#!/usr/bin/env python3
"""
Terminal Monitor Hook Module

タスク開始/終了時に自動的にモニターウィンドウを制御するフック。

主な機能:
- タスク開始時: ログファイル監視ウィンドウを自動起動
- タスク終了時: 成功時は自動クローズ、失敗時は残す
- セッション終了時: 全モニターのクリーンアップ

設計: UX-002 Phase 3
依存: terminal_monitor.py (Phase 2)
"""

import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from chaincrew.utils.terminal_monitor import (
    TaskMonitorManager,
    arrange_windows,
    start_log_monitor,
)
from chaincrew.paths import get_project_root

# パス定義
BASE_PATH = get_project_root()
CONFIG_FILE = BASE_PATH / "config" / "terminal_monitor.yaml"
DEFAULT_LOG_DIR = BASE_PATH / "logs" / "tasks"

# グローバルマネージャーインスタンス（シングルトン）
_manager: Optional[TaskMonitorManager] = None
_manager_lock = threading.Lock()


def _get_manager() -> TaskMonitorManager:
    """
    グローバルマネージャーインスタンスを取得（遅延初期化）

    Returns:
        TaskMonitorManager: シングルトンインスタンス
    """
    global _manager
    if _manager is None:
        with _manager_lock:
            if _manager is None:
                _manager = TaskMonitorManager()
    return _manager


def _load_config() -> Dict[str, Any]:
    """
    設定ファイルを読み込む

    Returns:
        設定辞書（ファイルがない場合はデフォルト値）

    設定項目:
    - enabled: モニター機能の有効/無効
    - auto_close_on_success: 成功時に自動クローズするか
    - close_delay_seconds: クローズ前の遅延秒数
    - window_layout: ウィンドウ配置方法
    - log_directory: ログファイルの基準ディレクトリ
    """
    default_config = {
        "enabled": True,
        "auto_close_on_success": True,
        "close_delay_seconds": 5,
        "window_layout": "cascade",
        "log_directory": "logs/tasks",
    }

    if not CONFIG_FILE.exists():
        return default_config

    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
            if loaded is None:
                return default_config
            # デフォルト値とマージ
            return {**default_config, **loaded}
    except Exception:
        return default_config


def get_task_log_path(task_id: str) -> str:
    """
    タスクIDからログファイルパスを決定

    Args:
        task_id: タスクID

    Returns:
        ログファイルの絶対パス

    パス決定ロジック:
    1. 設定ファイルの log_directory を基準ディレクトリとする
    2. 相対パスの場合は BASE_PATH からの相対パスとして解決
    3. task_id.log というファイル名を生成
    """
    config = _load_config()
    log_dir_str = config.get("log_directory", "logs/tasks")

    log_dir = Path(log_dir_str)
    if not log_dir.is_absolute():
        log_dir = BASE_PATH / log_dir

    # ディレクトリが存在しない場合は作成
    log_dir.mkdir(parents=True, exist_ok=True)

    return str(log_dir / f"{task_id}.log")


def on_task_start(task_id: str, context: Optional[Dict[str, Any]] = None) -> Optional[int]:
    """
    タスク開始時にモニターウィンドウを開く

    Args:
        task_id: タスクID
        context: タスクコンテキスト情報（オプション）
            - log_path: カスタムログパス（指定しない場合は自動決定）
            - arrange: ウィンドウ配置を実行するか（デフォルト: True）

    Returns:
        window_id: 開いたウィンドウのID、無効化されている場合はNone

    動作:
    1. 設定ファイルを読み込み、enabled チェック
    2. ログファイルパスを決定
    3. モニターウィンドウを起動
    4. 必要に応じてウィンドウ配置を実行
    """
    config = _load_config()

    if not config.get("enabled", True):
        return None

    context = context or {}

    # ログパスの決定
    log_path = context.get("log_path") or get_task_log_path(task_id)

    # マネージャーを使用してモニター開始
    manager = _get_manager()

    try:
        window_id = manager.start_monitor(task_id, log_path)
    except Exception as e:
        # モニター起動に失敗してもタスク実行は継続
        print(f"[MONITOR-HOOK] Warning: Failed to start monitor for {task_id}: {e}")
        return None

    # ウィンドウ配置
    if context.get("arrange", True):
        layout = config.get("window_layout", "cascade")
        try:
            window_ids = manager.get_all_window_ids()
            if window_ids:
                arrange_windows(window_ids, layout=layout)
        except Exception:
            # 配置失敗は無視
            pass

    return window_id


def on_task_end(
    task_id: str,
    context: Optional[Dict[str, Any]] = None
) -> bool:
    """
    タスク終了時の処理

    Args:
        task_id: タスクID
        context: タスクコンテキスト情報（オプション）
            - success: タスクが成功したか（デフォルト: True）
            - force_close: 強制的にクローズするか（デフォルト: False）

    Returns:
        True: 正常に処理完了
        False: 処理失敗またはモニターが見つからない

    動作:
    - 成功時: 設定に応じて遅延後に自動クローズ
    - 失敗時: ウィンドウを残す（デバッグ用）
    - force_close=True: 成功/失敗に関係なく即座にクローズ
    """
    config = _load_config()

    if not config.get("enabled", True):
        return True

    context = context or {}
    success = context.get("success", True)
    force_close = context.get("force_close", False)

    manager = _get_manager()

    # モニターが存在するか確認
    window_id = manager.get_window_id(task_id)
    if window_id is None:
        return False

    # 強制クローズの場合は即座にクローズ
    if force_close:
        return manager.stop_monitor(task_id)

    # 失敗時はウィンドウを残す
    if not success:
        print(f"[MONITOR-HOOK] Keeping monitor window for failed task: {task_id}")
        return True

    # 成功時の処理
    auto_close = config.get("auto_close_on_success", True)
    if not auto_close:
        return True

    delay = config.get("close_delay_seconds", 5)

    # 遅延クローズを別スレッドで実行
    def delayed_close():
        time.sleep(delay)
        try:
            manager.stop_monitor(task_id)
        except Exception:
            pass

    thread = threading.Thread(target=delayed_close, daemon=True)
    thread.start()

    return True


def on_session_end() -> int:
    """
    セッション終了時に全モニターをクリーンアップ

    Returns:
        停止したモニターの数
    """
    manager = _get_manager()
    stopped = manager.stop_all()

    if stopped > 0:
        print(f"[MONITOR-HOOK] Session end: Stopped {stopped} monitor(s)")

    return stopped


def get_active_monitors() -> Dict[str, int]:
    """
    現在アクティブなモニター一覧を取得

    Returns:
        {task_id: window_id} の辞書
    """
    manager = _get_manager()
    active_tasks = manager.list_active()

    return {
        task_id: manager.get_window_id(task_id)
        for task_id in active_tasks
        if manager.get_window_id(task_id) is not None
    }


def is_monitor_enabled() -> bool:
    """
    モニター機能が有効かどうかを確認

    Returns:
        True: 有効
        False: 無効
    """
    config = _load_config()
    return config.get("enabled", True)


# モジュール公開API
__all__ = [
    # Main hook functions
    "on_task_start",
    "on_task_end",
    "on_session_end",
    # Utility functions
    "get_task_log_path",
    "get_active_monitors",
    "is_monitor_enabled",
]


# テスト用エントリーポイント
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python terminal_monitor_hook.py <command> [task_id]")
        print("")
        print("Commands:")
        print("  start <task_id>  - Start monitor for task")
        print("  end <task_id>    - End monitor for task (success)")
        print("  fail <task_id>   - End monitor for task (failure)")
        print("  list             - List active monitors")
        print("  cleanup          - Stop all monitors")
        sys.exit(1)

    command = sys.argv[1]

    if command == "start":
        if len(sys.argv) < 3:
            print("Error: task_id required")
            sys.exit(1)
        task_id = sys.argv[2]
        window_id = on_task_start(task_id)
        if window_id:
            print(f"Started monitor for {task_id}: window_id={window_id}")
        else:
            print(f"Monitor disabled or failed to start for {task_id}")

    elif command == "end":
        if len(sys.argv) < 3:
            print("Error: task_id required")
            sys.exit(1)
        task_id = sys.argv[2]
        result = on_task_end(task_id, {"success": True})
        print(f"Task end result: {result}")

    elif command == "fail":
        if len(sys.argv) < 3:
            print("Error: task_id required")
            sys.exit(1)
        task_id = sys.argv[2]
        result = on_task_end(task_id, {"success": False})
        print(f"Task end result: {result}")

    elif command == "list":
        monitors = get_active_monitors()
        if monitors:
            print("Active monitors:")
            for tid, wid in monitors.items():
                print(f"  {tid}: window_id={wid}")
        else:
            print("No active monitors")

    elif command == "cleanup":
        stopped = on_session_end()
        print(f"Stopped {stopped} monitor(s)")

    else:
        print(f"Unknown command: {command}")
        sys.exit(1)
