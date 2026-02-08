"""
Task Progress Monitor Module

Phase 1のCoreモジュール（macos_terminal.py）を使用して、
タスク進捗のリアルタイム監視機能を提供する。

主な機能:
- ログファイルのtail -f監視
- 複数タスクのモニターウィンドウ管理
- ウィンドウの自動配置

使用例:
    from chaincrew.utils.terminal_monitor import (
        start_log_monitor,
        TaskMonitorManager,
        arrange_windows,
    )

    # 単一タスクの監視
    window_id = start_log_monitor("task-001", "/path/to/task.log")

    # 複数タスク管理
    manager = TaskMonitorManager()
    manager.start_monitor("task-001", "/path/to/task1.log")
    manager.start_monitor("task-002", "/path/to/task2.log")

    # ウィンドウ配置
    arrange_windows(list(manager._monitors.values()), layout="grid")

    # クリーンアップ
    manager.stop_all()
"""

import os
import shlex
from typing import Dict, List, Optional, Tuple

from .macos_terminal import (
    get_or_create_window,
    close_window,
    run_command,
    set_window_bounds,
    window_exists,
    TerminalError,
    PlatformError,
)


# モニターウィンドウのタイトルプレフィックス
MONITOR_TITLE_PREFIX = "ChainCrew-Monitor-"


def start_log_monitor(task_id: str, log_path: str) -> int:
    """
    指定タスクのログファイルをtail -fで監視するウィンドウを開く

    Args:
        task_id: タスクID（ウィンドウタイトルに使用）
        log_path: 監視するログファイルパス

    Returns:
        window_id: ウィンドウID（整数）

    Raises:
        PlatformError: macOS以外で実行された場合
        TerminalError: ウィンドウ作成に失敗した場合
        FileNotFoundError: ログファイルが存在しない場合
        ValueError: task_idまたはlog_pathが空の場合
    """
    if not task_id:
        raise ValueError("task_id cannot be empty")
    if not log_path:
        raise ValueError("log_path cannot be empty")

    # ログファイルの存在確認（ディレクトリは作成されている必要がある）
    log_dir = os.path.dirname(log_path)
    if log_dir and not os.path.exists(log_dir):
        raise FileNotFoundError(f"Log directory does not exist: {log_dir}")

    # ファイルが存在しない場合は作成（tail -fはファイルがないと動かない）
    if not os.path.exists(log_path):
        # touchでファイル作成
        with open(log_path, 'a'):
            pass

    title = f"{MONITOR_TITLE_PREFIX}{task_id}"
    # パスをシェル用にエスケープ
    escaped_path = shlex.quote(log_path)
    command = f"tail -f {escaped_path}"

    return get_or_create_window(title, command)


class TaskMonitorManager:
    """
    複数タスクのモニターウィンドウを管理するクラス

    各タスクに対して1つのモニターウィンドウを管理し、
    開始・停止・一覧表示などの操作を提供する。

    Attributes:
        _monitors: タスクIDからウィンドウIDへのマッピング

    使用例:
        manager = TaskMonitorManager()

        # モニター開始
        manager.start_monitor("task-001", "/path/to/task1.log")
        manager.start_monitor("task-002", "/path/to/task2.log")

        # アクティブなモニター確認
        active = manager.list_active()
        print(f"Active monitors: {active}")

        # 特定のモニター停止
        manager.stop_monitor("task-001")

        # 全モニター停止
        manager.stop_all()
    """

    def __init__(self):
        """TaskMonitorManagerを初期化"""
        self._monitors: Dict[str, int] = {}  # task_id -> window_id

    def start_monitor(self, task_id: str, log_path: str) -> int:
        """
        モニター開始（既存があれば再利用）

        Args:
            task_id: タスクID
            log_path: 監視するログファイルパス

        Returns:
            window_id: ウィンドウID

        Raises:
            PlatformError: macOS以外で実行された場合
            TerminalError: ウィンドウ作成に失敗した場合
            FileNotFoundError: ログディレクトリが存在しない場合
            ValueError: task_idまたはlog_pathが空の場合
        """
        # 既存のモニターがあり、ウィンドウがまだ存在する場合は再利用
        if task_id in self._monitors:
            existing_window_id = self._monitors[task_id]
            if window_exists(existing_window_id):
                return existing_window_id
            # ウィンドウが閉じられていた場合は記録を削除
            del self._monitors[task_id]

        # 新規モニター開始
        window_id = start_log_monitor(task_id, log_path)
        self._monitors[task_id] = window_id
        return window_id

    def stop_monitor(self, task_id: str) -> bool:
        """
        モニター停止（ウィンドウを閉じる）

        Args:
            task_id: タスクID

        Returns:
            True: 正常に停止
            False: タスクが見つからない、または停止に失敗
        """
        if task_id not in self._monitors:
            return False

        window_id = self._monitors[task_id]
        success = close_window(window_id)

        # 成功・失敗に関わらず記録から削除
        del self._monitors[task_id]

        return success

    def stop_all(self) -> int:
        """
        全モニター停止

        Returns:
            停止したモニターの数
        """
        # リストをコピーしてイテレート中の変更を避ける
        task_ids = list(self._monitors.keys())
        stopped_count = 0

        for task_id in task_ids:
            if self.stop_monitor(task_id):
                stopped_count += 1

        return stopped_count

    def list_active(self) -> List[str]:
        """
        アクティブなモニター一覧を取得

        閉じられたウィンドウがあれば記録から削除する

        Returns:
            アクティブなタスクIDのリスト
        """
        # 閉じられたウィンドウを検出して削除
        closed_tasks = []
        for task_id, window_id in self._monitors.items():
            if not window_exists(window_id):
                closed_tasks.append(task_id)

        for task_id in closed_tasks:
            del self._monitors[task_id]

        return list(self._monitors.keys())

    def get_window_id(self, task_id: str) -> Optional[int]:
        """
        タスクIDからウィンドウIDを取得

        Args:
            task_id: タスクID

        Returns:
            window_id: ウィンドウID、見つからない場合はNone
        """
        window_id = self._monitors.get(task_id)
        if window_id is not None and not window_exists(window_id):
            # ウィンドウが閉じられていた場合
            del self._monitors[task_id]
            return None
        return window_id

    def get_all_window_ids(self) -> List[int]:
        """
        全アクティブモニターのウィンドウIDリストを取得

        Returns:
            アクティブなウィンドウIDのリスト
        """
        # list_activeで閉じられたウィンドウを整理
        self.list_active()
        return list(self._monitors.values())

    @property
    def count(self) -> int:
        """
        アクティブなモニター数を取得

        Returns:
            アクティブなモニターの数
        """
        return len(self.list_active())


def _get_screen_size() -> Tuple[int, int]:
    """
    スクリーンサイズを取得

    Returns:
        (width, height) のタプル

    Note:
        AppleScriptでスクリーンサイズを取得。
        取得できない場合はデフォルト値を返す。
    """
    import subprocess

    script = '''
tell application "Finder"
    set screenBounds to bounds of window of desktop
    return (item 3 of screenBounds) & "x" & (item 4 of screenBounds)
end tell
'''
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0 and "x" in result.stdout:
            parts = result.stdout.strip().split("x")
            return int(parts[0]), int(parts[1])
    except Exception:
        pass

    # デフォルト値
    return 1920, 1080


def arrange_windows(window_ids: List[int], layout: str = "grid") -> None:
    """
    複数ウィンドウを配置

    Args:
        window_ids: 配置するウィンドウIDのリスト
        layout: レイアウト種別
            - "grid": グリッド配置（2列）
            - "cascade": カスケード配置（斜めにずらす）
            - "tile-horizontal": 横並び配置
            - "tile-vertical": 縦並び配置

    Raises:
        ValueError: 無効なlayout値
        PlatformError: macOS以外で実行された場合
    """
    valid_layouts = {"grid", "cascade", "tile-horizontal", "tile-vertical"}
    if layout not in valid_layouts:
        raise ValueError(f"Invalid layout: {layout}. Must be one of {valid_layouts}")

    if not window_ids:
        return

    # 存在するウィンドウのみフィルタリング
    valid_windows = [wid for wid in window_ids if window_exists(wid)]
    if not valid_windows:
        return

    screen_width, screen_height = _get_screen_size()

    # メニューバーとDockを考慮したマージン
    margin_top = 25  # メニューバー
    margin_bottom = 80  # Dock
    margin_side = 10

    usable_width = screen_width - (margin_side * 2)
    usable_height = screen_height - margin_top - margin_bottom

    n = len(valid_windows)

    if layout == "grid":
        _arrange_grid(valid_windows, margin_side, margin_top, usable_width, usable_height)
    elif layout == "cascade":
        _arrange_cascade(valid_windows, margin_side, margin_top, usable_width, usable_height)
    elif layout == "tile-horizontal":
        _arrange_tile_horizontal(valid_windows, margin_side, margin_top, usable_width, usable_height)
    elif layout == "tile-vertical":
        _arrange_tile_vertical(valid_windows, margin_side, margin_top, usable_width, usable_height)


def _arrange_grid(
    window_ids: List[int],
    start_x: int,
    start_y: int,
    usable_width: int,
    usable_height: int
) -> None:
    """グリッド配置（2列）"""
    n = len(window_ids)
    cols = 2
    rows = (n + cols - 1) // cols  # 切り上げ除算

    cell_width = usable_width // cols
    cell_height = usable_height // rows

    gap = 5  # ウィンドウ間のギャップ

    for i, wid in enumerate(window_ids):
        row = i // cols
        col = i % cols

        x = start_x + (col * cell_width) + gap
        y = start_y + (row * cell_height) + gap
        width = cell_width - (gap * 2)
        height = cell_height - (gap * 2)

        set_window_bounds(wid, x, y, width, height)


def _arrange_cascade(
    window_ids: List[int],
    start_x: int,
    start_y: int,
    usable_width: int,
    usable_height: int
) -> None:
    """カスケード配置（斜めにずらす）"""
    offset_x = 30
    offset_y = 30

    # ウィンドウサイズは画面の60%
    width = int(usable_width * 0.6)
    height = int(usable_height * 0.6)

    for i, wid in enumerate(window_ids):
        x = start_x + (i * offset_x)
        y = start_y + (i * offset_y)

        # 画面外に出ないように調整
        max_x = start_x + usable_width - width
        max_y = start_y + usable_height - height

        x = min(x, max_x)
        y = min(y, max_y)

        set_window_bounds(wid, x, y, width, height)


def _arrange_tile_horizontal(
    window_ids: List[int],
    start_x: int,
    start_y: int,
    usable_width: int,
    usable_height: int
) -> None:
    """横並び配置"""
    n = len(window_ids)
    window_width = usable_width // n
    gap = 5

    for i, wid in enumerate(window_ids):
        x = start_x + (i * window_width) + gap
        y = start_y + gap
        width = window_width - (gap * 2)
        height = usable_height - (gap * 2)

        set_window_bounds(wid, x, y, width, height)


def _arrange_tile_vertical(
    window_ids: List[int],
    start_x: int,
    start_y: int,
    usable_width: int,
    usable_height: int
) -> None:
    """縦並び配置"""
    n = len(window_ids)
    window_height = usable_height // n
    gap = 5

    for i, wid in enumerate(window_ids):
        x = start_x + gap
        y = start_y + (i * window_height) + gap
        width = usable_width - (gap * 2)
        height = window_height - (gap * 2)

        set_window_bounds(wid, x, y, width, height)


# モジュール公開API
__all__ = [
    # Main functions
    "start_log_monitor",
    "arrange_windows",
    # Manager class
    "TaskMonitorManager",
    # Constants
    "MONITOR_TITLE_PREFIX",
]
