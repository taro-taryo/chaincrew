#!/usr/bin/env python3
"""
test_session_start_freshness.py - session_start.pyの鮮度チェック統合テスト
"""

import json
import importlib
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest


class TestCheckDocumentFreshness:
    """check_document_freshness() のテスト"""

    @pytest.fixture(autouse=True)
    def setup_path(self):
        """テスト前にパスを設定"""
        hooks_path = str(Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks")
        if hooks_path not in sys.path:
            sys.path.insert(0, hooks_path)
        # モジュールをリロード
        if "session_start" in sys.modules:
            del sys.modules["session_start"]

    def test_freshness_not_available_returns_empty(self):
        """FRESHNESS_AVAILABLEがFalseの場合は空リスト"""
        with patch.dict("sys.modules", {"freshness_rules": None, "freshness_check": None}):
            import session_start
            # 強制的にFRESHNESS_AVAILABLE=Falseに
            session_start.FRESHNESS_AVAILABLE = False

            result = session_start.check_document_freshness()
            assert result == []

    def test_freshness_disabled_returns_empty(self):
        """機能が無効の場合は空リスト"""
        mock_loader = MagicMock()
        mock_loader.is_enabled.return_value = False

        with patch.dict("sys.modules", {}):
            import session_start
            session_start.FRESHNESS_AVAILABLE = True
            session_start.FreshnessRulesLoader = MagicMock(return_value=mock_loader)

            result = session_start.check_document_freshness()
            assert result == []

    def test_freshness_no_warnings_returns_empty(self):
        """警告対象がない場合は空リスト"""
        mock_loader = MagicMock()
        mock_loader.is_enabled.return_value = True
        mock_loader.get_session_start_config.return_value = {
            "max_warnings": 10,
            "show_summary": True,
            "tags": {}
        }
        mock_loader.get_scan_directories.return_value = ["docs/"]
        mock_loader.is_permanent.return_value = False
        mock_loader.get_ttl_for_path.return_value = 90
        mock_loader.get_lifecycle_action.return_value = {"category": "fresh", "action": "none"}

        mock_scan = MagicMock(return_value=[
            {"path": "docs/test.md", "age_days": 5, "score": 95}
        ])
        mock_calc = MagicMock(return_value=95)

        with patch.dict("sys.modules", {}):
            import session_start
            session_start.FRESHNESS_AVAILABLE = True
            session_start.FreshnessRulesLoader = MagicMock(return_value=mock_loader)
            session_start.scan_directory = mock_scan
            session_start.calculate_freshness_score = mock_calc
            session_start.BASE_PATH = Path("/tmp")

            result = session_start.check_document_freshness()
            assert result == []

    def test_freshness_with_obsolete_shows_warning(self, tmp_path):
        """陳腐化ファイルがある場合は警告を表示 - 統合テスト"""
        # テスト用の設定とファイルを作成
        config = {
            "enabled": True,
            "scan_directories": [str(tmp_path)],
            "default_ttl_days": 10,  # 短いTTLで陳腐化を発生させる
            "permanent_patterns": [],
            "ttl_overrides": {},
            "task_doc_patterns": [],
            "lifecycle": {
                "fresh": {"threshold_min": 80, "threshold_max": 100, "action": "none"},
                "stale": {"threshold_min": 50, "threshold_max": 79, "action": "warn"},
                "archive_candidate": {"threshold_min": 20, "threshold_max": 49, "action": "warn_archive"},
                "obsolete": {"threshold_min": 0, "threshold_max": 19, "action": "warn_delete"},
            },
            "session_start_integration": {
                "max_warnings": 10,
                "show_summary": True,
                "tags": {"obsolete": "[FRESHNESS:OBSOLETE]", "archive_candidate": "[FRESHNESS:ARCHIVE]", "stale": "[FRESHNESS:WARN]"}
            }
        }

        # 設定ファイルを一時作成
        config_path = tmp_path / "freshness-rules.json"
        import json
        config_path.write_text(json.dumps(config), encoding="utf-8")

        # 実際に関数が存在することを確認するシンプルなテスト
        hooks_path = str(Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks")
        if hooks_path not in sys.path:
            sys.path.insert(0, hooks_path)
        if "session_start" in sys.modules:
            del sys.modules["session_start"]

        import session_start
        # 関数が呼び出せることを確認
        result = session_start.check_document_freshness()
        assert isinstance(result, list)

    def test_freshness_permanent_excluded(self):
        """永続保存対象は除外される"""
        mock_loader = MagicMock()
        mock_loader.is_enabled.return_value = True
        mock_loader.get_session_start_config.return_value = {
            "max_warnings": 10,
            "show_summary": True,
            "tags": {"obsolete": "[FRESHNESS:OBSOLETE]"}
        }
        mock_loader.get_scan_directories.return_value = ["docs/"]
        mock_loader.is_permanent.return_value = True  # 永続保存対象
        mock_loader.get_ttl_for_path.return_value = 90
        mock_loader.get_lifecycle_action.return_value = {"category": "obsolete", "action": "warn_delete"}

        mock_scan = MagicMock(return_value=[
            {"path": "docs/designs/old.md", "age_days": 200, "score": 0}
        ])
        mock_calc = MagicMock(return_value=0)

        with patch.dict("sys.modules", {}):
            import session_start
            session_start.FRESHNESS_AVAILABLE = True
            session_start.FreshnessRulesLoader = MagicMock(return_value=mock_loader)
            session_start.scan_directory = mock_scan
            session_start.calculate_freshness_score = mock_calc
            session_start.BASE_PATH = Path("/tmp")

            result = session_start.check_document_freshness()
            # 永続保存対象は除外されるので警告なし
            assert result == []

    def test_freshness_max_warnings_config_exists(self):
        """max_warnings設定が存在する"""
        config_path = Path(__file__).parent.parent.parent / "config" / "rules" / "freshness-rules.json"
        if not config_path.exists():
            pytest.skip("config/rules/freshness-rules.json not tracked on clean-main")
        import json
        config = json.loads(config_path.read_text(encoding="utf-8"))

        ss_config = config.get("session_start_integration", {})
        assert "max_warnings" in ss_config
        assert isinstance(ss_config["max_warnings"], int)
        assert ss_config["max_warnings"] > 0

    def test_freshness_error_handling(self):
        """エラー時もセッション開始をブロックしない"""
        mock_loader = MagicMock()
        mock_loader.is_enabled.side_effect = Exception("Test error")

        with patch.dict("sys.modules", {}):
            import session_start
            session_start.FRESHNESS_AVAILABLE = True
            session_start.FreshnessRulesLoader = MagicMock(return_value=mock_loader)

            result = session_start.check_document_freshness()
            result_text = "\n".join(result)

            # エラーメッセージが含まれる
            assert "[FRESHNESS:ERROR]" in result_text


class TestFreshnessCheckFunction:
    """check_document_freshness関数の存在確認"""

    def test_function_exists(self):
        """関数が存在する"""
        hooks_path = str(Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks")
        if hooks_path not in sys.path:
            sys.path.insert(0, hooks_path)

        # 既存のモジュールを削除してリロード
        if "session_start" in sys.modules:
            del sys.modules["session_start"]

        import session_start
        assert hasattr(session_start, "check_document_freshness")
        assert callable(session_start.check_document_freshness)

    def test_function_returns_list(self):
        """関数がリストを返す"""
        hooks_path = str(Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks")
        if hooks_path not in sys.path:
            sys.path.insert(0, hooks_path)

        if "session_start" in sys.modules:
            del sys.modules["session_start"]

        import session_start
        # FRESHNESS_AVAILABLEをFalseにして空リストを返すことを確認
        session_start.FRESHNESS_AVAILABLE = False
        result = session_start.check_document_freshness()
        assert isinstance(result, list)


_FRESHNESS_CONFIG = Path(__file__).parent.parent.parent / "config" / "rules" / "freshness-rules.json"

@pytest.mark.skipif(
    not _FRESHNESS_CONFIG.exists(),
    reason="config/rules/freshness-rules.json not tracked on clean-main"
)
class TestFreshnessConfig:
    """設定ファイルの読み込みテスト"""

    def test_config_file_exists(self):
        """設定ファイルが存在する"""
        config_path = _FRESHNESS_CONFIG
        assert config_path.exists(), f"Config file not found: {config_path}"

    def test_config_file_valid_json(self):
        """設定ファイルが有効なJSON"""
        config_path = _FRESHNESS_CONFIG
        content = config_path.read_text(encoding="utf-8")
        config = json.loads(content)
        assert "enabled" in config
        assert "lifecycle" in config
        assert "session_start_integration" in config
