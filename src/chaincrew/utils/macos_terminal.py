"""
macOS Terminal.app Controller Module

AppleScriptを使用してmacOS Terminal.appをプログラム的に制御する。
ウィンドウの作成、検出、再利用、コマンド実行、クローズなどの機能を提供。

使用例:
    from chaincrew.utils.macos_terminal import (
        create_window,
        find_window_by_title,
        get_or_create_window,
        run_command,
        close_window,
    )

    # 新規ウィンドウ作成
    window_id = create_window("ChainCrew-Task-001", "cd ~/project")

    # 既存ウィンドウでコマンド実行
    run_command(window_id, "python main.py")

    # ウィンドウを閉じる
    close_window(window_id)
"""

import subprocess
import sys
from typing import Optional, List, Tuple


class TerminalError(Exception):
    """Terminal.app制御でエラーが発生した場合の例外"""
    pass


class PlatformError(TerminalError):
    """macOS以外のプラットフォームで実行された場合の例外"""
    pass


def _check_platform() -> None:
    """macOSで実行されているかチェック"""
    if sys.platform != "darwin":
        raise PlatformError(
            f"This module only supports macOS (darwin). "
            f"Current platform: {sys.platform}"
        )


def _run_osascript(script: str) -> Tuple[str, str, int]:
    """
    AppleScriptを実行し、結果を返す

    Args:
        script: 実行するAppleScript

    Returns:
        Tuple of (stdout, stderr, return_code)
    """
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip(), result.stderr.strip(), result.returncode


def _escape_applescript_string(s: str) -> str:
    """
    AppleScript文字列用にエスケープ処理

    Args:
        s: エスケープする文字列

    Returns:
        エスケープされた文字列
    """
    # バックスラッシュを先にエスケープ
    s = s.replace("\\", "\\\\")
    # ダブルクォートをエスケープ
    s = s.replace('"', '\\"')
    return s


def create_window(title: str, command: str = "") -> int:
    """
    新規ターミナルウィンドウを作成

    Args:
        title: カスタムタイトル（例: "ChainCrew-Task-001"）
        command: 初期コマンド（オプション）

    Returns:
        window_id: ウィンドウID（整数）

    Raises:
        PlatformError: macOS以外で実行された場合
        TerminalError: ウィンドウ作成に失敗した場合
    """
    _check_platform()

    escaped_title = _escape_applescript_string(title)
    escaped_command = _escape_applescript_string(command)

    # コマンドが空の場合は空文字列でdo scriptを実行（新規ウィンドウを開くのみ）
    script = f'''
tell application "Terminal"
    activate
    do script "{escaped_command}"
    delay 0.1
    set custom title of tab 1 of window 1 to "{escaped_title}"
    return id of window 1
end tell
'''

    stdout, stderr, returncode = _run_osascript(script)

    if returncode != 0:
        raise TerminalError(f"Failed to create window: {stderr}")

    try:
        window_id = int(stdout)
        return window_id
    except ValueError:
        raise TerminalError(f"Invalid window ID returned: {stdout}")


def find_window_by_title(title: str) -> Optional[int]:
    """
    カスタムタイトルでウィンドウを検索

    Args:
        title: 検索するカスタムタイトル

    Returns:
        window_id: 見つかった場合はウィンドウID、見つからない場合はNone

    Raises:
        PlatformError: macOS以外で実行された場合
    """
    _check_platform()

    escaped_title = _escape_applescript_string(title)

    script = f'''
tell application "Terminal"
    set targetTitle to "{escaped_title}"
    repeat with w in every window
        repeat with t in every tab of w
            try
                if custom title of t is targetTitle then
                    return id of w
                end if
            end try
        end repeat
    end repeat
    return "NOT_FOUND"
end tell
'''

    stdout, stderr, returncode = _run_osascript(script)

    if returncode != 0:
        # Terminal.appが起動していない場合など
        return None

    if stdout == "NOT_FOUND" or stdout == "":
        return None

    try:
        return int(stdout)
    except ValueError:
        return None


def get_or_create_window(title: str, command: str = "") -> int:
    """
    既存ウィンドウがあれば再利用、なければ新規作成

    Args:
        title: カスタムタイトル
        command: 新規作成時の初期コマンド（オプション）

    Returns:
        window_id: ウィンドウID（整数）

    Raises:
        PlatformError: macOS以外で実行された場合
        TerminalError: ウィンドウ作成に失敗した場合
    """
    _check_platform()

    # まず既存ウィンドウを検索
    existing_id = find_window_by_title(title)
    if existing_id is not None:
        # 既存ウィンドウを前面に
        _bring_window_to_front(existing_id)
        return existing_id

    # 見つからなければ新規作成
    return create_window(title, command)


def _bring_window_to_front(window_id: int) -> bool:
    """
    ウィンドウを前面に移動

    Args:
        window_id: ウィンドウID

    Returns:
        成功した場合True
    """
    script = f'''
tell application "Terminal"
    activate
    try
        set index of window id {window_id} to 1
        return "OK"
    on error
        return "ERROR"
    end try
end tell
'''

    stdout, _, returncode = _run_osascript(script)
    return returncode == 0 and stdout == "OK"


def run_command(window_id: int, command: str) -> bool:
    """
    指定ウィンドウでコマンド実行

    Args:
        window_id: ウィンドウID
        command: 実行するコマンド

    Returns:
        成功した場合True

    Raises:
        PlatformError: macOS以外で実行された場合
    """
    _check_platform()

    escaped_command = _escape_applescript_string(command)

    script = f'''
tell application "Terminal"
    try
        do script "{escaped_command}" in window id {window_id}
        return "OK"
    on error errMsg
        return "ERROR: " & errMsg
    end try
end tell
'''

    stdout, stderr, returncode = _run_osascript(script)

    if returncode != 0:
        return False

    return stdout == "OK"


def close_window(window_id: int) -> bool:
    """
    ウィンドウを閉じる

    Args:
        window_id: ウィンドウID

    Returns:
        成功した場合True

    Raises:
        PlatformError: macOS以外で実行された場合
    """
    _check_platform()

    script = f'''
tell application "Terminal"
    try
        close window id {window_id}
        return "OK"
    on error errMsg
        return "ERROR: " & errMsg
    end try
end tell
'''

    stdout, stderr, returncode = _run_osascript(script)

    if returncode != 0:
        return False

    return stdout == "OK"


def list_windows() -> List[Tuple[int, str]]:
    """
    全てのTerminalウィンドウとそのカスタムタイトルを一覧取得

    Returns:
        List of (window_id, custom_title) tuples

    Raises:
        PlatformError: macOS以外で実行された場合
    """
    _check_platform()

    script = '''
tell application "Terminal"
    set windowList to {}
    repeat with w in every window
        set wid to id of w
        repeat with t in every tab of w
            try
                set ctitle to custom title of t
                if ctitle is not "" then
                    set end of windowList to (wid as text) & "|" & ctitle
                else
                    set end of windowList to (wid as text) & "|"
                end if
            on error
                set end of windowList to (wid as text) & "|"
            end try
        end repeat
    end repeat
    set AppleScript's text item delimiters to "\\n"
    return windowList as text
end tell
'''

    stdout, stderr, returncode = _run_osascript(script)

    if returncode != 0 or not stdout:
        return []

    result = []
    for line in stdout.split("\n"):
        line = line.strip()
        if not line:
            continue
        parts = line.split("|", 1)
        if len(parts) == 2:
            try:
                window_id = int(parts[0])
                title = parts[1] if parts[1] else ""
                result.append((window_id, title))
            except ValueError:
                continue

    return result


def is_window_busy(window_id: int) -> Optional[bool]:
    """
    ウィンドウがコマンド実行中かどうかを確認

    Args:
        window_id: ウィンドウID

    Returns:
        True: コマンド実行中
        False: アイドル状態
        None: ウィンドウが見つからない場合

    Raises:
        PlatformError: macOS以外で実行された場合
    """
    _check_platform()

    script = f'''
tell application "Terminal"
    try
        set busyState to busy of tab 1 of window id {window_id}
        if busyState then
            return "BUSY"
        else
            return "IDLE"
        end if
    on error
        return "NOT_FOUND"
    end try
end tell
'''

    stdout, _, returncode = _run_osascript(script)

    if returncode != 0 or stdout == "NOT_FOUND":
        return None

    return stdout == "BUSY"


def get_window_contents(window_id: int) -> Optional[str]:
    """
    ウィンドウの表示内容を取得

    Args:
        window_id: ウィンドウID

    Returns:
        ウィンドウの内容（文字列）、取得できない場合はNone

    Raises:
        PlatformError: macOS以外で実行された場合
    """
    _check_platform()

    script = f'''
tell application "Terminal"
    try
        return contents of tab 1 of window id {window_id}
    on error
        return ""
    end try
end tell
'''

    stdout, _, returncode = _run_osascript(script)

    if returncode != 0:
        return None

    return stdout if stdout else None


def set_window_bounds(window_id: int, x: int, y: int, width: int, height: int) -> bool:
    """
    ウィンドウの位置とサイズを設定

    Args:
        window_id: ウィンドウID
        x: 左上X座標
        y: 左上Y座標
        width: 幅
        height: 高さ

    Returns:
        成功した場合True

    Raises:
        PlatformError: macOS以外で実行された場合
    """
    _check_platform()

    # boundsは {left, top, right, bottom} の形式
    right = x + width
    bottom = y + height

    script = f'''
tell application "Terminal"
    try
        set bounds of window id {window_id} to {{{x}, {y}, {right}, {bottom}}}
        return "OK"
    on error
        return "ERROR"
    end try
end tell
'''

    stdout, _, returncode = _run_osascript(script)

    return returncode == 0 and stdout == "OK"


def window_exists(window_id: int) -> bool:
    """
    ウィンドウが存在するか確認

    Args:
        window_id: ウィンドウID

    Returns:
        存在する場合True

    Raises:
        PlatformError: macOS以外で実行された場合
    """
    _check_platform()

    script = f'''
tell application "Terminal"
    try
        get id of window id {window_id}
        return "EXISTS"
    on error
        return "NOT_EXISTS"
    end try
end tell
'''

    stdout, _, returncode = _run_osascript(script)

    return returncode == 0 and stdout == "EXISTS"


# モジュール公開API
__all__ = [
    # Exceptions
    "TerminalError",
    "PlatformError",
    # Core functions (required by spec)
    "create_window",
    "find_window_by_title",
    "get_or_create_window",
    "run_command",
    "close_window",
    # Additional utility functions
    "list_windows",
    "is_window_busy",
    "get_window_contents",
    "set_window_bounds",
    "window_exists",
]
