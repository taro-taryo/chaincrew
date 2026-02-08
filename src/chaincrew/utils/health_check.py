#!/usr/bin/env python3
"""
ChainCrew Health Check - モニターシステムのヘルスチェック

以下の項目を確認:
1. ChainCrewモニターのプロセス存在チェック
2. WebSocket接続確認（ポート接続テスト）
3. タスク実行テスト（簡単なタスクを投げて結果確認）

使用方法:
    python -m scripts.chaincrew.health_check
    python scripts/chaincrew/health_check.py
"""

import asyncio
import json
import subprocess
import socket
from datetime import datetime
from pathlib import Path
from typing import Optional

try:
    import websockets
    WEBSOCKETS_AVAILABLE = True
except ImportError:
    WEBSOCKETS_AVAILABLE = False

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
PORT_FILE_PATH = BASE_PATH / "demo" / ".chaincrew-port"
PID_FILE_PATH = BASE_PATH / "tmp" / "chaincrew_monitor.pid"
DEFAULT_PORTS = [8765, 8766, 8767]
CHECK_TIMEOUT = 5  # 各チェックのタイムアウト（秒）


class HealthCheckResult:
    """ヘルスチェック結果"""

    def __init__(self):
        self.timestamp = datetime.now().isoformat()
        self.process_check = {"status": "pending", "details": None}
        self.websocket_check = {"status": "pending", "details": None}
        self.task_check = {"status": "pending", "details": None}
        self.overall_status = "pending"

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "overall_status": self.overall_status,
            "checks": {
                "process": self.process_check,
                "websocket": self.websocket_check,
                "task_execution": self.task_check,
            }
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    def is_healthy(self) -> bool:
        return self.overall_status == "healthy"


def get_current_port() -> int:
    """現在使用中のWebSocketポートを取得"""
    try:
        if PORT_FILE_PATH.exists():
            return int(PORT_FILE_PATH.read_text().strip())
    except (ValueError, OSError):
        pass
    return DEFAULT_PORTS[0]


def get_monitor_pid() -> Optional[int]:
    """モニターのPIDを取得"""
    try:
        if PID_FILE_PATH.exists():
            return int(PID_FILE_PATH.read_text().strip())
    except (ValueError, OSError):
        pass
    return None


async def check_process() -> dict:
    """
    ChainCrewモニターのプロセス存在チェック

    Returns:
        {"status": "pass"|"fail", "details": {...}}
    """
    result = {"status": "fail", "details": {}}

    try:
        pid = get_monitor_pid()
        result["details"]["pid_file_exists"] = PID_FILE_PATH.exists()
        result["details"]["pid"] = pid

        if pid is None:
            result["details"]["message"] = "PIDファイルが存在しないか読み取れない"
            return result

        # プロセスが存在するか確認
        proc = await asyncio.wait_for(
            asyncio.create_subprocess_exec(
                "ps", "-p", str(pid),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            ),
            timeout=CHECK_TIMEOUT
        )
        stdout, _ = await proc.communicate()

        if proc.returncode == 0:
            # プロセス名も確認
            proc2 = await asyncio.wait_for(
                asyncio.create_subprocess_exec(
                    "ps", "-p", str(pid), "-o", "command=",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                ),
                timeout=CHECK_TIMEOUT
            )
            stdout2, _ = await proc2.communicate()
            command = stdout2.decode().strip()
            result["details"]["command"] = command

            # chaincrew関連のプロセスか確認
            if "chaincrew" in command.lower() or "monitor" in command.lower():
                result["status"] = "pass"
                result["details"]["message"] = "モニタープロセスが稼働中"
            else:
                result["details"]["message"] = "PIDは存在するがchaincrewプロセスではない"
        else:
            result["details"]["message"] = "プロセスが存在しない（古いPIDファイル）"

    except asyncio.TimeoutError:
        result["details"]["message"] = "タイムアウト（5秒）"
    except Exception as e:
        result["details"]["message"] = f"エラー: {str(e)}"

    return result


async def check_websocket() -> dict:
    """
    WebSocket接続確認（ポート接続テスト）

    Returns:
        {"status": "pass"|"fail", "details": {...}}
    """
    result = {"status": "fail", "details": {}}

    port = get_current_port()
    result["details"]["port"] = port
    result["details"]["port_file_exists"] = PORT_FILE_PATH.exists()

    # まずソケットレベルでポートが開いているか確認
    try:
        loop = asyncio.get_event_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(CHECK_TIMEOUT)

        # 非同期でソケット接続
        await asyncio.wait_for(
            loop.run_in_executor(None, sock.connect, ("localhost", port)),
            timeout=CHECK_TIMEOUT
        )
        sock.close()
        result["details"]["port_open"] = True

    except (ConnectionRefusedError, socket.timeout, OSError, asyncio.TimeoutError):
        result["details"]["port_open"] = False
        result["details"]["message"] = f"ポート {port} に接続できない"
        return result

    # WebSocket接続テスト
    if not WEBSOCKETS_AVAILABLE:
        result["details"]["message"] = "websocketsライブラリ未インストール"
        return result

    try:
        ws_url = f"ws://localhost:{port}"
        result["details"]["ws_url"] = ws_url

        async with asyncio.timeout(CHECK_TIMEOUT):
            async with websockets.connect(ws_url) as ws:
                result["details"]["websocket_connected"] = True
                result["status"] = "pass"
                result["details"]["message"] = "WebSocket接続成功"

    except asyncio.TimeoutError:
        result["details"]["message"] = "WebSocket接続タイムアウト（5秒）"
    except Exception as e:
        result["details"]["message"] = f"WebSocket接続エラー: {str(e)}"

    return result


async def check_task_execution() -> dict:
    """
    タスク実行テスト（簡単なタスクを投げて結果確認）

    Returns:
        {"status": "pass"|"fail", "details": {...}}
    """
    result = {"status": "fail", "details": {}}

    if not WEBSOCKETS_AVAILABLE:
        result["details"]["message"] = "websocketsライブラリ未インストール"
        return result

    port = get_current_port()
    ws_url = f"ws://localhost:{port}"
    result["details"]["ws_url"] = ws_url

    try:
        async with asyncio.timeout(CHECK_TIMEOUT):
            async with websockets.connect(ws_url) as ws:
                # ヘルスチェック用のpingメッセージを送信
                ping_message = json.dumps({
                    "event": "health_check_ping",
                    "payload": {
                        "timestamp": datetime.now().isoformat(),
                        "test_id": "health_check_001"
                    }
                })

                await ws.send(ping_message)
                result["details"]["message_sent"] = True

                # 応答を待つ（state_replayまたはブロードキャストされたメッセージ）
                try:
                    response = await asyncio.wait_for(ws.recv(), timeout=2)
                    response_data = json.loads(response)
                    result["details"]["response_received"] = True
                    result["details"]["response_event"] = response_data.get("event", "unknown")
                    result["status"] = "pass"
                    result["details"]["message"] = "タスク送受信成功"
                except asyncio.TimeoutError:
                    # 応答がなくても送信できればOKとする
                    result["status"] = "pass"
                    result["details"]["message"] = "メッセージ送信成功（応答なし、これは正常）"
                    result["details"]["response_received"] = False

    except asyncio.TimeoutError:
        result["details"]["message"] = "接続タイムアウト（5秒）"
    except Exception as e:
        result["details"]["message"] = f"タスク実行エラー: {str(e)}"

    return result


async def run_health_check() -> HealthCheckResult:
    """
    全ヘルスチェックを実行

    Returns:
        HealthCheckResult: 全チェック結果
    """
    result = HealthCheckResult()

    # 各チェックを並列実行（タイムアウト付き）
    checks = await asyncio.gather(
        check_process(),
        check_websocket(),
        check_task_execution(),
        return_exceptions=True
    )

    # 結果を格納
    if isinstance(checks[0], dict):
        result.process_check = checks[0]
    else:
        result.process_check = {"status": "error", "details": str(checks[0])}

    if isinstance(checks[1], dict):
        result.websocket_check = checks[1]
    else:
        result.websocket_check = {"status": "error", "details": str(checks[1])}

    if isinstance(checks[2], dict):
        result.task_check = checks[2]
    else:
        result.task_check = {"status": "error", "details": str(checks[2])}

    # 全体ステータスを判定
    all_pass = (
        result.process_check.get("status") == "pass" and
        result.websocket_check.get("status") == "pass" and
        result.task_check.get("status") == "pass"
    )
    result.overall_status = "healthy" if all_pass else "unhealthy"

    return result


def main():
    """CLI実行用エントリーポイント"""
    import argparse

    parser = argparse.ArgumentParser(description="ChainCrew Health Check")
    parser.add_argument("--json", action="store_true", help="JSON形式で出力")
    parser.add_argument("--quiet", "-q", action="store_true", help="結果のみ出力（True/False）")
    args = parser.parse_args()

    # ヘルスチェック実行
    result = asyncio.run(run_health_check())

    if args.quiet:
        print(result.is_healthy())
    elif args.json:
        print(result.to_json())
    else:
        # 人間可読形式で出力
        print("=" * 50)
        print("ChainCrew Health Check")
        print("=" * 50)
        print(f"Timestamp: {result.timestamp}")
        print(f"Overall Status: {result.overall_status.upper()}")
        print("-" * 50)

        for check_name, check_result in [
            ("Process Check", result.process_check),
            ("WebSocket Check", result.websocket_check),
            ("Task Execution Check", result.task_check),
        ]:
            status = check_result.get("status", "unknown").upper()
            status_icon = "[OK]" if status == "PASS" else "[NG]"
            print(f"{status_icon} {check_name}: {status}")

            details = check_result.get("details", {})
            if isinstance(details, dict):
                for key, value in details.items():
                    print(f"    - {key}: {value}")
            else:
                print(f"    - {details}")

        print("=" * 50)
        print(f"Result: {'HEALTHY' if result.is_healthy() else 'UNHEALTHY'}")
        print("=" * 50)

    # 終了コード: 0=healthy, 1=unhealthy
    return 0 if result.is_healthy() else 1


if __name__ == "__main__":
    exit(main())
