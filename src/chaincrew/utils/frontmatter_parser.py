"""
ChainCrew v3.23.0 - Frontmatter Parser

エージェント定義ファイル(.md)のYAML Frontmatterを解析し、
エージェント固有のルール・フック設定を取得する。

タスクID: TASK-040
作成日: 2026-01-17

設計書参照:
- /docs/designs/subagent-config-interface-design.md
"""

import re
import yaml
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


# =============================================================================
# データクラス定義
# =============================================================================

@dataclass
class AgentRules:
    """エージェントに適用されるルール設定"""
    inherit: List[str] = field(default_factory=list)
    specific: List[str] = field(default_factory=list)
    overrides: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class AgentHooks:
    """エージェント固有のフック設定"""
    pre_execution: List[str] = field(default_factory=list)
    post_execution: List[str] = field(default_factory=list)
    on_error: List[str] = field(default_factory=list)


@dataclass
class IOConstraints:
    """入出力制約"""
    input: Dict[str, Any] = field(default_factory=dict)
    output: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TimeBox:
    """タイムボックス設定"""
    warning_minutes: int = 30
    error_minutes: int = 60
    action_on_timeout: str = "warn"  # escalate | warn | abort


@dataclass
class ReviewConfig:
    """レビュー設定"""
    required: bool = False
    reviewer: Optional[str] = None
    meta_reviewer: Optional[str] = None
    max_rounds: int = 3
    focus: List[str] = field(default_factory=list)


@dataclass
class AgentFrontmatter:
    """エージェント定義のFrontmatter"""
    agent_id: str
    version: str = "1.0"
    category: str = "general"  # content_creation | qa | research | operations | executive | general
    rules: AgentRules = field(default_factory=AgentRules)
    hooks: AgentHooks = field(default_factory=AgentHooks)
    io_constraints: IOConstraints = field(default_factory=IOConstraints)
    time_box: TimeBox = field(default_factory=TimeBox)
    review: ReviewConfig = field(default_factory=ReviewConfig)
    raw_yaml: Dict[str, Any] = field(default_factory=dict)


# =============================================================================
# Frontmatter Parser
# =============================================================================

class FrontmatterParser:
    """
    Markdownファイルからフロントマターを解析するパーサー

    対応フォーマット:
    ---
    agent_id: copywriter
    version: "1.0"
    category: content_creation
    rules:
      inherit: [base, content_quality]
      specific: [character_consistency]
    hooks:
      pre_execution: [check_character_loaded]
      post_execution: [ai_voice_audit]
    ---
    """

    # フロントマター検出の正規表現
    FRONTMATTER_PATTERN = re.compile(
        r'^---\s*\n(.*?)\n---\s*\n',
        re.DOTALL
    )

    def __init__(self, agents_path: Path = None):
        """
        初期化

        Args:
            agents_path: エージェント定義ファイルのディレクトリパス
        """
        self.agents_path = agents_path

    def parse_file(self, file_path: Path) -> Optional[AgentFrontmatter]:
        """
        ファイルからフロントマターを解析

        Args:
            file_path: Markdownファイルパス

        Returns:
            AgentFrontmatter or None (フロントマターがない場合)
        """
        if not file_path.exists():
            logger.warning(f"[FrontmatterParser] ファイルが存在しません: {file_path}")
            return None

        content = file_path.read_text(encoding='utf-8')
        return self.parse_content(content, file_path.stem)

    def parse_content(
        self,
        content: str,
        default_agent_id: str = "unknown"
    ) -> Optional[AgentFrontmatter]:
        """
        コンテンツからフロントマターを解析

        Args:
            content: Markdownコンテンツ
            default_agent_id: フロントマターにagent_idがない場合のデフォルト値

        Returns:
            AgentFrontmatter or None
        """
        match = self.FRONTMATTER_PATTERN.match(content)
        if not match:
            return None

        yaml_content = match.group(1)

        try:
            data = yaml.safe_load(yaml_content)
            if not isinstance(data, dict):
                logger.warning(f"[FrontmatterParser] 無効なYAML形式")
                return None

            return self._parse_dict(data, default_agent_id)

        except yaml.YAMLError as e:
            logger.error(f"[FrontmatterParser] YAML解析エラー: {e}")
            return None

    def _parse_dict(
        self,
        data: Dict[str, Any],
        default_agent_id: str
    ) -> AgentFrontmatter:
        """
        辞書からAgentFrontmatterを生成

        Args:
            data: YAML辞書
            default_agent_id: デフォルトのエージェントID

        Returns:
            AgentFrontmatter
        """
        # 基本情報
        agent_id = data.get('agent_id', default_agent_id)
        version = str(data.get('version', '1.0'))
        category = data.get('category', 'general')

        # ルール設定
        rules_data = data.get('rules', {})
        rules = AgentRules(
            inherit=rules_data.get('inherit', []) if isinstance(rules_data.get('inherit'), list) else [],
            specific=rules_data.get('specific', []) if isinstance(rules_data.get('specific'), list) else [],
            overrides=rules_data.get('overrides', []) if isinstance(rules_data.get('overrides'), list) else [],
        )

        # フック設定
        hooks_data = data.get('hooks', {})
        hooks = AgentHooks(
            pre_execution=hooks_data.get('pre_execution', []) if isinstance(hooks_data.get('pre_execution'), list) else [],
            post_execution=hooks_data.get('post_execution', []) if isinstance(hooks_data.get('post_execution'), list) else [],
            on_error=hooks_data.get('on_error', []) if isinstance(hooks_data.get('on_error'), list) else [],
        )

        # 入出力制約
        io_data = data.get('io_constraints', {})
        io_constraints = IOConstraints(
            input=io_data.get('input', {}) if isinstance(io_data.get('input'), dict) else {},
            output=io_data.get('output', {}) if isinstance(io_data.get('output'), dict) else {},
        )

        # タイムボックス
        tb_data = data.get('time_box', {})
        time_box = TimeBox(
            warning_minutes=tb_data.get('warning_minutes', 30),
            error_minutes=tb_data.get('error_minutes', 60),
            action_on_timeout=tb_data.get('action_on_timeout', 'warn'),
        )

        # レビュー設定
        review_data = data.get('review', {})
        review = ReviewConfig(
            required=review_data.get('required', False),
            reviewer=review_data.get('reviewer'),
            meta_reviewer=review_data.get('meta_reviewer'),
            max_rounds=review_data.get('max_rounds', 3),
            focus=review_data.get('focus', []) if isinstance(review_data.get('focus'), list) else [],
        )

        return AgentFrontmatter(
            agent_id=agent_id,
            version=version,
            category=category,
            rules=rules,
            hooks=hooks,
            io_constraints=io_constraints,
            time_box=time_box,
            review=review,
            raw_yaml=data,
        )

    def get_agent_config(self, agent_name: str) -> Optional[AgentFrontmatter]:
        """
        エージェント名からフロントマターを取得

        Args:
            agent_name: エージェント名（例: "copywriter"）

        Returns:
            AgentFrontmatter or None
        """
        if not self.agents_path:
            logger.warning("[FrontmatterParser] agents_pathが未設定")
            return None

        agent_file = self.agents_path / f"{agent_name}.md"
        return self.parse_file(agent_file)

    def list_configured_agents(self) -> List[str]:
        """
        フロントマターが設定されているエージェント一覧を取得

        Returns:
            List[str]: エージェント名のリスト
        """
        if not self.agents_path:
            return []

        configured = []
        for md_file in self.agents_path.glob("*.md"):
            frontmatter = self.parse_file(md_file)
            if frontmatter:
                configured.append(frontmatter.agent_id)

        return configured


# =============================================================================
# ヘルパー関数
# =============================================================================

def extract_body_without_frontmatter(content: str) -> str:
    """
    フロントマターを除いた本文を取得

    Args:
        content: Markdownコンテンツ

    Returns:
        str: フロントマターを除いた本文
    """
    match = FrontmatterParser.FRONTMATTER_PATTERN.match(content)
    if match:
        return content[match.end():]
    return content


def has_frontmatter(content: str) -> bool:
    """
    フロントマターが存在するか確認

    Args:
        content: Markdownコンテンツ

    Returns:
        bool: フロントマターが存在するか
    """
    return bool(FrontmatterParser.FRONTMATTER_PATTERN.match(content))


# =============================================================================
# グローバルインスタンス
# =============================================================================

_global_parser: Optional[FrontmatterParser] = None


def get_frontmatter_parser(agents_path: Path = None) -> FrontmatterParser:
    """
    グローバルパーサーインスタンスを取得

    Args:
        agents_path: エージェント定義ファイルのディレクトリパス（初回のみ有効）

    Returns:
        FrontmatterParser
    """
    global _global_parser
    if _global_parser is None:
        _global_parser = FrontmatterParser(agents_path)
    return _global_parser


def reset_frontmatter_parser():
    """グローバルパーサーをリセット（テスト用）"""
    global _global_parser
    _global_parser = None
