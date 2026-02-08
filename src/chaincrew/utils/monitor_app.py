#!/usr/bin/env python3
"""
ChainCrew Monitor - ネイティブウィンドウアプリケーション

ブラウザのタブではなく、独立したネイティブウィンドウでモニターを表示する。
PyWebViewを使用。

使用方法:
    python -m scripts.chaincrew.monitor_app
    または
    python scripts/chaincrew/monitor_app.py

インストール:
    pip install pywebview

macOSの場合、追加で以下が必要な場合あり:
    pip install pyobjc-framework-Cocoa pyobjc-framework-WebKit
"""

import sys
from pathlib import Path
from typing import Optional

# PyWebViewのインポート確認
try:
    import webview
    WEBVIEW_AVAILABLE = True
except ImportError:
    WEBVIEW_AVAILABLE = False

# パス設定
MONITOR_HTML_PATH = Path(__file__).parent.parent.parent / "demo" / "chaincrew-monitor.html"
PORT_FILE_PATH = Path(__file__).parent.parent.parent / "demo" / ".chaincrew-port"
DEFAULT_PORT = 8765


def get_current_port() -> int:
    """現在使用中のWebSocketポートを取得"""
    try:
        if PORT_FILE_PATH.exists():
            return int(PORT_FILE_PATH.read_text().strip())
    except (ValueError, OSError):
        pass
    return DEFAULT_PORT


def launch_monitor_window(
    port: Optional[int] = None,
    width: int = 1200,
    height: int = 800,
    title: str = "ChainCrew Monitor"
) -> bool:
    """
    モニターをネイティブウィンドウで起動

    Args:
        port: WebSocketポート（指定なしならポートファイルから自動取得）
        width: ウィンドウ幅
        height: ウィンドウ高さ
        title: ウィンドウタイトル

    Returns:
        起動成功したかどうか
    """
    if not WEBVIEW_AVAILABLE:
        print("[Monitor] pywebview未インストール。以下を実行:")
        print("  pip install pywebview")
        print("  # macOSの場合は追加で:")
        print("  pip install pyobjc-framework-Cocoa pyobjc-framework-WebKit")
        return False

    if not MONITOR_HTML_PATH.exists():
        print(f"[Monitor] HTMLファイルが見つかりません: {MONITOR_HTML_PATH}")
        return False

    # ポート決定
    actual_port = port or get_current_port()

    # HTMLファイルのURLを構築（ポートパラメータ付き）
    html_url = f"file://{MONITOR_HTML_PATH.resolve()}?port={actual_port}"

    print(f"[Monitor] ネイティブウィンドウを起動: {title}")
    print(f"[Monitor] WebSocketポート: {actual_port}")

    # ウィンドウ作成・表示
    window = webview.create_window(
        title=title,
        url=html_url,
        width=width,
        height=height,
        resizable=True,
        min_size=(800, 600),
        background_color='#0a0a12'  # ダークテーマに合わせた背景色
    )

    # イベントループ開始（ブロッキング）
    webview.start()

    return True


def launch_monitor_window_async(
    port: Optional[int] = None,
    width: int = 1200,
    height: int = 800,
    title: str = "ChainCrew Monitor"
) -> bool:
    """
    モニターをネイティブウィンドウで非同期起動（別スレッド）

    メインスレッドをブロックしないバージョン。
    WebSocketサーバーと並行して動作させる場合に使用。

    Args:
        port: WebSocketポート
        width: ウィンドウ幅
        height: ウィンドウ高さ
        title: ウィンドウタイトル

    Returns:
        起動成功したかどうか
    """
    if not WEBVIEW_AVAILABLE:
        print("[Monitor] pywebview未インストール")
        return False

    if not MONITOR_HTML_PATH.exists():
        print(f"[Monitor] HTMLファイルが見つかりません: {MONITOR_HTML_PATH}")
        return False

    import threading

    actual_port = port or get_current_port()
    html_url = f"file://{MONITOR_HTML_PATH.resolve()}?port={actual_port}"

    def run_window():
        window = webview.create_window(
            title=title,
            url=html_url,
            width=width,
            height=height,
            resizable=True,
            min_size=(800, 600),
            background_color='#0a0a12'
        )
        webview.start()

    thread = threading.Thread(target=run_window, daemon=True)
    thread.start()

    print(f"[Monitor] ネイティブウィンドウを別スレッドで起動: ポート {actual_port}")
    return True


# スタンドアロン実行用
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="ChainCrew Monitor ネイティブアプリ")
    parser.add_argument("--port", type=int, help="WebSocketポート（デフォルト: 自動検出）")
    parser.add_argument("--width", type=int, default=1200, help="ウィンドウ幅")
    parser.add_argument("--height", type=int, default=800, help="ウィンドウ高さ")
    args = parser.parse_args()

    if not WEBVIEW_AVAILABLE:
        print("エラー: pywebviewがインストールされていません")
        print("インストール: pip install pywebview")
        sys.exit(1)

    success = launch_monitor_window(
        port=args.port,
        width=args.width,
        height=args.height
    )

    sys.exit(0 if success else 1)
