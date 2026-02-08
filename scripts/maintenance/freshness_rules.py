#!/usr/bin/env python3
"""
freshness_rules.py - 鮮度管理ルール設定ローダー

freshness-rules.jsonを読み込み、鮮度管理の設定を提供する。
"""

import fnmatch
import json
from pathlib import Path
from typing import Dict, List, Optional, Any


# デフォルト設定パス
DEFAULT_CONFIG_PATH = Path(__file__).parent.parent.parent / "config" / "rules" / "freshness-rules.json"


class FreshnessRulesLoader:
    """鮮度管理ルール設定ローダー"""

    def __init__(self, config_path: Path = None):
        """
        Args:
            config_path: 設定ファイルパス（Noneでデフォルト）
        """
        self.config_path = config_path or DEFAULT_CONFIG_PATH
        self._config: Optional[Dict] = None

    def load_config(self) -> Dict:
        """
        設定ファイルを読み込む

        Returns:
            設定辞書

        Raises:
            FileNotFoundError: 設定ファイルが存在しない
            json.JSONDecodeError: JSONパースエラー
        """
        if self._config is not None:
            return self._config

        if not self.config_path.exists():
            raise FileNotFoundError(f"Config file not found: {self.config_path}")

        self._config = json.loads(self.config_path.read_text(encoding="utf-8"))
        return self._config

    def is_enabled(self) -> bool:
        """機能が有効か判定"""
        config = self.load_config()
        return config.get("enabled", False)

    def get_default_ttl(self) -> int:
        """デフォルトTTL日数を取得"""
        config = self.load_config()
        return config.get("default_ttl_days", 90)

    def get_scan_directories(self) -> List[str]:
        """スキャン対象ディレクトリを取得"""
        config = self.load_config()
        return config.get("scan_directories", ["docs/"])

    def get_ttl_for_path(self, path: str) -> int:
        """
        パス別TTLを取得

        ttl_overridesでディレクトリ別に設定されたTTLがあればそれを返す。
        なければデフォルトTTLを返す。

        Args:
            path: ファイルパス（プロジェクトルートからの相対パス）

        Returns:
            TTL日数
        """
        config = self.load_config()
        ttl_overrides = config.get("ttl_overrides", {})

        # パスを正規化
        path = str(path).replace("\\", "/")

        # ディレクトリマッチング（長いパスから優先）
        sorted_dirs = sorted(ttl_overrides.keys(), key=len, reverse=True)
        for dir_pattern in sorted_dirs:
            if path.startswith(dir_pattern) or path.startswith(dir_pattern.rstrip("/")):
                return ttl_overrides[dir_pattern]

        return self.get_default_ttl()

    def is_permanent(self, path: str) -> bool:
        """
        永続保存対象か判定

        permanent_patternsのglobパターンにマッチするか確認。

        Args:
            path: ファイルパス（プロジェクトルートからの相対パス）

        Returns:
            永続保存対象ならTrue
        """
        config = self.load_config()
        permanent_patterns = config.get("permanent_patterns", [])

        # パスを正規化
        path = str(path).replace("\\", "/")
        filename = Path(path).name

        for pattern in permanent_patterns:
            # **/filename パターン（どのディレクトリでもマッチ）
            if pattern.startswith("**/"):
                filename_pattern = pattern[3:]  # "**/README.md" → "README.md"
                if fnmatch.fnmatch(filename, filename_pattern):
                    return True
            # dir/** パターン（ディレクトリ以下すべて）
            elif pattern.endswith("/**"):
                base = pattern[:-3]  # "docs/designs/**" → "docs/designs"
                if path.startswith(base + "/") or path == base:
                    return True
            # 通常のglobパターン
            elif fnmatch.fnmatch(path, pattern):
                return True
            elif fnmatch.fnmatch(filename, pattern):
                # ファイル名だけでもマッチ確認
                return True

        return False

    def is_task_doc(self, path: str) -> bool:
        """
        タスク関連ドキュメントか判定

        task_doc_patternsにマッチするか確認。

        Args:
            path: ファイルパス

        Returns:
            タスク関連ドキュメントならTrue
        """
        config = self.load_config()
        task_patterns = config.get("task_doc_patterns", [])

        # ファイル名を取得
        filename = Path(path).name

        for pattern in task_patterns:
            if fnmatch.fnmatch(filename, pattern):
                return True

        return False

    def extract_task_id(self, path: str) -> Optional[str]:
        """
        パスからタスクIDを抽出

        Args:
            path: ファイルパス

        Returns:
            タスクID（TASK-XXX, ISSUE-XXX等）、見つからない場合はNone
        """
        import re

        filename = Path(path).name

        # タスクIDパターン
        patterns = [
            r"(TASK-\d+)",
            r"(ISSUE-\d+)",
            r"(CRITICAL-\d+)",
            r"(IMPROVE-\d+)",
            r"(BUG-\d+)",
        ]

        for pattern in patterns:
            match = re.search(pattern, filename, re.IGNORECASE)
            if match:
                return match.group(1).upper()

        return None

    def get_lifecycle_action(self, score: int) -> Dict[str, Any]:
        """
        スコアに応じたライフサイクルアクションを取得

        Args:
            score: 鮮度スコア（0-100）

        Returns:
            アクション情報（action, description, category）
        """
        config = self.load_config()
        lifecycle = config.get("lifecycle", {})

        for category, settings in lifecycle.items():
            threshold_min = settings.get("threshold_min", 0)
            threshold_max = settings.get("threshold_max", 100)

            if threshold_min <= score <= threshold_max:
                return {
                    "category": category,
                    "action": settings.get("action", "none"),
                    "description": settings.get("description", ""),
                }

        # デフォルト
        return {
            "category": "unknown",
            "action": "none",
            "description": "スコア範囲外",
        }

    def get_session_start_config(self) -> Dict[str, Any]:
        """session_start統合用の設定を取得"""
        config = self.load_config()
        return config.get("session_start_integration", {
            "max_warnings": 10,
            "show_summary": True,
            "tags": {
                "stale": "[FRESHNESS:WARN]",
                "archive_candidate": "[FRESHNESS:ARCHIVE]",
                "obsolete": "[FRESHNESS:OBSOLETE]",
            }
        })

    def get_archive_config(self) -> Dict[str, Any]:
        """アーカイブ設定を取得"""
        config = self.load_config()
        return config.get("archive_config", {
            "archive_directory": "docs/archive",
            "use_monthly_subdirs": True,
            "preserve_relative_path": True,
            "log_file": "logs/maintenance/archive.jsonl",
        })

    def get_delete_config(self) -> Dict[str, Any]:
        """削除設定を取得"""
        config = self.load_config()
        return config.get("delete_config", {
            "require_confirmation": True,
            "backup_before_delete": True,
            "backup_directory": "tmp/deleted_backup",
            "log_file": "logs/maintenance/deleted.jsonl",
        })


# グローバルインスタンス（キャッシュ用）
_loader_instance: Optional[FreshnessRulesLoader] = None


def get_freshness_rules_loader(config_path: Path = None) -> FreshnessRulesLoader:
    """
    FreshnessRulesLoaderのシングルトンインスタンスを取得

    Args:
        config_path: 設定ファイルパス（Noneでデフォルト）

    Returns:
        FreshnessRulesLoaderインスタンス
    """
    global _loader_instance
    if _loader_instance is None or config_path is not None:
        _loader_instance = FreshnessRulesLoader(config_path)
    return _loader_instance


if __name__ == "__main__":
    # テスト用
    loader = FreshnessRulesLoader()

    print("=== Freshness Rules Test ===")
    print(f"Enabled: {loader.is_enabled()}")
    print(f"Default TTL: {loader.get_default_ttl()} days")
    print(f"Scan directories: {loader.get_scan_directories()}")

    # パス別TTLテスト
    test_paths = [
        "docs/test.md",
        "docs/reports/weekly.md",
        "status/current.md",
        "logs/hook.log",
    ]
    print("\n--- TTL by path ---")
    for p in test_paths:
        print(f"  {p}: {loader.get_ttl_for_path(p)} days")

    # 永続保存判定テスト
    test_permanent = [
        "docs/designs/test-design.md",
        "docs/guides/setup.md",
        "README.md",
        "docs/temp-note.md",
    ]
    print("\n--- Permanent check ---")
    for p in test_permanent:
        print(f"  {p}: {loader.is_permanent(p)}")

    # タスクドキュメント判定テスト
    test_task_docs = [
        "TASK-001-plan.md",
        "ISSUE-123-fix.md",
        "regular-doc.md",
        "CRITICAL-005-implementation-plan.md",
    ]
    print("\n--- Task doc check ---")
    for p in test_task_docs:
        print(f"  {p}: {loader.is_task_doc(p)}, ID: {loader.extract_task_id(p)}")

    # ライフサイクルアクションテスト
    test_scores = [95, 70, 35, 10]
    print("\n--- Lifecycle action ---")
    for score in test_scores:
        action = loader.get_lifecycle_action(score)
        print(f"  Score {score}: {action['category']} -> {action['action']}")
