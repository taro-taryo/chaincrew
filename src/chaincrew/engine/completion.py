"""
ChainCrew v3.5 - Python完了条件チェック

v3.5更新:
- 依存関係チェック機能追加
- dependency_check: 依存先コードの更新チェック
- dependency_updated: 依存先ファイルの更新確認
- consistency_check: 整合性チェック
"""

import re
import os
from pathlib import Path
from typing import List, Callable, Any, Optional

from chaincrew.utils.models import CompletionCondition, CompletionResult


class CompletionChecker:
    """
    Pythonによる完了条件チェック

    Claudeが完了条件を無視しがちなので、
    Pythonで強制的にチェックする

    v3.5: 依存関係チェック追加
    - エージェント定義作成時、関連Pythonコードの更新漏れを検出
    """

    def __init__(self, base_path: Optional[Path] = None):
        """
        Args:
            base_path: プロジェクトベースパス（依存関係チェック用）
        """
        self.base_path = base_path
        self._dependency_registry = None

    @property
    def dependency_registry(self):
        """遅延初期化で依存関係レジストリを取得"""
        if self._dependency_registry is None and self.base_path:
            from chaincrew.utils.dependency_registry import DependencyRegistry
            self._dependency_registry = DependencyRegistry(self.base_path)
        return self._dependency_registry

    def check(
        self,
        output: str,
        conditions: List[CompletionCondition]
    ) -> CompletionResult:
        """
        完了条件をPythonでチェック

        チェックタイプ:
        - file_exists: 指定ファイルが存在するか
        - content_contains: 出力に特定文字列が含まれるか
        - no_table: Markdownテーブルがないか
        - word_count: 文字数が範囲内か
        - custom: カスタムチェック関数

        Args:
            output: 出力内容
            conditions: 完了条件リスト

        Returns:
            CompletionResult: チェック結果
        """
        passed = []
        failed = []

        for condition in conditions:
            if self._check_condition(output, condition):
                passed.append(condition.description)
            else:
                failed.append(condition.description)

        return CompletionResult(
            all_passed=len(failed) == 0,
            passed_conditions=passed,
            failed_conditions=failed
        )

    def _check_condition(
        self,
        output: str,
        condition: CompletionCondition
    ) -> bool:
        """個別条件チェック"""

        if condition.check_type == "file_exists":
            path = Path(condition.params["path"])
            return path.exists()

        elif condition.check_type == "content_contains":
            target = condition.params["target"]
            return target in output

        elif condition.check_type == "content_not_contains":
            target = condition.params["target"]
            return target not in output

        elif condition.check_type == "no_table":
            # Markdownテーブル検出
            return not re.search(r'^\|.+\|', output, re.MULTILINE)

        elif condition.check_type == "word_count":
            min_count = condition.params.get("min", 0)
            max_count = condition.params.get("max", float('inf'))
            word_count = len(output)
            return min_count <= word_count <= max_count

        elif condition.check_type == "regex_match":
            pattern = condition.params["pattern"]
            return bool(re.search(pattern, output))

        elif condition.check_type == "regex_not_match":
            pattern = condition.params["pattern"]
            return not bool(re.search(pattern, output))

        elif condition.check_type == "custom":
            # カスタム関数呼び出し
            func = condition.params.get("function")
            if callable(func):
                return func(output)
            return False

        # v3.5: 依存関係チェック
        elif condition.check_type == "dependency_check":
            return self._check_dependency(output, condition)

        elif condition.check_type == "dependency_updated":
            return self._check_dependency_updated(output, condition)

        elif condition.check_type == "consistency_check":
            return self._check_consistency(output, condition)

        return False

    def _check_dependency(
        self,
        output: str,
        condition: CompletionCondition
    ) -> bool:
        """
        依存先コードの更新チェック

        エージェント定義を作成/更新した場合、
        関連するPythonコードの更新が出力に含まれているかチェック

        Args:
            output: タスク出力
            condition: 完了条件

        Returns:
            bool: チェック結果
        """
        task = condition.params.get("task", "")

        # エージェント名を抽出
        agent_match = re.search(r'/agents/([a-z\-]+)\.md', task)
        if not agent_match:
            # エージェント定義タスクでなければパス
            return True

        agent_name = agent_match.group(1)

        # 出力に依存先の更新言及があるかチェック
        dependency_keywords = [
            "pmo_integrator",
            "DOMAIN_DECOMPOSERS",
            "依存先",
            "マッピング",
            "更新済み",
            "整合性確認",
        ]

        # 少なくとも1つの依存関連キーワードがあればOK
        # または、依存先が存在しないシンプルなエージェントならパス
        if self.dependency_registry:
            impact = self.dependency_registry.analyze_impact(
                f"/agents/{agent_name}.md"
            )
            if not impact.requires_update and not impact.affected_files:
                # 依存先なし
                return True

        for keyword in dependency_keywords:
            if keyword in output:
                return True

        return False

    def _check_dependency_updated(
        self,
        output: str,
        condition: CompletionCondition
    ) -> bool:
        """
        依存先ファイルの更新確認

        Args:
            output: タスク出力
            condition: 完了条件

        Returns:
            bool: チェック結果
        """
        target_file = condition.params.get("target_file", "")
        source_file = condition.params.get("source_file", "")

        if not target_file:
            return True

        # 出力にターゲットファイルへの更新言及があるかチェック
        target_name = Path(target_file).name
        update_patterns = [
            f"{target_name}.*更新",
            f"{target_name}.*追加",
            f"{target_name}.*修正",
            f"Edit.*{target_name}",
            f"Write.*{target_name}",
        ]

        for pattern in update_patterns:
            if re.search(pattern, output, re.IGNORECASE):
                return True

        # ファイル自体の更新時刻をチェック（source_fileより新しければOK）
        if os.path.exists(target_file) and os.path.exists(source_file):
            target_mtime = os.path.getmtime(target_file)
            source_mtime = os.path.getmtime(source_file)
            # ターゲットがソースより後に更新されていればOK
            if target_mtime >= source_mtime:
                return True

        return False

    def _check_consistency(
        self,
        output: str,
        condition: CompletionCondition
    ) -> bool:
        """
        整合性チェック

        Args:
            output: タスク出力
            condition: 完了条件

        Returns:
            bool: チェック結果
        """
        affected_file = condition.params.get("affected_file", "")

        if not affected_file:
            return True

        # 出力に整合性確認の言及があるかチェック
        affected_name = Path(affected_file).name
        consistency_patterns = [
            f"{affected_name}.*確認",
            f"{affected_name}.*整合",
            f"{affected_name}.*チェック",
            "整合性.*OK",
            "依存関係.*問題なし",
        ]

        for pattern in consistency_patterns:
            if re.search(pattern, output, re.IGNORECASE):
                return True

        return False

    def create_condition(
        self,
        description: str,
        check_type: str,
        **params
    ) -> CompletionCondition:
        """
        完了条件を作成するヘルパー

        Args:
            description: 条件の説明
            check_type: チェックタイプ
            **params: パラメータ

        Returns:
            CompletionCondition: 完了条件
        """
        return CompletionCondition(
            description=description,
            check_type=check_type,
            params=params
        )

    def default_conditions(self) -> List[CompletionCondition]:
        """
        デフォルトの完了条件を返す

        Returns:
            List[CompletionCondition]: デフォルト条件
        """
        return [
            CompletionCondition(
                description="Markdownテーブルなし",
                check_type="no_table",
                params={}
            ),
            CompletionCondition(
                description="出力が空でない",
                check_type="word_count",
                params={"min": 10}
            ),
        ]
