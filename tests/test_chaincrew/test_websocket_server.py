"""
ChainCrew WebSocketServer ユニットテスト

WebSocketサーバーのテスト（ネットワーク操作はモック化）
"""

import pytest
import json
from pathlib import Path
from unittest.mock import patch, MagicMock, AsyncMock
import socket

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from chaincrew.websocket_server import (
    WebSocketServer,
    _is_port_in_use,
    _kill_process_on_port,
    _find_available_port,
    get_server,
    DEFAULT_PORT,
    FALLBACK_PORTS,
)


class TestPortUtilities:
    """ポート関連ユーティリティのテスト"""

    def test_is_port_in_use_returns_false_for_free_port(self):
        """未使用ポートでFalseが返ること"""
        # 高いポート番号は通常使われていない
        with patch('socket.socket') as mock_socket:
            mock_instance = MagicMock()
            mock_socket.return_value.__enter__.return_value = mock_instance
            mock_instance.connect.side_effect = ConnectionRefusedError()

            result = _is_port_in_use(59999, "localhost")
            assert result is False

    def test_is_port_in_use_returns_true_for_used_port(self):
        """使用中ポートでTrueが返ること"""
        with patch('socket.socket') as mock_socket:
            mock_instance = MagicMock()
            mock_socket.return_value.__enter__.return_value = mock_instance
            mock_instance.connect.return_value = None  # 接続成功

            result = _is_port_in_use(8080, "localhost")
            assert result is True

    def test_kill_process_on_port_handles_no_process(self):
        """プロセスがない場合のハンドリング"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(returncode=1, stdout="")
            result = _kill_process_on_port(8765)
            assert result is False

    def test_kill_process_on_port_kills_process(self):
        """プロセスをkillすること"""
        with patch('subprocess.run') as mock_run:
            # lsofでPIDを返す
            mock_run.return_value = MagicMock(returncode=0, stdout="12345\n")
            result = _kill_process_on_port(8765)
            assert result is True
            # kill が呼ばれたか確認
            assert any("kill" in str(call) for call in mock_run.call_args_list)

    def test_find_available_port_returns_first_free(self):
        """最初の空きポートを返すこと"""
        with patch('chaincrew.websocket_server._is_port_in_use') as mock_in_use:
            mock_in_use.side_effect = [True, False, True]  # 2番目が空き

            port, killed = _find_available_port([8765, 8766, 8767])
            assert port == 8766
            assert killed is False

    def test_find_available_port_force_kills_if_all_used(self):
        """全ポート使用中で強制終了すること"""
        with patch('chaincrew.websocket_server._is_port_in_use') as mock_in_use, \
             patch('chaincrew.websocket_server._kill_process_on_port') as mock_kill, \
             patch('time.sleep'):
            # 最初は全部使用中、kill後は空く
            mock_in_use.side_effect = [True, True, True, False]
            mock_kill.return_value = True

            port, killed = _find_available_port([8765, 8766, 8767], force_kill=True)
            assert port == 8765
            assert killed is True


class TestWebSocketServerInitialization:
    """WebSocketServer初期化のテスト"""

    def test_init_with_defaults(self):
        """デフォルト値で初期化できること"""
        server = WebSocketServer()
        assert server.host == "localhost"
        assert server.port == DEFAULT_PORT
        assert len(server.clients) == 0

    def test_init_with_custom_port(self):
        """カスタムポートで初期化できること"""
        server = WebSocketServer(port=9999)
        assert server.port == 9999

    def test_init_with_custom_host(self):
        """カスタムホストで初期化できること"""
        server = WebSocketServer(host="0.0.0.0")
        assert server.host == "0.0.0.0"


class TestWebSocketServerState:
    """WebSocketサーバー状態管理のテスト"""

    def test_clear_state(self):
        """状態クリアが動作すること"""
        server = WebSocketServer()
        server._events = [{"event": "test"}]
        server.clear_state()
        assert len(server._events) == 0

    def test_is_running_initially_false(self):
        """初期状態でis_runningがFalse"""
        server = WebSocketServer()
        assert server.is_running is False


class TestWebSocketServerBroadcast:
    """WebSocketサーバーブロードキャストのテスト"""

    @pytest.mark.asyncio
    async def test_broadcast_to_no_clients(self):
        """クライアントがない場合のブロードキャスト"""
        server = WebSocketServer()
        # 例外が発生しないこと
        await server.broadcast('{"event": "test"}')

    @pytest.mark.asyncio
    async def test_broadcast_adds_event_id(self):
        """ブロードキャスト時にイベントIDが追加されること"""
        server = WebSocketServer()
        server.clear_state()  # テスト用に状態をクリア
        await server.broadcast('{"event": "test_event"}')

        # イベントが記録されていること
        assert len(server._events) == 1
        assert "id" in server._events[0]

    @pytest.mark.asyncio
    async def test_broadcast_resets_on_task_started(self):
        """task_startedでイベントがリセットされること"""
        server = WebSocketServer()
        server._events = [{"event": "old_event"}]

        await server.broadcast('{"event": "task_started"}')

        # 古いイベントがクリアされ、新しいイベントのみ
        assert len(server._events) == 1
        assert server._events[0]["event"] == "task_started"

    @pytest.mark.asyncio
    async def test_broadcast_to_clients_removes_disconnected(self):
        """切断されたクライアントを削除すること"""
        server = WebSocketServer()

        # モッククライアント
        good_client = AsyncMock()
        bad_client = AsyncMock()
        bad_client.send.side_effect = Exception("Disconnected")

        server.clients = {good_client, bad_client}
        await server.broadcast('{"event": "test"}')

        # 切断されたクライアントが削除されている
        assert bad_client not in server.clients


class TestWebSocketServerStart:
    """WebSocketサーバー起動のテスト"""

    @pytest.mark.asyncio
    async def test_start_returns_false_without_websockets(self):
        """websocketsモジュールがない場合Falseを返すこと"""
        server = WebSocketServer()

        with patch.dict('sys.modules', {'websockets': None}):
            # websocketsがない状態をシミュレート
            import chaincrew.websocket_server as ws_module
            original = ws_module.WEBSOCKETS_AVAILABLE
            ws_module.WEBSOCKETS_AVAILABLE = False

            result = await server.start(open_browser=False)

            ws_module.WEBSOCKETS_AVAILABLE = original
            assert result is False

    @pytest.mark.asyncio
    async def test_start_returns_true_if_already_running(self):
        """既に起動中ならTrueを返すこと"""
        server = WebSocketServer()
        server._running = True

        result = await server.start(open_browser=False)
        assert result is True


class TestWebSocketServerStop:
    """WebSocketサーバー停止のテスト"""

    @pytest.mark.asyncio
    async def test_stop_clears_running_flag(self):
        """停止時にrunningフラグがクリアされること"""
        server = WebSocketServer()
        server._running = True
        server._server = MagicMock()
        server._server.close = MagicMock()
        server._server.wait_closed = AsyncMock()

        await server.stop()

        assert server._running is False


class TestGetServer:
    """get_server関数のテスト"""

    def test_get_server_returns_singleton(self):
        """シングルトンインスタンスを返すこと"""
        # 既存のグローバルインスタンスをクリア
        import chaincrew.websocket_server as ws_module
        ws_module._global_server = None

        server1 = get_server()
        server2 = get_server()

        assert server1 is server2


class TestMonitorRunning:
    """モニター実行状態チェックのテスト"""

    def test_is_monitor_running_returns_false_if_no_pid_file(self):
        """PIDファイルがない場合Falseを返すこと"""
        server = WebSocketServer()

        with patch.object(Path, 'exists', return_value=False):
            # PID_FILE_PATHをモック
            import chaincrew.websocket_server as ws_module
            original_path = ws_module.PID_FILE_PATH
            ws_module.PID_FILE_PATH = MagicMock()
            ws_module.PID_FILE_PATH.exists.return_value = False

            result = server._is_monitor_running()

            ws_module.PID_FILE_PATH = original_path
            assert result is False
