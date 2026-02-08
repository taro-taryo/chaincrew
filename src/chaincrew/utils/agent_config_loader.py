"""
ChainCrew v3.23.0 - Agent Config Loader

FrontmatterParserとagent-rules.jsonを統合し、
エージェント実行時に必要な設定をロードする。

タスクID: TASK-040
作成日: 2026-01-17

設計書参照:
- /docs/designs/subagent-config-interface-design.md
"""

import json
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field

from .frontmatter_parser import (
    FrontmatterParser,
    AgentFrontmatter,
    AgentRules,
    AgentHooks,
    get_frontmatter_parser,
)
from chaincrew.paths import get_project_root

logger = logging.getLogger(__name__)


# =============================================================================
# 定数
# =============================================================================

BASE_PATH = get_project_root()
RULES_PATH = BASE_PATH / "config" / "rules" / "agent-rules.json"
AGENTS_PATH = BASE_PATH / "agents"


# =============================================================================
# データクラス
# =============================================================================

@dataclass
class RuleDefinition:
    """個別ルール定義"""
    id: str
    description: str
    severity: str = "warning"  # critical | error | warning | info
    check_type: str = "regex"  # regex | keyword | custom
    patterns: List[str] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)
    invert_match: bool = False
    action: str = "warn"  # block | block_on_fail | warn_and_log | warn | log
    validator: Optional[str] = None
    config_ref: Optional[str] = None


@dataclass
class LoadedAgentConfig:
    """ロードされたエージェント設定"""
    agent_id: str
    category: str
    frontmatter: Optional[AgentFrontmatter]
    applicable_rules: List[RuleDefinition]
    hooks: AgentHooks
    inherit_chain: List[str]
    has_frontmatter: bool


# =============================================================================
# Agent Config Loader
# =============================================================================

class AgentConfigLoader:
    """
    エージェント設定ロードクラス

    Frontmatterとagent-rules.jsonを統合し、
    エージェント実行に必要な設定を提供する。

    使用例:
        loader = AgentConfigLoader()
        config = loader.load_config("copywriter")
        for rule in config.applicable_rules:
            print(f"{rule.id}: {rule.description}")
    """

    def __init__(
        self,
        agents_path: Path = None,
        rules_path: Path = None
    ):
        """
        初期化

        Args:
            agents_path: エージェント定義ファイルのディレクトリパス
            rules_path: agent-rules.jsonのパス
        """
        self.agents_path = agents_path or AGENTS_PATH
        self.rules_path = rules_path or RULES_PATH
        self._rules_cache: Optional[Dict[str, Any]] = None
        self._frontmatter_parser = FrontmatterParser(self.agents_path)

    def _load_rules_json(self) -> Dict[str, Any]:
        """agent-rules.jsonをロード（キャッシュ付き）"""
        if self._rules_cache is not None:
            return self._rules_cache

        if not self.rules_path.exists():
            logger.warning(f"[AgentConfigLoader] agent-rules.json not found: {self.rules_path}")
            return {}

        try:
            self._rules_cache = json.loads(self.rules_path.read_text(encoding='utf-8'))
            return self._rules_cache
        except json.JSONDecodeError as e:
            logger.error(f"[AgentConfigLoader] JSON parse error: {e}")
            return {}

    def _get_rule_sets(self) -> Dict[str, Any]:
        """ルールセット定義を取得"""
        rules_json = self._load_rules_json()
        return rules_json.get("rule_sets", {})

    def _get_agent_overrides(self) -> Dict[str, Any]:
        """エージェント別オーバーライド設定を取得"""
        rules_json = self._load_rules_json()
        return rules_json.get("agent_overrides", {})

    def _get_default_rules(self) -> Dict[str, Any]:
        """デフォルトルール設定を取得"""
        rules_json = self._load_rules_json()
        return rules_json.get("default_rules", {"inherit": ["base"]})

    def _parse_rule(self, rule_data: Dict[str, Any]) -> RuleDefinition:
        """ルールデータをRuleDefinitionに変換"""
        return RuleDefinition(
            id=rule_data.get("id", "unknown"),
            description=rule_data.get("description", ""),
            severity=rule_data.get("severity", "warning"),
            check_type=rule_data.get("check_type", "regex"),
            patterns=rule_data.get("patterns", []),
            keywords=rule_data.get("keywords", []),
            invert_match=rule_data.get("invert_match", False),
            action=rule_data.get("action", "warn"),
            validator=rule_data.get("validator"),
            config_ref=rule_data.get("config_ref"),
        )

    def _resolve_applicable_rules(
        self,
        agent_id: str,
        frontmatter: Optional[AgentFrontmatter] = None
    ) -> tuple[List[RuleDefinition], List[str]]:
        """
        エージェントに適用されるルールを解決

        優先順位:
        1. Frontmatterのrules.overrides (有効/無効切り替え)
        2. Frontmatterのrules.specific
        3. agent-rules.jsonのagent_overrides.specific_rules
        4. agent-rules.jsonのagent_overrides.inherit -> rule_sets展開
        5. Frontmatterのrules.inherit
        6. デフォルト(base)

        Returns:
            (適用ルールリスト, 継承チェーン)
        """
        rules: List[RuleDefinition] = []
        inherit_chain: List[str] = []
        disabled_rule_ids: set = set()

        rule_sets = self._get_rule_sets()
        agent_overrides = self._get_agent_overrides()
        default_rules = self._get_default_rules()

        # エージェント固有のオーバーライド取得
        override = agent_overrides.get(agent_id, default_rules)

        # 1. 無効化ルールIDを収集
        disabled_rule_ids.update(override.get("disabled_rules", []))

        # Frontmatterからの無効化も追加
        if frontmatter and frontmatter.rules.overrides:
            for ov in frontmatter.rules.overrides:
                if isinstance(ov, dict) and ov.get("enabled") is False:
                    disabled_rule_ids.add(ov.get("rule_id", ""))

        # 2. 継承ルールセットを解決
        inherit_list = override.get("inherit", ["base"])

        # Frontmatterの継承設定をマージ
        if frontmatter and frontmatter.rules.inherit:
            for inh in frontmatter.rules.inherit:
                if inh not in inherit_list:
                    inherit_list.append(inh)

        # 継承ルールセットからルール収集
        for set_id in inherit_list:
            rule_set = rule_sets.get(set_id, {})
            if rule_set:
                inherit_chain.append(set_id)
                for rule_data in rule_set.get("rules", []):
                    rule = self._parse_rule(rule_data)
                    if rule.id not in disabled_rule_ids:
                        rules.append(rule)

        # 3. agent_overridesのspecific_rulesを追加
        for rule_data in override.get("specific_rules", []):
            rule = self._parse_rule(rule_data)
            if rule.id not in disabled_rule_ids:
                rules.append(rule)

        # 4. Frontmatterのspecificルールを追加
        # (これはルールIDなので、rule_setsから検索する必要がある)
        if frontmatter and frontmatter.rules.specific:
            for specific_id in frontmatter.rules.specific:
                # specific_idはルールセットIDまたは個別ルールID
                if specific_id in rule_sets:
                    inherit_chain.append(specific_id)
                    for rule_data in rule_sets[specific_id].get("rules", []):
                        rule = self._parse_rule(rule_data)
                        if rule.id not in disabled_rule_ids:
                            rules.append(rule)

        # 重複除去（ID基準）
        seen_ids = set()
        unique_rules = []
        for rule in rules:
            if rule.id not in seen_ids:
                seen_ids.add(rule.id)
                unique_rules.append(rule)

        return unique_rules, inherit_chain

    def load_config(self, agent_id: str) -> LoadedAgentConfig:
        """
        エージェント設定をロード

        Args:
            agent_id: エージェントID（例: "copywriter"）

        Returns:
            LoadedAgentConfig
        """
        # Frontmatter取得を試行
        frontmatter = self._frontmatter_parser.get_agent_config(agent_id)
        has_frontmatter = frontmatter is not None

        # カテゴリ決定（Frontmatter優先、なければagent_overridesから推定）
        category = "general"
        if frontmatter:
            category = frontmatter.category
        else:
            # agent-rules.jsonのagent_overridesから推定
            overrides = self._get_agent_overrides().get(agent_id, {})
            inherit = overrides.get("inherit", [])
            if "content_quality" in inherit:
                category = "content_creation"
            elif "qa_strict" in inherit:
                category = "qa"
            elif "code_quality" in inherit:
                category = "operations"
            elif "research_quality" in inherit:
                category = "research"

        # ルール解決
        applicable_rules, inherit_chain = self._resolve_applicable_rules(agent_id, frontmatter)

        # フック設定
        hooks = frontmatter.hooks if frontmatter else AgentHooks()

        return LoadedAgentConfig(
            agent_id=agent_id,
            category=category,
            frontmatter=frontmatter,
            applicable_rules=applicable_rules,
            hooks=hooks,
            inherit_chain=inherit_chain,
            has_frontmatter=has_frontmatter,
        )

    def list_agents_with_config(self) -> List[str]:
        """設定が存在するエージェント一覧を取得"""
        agents = set()

        # agent-rules.jsonのagent_overridesから
        for agent_id in self._get_agent_overrides().keys():
            agents.add(agent_id)

        # Frontmatter付きエージェントファイルから
        for md_file in self.agents_path.glob("*.md"):
            frontmatter = self._frontmatter_parser.parse_file(md_file)
            if frontmatter:
                agents.add(frontmatter.agent_id)

        return sorted(list(agents))

    def validate_config(self, agent_id: str) -> List[str]:
        """
        エージェント設定の検証

        Args:
            agent_id: エージェントID

        Returns:
            List[str]: 警告・エラーメッセージのリスト（空なら問題なし）
        """
        issues = []
        config = self.load_config(agent_id)

        # Frontmatterの有無チェック
        if not config.has_frontmatter:
            issues.append(f"[INFO] {agent_id}: Frontmatterが未設定（agent-rules.jsonのみで動作）")

        # ルールの整合性チェック
        if not config.applicable_rules:
            issues.append(f"[WARNING] {agent_id}: 適用ルールが0件")

        # 継承チェーンにbaseが含まれるか
        if "base" not in config.inherit_chain:
            issues.append(f"[WARNING] {agent_id}: baseルールセットが継承されていません")

        # フックの検証（フックスクリプトの存在確認）
        hooks_path = BASE_PATH / "scripts" / "hooks"
        for hook_id in config.hooks.pre_execution:
            hook_file = hooks_path / f"{hook_id}.py"
            if not hook_file.exists():
                issues.append(f"[WARNING] {agent_id}: pre_execution hook not found: {hook_id}")

        for hook_id in config.hooks.post_execution:
            hook_file = hooks_path / f"{hook_id}.py"
            if not hook_file.exists():
                issues.append(f"[WARNING] {agent_id}: post_execution hook not found: {hook_id}")

        return issues

    def reload(self):
        """設定をリロード（キャッシュクリア）"""
        self._rules_cache = None
        logger.info("[AgentConfigLoader] Configuration reloaded")


# =============================================================================
# グローバルインスタンス
# =============================================================================

_global_loader: Optional[AgentConfigLoader] = None


def get_agent_config_loader() -> AgentConfigLoader:
    """グローバルローダーインスタンスを取得"""
    global _global_loader
    if _global_loader is None:
        _global_loader = AgentConfigLoader()
    return _global_loader


def load_agent_config(agent_id: str) -> LoadedAgentConfig:
    """
    エージェント設定をロード（ショートカット関数）

    Args:
        agent_id: エージェントID

    Returns:
        LoadedAgentConfig
    """
    return get_agent_config_loader().load_config(agent_id)


def reset_agent_config_loader():
    """グローバルローダーをリセット（テスト用）"""
    global _global_loader
    _global_loader = None
