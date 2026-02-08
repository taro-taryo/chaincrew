"""
ChainCrew WebSocket Server - 進捗可視化用WebSocketサーバー

ブラウザとリアルタイム通信を行う。
claude_org.py実行時に自動起動される。

設計方針:
- ポート競合時は既存プロセスを強制終了して確実に起動
- フォールバックポート対応（8765 → 8766 → 8767）
- 状態は常にファイルに保存（WebSocket切断時も閲覧可能）
"""

import asyncio
import json
import socket
import subprocess
import webbrowser
from pathlib import Path
from typing import Set, Optional, Tuple
from datetime import datetime

try:
    import websockets
    from websockets.server import serve
    WEBSOCKETS_AVAILABLE = True
except ImportError:
    WEBSOCKETS_AVAILABLE = False

try:
    import webview
    WEBVIEW_AVAILABLE = True
except ImportError:
    WEBVIEW_AVAILABLE = False

try:
    from .event_emitter import get_emitter
except ImportError:
    # 直接実行時のフォールバック
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    from event_emitter import get_emitter

# 設定
DEFAULT_HOST = "localhost"
DEFAULT_PORT = 8765
FALLBACK_PORTS = [8765, 8766, 8767]  # 試行するポート
MONITOR_HTML_PATH = Path(__file__).parent.parent.parent / "demo" / "chaincrew-monitor.html"
STATE_FILE_PATH = Path(__file__).parent.parent.parent / "demo" / "chaincrew-state.json"
PORT_FILE_PATH = Path(__file__).parent.parent.parent / "demo" / ".chaincrew-port"  # 現在使用中のポートを記録
PID_FILE_PATH = Path(__file__).parent.parent.parent / "demo" / ".chaincrew-monitor-pid"  # モニターPIDを記録


def _is_port_in_use(port: int, host: str = "localhost") -> bool:
    """ポートが使用中かチェック"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        try:
            s.connect((host, port))
            return True
        except (ConnectionRefusedError, socket.timeout, OSError):
            return False


def _kill_process_on_port(port: int) -> bool:
    """指定ポートを使用しているプロセスを強制終了"""
    try:
        # lsofでポートを使用しているPIDを取得
        result = subprocess.run(
            ["lsof", "-ti", f":{port}"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0 and result.stdout.strip():
            pids = result.stdout.strip().split('\n')
            for pid in pids:
                if pid:
                    subprocess.run(["kill", "-9", pid], timeout=5)
                    print(f"[Monitor] Killed process {pid} on port {port}")
            return True
        return False
    except Exception as e:
        print(f"[Monitor] Failed to kill process on port {port}: {e}")
        return False


def _find_available_port(ports: list, host: str = "localhost", force_kill: bool = True) -> Tuple[int, bool]:
    """
    利用可能なポートを探す

    Returns:
        (port, killed): 使用するポートと、プロセスを強制終了したかどうか
    """
    for port in ports:
        if not _is_port_in_use(port, host):
            return port, False

    # 全ポート使用中 → 最初のポートを強制解放
    if force_kill:
        target_port = ports[0]
        if _kill_process_on_port(target_port):
            # 少し待ってから再確認
            import time
            time.sleep(0.5)
            if not _is_port_in_use(target_port, host):
                return target_port, True

    # それでもダメなら最初のポートで試す（エラーになる可能性あり）
    return ports[0], False


class WebSocketServer:
    """
    WebSocketサーバー

    - クライアント接続管理
    - イベントブロードキャスト
    - 自動ブラウザ起動
    - ポート競合時の自動解決
    """

    def __init__(self, host: str = DEFAULT_HOST, port: int = None):
        self.host = host
        self._initial_port = port  # 指定されたポート（Noneなら自動選択）
        self.port = port or DEFAULT_PORT  # 実際に使用するポート
        self.clients: Set = set()
        self._server = None
        self._running = False
        self._started_event = asyncio.Event()
        self._events: list = []  # 全イベント履歴
        self._load_state()  # 起動時にファイルから状態復元

    def _load_state(self):
        """ファイルから状態を読み込み（前回の状態復元）"""
        try:
            if STATE_FILE_PATH.exists():
                data = json.loads(STATE_FILE_PATH.read_text(encoding="utf-8"))
                self._events = data.get("events", [])
                print(f"[Monitor] Loaded {len(self._events)} events from state file")
        except Exception as e:
            print(f"[Monitor] State load failed: {e}")
            self._events = []

    def clear_state(self):
        """状態をクリア（新タスク開始時用）"""
        self._events = []
        self._save_state()
        print("[Monitor] State cleared for new task")

    async def broadcast(self, message: str):
        """全クライアントにメッセージ送信 + ファイル保存"""
        # イベント履歴に追加（IDを付与して重複防止）
        try:
            event_data = json.loads(message)

            # task_started時は状態をリセット
            if event_data.get("event") == "task_started":
                self._events = []

            # ユニークIDを付与
            event_data["id"] = f"{datetime.now().timestamp()}-{len(self._events)}"
            message = json.dumps(event_data, ensure_ascii=False)
            self._events.append(event_data)
            self._save_state()
        except:
            pass

        if not self.clients:
            return

        disconnected = set()
        for client in self.clients:
            try:
                await client.send(message)
            except Exception:
                disconnected.add(client)

        # 切断されたクライアントを削除
        self.clients -= disconnected

    def _save_state(self):
        """状態をファイルに保存（UIが後から読める）"""
        try:
            STATE_FILE_PATH.write_text(
                json.dumps({"events": self._events}, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
        except Exception as e:
            print(f"[Monitor] State save failed: {e}")

    async def _handler(self, websocket):
        """WebSocket接続ハンドラ"""
        self.clients.add(websocket)
        print(f"[Monitor] Client connected. Total: {len(self.clients)}")

        # 接続時に過去の全イベントを送信（状態復元用）
        if self._events:
            replay = json.dumps({
                "event": "state_replay",
                "payload": {"events": self._events}
            }, ensure_ascii=False)
            await websocket.send(replay)
            print(f"[Monitor] Sent {len(self._events)} past events to new client")

        try:
            async for message in websocket:
                # クライアントからのメッセージを他クライアントにブロードキャスト
                await self.broadcast(message)
        except Exception:
            pass
        finally:
            self.clients.discard(websocket)
            print(f"[Monitor] Client disconnected. Total: {len(self.clients)}")

    async def start(self, open_browser: bool = True, force_kill: bool = True):
        """
        サーバー起動

        Args:
            open_browser: ブラウザを自動で開くか
            force_kill: ポート競合時に既存プロセスを強制終了するか
        """
        if not WEBSOCKETS_AVAILABLE:
            print("[Monitor] websockets not installed. Run: pip install websockets")
            return False

        if self._running:
            return True

        # ポート選択: 指定がなければ自動選択
        if self._initial_port is None:
            self.port, killed = _find_available_port(FALLBACK_PORTS, self.host, force_kill)
            if killed:
                print(f"[Monitor] Force-killed existing process on port {self.port}")
        else:
            # 特定ポート指定時: 使用中なら強制終了を試みる
            if _is_port_in_use(self._initial_port, self.host):
                if force_kill:
                    _kill_process_on_port(self._initial_port)
                    import time
                    time.sleep(0.5)
            self.port = self._initial_port

        # サーバー起動
        try:
            self._server = await serve(
                self._handler,
                self.host,
                self.port,
                ping_interval=30,
                ping_timeout=10
            )
            self._running = True
            self._started_event.set()
            print(f"[Monitor] Server started at ws://{self.host}:{self.port}")

            # ポートをファイルに記録（クライアントが参照できるように）
            self._save_port()

            # EventEmitterにブロードキャストコールバックを設定
            emitter = get_emitter()
            emitter.set_broadcast_callback(self.broadcast)

            # ブラウザ自動起動
            if open_browser:
                self._open_browser()

            return True

        except OSError as e:
            if "Address already in use" in str(e):
                print(f"[Monitor] FATAL: Port {self.port} still in use after cleanup attempt")
                print(f"[Monitor] Manual cleanup required: lsof -ti :{self.port} | xargs kill -9")
                # 状態ファイルは存在するので、ブラウザで状態は見れる
                if open_browser:
                    self._open_browser()
                return False  # 起動失敗を正直に返す
            raise

    def _save_port(self):
        """現在使用中のポートをファイルに保存"""
        try:
            PORT_FILE_PATH.write_text(str(self.port), encoding="utf-8")
        except Exception as e:
            print(f"[Monitor] Port file save failed: {e}")

    def _open_browser(self):
        """モニター画面を開く（tkinterネイティブUI優先）"""
        # 優先: tkinterネイティブUI起動
        try:
            self._open_native_tkinter()
            return
        except Exception as e:
            print(f"[Monitor] Native tkinter UI failed: {e}")

        # フォールバック: PyWebViewでネイティブウィンドウ
        if WEBVIEW_AVAILABLE:
            try:
                self._open_native_window()
                return
            except Exception as e:
                print(f"[Monitor] PyWebView failed: {e}")

        # 最終フォールバック: ブラウザで開く（非推奨）
        import urllib.parse
        if MONITOR_HTML_PATH.exists():
            file_path = str(MONITOR_HTML_PATH.resolve())
            url = f"file://{urllib.parse.quote(file_path)}?port={self.port}"
            try:
                subprocess.run(["open", url], check=True)
                print(f"[Monitor] Opened browser (fallback): {url}")
            except Exception:
                webbrowser.open(url)
                print(f"[Monitor] Opened browser (fallback): {url}")

    def _is_monitor_running(self) -> bool:
        """モニタープロセスが既に起動しているか確認"""
        if not PID_FILE_PATH.exists():
            return False

        try:
            pid = int(PID_FILE_PATH.read_text().strip())
            # プロセスが存在するか確認
            result = subprocess.run(
                ["ps", "-p", str(pid)],
                capture_output=True,
                timeout=5
            )
            if result.returncode == 0:
                # プロセス名も確認（chaincrew_monitor_ui.pyであること）
                result2 = subprocess.run(
                    ["ps", "-p", str(pid), "-o", "command="],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                if "chaincrew_monitor_ui" in result2.stdout:
                    print(f"[Monitor] Existing monitor found (PID: {pid})")
                    return True
            # 古いPIDファイルを削除
            PID_FILE_PATH.unlink(missing_ok=True)
            return False
        except Exception:
            return False

    def _open_native_tkinter(self):
        """tkinterネイティブUIを起動（別プロセス）- シングルプロセス管理"""
        import sys

        # 既存のモニターが動作中なら起動しない（WebSocketで自動再接続される）
        if self._is_monitor_running():
            print(f"[Monitor] Reusing existing monitor process (port: {self.port})")
            return

        # モニターUIスクリプトのパス
        monitor_script = Path(__file__).parent.parent / "chaincrew_monitor_ui.py"

        if not monitor_script.exists():
            print(f"[Monitor] Monitor script not found: {monitor_script}")
            return

        # 別プロセスとして起動（macOSではtkinterはメインスレッドが必要）
        try:
            proc = subprocess.Popen(
                [sys.executable, str(monitor_script), "--port", str(self.port)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True
            )
            # PIDを記録
            PID_FILE_PATH.write_text(str(proc.pid), encoding="utf-8")
            print(f"[Monitor] Native tkinter UI started as subprocess (PID: {proc.pid}, port: {self.port})")
        except Exception as e:
            print(f"[Monitor] Failed to start tkinter UI: {e}")

    def _open_native_window(self):
        """PyWebViewでネイティブウィンドウを開く（非同期・フォールバック用）"""
        import threading

        html_url = f"file://{MONITOR_HTML_PATH.resolve()}?port={self.port}"

        def run_window():
            try:
                window = webview.create_window(
                    title="ChainCrew Monitor",
                    url=html_url,
                    width=1200,
                    height=800,
                    resizable=True,
                    min_size=(800, 600),
                    background_color='#0a0a12'
                )
                webview.start()
            except Exception as e:
                print(f"[Monitor] WebView error: {e}")

        thread = threading.Thread(target=run_window, daemon=True)
        thread.start()
        print(f"[Monitor] Native PyWebView window started (port: {self.port})")

    async def stop(self):
        """サーバー停止"""
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._running = False
            self._started_event.clear()
            print("[Monitor] Server stopped")

    async def wait_started(self):
        """サーバー起動完了を待機"""
        await self._started_event.wait()

    @property
    def is_running(self) -> bool:
        return self._running


# グローバルインスタンス
_global_server: Optional[WebSocketServer] = None


def get_server() -> WebSocketServer:
    """グローバルWebSocketServerを取得"""
    global _global_server
    if _global_server is None:
        _global_server = WebSocketServer()
    return _global_server


async def start_monitor_server(open_browser: bool = True) -> WebSocketServer:
    """モニターサーバーを起動"""
    server = get_server()
    await server.start(open_browser=open_browser)
    return server


async def stop_monitor_server():
    """モニターサーバーを停止"""
    global _global_server
    if _global_server:
        await _global_server.stop()
        _global_server = None


# スタンドアロン実行用
if __name__ == "__main__":
    async def main():
        server = await start_monitor_server()
        print("Press Ctrl+C to stop")
        try:
            while True:
                await asyncio.sleep(1)
        except KeyboardInterrupt:
            await stop_monitor_server()

    asyncio.run(main())
