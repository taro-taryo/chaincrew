#!/usr/bin/env python3
"""
test_freshness_rules.py - 鮮度管理ルール設定ローダーのテスト
"""

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# Add scripts to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts" / "maintenance"))

from freshness_rules import (
    FreshnessRulesLoader,
    get_freshness_rules_loader,
)


@pytest.fixture
def sample_config():
    """サンプル設定"""
    return {
        "version": "1.0.0",
        "enabled": True,
        "scan_directories": ["docs/"],
        "default_ttl_days": 90,
        "permanent_patterns": [
            "docs/designs/**",
            "docs/guides/**",
            "**/README.md",
        ],
        "ttl_overrides": {
            "docs/reports/": 30,
            "status/": 14,
        },
        "task_doc_patterns": [
            "*TASK-*",
            "*ISSUE-*",
            "*CRITICAL-*",
        ],
        "lifecycle": {
            "fresh": {"threshold_min": 80, "threshold_max": 100, "action": "none"},
            "stale": {"threshold_min": 50, "threshold_max": 79, "action": "warn"},
            "archive_candidate": {"threshold_min": 20, "threshold_max": 49, "action": "warn_archive"},
            "obsolete": {"threshold_min": 0, "threshold_max": 19, "action": "warn_delete"},
        },
        "session_start_integration": {
            "max_warnings": 10,
            "show_summary": True,
            "tags": {
                "stale": "[FRESHNESS:WARN]",
                "archive_candidate": "[FRESHNESS:ARCHIVE]",
                "obsolete": "[FRESHNESS:OBSOLETE]",
            }
        },
        "archive_config": {
            "archive_directory": "docs/archive",
            "use_monthly_subdirs": True,
        },
        "delete_config": {
            "require_confirmation": True,
            "backup_before_delete": True,
        },
    }


@pytest.fixture
def config_file(sample_config, tmp_path):
    """一時設定ファイル"""
    config_path = tmp_path / "freshness-rules.json"
    config_path.write_text(json.dumps(sample_config), encoding="utf-8")
    return config_path


class TestFreshnessRulesLoaderInit:
    """初期化テスト"""

    def test_init_with_default_path(self):
        """デフォルトパスで初期化"""
        loader = FreshnessRulesLoader()
        assert loader.config_path is not None
        assert "freshness-rules.json" in str(loader.config_path)

    def test_init_with_custom_path(self, tmp_path):
        """カスタムパスで初期化"""
        custom_path = tmp_path / "custom.json"
        loader = FreshnessRulesLoader(custom_path)
        assert loader.config_path == custom_path


class TestLoadConfig:
    """設定読み込みテスト"""

    def test_load_config_success(self, config_file, sample_config):
        """正常読み込み"""
        loader = FreshnessRulesLoader(config_file)
        config = loader.load_config()
        assert config["version"] == sample_config["version"]
        assert config["enabled"] == True

    def test_load_config_cached(self, config_file):
        """キャッシュが機能する"""
        loader = FreshnessRulesLoader(config_file)
        config1 = loader.load_config()
        config2 = loader.load_config()
        assert config1 is config2

    def test_load_config_file_not_found(self, tmp_path):
        """ファイル未存在でエラー"""
        loader = FreshnessRulesLoader(tmp_path / "nonexistent.json")
        with pytest.raises(FileNotFoundError):
            loader.load_config()

    def test_load_config_invalid_json(self, tmp_path):
        """不正JSONでエラー"""
        invalid_file = tmp_path / "invalid.json"
        invalid_file.write_text("not valid json {", encoding="utf-8")
        loader = FreshnessRulesLoader(invalid_file)
        with pytest.raises(json.JSONDecodeError):
            loader.load_config()


class TestIsEnabled:
    """有効判定テスト"""

    def test_is_enabled_true(self, config_file):
        """有効な場合"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.is_enabled() == True

    def test_is_enabled_false(self, tmp_path):
        """無効な場合"""
        config = {"enabled": False}
        config_path = tmp_path / "disabled.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        loader = FreshnessRulesLoader(config_path)
        assert loader.is_enabled() == False

    def test_is_enabled_default_false(self, tmp_path):
        """enabledキーがない場合はデフォルトFalse"""
        config = {"version": "1.0.0"}
        config_path = tmp_path / "no-enabled.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        loader = FreshnessRulesLoader(config_path)
        assert loader.is_enabled() == False


class TestGetTTLForPath:
    """パス別TTL取得テスト"""

    def test_default_ttl(self, config_file):
        """デフォルトTTL"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.get_ttl_for_path("docs/test.md") == 90

    def test_ttl_override_reports(self, config_file):
        """reports/のTTLオーバーライド"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.get_ttl_for_path("docs/reports/weekly.md") == 30

    def test_ttl_override_status(self, config_file):
        """status/のTTLオーバーライド"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.get_ttl_for_path("status/current.md") == 14

    def test_ttl_nested_path(self, config_file):
        """ネストしたパス"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.get_ttl_for_path("docs/reports/2026/01/report.md") == 30

    def test_ttl_windows_path(self, config_file):
        """Windowsパス（バックスラッシュ）"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.get_ttl_for_path("docs\\reports\\test.md") == 30


class TestIsPermanent:
    """永続保存判定テスト"""

    def test_permanent_designs(self, config_file):
        """docs/designs/は永続保存"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.is_permanent("docs/designs/test-design.md") == True

    def test_permanent_guides(self, config_file):
        """docs/guides/は永続保存"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.is_permanent("docs/guides/setup.md") == True

    def test_permanent_readme(self, config_file):
        """README.mdは永続保存"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.is_permanent("README.md") == True
        assert loader.is_permanent("docs/README.md") == True

    def test_not_permanent(self, config_file):
        """通常ファイルは永続保存でない"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.is_permanent("docs/temp-note.md") == False

    def test_permanent_nested(self, config_file):
        """ネストしたdesignsパス"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.is_permanent("docs/designs/sub/nested.md") == True


class TestIsTaskDoc:
    """タスクドキュメント判定テスト"""

    def test_task_doc_task(self, config_file):
        """TASK-XXXパターン"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.is_task_doc("TASK-001-plan.md") == True

    def test_task_doc_issue(self, config_file):
        """ISSUE-XXXパターン"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.is_task_doc("ISSUE-123-fix.md") == True

    def test_task_doc_critical(self, config_file):
        """CRITICAL-XXXパターン"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.is_task_doc("CRITICAL-005-plan.md") == True

    def test_not_task_doc(self, config_file):
        """通常ファイル"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.is_task_doc("regular-doc.md") == False

    def test_task_doc_with_path(self, config_file):
        """パス付きファイル名"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.is_task_doc("docs/plans/TASK-001-plan.md") == True


class TestExtractTaskId:
    """タスクID抽出テスト"""

    def test_extract_task_id(self, config_file):
        """TASK-XXX抽出"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.extract_task_id("TASK-001-plan.md") == "TASK-001"

    def test_extract_issue_id(self, config_file):
        """ISSUE-XXX抽出"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.extract_task_id("ISSUE-123-fix.md") == "ISSUE-123"

    def test_extract_critical_id(self, config_file):
        """CRITICAL-XXX抽出"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.extract_task_id("docs/CRITICAL-005-plan.md") == "CRITICAL-005"

    def test_extract_no_id(self, config_file):
        """ID無し"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.extract_task_id("regular-doc.md") is None

    def test_extract_lowercase(self, config_file):
        """小文字でもマッチ"""
        loader = FreshnessRulesLoader(config_file)
        result = loader.extract_task_id("task-001-plan.md")
        assert result == "TASK-001"


class TestGetLifecycleAction:
    """ライフサイクルアクション取得テスト"""

    def test_fresh_score(self, config_file):
        """freshスコア（80-100）"""
        loader = FreshnessRulesLoader(config_file)
        action = loader.get_lifecycle_action(95)
        assert action["category"] == "fresh"
        assert action["action"] == "none"

    def test_stale_score(self, config_file):
        """staleスコア（50-79）"""
        loader = FreshnessRulesLoader(config_file)
        action = loader.get_lifecycle_action(65)
        assert action["category"] == "stale"
        assert action["action"] == "warn"

    def test_archive_candidate_score(self, config_file):
        """archive_candidateスコア（20-49）"""
        loader = FreshnessRulesLoader(config_file)
        action = loader.get_lifecycle_action(35)
        assert action["category"] == "archive_candidate"
        assert action["action"] == "warn_archive"

    def test_obsolete_score(self, config_file):
        """obsoleteスコア（0-19）"""
        loader = FreshnessRulesLoader(config_file)
        action = loader.get_lifecycle_action(10)
        assert action["category"] == "obsolete"
        assert action["action"] == "warn_delete"

    def test_boundary_fresh_stale(self, config_file):
        """境界値: fresh/stale"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.get_lifecycle_action(80)["category"] == "fresh"
        assert loader.get_lifecycle_action(79)["category"] == "stale"

    def test_boundary_stale_archive(self, config_file):
        """境界値: stale/archive_candidate"""
        loader = FreshnessRulesLoader(config_file)
        assert loader.get_lifecycle_action(50)["category"] == "stale"
        assert loader.get_lifecycle_action(49)["category"] == "archive_candidate"


class TestGetSessionStartConfig:
    """session_start設定取得テスト"""

    def test_get_session_start_config(self, config_file):
        """session_start設定取得"""
        loader = FreshnessRulesLoader(config_file)
        config = loader.get_session_start_config()
        assert config["max_warnings"] == 10
        assert config["show_summary"] == True
        assert "[FRESHNESS:WARN]" in config["tags"]["stale"]

    def test_get_session_start_config_default(self, tmp_path):
        """session_start設定がない場合のデフォルト"""
        config = {"enabled": True}
        config_path = tmp_path / "minimal.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        loader = FreshnessRulesLoader(config_path)
        ss_config = loader.get_session_start_config()
        assert "max_warnings" in ss_config
        assert "tags" in ss_config


class TestGetArchiveConfig:
    """アーカイブ設定取得テスト"""

    def test_get_archive_config(self, config_file):
        """アーカイブ設定取得"""
        loader = FreshnessRulesLoader(config_file)
        config = loader.get_archive_config()
        assert config["archive_directory"] == "docs/archive"
        assert config["use_monthly_subdirs"] == True


class TestGetDeleteConfig:
    """削除設定取得テスト"""

    def test_get_delete_config(self, config_file):
        """削除設定取得"""
        loader = FreshnessRulesLoader(config_file)
        config = loader.get_delete_config()
        assert config["require_confirmation"] == True
        assert config["backup_before_delete"] == True


class TestGetFreshnessRulesLoader:
    """シングルトン取得テスト"""

    def test_singleton(self, config_file):
        """同じインスタンスを返す"""
        # グローバル変数をリセット
        import freshness_rules
        freshness_rules._loader_instance = None

        loader1 = get_freshness_rules_loader(config_file)
        loader2 = get_freshness_rules_loader()
        assert loader1 is loader2

    def test_new_instance_with_path(self, config_file, tmp_path):
        """パス指定で新しいインスタンス"""
        import freshness_rules
        freshness_rules._loader_instance = None

        loader1 = get_freshness_rules_loader(config_file)

        # 別の設定ファイルを作成
        other_config = tmp_path / "other.json"
        other_config.write_text('{"enabled": false}', encoding="utf-8")

        loader2 = get_freshness_rules_loader(other_config)
        assert loader1 is not loader2


class TestIntegration:
    """統合テスト"""

    def test_full_workflow(self, config_file):
        """完全なワークフロー"""
        loader = FreshnessRulesLoader(config_file)

        # 有効確認
        assert loader.is_enabled()

        # ファイル分類
        test_files = [
            ("docs/designs/test.md", True, False, 90),   # permanent, not task, default TTL
            ("docs/reports/TASK-001.md", False, True, 30),  # not permanent, task, override TTL
            ("status/current.md", False, False, 14),    # not permanent, not task, override TTL
        ]

        for path, is_perm, is_task, expected_ttl in test_files:
            assert loader.is_permanent(path) == is_perm, f"{path} permanent check"
            assert loader.is_task_doc(path) == is_task, f"{path} task doc check"
            assert loader.get_ttl_for_path(path) == expected_ttl, f"{path} TTL check"

        # ライフサイクル確認
        assert loader.get_lifecycle_action(100)["action"] == "none"
        assert loader.get_lifecycle_action(0)["action"] == "warn_delete"
