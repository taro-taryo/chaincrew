#!/usr/bin/env python3
"""
Alert Manager Module Tests

AlertManagerのユニットテスト。
カバレッジ目標: 80%
"""

import pytest
from unittest.mock import patch, MagicMock
import subprocess

from chaincrew.utils.alert_manager import (
    AlertManager,
    AlertConfig,
    EnvironmentValidator,
    get_alert_manager,
)


class TestEnvironmentValidator:
    """EnvironmentValidatorのテスト"""

    def test_check_macos_on_darwin(self):
        """macOS環境チェック（darwin）"""
        with patch('sys.platform', 'darwin'):
            ok, msg = EnvironmentValidator.check_macos()
            assert ok is True
            assert msg == "OK"

    def test_check_macos_on_linux(self):
        """macOS環境チェック（Linux）"""
        with patch('sys.platform', 'linux'):
            ok, msg = EnvironmentValidator.check_macos()
            assert ok is False
            assert 'linux' in msg

    def test_check_osascript_success(self):
        """osascriptチェック成功"""
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = 'test'

        with patch('subprocess.run', return_value=mock_result):
            ok, msg = EnvironmentValidator.check_osascript()
            assert ok is True
            assert msg == "OK"

    def test_check_osascript_not_found(self):
        """osascriptが見つからない"""
        with patch('subprocess.run', side_effect=FileNotFoundError()):
            ok, msg = EnvironmentValidator.check_osascript()
            assert ok is False
            assert 'not found' in msg

    def test_check_osascript_timeout(self):
        """osascriptタイムアウト"""
        with patch('subprocess.run', side_effect=subprocess.TimeoutExpired('osascript', 5)):
            ok, msg = EnvironmentValidator.check_osascript()
            assert ok is False
            assert 'timed out' in msg

    def test_check_afplay_success(self):
        """afplayチェック成功"""
        mock_result = MagicMock()
        mock_result.returncode = 0

        with patch('subprocess.run', return_value=mock_result):
            ok, msg = EnvironmentValidator.check_afplay()
            assert ok is True
            assert msg == "OK"

    def test_check_afplay_not_found(self):
        """afplayが見つからない"""
        mock_result = MagicMock()
        mock_result.returncode = 1

        with patch('subprocess.run', return_value=mock_result):
            ok, msg = EnvironmentValidator.check_afplay()
            assert ok is False
            assert 'not found' in msg

    def test_validate_full_all_ok(self):
        """完全バリデーション成功"""
        with patch.object(EnvironmentValidator, 'check_macos', return_value=(True, "OK")):
            with patch.object(EnvironmentValidator, 'check_osascript', return_value=(True, "OK")):
                with patch.object(EnvironmentValidator, 'check_afplay', return_value=(True, "OK")):
                    ok, errors = EnvironmentValidator.validate_full()
                    assert ok is True
                    assert len(errors) == 0

    def test_validate_full_macos_fail(self):
        """完全バリデーション - macOS失敗"""
        with patch.object(EnvironmentValidator, 'check_macos', return_value=(False, "Not macOS")):
            with patch.object(EnvironmentValidator, 'check_osascript', return_value=(True, "OK")):
                with patch.object(EnvironmentValidator, 'check_afplay', return_value=(True, "OK")):
                    ok, errors = EnvironmentValidator.validate_full()
                    assert ok is False
                    assert any('[FATAL]' in e for e in errors)

    def test_validate_full_afplay_fail(self):
        """完全バリデーション - afplay失敗（警告のみ）"""
        with patch.object(EnvironmentValidator, 'check_macos', return_value=(True, "OK")):
            with patch.object(EnvironmentValidator, 'check_osascript', return_value=(True, "OK")):
                with patch.object(EnvironmentValidator, 'check_afplay', return_value=(False, "not found")):
                    ok, errors = EnvironmentValidator.validate_full()
                    assert ok is True  # afplayは警告のみ
                    assert any('[WARN]' in e for e in errors)


class TestAlertConfig:
    """AlertConfigのテスト"""

    def test_default_config(self):
        """デフォルト設定"""
        config = AlertConfig()
        assert config.sound_enabled is True
        assert config.sound_type == 'Ping'
        assert config.flash_enabled is True
        assert config.notification_enabled is False

    def test_custom_config(self):
        """カスタム設定"""
        config = AlertConfig(
            sound_enabled=False,
            sound_type='Sosumi',
            notification_enabled=True
        )
        assert config.sound_enabled is False
        assert config.sound_type == 'Sosumi'
        assert config.notification_enabled is True


class TestAlertManager:
    """AlertManagerのテスト"""

    @pytest.fixture
    def mock_environment(self):
        """環境チェックをモック"""
        with patch.object(EnvironmentValidator, 'check_macos', return_value=(True, "OK")):
            with patch.object(EnvironmentValidator, 'check_osascript', return_value=(True, "OK")):
                with patch.object(EnvironmentValidator, 'check_afplay', return_value=(True, "OK")):
                    yield

    def test_init_default(self, mock_environment):
        """デフォルト初期化"""
        manager = AlertManager()
        assert manager.is_available is True
        assert manager.sound_available is True
        assert manager.visual_available is True

    def test_init_with_config(self, mock_environment):
        """設定付き初期化"""
        config = AlertConfig(sound_enabled=False)
        manager = AlertManager(config=config)
        assert manager._config.sound_enabled is False

    def test_trigger_sound_alert_disabled(self, mock_environment):
        """音声アラート無効時"""
        config = AlertConfig(sound_enabled=False)
        manager = AlertManager(config=config)
        result = manager.trigger_sound_alert('[BLOCKED]', 'Test', 'HIGH')
        assert result is False

    @patch('subprocess.run')
    def test_trigger_sound_alert_enabled(self, mock_run, mock_environment):
        """音声アラート有効時"""
        manager = AlertManager()
        manager.start()
        result = manager.trigger_sound_alert('[BLOCKED]', 'Test', 'HIGH')
        assert result is True
        manager.stop()

    def test_trigger_visual_alert_disabled(self, mock_environment):
        """視覚アラート無効時"""
        config = AlertConfig(flash_enabled=False)
        manager = AlertManager(config=config)
        result = manager.trigger_visual_alert('[BLOCKED]', 'Test')
        assert result is False

    def test_trigger_notification_disabled(self, mock_environment):
        """通知無効時（デフォルト）"""
        manager = AlertManager()
        result = manager.trigger_notification('[BLOCKED]', 'Test')
        assert result is False

    def test_start_stop(self, mock_environment):
        """開始・停止"""
        manager = AlertManager()
        manager.start()
        assert manager._running is True
        manager.stop()
        assert manager._running is False

    def test_is_available_no_macos(self):
        """macOS以外では利用不可"""
        with patch.object(EnvironmentValidator, 'check_macos', return_value=(False, "Not macOS")):
            with patch.object(EnvironmentValidator, 'check_osascript', return_value=(True, "OK")):
                with patch.object(EnvironmentValidator, 'check_afplay', return_value=(True, "OK")):
                    manager = AlertManager()
                    assert manager.is_available is False


class TestGetAlertManager:
    """get_alert_manager関数のテスト"""

    def test_singleton(self):
        """シングルトンパターン"""
        # グローバル変数をリセット
        import chaincrew.utils.alert_manager as am
        am._default_manager = None

        with patch.object(EnvironmentValidator, 'check_macos', return_value=(True, "OK")):
            with patch.object(EnvironmentValidator, 'check_osascript', return_value=(True, "OK")):
                with patch.object(EnvironmentValidator, 'check_afplay', return_value=(True, "OK")):
                    manager1 = get_alert_manager()
                    manager2 = get_alert_manager()
                    assert manager1 is manager2

        # テスト後にリセット
        am._default_manager = None
