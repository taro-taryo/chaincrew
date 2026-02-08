#!/usr/bin/env python3
"""
Hidden Message Monitor Module Tests

FailSafeMonitorのユニットテスト。
カバレッジ目標: 85%
"""

import json
import os
import signal
import tempfile
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock, mock_open

from chaincrew.utils.hidden_message_monitor import (
    FailSafeMonitor,
    PidFileManager,
    MonitorConfig,
    cleanup_hidden_message_monitor,
    EXIT_SUCCESS,
    EXIT_GENERAL_ERROR,
    EXIT_ENVIRONMENT_ERROR,
    EXIT_PID_LOCK_ERROR,
)


class TestPidFileManager:
    """PidFileManagerのテスト"""

    def test_init(self):
        """初期化"""
        manager = PidFileManager('test-session')
        assert manager.session_id == 'test-session'
        assert 'test-session.pid' in str(manager.pid_path)

    def test_acquire_success(self, tmp_path):
        """PIDファイル取得成功"""
        manager = PidFileManager('test-session', pid_dir=tmp_path)
        result = manager.acquire()
        assert result is True
        assert manager.pid_path.exists()

        # クリーンアップ
        manager.release()

    def test_acquire_already_locked(self, tmp_path):
        """既にロックされている場合"""
        manager1 = PidFileManager('test-session', pid_dir=tmp_path)
        manager1.acquire()

        manager2 = PidFileManager('test-session', pid_dir=tmp_path)
        result = manager2.acquire()
        assert result is False

        # クリーンアップ
        manager1.release()

    def test_release(self, tmp_path):
        """PIDファイル解放"""
        manager = PidFileManager('test-session', pid_dir=tmp_path)
        manager.acquire()
        assert manager.pid_path.exists()

        manager.release()
        assert not manager.pid_path.exists()

    def test_read_pid_exists(self, tmp_path):
        """PID読み取り（存在する）"""
        pid_file = tmp_path / 'test-session.pid'
        pid_file.write_text('12345')

        pid = PidFileManager.read_pid('test-session', pid_dir=tmp_path)
        assert pid == 12345

    def test_read_pid_not_exists(self, tmp_path):
        """PID読み取り（存在しない）"""
        pid = PidFileManager.read_pid('nonexistent', pid_dir=tmp_path)
        assert pid is None

    def test_read_pid_invalid_content(self, tmp_path):
        """PID読み取り（無効な内容）"""
        pid_file = tmp_path / 'test-session.pid'
        pid_file.write_text('not-a-number')

        pid = PidFileManager.read_pid('test-session', pid_dir=tmp_path)
        assert pid is None

    def test_is_process_running_current(self):
        """現在のプロセスは実行中"""
        current_pid = os.getpid()
        assert PidFileManager.is_process_running(current_pid) is True

    def test_is_process_running_nonexistent(self):
        """存在しないプロセス"""
        # 大きなPIDは通常存在しない
        assert PidFileManager.is_process_running(999999999) is False

    def test_cleanup_stale(self, tmp_path):
        """古いPIDファイルのクリーンアップ"""
        pid_file = tmp_path / 'test-session.pid'
        pid_file.write_text('12345')
        assert pid_file.exists()

        PidFileManager.cleanup_stale('test-session', pid_dir=tmp_path)
        assert not pid_file.exists()


class TestMonitorConfig:
    """MonitorConfigのテスト"""

    def test_default_config(self):
        """デフォルト設定"""
        config = MonitorConfig()
        assert config.priority == 'HIGH,MEDIUM'
        assert config.sound_enabled is True
        assert config.flash_enabled is True

    def test_custom_config(self):
        """カスタム設定"""
        config = MonitorConfig(
            priority='HIGH',
            sound_enabled=False
        )
        assert config.priority == 'HIGH'
        assert config.sound_enabled is False


class TestFailSafeMonitor:
    """FailSafeMonitorのテスト"""

    @pytest.fixture
    def mock_environment(self):
        """環境チェックをモック"""
        from chaincrew.utils.alert_manager import EnvironmentValidator
        with patch.object(EnvironmentValidator, 'validate_full', return_value=(True, [])):
            yield

    def test_init(self):
        """初期化"""
        monitor = FailSafeMonitor(
            session_id='test-session',
            priority='HIGH,MEDIUM'
        )
        assert monitor.session_id == 'test-session'
        assert monitor.priority == 'HIGH,MEDIUM'
        assert monitor.degraded_mode is False

    def test_validate_environment_success(self, mock_environment):
        """環境バリデーション成功"""
        monitor = FailSafeMonitor(session_id='test-session')
        result = monitor._validate_environment()
        assert result is True

    def test_validate_environment_fail(self):
        """環境バリデーション失敗"""
        from chaincrew.utils.alert_manager import EnvironmentValidator
        with patch.object(EnvironmentValidator, 'validate_full', return_value=(False, ['[FATAL] Not macOS'])):
            monitor = FailSafeMonitor(session_id='test-session')
            result = monitor._validate_environment()
            assert result is False

    def test_initialize_monitor_success(self, mock_environment, tmp_path):
        """モニター初期化成功"""
        monitor = FailSafeMonitor(session_id='test-session')
        monitor.config.log_dir = tmp_path / 'logs'
        monitor.config.pid_dir = tmp_path / 'pids'

        with patch('chaincrew.utils.hidden_message_monitor.get_alert_manager'):
            result = monitor._initialize_monitor()
            assert result is True

        # クリーンアップ
        monitor._cleanup()

    def test_initialize_monitor_pid_lock_fail(self, mock_environment, tmp_path):
        """PIDロック失敗（別プロセスがロックを保持している場合）"""
        monitor = FailSafeMonitor(session_id='test-session')
        monitor.config.pid_dir = tmp_path
        monitor.config.log_dir = tmp_path / 'logs'

        # PidFileManager.acquireが常に失敗するようにモック
        # かつ、既存プロセスが実行中と報告されるようにモック
        with patch('chaincrew.utils.hidden_message_monitor.get_alert_manager'):
            with patch.object(PidFileManager, 'acquire', return_value=False):
                with patch.object(PidFileManager, 'read_pid', return_value=12345):
                    with patch.object(PidFileManager, 'is_process_running', return_value=True):
                        result = monitor._initialize_monitor()
                        assert result is False

    def test_process_line_valid_json(self, mock_environment, tmp_path):
        """有効なJSON行を処理"""
        monitor = FailSafeMonitor(session_id='test-session')
        monitor.config.log_dir = tmp_path / 'logs'
        monitor.config.log_dir.mkdir(parents=True)
        monitor._log_file = open(tmp_path / 'logs' / 'test.log', 'w')

        # フィルターをモック
        from chaincrew.utils.tag_parser import HiddenMessageFilter, ParsedHiddenMessage
        mock_parsed = ParsedHiddenMessage(
            tag='[BLOCKED]',
            priority='HIGH',
            message='Test'
        )
        monitor.filter = MagicMock(spec=HiddenMessageFilter)
        monitor.filter.filter_line.return_value = mock_parsed

        # AlertManagerをモック
        monitor.alert_manager = MagicMock()

        line = json.dumps({'tag': '[BLOCKED]', 'message': 'Test'})
        monitor._process_line(line)

        # フィルターが呼ばれた
        monitor.filter.filter_line.assert_called_once()
        # アラートがトリガーされた
        monitor.alert_manager.trigger_alert.assert_called_once()

        # クリーンアップ
        monitor._log_file.close()

    def test_process_line_invalid_json(self, mock_environment):
        """無効なJSON行を処理（無視）"""
        monitor = FailSafeMonitor(session_id='test-session')
        monitor.filter = MagicMock()
        monitor.filter.filter_line.return_value = None

        # 例外が発生しないこと
        monitor._process_line('not a json')

    def test_signal_handler(self, mock_environment):
        """シグナルハンドラ"""
        monitor = FailSafeMonitor(session_id='test-session')
        monitor._running = True

        monitor._signal_handler(signal.SIGTERM, None)

        assert monitor._running is False

    def test_cleanup(self, mock_environment, tmp_path):
        """クリーンアップ"""
        monitor = FailSafeMonitor(session_id='test-session')
        monitor.config.pid_dir = tmp_path
        monitor.pid_manager = PidFileManager('test-session', pid_dir=tmp_path)
        monitor.pid_manager.acquire()
        monitor.alert_manager = MagicMock()
        monitor._log_file = MagicMock()

        monitor._cleanup()

        assert monitor._running is False
        monitor.alert_manager.stop.assert_called_once()
        monitor._log_file.close.assert_called_once()

    def test_stop(self, mock_environment):
        """停止"""
        monitor = FailSafeMonitor(session_id='test-session')
        monitor._running = True

        with patch.object(monitor, '_cleanup') as mock_cleanup:
            monitor.stop()
            mock_cleanup.assert_called_once()


class TestCleanupHiddenMessageMonitor:
    """cleanup_hidden_message_monitor関数のテスト"""

    def test_no_pid_file(self, tmp_path):
        """PIDファイルなし"""
        result = cleanup_hidden_message_monitor('nonexistent', pid_dir=tmp_path)
        assert result == 0

    def test_process_not_running(self, tmp_path):
        """プロセスが実行中でない"""
        pid_file = tmp_path / 'test-session.pid'
        pid_file.write_text('999999999')  # 存在しないPID

        result = cleanup_hidden_message_monitor('test-session', pid_dir=tmp_path)
        assert result == 0
        assert not pid_file.exists()  # クリーンアップされる

    def test_sigterm_success(self, tmp_path):
        """SIGTERM成功"""
        pid_file = tmp_path / 'test-session.pid'
        current_pid = os.getpid()
        pid_file.write_text(str(current_pid))

        # os.killをモック
        with patch('os.kill') as mock_kill:
            with patch.object(PidFileManager, 'is_process_running', side_effect=[True, False]):
                result = cleanup_hidden_message_monitor('test-session', pid_dir=tmp_path)
                assert result == 1
                mock_kill.assert_called_with(current_pid, signal.SIGTERM)


class TestExitCodes:
    """終了コードのテスト"""

    def test_exit_codes_defined(self):
        """終了コードが定義されている"""
        assert EXIT_SUCCESS == 0
        assert EXIT_GENERAL_ERROR == 1
        assert EXIT_ENVIRONMENT_ERROR == 2
        assert EXIT_PID_LOCK_ERROR == 3
