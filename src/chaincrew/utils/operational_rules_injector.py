"""
ChainCrew - 運用ルール注入

タスク内容に応じて運用ルールを自動注入する。
CLAUDE.md肥大化を避けつつ、必要なルールを確実に伝達。

v1.0.0 (2026-01-19):
- docs作成時のキーワードマッピング更新ルール
"""

import json
import re
from pathlib import Path
from typing import Optional, List


class OperationalRulesInjector:
    """
    タスク内容に応じた運用ルール注入

    設計方針:
    - 特定のパターンを検知したら対応ルールを注入
    - ルールは各設定ファイルに記載（_operation_rule等）
    - コード変更なしでルール追加可能
    """

    def __init__(self, base_path: Path):
        self.base_path = base_path
        self.config_path = base_path / "config" / "rules"

    def get_injection(self, task_description: str) -> Optional[str]:
        """
        タスク内容に応じたルール注入テキストを返す

        Args:
            task_description: タスクの説明文

        Returns:
            注入するルールテキスト、該当なしならNone
        """
        rules = []

        # docs作成検知
        if self._detects_docs_creation(task_description):
            rule = self._get_keyword_mapping_rule()
            if rule:
                rules.append(rule)

        if not rules:
            return None

        return "\n\n【運用ルール】\n" + "\n".join(rules)

    def _detects_docs_creation(self, text: str) -> bool:
        """docs/配下へのドキュメント作成を検知"""
        patterns = [
            r'docs/',
            r'ドキュメント.*作成',
            r'設計書.*作成',
            r'\.md.*作成',
            r'作成.*docs',
            r'create.*docs',
        ]
        text_lower = text.lower()
        return any(re.search(p, text_lower) for p in patterns)

    def _get_keyword_mapping_rule(self) -> Optional[str]:
        """キーワードマッピングルールを取得"""
        mapping_file = self.config_path / "keyword_doc_mapping.json"
        if not mapping_file.exists():
            return None

        try:
            data = json.loads(mapping_file.read_text(encoding='utf-8'))
            rule = data.get("_operation_rule", "")
            if rule:
                return f"- {rule}"
        except Exception:
            pass
        return None
