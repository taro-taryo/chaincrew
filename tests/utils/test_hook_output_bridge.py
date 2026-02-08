#!/usr/bin/env python3
"""
Hook Output Bridge Module Tests

IMPROVE-015 フック連携設計のユニットテスト。
カバレッジ目標: 85%

テスト対象:
- HiddenMessageConfig
- HookOutputWriter
- HiddenMessageMonitor
- session_idバリデーション (M-2)
- エラー出力のJSONエスケープ (M-4)
"""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import pytest
from io import StringIO
from pathlib import Path
from unittest.mock import patch, MagicMock, mock_open

from chaincrew.utils.hook_output_bridge import (
    HiddenMessageConfig,
    HookOutputWriter,
    HiddenMessageMonitor,
    validate_session_id,
    validate_environment,
    is_macos,
    resolve_session_id,
    start_monitor_background,
    stop_monitor,
    SessionIdValidationError,
    SESSION_ID_PATTERN,
    DEFAULT_LOG_DIR,
    EXIT_SUCCESS,
    EXIT_VALIDATION_ERROR,
    EXIT_ENVIRONMENT_ERROR,
    EXIT_IO_ERROR,
)


# =============================================================================
# session_idバリデーションテスト (M-2)
# =============================================================================

class TestSessionIdValidation:
    """session_idバリデーションのテスト（M-2対応）"""

    def test_valid_session_ids(self):
        """有効なsession_id"""
        valid_ids = [
            'abc123',
            'test-session',
            'session_001',
            'A1B2C3',
            'a' * 64,  # 最大長
            '0',  # 最小長
            'test_session-123',
        ]
        for session_id in valid_ids:
            # 例外が発生しないこと
            validate_session_id(session_id)

    def test_invalid_session_ids(self):
        """無効なsession_id"""
        invalid_ids = [
            '',  # 空
            None,  # None
            'a' * 65,  # 長すぎる
            'test.session',  # ドット含む
            'test session',  # スペース含む
            'test/session',  # スラッシュ含む
            'テスト',  # 日本語
            'test@session',  # 特殊文字
        ]
        for session_id in invalid_ids:
            with pytest.raises(SessionIdValidationError):
                validate_session_id(session_id)

    def test_session_id_pattern(self):
        """正規表現パターンのテスト"""
        assert SESSION_ID_PATTERN.match('abc123')
        assert SESSION_ID_PATTERN.match('test-session_001')
        assert not SESSION_ID_PATTERN.match('test.session')
        assert not SESSION_ID_PATTERN.match('')


# =============================================================================
# HiddenMessageConfigテスト
# =============================================================================

class TestHiddenMessageConfig:
    """HiddenMessageConfigのテスト"""

    def test_default_config(self):
        """デフォルト設定"""
        config = HiddenMessageConfig(session_id='test123')
        assert config.session_id == 'test123'
        assert config.log_dir == DEFAULT_LOG_DIR
        assert config.priority_filter == 'HIGH,MEDIUM'
        assert config.poll_interval == 0.1

    def test_custom_config(self):
        """カスタム設定"""
        custom_dir = Path('/tmp/custom_logs')
        config = HiddenMessageConfig(
            session_id='custom-session',
            log_dir=custom_dir,
            priority_filter='HIGH',
            poll_interval=0.5,
            source='custom_source'
        )
        assert config.session_id == 'custom-session'
        assert config.log_dir == custom_dir
        assert config.priority_filter == 'HIGH'
        assert config.poll_interval == 0.5
        assert config.source == 'custom_source'

    def test_log_file_path(self):
        """ログファイルパスの生成"""
        config = HiddenMessageConfig(session_id='test123')
        expected = DEFAULT_LOG_DIR / 'test123.log'
        assert config.log_file_path == expected

    def test_invalid_session_id_raises(self):
        """無効なsession_idで例外"""
        with pytest.raises(SessionIdValidationError):
            HiddenMessageConfig(session_id='invalid.session')

    def test_string_log_dir_conversion(self):
        """文字列のlog_dirがPathに変換される"""
        config = HiddenMessageConfig(
            session_id='test123',
            log_dir='/tmp/logs'
        )
        assert isinstance(config.log_dir, Path)
        assert config.log_dir == Path('/tmp/logs')


# =============================================================================
# HookOutputWriterテスト
# =============================================================================

class TestHookOutputWriter:
    """HookOutputWriterのテスト"""

    def test_init(self, tmp_path):
        """初期化"""
        writer = HookOutputWriter(
            session_id='test123',
            log_dir=tmp_path,
            source='test_hook'
        )
        assert writer.session_id == 'test123'
        assert writer.log_dir == tmp_path
        assert writer.source == 'test_hook'

    def test_init_invalid_session_id(self):
        """無効なsession_idで例外"""
        with pytest.raises(SessionIdValidationError):
            HookOutputWriter(session_id='invalid.session')

    def test_write_message_success(self, tmp_path):
        """メッセージ書き込み成功"""
        writer = HookOutputWriter(
            session_id='test123',
            log_dir=tmp_path,
            source='test_hook'
        )

        result = writer.write_message(
            tag='[BLOCKED]',
            message='Task too complex',
            priority='HIGH',
            metadata={'granularity': 7}
        )

        assert result is True
        log_file = tmp_path / 'test123.log'
        assert log_file.exists()

        content = log_file.read_text()
        record = json.loads(content.strip())
        assert record['tag'] == '[BLOCKED]'
        assert record['message'] == 'Task too complex'
        assert record['priority'] == 'HIGH'
        assert record['source'] == 'test_hook'
        assert record['session_id'] == 'test123'
        assert record['metadata'] == {'granularity': 7}
        assert 'timestamp' in record

    def test_write_message_multiple(self, tmp_path):
        """複数メッセージの書き込み"""
        writer = HookOutputWriter(session_id='test123', log_dir=tmp_path)

        writer.write_message('[BLOCKED]', 'Message 1', 'HIGH')
        writer.write_message('[COMPLY]', 'Message 2', 'MEDIUM')
        writer.write_message('[OK]', 'Message 3', 'LOW')

        log_file = tmp_path / 'test123.log'
        lines = log_file.read_text().strip().split('\n')
        assert len(lines) == 3

        records = [json.loads(line) for line in lines]
        assert records[0]['tag'] == '[BLOCKED]'
        assert records[1]['tag'] == '[COMPLY]'
        assert records[2]['tag'] == '[OK]'

    def test_write_message_priority_uppercase(self, tmp_path):
        """優先度が大文字に変換される"""
        writer = HookOutputWriter(session_id='test123', log_dir=tmp_path)

        writer.write_message('[TEST]', 'Test message', 'high')

        log_file = tmp_path / 'test123.log'
        record = json.loads(log_file.read_text().strip())
        assert record['priority'] == 'HIGH'

    def test_write_error_json_escape(self, tmp_path, capsys):
        """エラー出力のJSONエスケープ（M-4対応）"""
        writer = HookOutputWriter(session_id='test123', log_dir=tmp_path)

        # 書き込みエラーをシミュレート
        with patch('builtins.open', side_effect=PermissionError('Access denied')):
            result = writer.write_message('[TEST]', 'Test', 'HIGH')

        assert result is False

        # stderrの出力がJSON形式であること
        captured = capsys.readouterr()
        error_record = json.loads(captured.err.strip())
        assert 'error' in error_record
        assert 'Access denied' in error_record['error']
        assert error_record['error_type'] == 'PermissionError'
        assert error_record['source'] == 'hook'

    def test_log_file_path_property(self, tmp_path):
        """log_file_pathプロパティ"""
        writer = HookOutputWriter(session_id='test123', log_dir=tmp_path)
        expected = tmp_path / 'test123.log'
        assert writer.log_file_path == expected


# =============================================================================
# HiddenMessageMonitorテスト
# =============================================================================

class TestHiddenMessageMonitor:
    """HiddenMessageMonitorのテスト"""

    def test_init(self, tmp_path):
        """初期化"""
        config = HiddenMessageConfig(
            session_id='test123',
            log_dir=tmp_path,
            priority_filter='HIGH,MEDIUM'
        )
        monitor = HiddenMessageMonitor(config)

        assert monitor.config == config
        assert monitor._running is False
        assert monitor._priority_set == {'HIGH', 'MEDIUM'}

    def test_priority_filter_parsing(self, tmp_path):
        """優先度フィルタのパース"""
        config = HiddenMessageConfig(
            session_id='test123',
            log_dir=tmp_path,
            priority_filter='HIGH, MEDIUM, LOW'
        )
        monitor = HiddenMessageMonitor(config)
        assert monitor._priority_set == {'HIGH', 'MEDIUM', 'LOW'}

    def test_display_message(self, tmp_path):
        """メッセージ表示"""
        config = HiddenMessageConfig(session_id='test123', log_dir=tmp_path)
        output = StringIO()
        monitor = HiddenMessageMonitor(config, output=output)

        record = {
            'timestamp': '2026-02-06T10:30:00',
            'tag': '[BLOCKED]',
            'message': 'Task blocked',
            'priority': 'HIGH'
        }
        monitor._display_message(record)

        output_text = output.getvalue()
        assert '[10:30:00]' in output_text
        assert '!!!' in output_text  # HIGH priority mark
        assert '[BLOCKED]' in output_text
        assert 'Task blocked' in output_text

    def test_display_message_priority_marks(self, tmp_path):
        """優先度に応じたマーク"""
        config = HiddenMessageConfig(session_id='test123', log_dir=tmp_path)
        output = StringIO()
        monitor = HiddenMessageMonitor(config, output=output)

        # HIGH
        monitor._display_message({'tag': '[TEST]', 'message': '', 'priority': 'HIGH'})
        assert '!!!' in output.getvalue()

        # MEDIUM
        output.truncate(0)
        output.seek(0)
        monitor._display_message({'tag': '[TEST]', 'message': '', 'priority': 'MEDIUM'})
        assert '>>' in output.getvalue()

        # LOW
        output.truncate(0)
        output.seek(0)
        monitor._display_message({'tag': '[TEST]', 'message': '', 'priority': 'LOW'})
        assert '--' in output.getvalue()

    def test_process_line_valid_json(self, tmp_path):
        """有効なJSON行の処理"""
        config = HiddenMessageConfig(
            session_id='test123',
            log_dir=tmp_path,
            priority_filter='HIGH'
        )
        output = StringIO()
        messages_received = []
        monitor = HiddenMessageMonitor(
            config,
            output=output,
            on_message=lambda m: messages_received.append(m)
        )

        line = json.dumps({
            'tag': '[BLOCKED]',
            'message': 'Test',
            'priority': 'HIGH'
        })
        monitor._process_line(line)

        assert len(messages_received) == 1
        assert messages_received[0]['tag'] == '[BLOCKED]'

    def test_process_line_filtered_by_priority(self, tmp_path):
        """優先度でフィルタされる"""
        config = HiddenMessageConfig(
            session_id='test123',
            log_dir=tmp_path,
            priority_filter='HIGH'  # HIGHのみ
        )
        output = StringIO()
        messages_received = []
        monitor = HiddenMessageMonitor(
            config,
            output=output,
            on_message=lambda m: messages_received.append(m)
        )

        # LOWは無視される
        low_line = json.dumps({
            'tag': '[OK]',
            'message': 'Low priority',
            'priority': 'LOW'
        })
        monitor._process_line(low_line)
        assert len(messages_received) == 0

        # HIGHは処理される
        high_line = json.dumps({
            'tag': '[BLOCKED]',
            'message': 'High priority',
            'priority': 'HIGH'
        })
        monitor._process_line(high_line)
        assert len(messages_received) == 1

    def test_process_line_invalid_json(self, tmp_path):
        """無効なJSON行は無視"""
        config = HiddenMessageConfig(session_id='test123', log_dir=tmp_path)
        output = StringIO()
        monitor = HiddenMessageMonitor(config, output=output)

        # 例外が発生しないこと
        monitor._process_line('not a json')
        monitor._process_line('')
        monitor._process_line('{invalid}')

    def test_signal_handler(self, tmp_path):
        """シグナルハンドラ"""
        config = HiddenMessageConfig(session_id='test123', log_dir=tmp_path)
        monitor = HiddenMessageMonitor(config)
        monitor._running = True

        monitor._signal_handler(signal.SIGTERM, None)

        assert monitor._running is False

    def test_stop(self, tmp_path):
        """停止"""
        config = HiddenMessageConfig(session_id='test123', log_dir=tmp_path)
        monitor = HiddenMessageMonitor(config)
        monitor._running = True
        mock_process = MagicMock()
        monitor._process = mock_process

        monitor.stop()

        assert monitor._running is False
        assert monitor._process is None  # プロセスがクリアされたことを確認
        mock_process.terminate.assert_called_once()

    def test_is_running_property(self, tmp_path):
        """is_runningプロパティ"""
        config = HiddenMessageConfig(session_id='test123', log_dir=tmp_path)
        monitor = HiddenMessageMonitor(config)

        assert monitor.is_running is False
        monitor._running = True
        assert monitor.is_running is True

    def test_write_error_json_escape(self, tmp_path, capsys):
        """エラー出力のJSONエスケープ（M-4対応）"""
        config = HiddenMessageConfig(session_id='test123', log_dir=tmp_path)
        monitor = HiddenMessageMonitor(config)

        test_error = ValueError('Test error message')
        monitor._write_error(test_error)

        captured = capsys.readouterr()
        error_record = json.loads(captured.err.strip())
        assert error_record['error'] == 'Test error message'
        assert error_record['error_type'] == 'ValueError'
        assert error_record['session_id'] == 'test123'


# =============================================================================
# 環境バリデーションテスト
# =============================================================================

class TestEnvironmentValidation:
    """環境バリデーションのテスト"""

    def test_is_macos(self):
        """macOS判定"""
        import platform
        expected = platform.system() == 'Darwin'
        assert is_macos() == expected

    def test_validate_environment_tail_exists(self, tmp_path):
        """tailコマンドの存在確認"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            with patch('chaincrew.utils.hook_output_bridge.DEFAULT_LOG_DIR', tmp_path):
                ok, errors = validate_environment()
                # tailコマンドが見つかることを確認
                assert '[ERROR]' not in str(errors) or 'tail' not in str(errors)

    def test_validate_environment_no_tail(self, tmp_path):
        """tailコマンドがない場合"""
        with patch('subprocess.run', side_effect=FileNotFoundError()):
            with patch('chaincrew.utils.hook_output_bridge.DEFAULT_LOG_DIR', tmp_path):
                ok, errors = validate_environment()
                assert any('tail' in e for e in errors)


# =============================================================================
# ユーティリティ関数テスト
# =============================================================================

class TestUtilityFunctions:
    """ユーティリティ関数のテスト"""

    def test_start_monitor_background_invalid_session(self, capsys):
        """無効なsession_idでNoneを返す"""
        result = start_monitor_background('invalid.session')
        assert result is None

        captured = capsys.readouterr()
        error_record = json.loads(captured.err.strip())
        assert 'Invalid session_id' in error_record['error']

    def test_stop_monitor(self):
        """モニター停止"""
        with patch('subprocess.run') as mock_run:
            result = stop_monitor('test123')
            assert result is True
            mock_run.assert_called_once()


# =============================================================================
# 終了コードテスト
# =============================================================================

class TestExitCodes:
    """終了コードのテスト"""

    def test_exit_codes_defined(self):
        """終了コードが定義されている"""
        assert EXIT_SUCCESS == 0
        assert EXIT_VALIDATION_ERROR == 1
        assert EXIT_ENVIRONMENT_ERROR == 2
        assert EXIT_IO_ERROR == 3


# =============================================================================
# 統合テスト
# =============================================================================

class TestIntegration:
    """統合テスト"""

    def test_writer_and_monitor_integration(self, tmp_path):
        """WriterとMonitorの連携"""
        # Writer側
        writer = HookOutputWriter(
            session_id='integration-test',
            log_dir=tmp_path
        )

        # 複数メッセージを書き込み
        writer.write_message('[BLOCKED]', 'First message', 'HIGH')
        writer.write_message('[COMPLY]', 'Second message', 'MEDIUM')
        writer.write_message('[OK]', 'Third message', 'LOW')

        # ログファイルを確認
        log_file = tmp_path / 'integration-test.log'
        assert log_file.exists()

        lines = log_file.read_text().strip().split('\n')
        assert len(lines) == 3

        # Monitor側でフィルタリング確認
        config = HiddenMessageConfig(
            session_id='integration-test',
            log_dir=tmp_path,
            priority_filter='HIGH'
        )
        output = StringIO()
        messages_received = []
        monitor = HiddenMessageMonitor(
            config,
            output=output,
            on_message=lambda m: messages_received.append(m)
        )

        # 各行を処理
        for line in lines:
            monitor._process_line(line)

        # HIGHのみが処理される
        assert len(messages_received) == 1
        assert messages_received[0]['tag'] == '[BLOCKED]'

    def test_config_to_writer_to_monitor(self, tmp_path):
        """Config → Writer → Monitor の連携"""
        session_id = 'e2e-test'

        # Configから設定を取得
        config = HiddenMessageConfig(
            session_id=session_id,
            log_dir=tmp_path,
            priority_filter='HIGH,MEDIUM'
        )

        # Writerでログファイルに書き込み
        writer = HookOutputWriter(
            session_id=session_id,
            log_dir=config.log_dir
        )
        writer.write_message('[BLOCKED]', 'Test', 'HIGH')

        # ログファイルパスが一致することを確認
        assert config.log_file_path == writer.log_file_path
        assert config.log_file_path.exists()


# =============================================================================
# resolve_session_id テスト
# =============================================================================

class TestResolveSessionId:
    """resolve_session_idのテスト"""

    def test_resolve_session_id_from_chaincrew_env(self):
        """CHAINCREW_SESSION_ID環境変数が設定されている場合、それが返る"""
        with patch.dict(os.environ, {'CHAINCREW_SESSION_ID': 'env-session-01'}, clear=False):
            # SESSION_IDも設定されていても、CHAINCREW_SESSION_IDが優先
            with patch.dict(os.environ, {'SESSION_ID': 'fallback-session'}, clear=False):
                result = resolve_session_id()
                assert result == 'env-session-01'

    def test_resolve_session_id_fallback_to_session_id_env(self):
        """SESSION_ID環境変数にフォールバック"""
        env_override = {'SESSION_ID': 'legacy-session-02'}
        with patch.dict(os.environ, env_override, clear=False):
            # CHAINCREW_SESSION_IDは未設定にする
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop('CHAINCREW_SESSION_ID', None)
                result = resolve_session_id()
                assert result == 'legacy-session-02'

    def test_resolve_session_id_fallback_to_file(self, tmp_path):
        """環境変数なし + .session/current.jsonからフォールバック"""
        # .session/current.json を作成
        session_dir = tmp_path / '.session'
        session_dir.mkdir()
        session_file = session_dir / 'current.json'
        session_file.write_text(json.dumps({'session_id': 'file-session-03'}))

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('CHAINCREW_SESSION_ID', None)
            os.environ.pop('SESSION_ID', None)
            result = resolve_session_id(base_path=tmp_path)
            assert result == 'file-session-03'

    def test_resolve_session_id_no_file_fallback_when_base_path_none(self, tmp_path):
        """base_path=Noneの場合、ファイルフォールバックなし"""
        # ファイルが存在していても、base_pathがNoneなら参照されない
        session_dir = tmp_path / '.session'
        session_dir.mkdir()
        session_file = session_dir / 'current.json'
        session_file.write_text(json.dumps({'session_id': 'file-session-04'}))

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('CHAINCREW_SESSION_ID', None)
            os.environ.pop('SESSION_ID', None)
            result = resolve_session_id(base_path=None)
            assert result is None

    def test_resolve_session_id_invalid_returns_none(self):
        """不正なセッションID（バリデーション失敗）の場合Noneが返る"""
        # ドットを含むIDはバリデーション失敗
        with patch.dict(os.environ, {'CHAINCREW_SESSION_ID': 'invalid.session.id'}, clear=False):
            result = resolve_session_id()
            assert result is None

    def test_resolve_session_id_all_unset_returns_none(self, tmp_path):
        """全て未設定の場合Noneが返る"""
        # 環境変数なし、ファイルもなし
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('CHAINCREW_SESSION_ID', None)
            os.environ.pop('SESSION_ID', None)
            result = resolve_session_id(base_path=tmp_path)
            assert result is None

    def test_resolve_session_id_file_takes_priority_over_env(self, tmp_path):
        """BUG-036: ファイルと環境変数の両方が設定されている場合、ファイルが優先"""
        # .session/current.json を作成
        session_dir = tmp_path / '.session'
        session_dir.mkdir()
        session_file = session_dir / 'current.json'
        session_file.write_text(json.dumps({'session_id': 'file-session-new'}))

        # 環境変数も設定
        with patch.dict(os.environ, {'CHAINCREW_SESSION_ID': 'env-session-old'}, clear=False):
            result = resolve_session_id(base_path=tmp_path)
            assert result == 'file-session-new'
