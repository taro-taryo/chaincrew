"""
ChainCrew v3.24 - エージェント実行

v3.24更新（2026-01-17）:
- TASK-045: 別インスタンス起動機能強化
- AgentConfigLoaderとの統合（frontmatter設定の自動適用）
- インスタンス分離モード（isolated_instance）追加
- フック実行サポート（pre_execution, post_execution）
- コンテキスト引き継ぎの強化（previous_outputs）
- インスタンスロール指定（producer/reviewer/meta_reviewer）

v3.10修正（2026-01-13）:
- claude_agent_sdk.query()失敗時のエラーログ強化
- 認証エラーパターン（login, auth, credential, session expired）を検知
- エラーログを /logs/chaincrew_errors.log に出力
- stderrの詳細情報を記録

v3.9修正（2026-01-13）:
- 判断系タスクで「確認する」で終了してしまう問題を修正
- 注意事項に「最終回答を必ず出力する」を追加
- 途中経過だけで終わることを明示的に禁止

v3.8更新（2026-01-13）:
- タスク内のディレクトリパスを検出し、絶対パスとしてプロンプトに明示注入
- エージェントがパスを誤解する問題（親ディレクトリへの出力）を修正

v3.3から移行
"""

import re
import logging
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Tuple, Dict, Any
from dataclasses import dataclass, field

from claude_agent_sdk import query, ClaudeAgentOptions

from chaincrew.utils.constants import (
    BASE_PATH,
    AGENTS_PATH,
    CLAUDE_MD_PATH,
    DISALLOWED_TOOLS,
    TRIPLE_INSTANCE_CONFIG,
)
from chaincrew.utils.agent_config_loader import (
    AgentConfigLoader,
    LoadedAgentConfig,
    get_agent_config_loader,
)


# エラーログ設定
ERROR_LOG_PATH = BASE_PATH / "logs" / "chaincrew_errors.log"
ERROR_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

error_logger = logging.getLogger("chaincrew_errors")
error_logger.setLevel(logging.ERROR)

# ファイルハンドラ設定
file_handler = logging.FileHandler(ERROR_LOG_PATH, encoding="utf-8")
file_handler.setFormatter(logging.Formatter("%(message)s"))
error_logger.addHandler(file_handler)

# 認証エラー検知パターン
AUTH_ERROR_PATTERNS = [
    "login",
    "auth",
    "credential",
    "session expired",
]


# =============================================================================
# v3.24: インスタンスロール定義
# =============================================================================

class InstanceRole:
    """インスタンスの役割"""
    PRODUCER = "producer"
    REVIEWER = "reviewer"
    META_REVIEWER = "meta_reviewer"
    SINGLE = "single"  # 通常の単一インスタンス


@dataclass
class InstanceContext:
    """インスタンス間のコンテキスト情報"""
    instance_id: str
    role: str  # InstanceRoleの値
    round_number: int = 1
    previous_outputs: List[Dict[str, Any]] = field(default_factory=list)
    shared_data: Dict[str, Any] = field(default_factory=dict)

    def add_output(self, agent_id: str, role: str, output: str) -> None:
        """前インスタンスの出力を追加"""
        self.previous_outputs.append({
            "agent_id": agent_id,
            "role": role,
            "output": output,
            "timestamp": datetime.now().isoformat(),
        })

    def get_outputs_by_role(self, role: str) -> List[Dict[str, Any]]:
        """特定ロールの出力を取得"""
        return [o for o in self.previous_outputs if o.get("role") == role]

    def format_previous_outputs(self) -> str:
        """前インスタンスの出力をフォーマット"""
        if not self.previous_outputs:
            return ""

        lines = ["【前インスタンスの出力】"]
        for output in self.previous_outputs:
            role_label = {
                InstanceRole.PRODUCER: "Producer",
                InstanceRole.REVIEWER: "Reviewer",
                InstanceRole.META_REVIEWER: "Meta-Reviewer",
            }.get(output.get("role"), output.get("role", "Unknown"))

            lines.append(f"\n## {role_label} ({output.get('agent_id', 'unknown')}):")
            lines.append(output.get("output", ""))

        return "\n".join(lines)


@dataclass
class RunResult:
    """実行結果"""
    success: bool
    output: str
    agent_id: str
    instance_id: str
    role: str
    violations: List[str] = field(default_factory=list)
    hooks_executed: Dict[str, bool] = field(default_factory=dict)
    error: Optional[str] = None


class AgentRunner:
    """
    エージェント実行クラス

    v3.24: 別インスタンス起動機能強化
    - AgentConfigLoaderとの統合
    - インスタンス分離モード
    - フック実行サポート
    - コンテキスト引き継ぎ
    """

    def __init__(self, base_path: Path = BASE_PATH):
        self.base_path = base_path
        self.agents_path = base_path / "agents"
        # v3.24: AgentConfigLoaderの統合
        self._config_loader = get_agent_config_loader()
        # インスタンス追跡
        self._active_instances: Dict[str, InstanceContext] = {}

    def create_instance_context(
        self,
        role: str = InstanceRole.SINGLE,
        round_number: int = 1
    ) -> InstanceContext:
        """
        新しいインスタンスコンテキストを作成

        Args:
            role: インスタンスの役割
            round_number: ラウンド番号

        Returns:
            InstanceContext
        """
        instance_id = str(uuid.uuid4())[:8]
        context = InstanceContext(
            instance_id=instance_id,
            role=role,
            round_number=round_number,
        )
        self._active_instances[instance_id] = context
        return context

    def get_instance_context(self, instance_id: str) -> Optional[InstanceContext]:
        """インスタンスコンテキストを取得"""
        return self._active_instances.get(instance_id)

    def load_agent(self, agent_name: str) -> str:
        """エージェント定義を読み込む"""
        agent_file = self.agents_path / f"{agent_name}.md"
        if not agent_file.exists():
            return f"エージェント '{agent_name}' が見つかりません"
        return agent_file.read_text()

    def load_violations(self) -> str:
        """CLAUDE.mdから違反履歴を読み込む"""
        if not CLAUDE_MD_PATH.exists():
            return ""

        content = CLAUDE_MD_PATH.read_text()

        # 「過去の違反履歴」セクションを抽出
        if "## 過去の違反履歴" in content:
            start = content.find("## 過去の違反履歴")
            remaining = content[start + 20:]
            end_markers = ["\n## ", "\n---"]
            end_pos = len(remaining)
            for marker in end_markers:
                pos = remaining.find(marker)
                if pos != -1 and pos < end_pos:
                    end_pos = pos
            return remaining[:end_pos].strip()
        return ""

    def build_system_prompt(
        self,
        agent_name: str,
        role: str = InstanceRole.SINGLE,
        flow: str = "default"
    ) -> str:
        """
        エージェント用system_promptを構築

        v3.24: ロール別の指示を追加

        Args:
            agent_name: エージェント名
            role: インスタンスの役割
            flow: フロー名（3人レビュー設定参照用）

        Returns:
            str: システムプロンプト
        """
        agent_def = self.load_agent(agent_name)
        violations = self.load_violations()

        # v3.24: AgentConfigLoaderから設定を取得
        config = self._config_loader.load_config(agent_name)

        # ロール別の追加指示
        role_instructions = self._build_role_instructions(role, flow)

        # 適用ルールの要約
        rules_summary = self._build_rules_summary(config)

        return f"""
{agent_def}

{role_instructions}

{rules_summary}

【必須ルール】
- Markdownテーブルではなく箇条書きを使用する
- AI臭い表現を避ける（「〜することができます」「いかがでしょうか」は使用しない）
- 「〜しますか？」と確認せず、判断して実行する

【過去の違反履歴（同じ過ちを繰り返さない）】
{violations}
"""

    def _build_role_instructions(self, role: str, flow: str) -> str:
        """
        ロール別の追加指示を生成

        Args:
            role: インスタンスの役割
            flow: フロー名

        Returns:
            str: ロール別指示
        """
        if role == InstanceRole.SINGLE:
            return ""

        # フロー別設定を取得
        flow_config = TRIPLE_INSTANCE_CONFIG.get(flow, TRIPLE_INSTANCE_CONFIG.get("default", {}))
        review_focus = flow_config.get("review_focus", [])

        if role == InstanceRole.PRODUCER:
            return """
【あなたの役割: Producer（制作担当）】
- 成果物を制作することに集中する
- Reviewerからフィードバックを受けたら修正を行え
- 修正時は指摘事項に具体的に対応する
"""

        elif role == InstanceRole.REVIEWER:
            focus_items = "\n".join([f"- {f}" for f in review_focus]) if review_focus else "- 品質全般"
            return f"""
【あなたの役割: Reviewer（レビュー担当）】
- Producerの成果物をレビューする
- 以下の観点でフィードバックを行え:
{focus_items}
- 具体的な改善点を指摘する
- 「PASS」または「要修正」を明示する
"""

        elif role == InstanceRole.META_REVIEWER:
            return """
【あなたの役割: Meta-Reviewer（メタレビュー担当）】
- Producer/Reviewer間のやり取りを俯瞰的に評価する
- レビューの質を評価する（具体性、根拠、優先度）
- 収束判断を行え（続行/終了の判断）
- 最終的な品質判定を行え
"""

        return ""

    def _build_rules_summary(self, config: LoadedAgentConfig) -> str:
        """
        適用ルールの要約を生成

        Args:
            config: ロードされた設定

        Returns:
            str: ルール要約
        """
        if not config.applicable_rules:
            return ""

        lines = ["【適用ルール】"]
        for rule in config.applicable_rules[:5]:  # 上位5件のみ表示
            severity_icon = {
                "critical": "🚫",
                "error": "❌",
                "warning": "⚠️",
                "info": "ℹ️",
            }.get(rule.severity, "•")
            lines.append(f"{severity_icon} {rule.id}: {rule.description}")

        if len(config.applicable_rules) > 5:
            lines.append(f"...他{len(config.applicable_rules) - 5}件")

        return "\n".join(lines)

    def validate_output(self, output: str) -> list:
        """出力を検証し違反を検出"""
        violations = []

        # テーブル検出
        if re.search(r'^\|.+\|', output, re.MULTILINE):
            violations.append("WARNING: Markdownテーブル検出（箇条書き推奨）")

        # AI臭フレーズ検出
        ai_phrases = [
            "することができます",
            "してみてはいかがでしょうか",
            "お気軽に",
            "と言えるでしょう",
            "ではないでしょうか"
        ]
        for phrase in ai_phrases:
            if phrase in output:
                violations.append(f"WARNING: AI臭フレーズ '{phrase}'")

        return violations

    def extract_directory_paths(self, task: str) -> List[Tuple[str, str]]:
        """
        タスクからディレクトリパスを検出し、絶対パスに変換

        v3.8追加: パス誤解問題の修正

        パターン:
        - /data/sales/listings/xxx/  (末尾スラッシュ)
        - /data/sales/listings/xxx-copypaste/ (コピペディレクトリ)
        - /path/to/dir/filename.txt (ファイルを含むパス → ディレクトリ部分抽出)

        Args:
            task: タスク内容

        Returns:
            List[Tuple[str, str]]: [(相対パス, 絶対パス), ...]
        """
        results = []

        # パターン1: 末尾スラッシュのディレクトリパス
        dir_pattern = r'(/[^\s]+/)'
        for match in re.finditer(dir_pattern, task):
            relative_path = match.group(1)
            # base_pathと結合して絶対パスを生成
            if relative_path.startswith('/'):
                absolute_path = str(self.base_path) + relative_path
            else:
                absolute_path = str(self.base_path / relative_path)
            results.append((relative_path, absolute_path))

        # パターン2: ファイルパスからディレクトリを抽出
        file_pattern = r'(/[^\s]+\.(txt|md|json|py))'
        for match in re.finditer(file_pattern, task):
            file_path = match.group(1)
            dir_path = str(Path(file_path).parent) + "/"
            if dir_path not in [r[0] for r in results]:
                if dir_path.startswith('/'):
                    absolute_path = str(self.base_path) + dir_path
                else:
                    absolute_path = str(self.base_path / dir_path)
                results.append((dir_path, absolute_path))

        return results

    def build_path_instruction(self, task: str) -> str:
        """
        パス関連の明示的な指示を生成

        v3.8追加: エージェントにパスを正確に伝える

        Args:
            task: タスク内容

        Returns:
            str: パス指示セクション（パスがなければ空文字）
        """
        paths = self.extract_directory_paths(task)
        if not paths:
            return ""

        lines = ["【出力先ディレクトリ（絶対パス・厳守）】"]
        for relative, absolute in paths:
            lines.append(f"- {relative} → {absolute}")
        lines.append("")
        lines.append("※ 上記の絶対パスを使用する。親ディレクトリや別の場所に作成しない。")

        return "\n".join(lines)

    def _detect_error_type(self, error_message: str) -> str:
        """
        エラーメッセージから認証エラーかどうかを判定

        Args:
            error_message: エラーメッセージ

        Returns:
            str: "AUTH_ERROR" or "EXECUTION_ERROR"
        """
        error_lower = error_message.lower()
        for pattern in AUTH_ERROR_PATTERNS:
            if pattern in error_lower:
                return "AUTH_ERROR"
        return "EXECUTION_ERROR"

    def _log_error(
        self,
        task_id: str,
        agent_name: str,
        error_type: str,
        error_message: str
    ) -> None:
        """
        エラーログをファイルに出力

        フォーマット: {timestamp} | {task_id} | {agent_name} | {error_type} | {error_message}

        Args:
            task_id: タスクID（なければ"N/A"）
            agent_name: エージェント名
            error_type: エラー種別（AUTH_ERROR / EXECUTION_ERROR）
            error_message: エラー詳細メッセージ
        """
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # 改行をスペースに置換してログの1行性を保つ
        sanitized_message = error_message.replace("\n", " ").replace("\r", "")
        log_line = f"{timestamp} | {task_id} | {agent_name} | {error_type} | {sanitized_message}"
        error_logger.error(log_line)

    async def run(
        self,
        agent_name: str,
        task: str,
        context: str = "",
        max_turns: int = 20,
        task_id: str = "N/A",
        role: str = InstanceRole.SINGLE,
        flow: str = "default"
    ) -> str:
        """
        単一エージェントを実行

        Args:
            agent_name: エージェント名（例: "copywriter", "qa-lead"）
            task: タスク内容
            context: コンテキスト（前のエージェントの出力など）
            max_turns: 最大ターン数
            task_id: タスクID（エラーログ用）
            role: インスタンスの役割（v3.24追加）
            flow: フロー名（v3.24追加）

        Returns:
            str: エージェントの出力

        Raises:
            Exception: query()が失敗した場合（エラーログ出力後に再raise）
        """
        # v3.24: ロール対応のシステムプロンプト
        system_prompt = self.build_system_prompt(agent_name, role=role, flow=flow)

        # v3.8: パス指示を生成
        path_instruction = self.build_path_instruction(task)

        full_prompt = f"""
【コンテキスト】
{context}

【タスク】
{task}

{path_instruction}

【注意事項（必須）】
- ファイルを読む場合はReadツールを使用する
- 検索にはGrepまたはGlobツールを使用する
- 出力は具体的な内容を含めよ（「〜を確認しました」だけでなく実データを示せ）
- ファイル作成時は指定された絶対パスを厳守する

【最重要: 必ず最終回答を出力する】
- 「〜を確認する」「〜を調査する」で終わるな
- 途中経過だけでなく、最終的な結論・判断・成果物を必ず出力する
- 判断依頼なら判断結果を、作成依頼なら作成したファイル内容を出力する
- 不完全な状態で終わることは禁止
"""

        options = ClaudeAgentOptions(
            tools={"type": "preset", "preset": "claude_code"},
            disallowed_tools=DISALLOWED_TOOLS,
            permission_mode="bypassPermissions",
            system_prompt=system_prompt,
            cwd=str(self.base_path),
            max_turns=max_turns,
            max_buffer_size=500000,
        )

        try:
            result = ""
            async for msg in query(prompt=full_prompt, options=options):
                if hasattr(msg, 'content'):
                    for block in msg.content:
                        if hasattr(block, 'text'):
                            result += block.text

            return result

        except Exception as e:
            # エラーメッセージを取得
            error_message = str(e)

            # stderrがある場合は追加
            if hasattr(e, 'stderr') and e.stderr:
                error_message += f" | stderr: {e.stderr}"

            # エラー種別を判定
            error_type = self._detect_error_type(error_message)

            # エラーログ出力
            self._log_error(
                task_id=task_id,
                agent_name=agent_name,
                error_type=error_type,
                error_message=error_message
            )

            # 呼び出し元に例外を伝播
            raise

    async def run_isolated(
        self,
        agent_name: str,
        task: str,
        instance_context: InstanceContext,
        max_turns: int = 20,
        task_id: str = "N/A",
        flow: str = "default"
    ) -> RunResult:
        """
        v3.24: 分離インスタンスとしてエージェントを実行

        別インスタンスとして起動し、コンテキストを完全に分離する。
        3人レビュー体制（Producer/Reviewer/Meta-Reviewer）用。

        Args:
            agent_name: エージェント名
            task: タスク内容
            instance_context: インスタンスコンテキスト
            max_turns: 最大ターン数
            task_id: タスクID
            flow: フロー名

        Returns:
            RunResult: 実行結果
        """
        role = instance_context.role

        # 前インスタンスの出力をコンテキストとして構築
        previous_context = instance_context.format_previous_outputs()

        # ロール別のシステムプロンプト
        system_prompt = self.build_system_prompt(agent_name, role=role, flow=flow)

        # AgentConfigからフック情報を取得
        config = self._config_loader.load_config(agent_name)
        hooks_executed = {}

        # pre_executionフックの実行（プレースホルダー）
        for hook_id in config.hooks.pre_execution:
            hooks_executed[f"pre_{hook_id}"] = True  # 実際のフック実行はここに実装

        # パス指示を生成
        path_instruction = self.build_path_instruction(task)

        # ロール別のタスク補足
        role_task_supplement = self._build_role_task_supplement(role, instance_context)

        full_prompt = f"""
{previous_context}

【タスク】
{task}

{role_task_supplement}

{path_instruction}

【インスタンス情報】
- Instance ID: {instance_context.instance_id}
- Role: {role}
- Round: {instance_context.round_number}

【注意事項（必須）】
- ファイルを読む場合はReadツールを使用する
- 検索にはGrepまたはGlobツールを使用する
- 出力は具体的な内容を含めよ
- ファイル作成時は指定された絶対パスを厳守する

【最重要: 必ず最終回答を出力する】
- 「〜を確認する」「〜を調査する」で終わるな
- 途中経過だけでなく、最終的な結論・判断・成果物を必ず出力する
- 不完全な状態で終わることは禁止
"""

        options = ClaudeAgentOptions(
            tools={"type": "preset", "preset": "claude_code"},
            disallowed_tools=DISALLOWED_TOOLS,
            permission_mode="bypassPermissions",
            system_prompt=system_prompt,
            cwd=str(self.base_path),
            max_turns=max_turns,
            max_buffer_size=500000,
        )

        try:
            result = ""
            async for msg in query(prompt=full_prompt, options=options):
                if hasattr(msg, 'content'):
                    for block in msg.content:
                        if hasattr(block, 'text'):
                            result += block.text

            # 出力検証
            violations = self.validate_output(result)

            # post_executionフックの実行（プレースホルダー）
            for hook_id in config.hooks.post_execution:
                hooks_executed[f"post_{hook_id}"] = True

            # コンテキストに出力を記録
            instance_context.add_output(agent_name, role, result)

            return RunResult(
                success=True,
                output=result,
                agent_id=agent_name,
                instance_id=instance_context.instance_id,
                role=role,
                violations=violations,
                hooks_executed=hooks_executed,
            )

        except Exception as e:
            error_message = str(e)
            if hasattr(e, 'stderr') and e.stderr:
                error_message += f" | stderr: {e.stderr}"

            error_type = self._detect_error_type(error_message)
            self._log_error(task_id, agent_name, error_type, error_message)

            return RunResult(
                success=False,
                output="",
                agent_id=agent_name,
                instance_id=instance_context.instance_id,
                role=role,
                error=error_message,
                hooks_executed=hooks_executed,
            )

    def _build_role_task_supplement(
        self,
        role: str,
        context: InstanceContext
    ) -> str:
        """
        ロール別のタスク補足指示を生成

        Args:
            role: インスタンスの役割
            context: インスタンスコンテキスト

        Returns:
            str: タスク補足指示
        """
        if role == InstanceRole.PRODUCER:
            if context.round_number == 1:
                return "【指示】初回の成果物を制作する。"
            else:
                return f"【指示】Round {context.round_number}: Reviewerのフィードバックを受けて修正する。"

        elif role == InstanceRole.REVIEWER:
            return "【指示】Producerの成果物をレビューし、具体的なフィードバックを提供する。"

        elif role == InstanceRole.META_REVIEWER:
            return """【指示】Producer/Reviewer間のやり取りを評価する。
以下の形式で出力:

## 決定
- CONTINUE: 続行（追加修正が必要）
- FINALIZE: 終了（品質基準達成）

## 評価理由
[具体的な評価]

## 品質スコア（10点満点）
[スコア]"""

        return ""

    def get_flow_agents(self, flow: str) -> Dict[str, str]:
        """
        フロー用のエージェント設定を取得

        Args:
            flow: フロー名

        Returns:
            Dict[str, str]: {producer, reviewer, meta_reviewer}
        """
        config = TRIPLE_INSTANCE_CONFIG.get(flow, TRIPLE_INSTANCE_CONFIG.get("default", {}))
        return {
            "producer": config.get("producer", "copywriter"),
            "reviewer": config.get("reviewer", "qa-lead"),
            "meta_reviewer": config.get("meta_reviewer", "ceo"),
        }
