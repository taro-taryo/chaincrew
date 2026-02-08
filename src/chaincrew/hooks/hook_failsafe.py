#!/usr/bin/env python3
"""
フック用フェールセーフモジュール

機能:
1. フックがエラーを起こしても操作不能にならない
2. エラーをログに記録する
3. バグ報告タスクを自動生成する
"""

import json
import sys
import traceback
from datetime import datetime
from pathlib import Path
from functools import wraps

from chaincrew.paths import get_project_root

# プロジェクトルート（スクリプト位置から自動検出）
PROJECT_ROOT = get_project_root()
HOOK_ERROR_LOG_DIR = PROJECT_ROOT / "logs" / "hooks" / "errors"
PENDING_TASKS_DIR = PROJECT_ROOT / "data" / "tasks" / "pending"


def ensure_directories():
    """必要なディレクトリを作成"""
    HOOK_ERROR_LOG_DIR.mkdir(parents=True, exist_ok=True)
    PENDING_TASKS_DIR.mkdir(parents=True, exist_ok=True)


def log_hook_error(hook_type: str, script_name: str, error: Exception, cwd: str) -> str:
    """
    フックエラーをログに記録し、バグ報告タスクを生成

    Returns:
        生成されたバグ報告のタスクID
    """
    ensure_directories()

    timestamp = datetime.now()
    timestamp_str = timestamp.strftime("%Y-%m-%d_%H%M%S")
    task_id = f"hook-error-{timestamp_str}"

    # エラーログ記録
    error_log = {
        "timestamp": timestamp.isoformat(),
        "hook_type": hook_type,
        "script": script_name,
        "error_type": type(error).__name__,
        "error_message": str(error),
        "traceback": traceback.format_exc(),
        "cwd": cwd,
        "auto_reported": True,
        "report_task_id": task_id
    }

    error_log_path = HOOK_ERROR_LOG_DIR / f"{timestamp_str}.json"
    error_log_path.write_text(json.dumps(error_log, ensure_ascii=False, indent=2))

    # バグ報告タスク自動生成
    bug_report = {
        "id": task_id,
        "type": "bug_report",
        "source": "hook_failsafe",
        "priority": "P0",
        "title": f"{hook_type}フック失敗: {script_name}",
        "description": f"フック実行中にエラーが発生しました。\n\nエラー: {type(error).__name__}: {error}",
        "error_log_path": str(error_log_path),
        "created_at": timestamp.isoformat(),
        "status": "pending"
    }

    bug_report_path = PENDING_TASKS_DIR / f"{task_id}.json"
    bug_report_path.write_text(json.dumps(bug_report, ensure_ascii=False, indent=2))

    # 標準エラー出力にも警告を出す（ユーザーに見える）
    print(f"[HOOK FAILSAFE] {hook_type}フック({script_name})でエラー発生。バグ報告を自動生成しました: {task_id}", file=sys.stderr)

    return task_id


def failsafe_hook(hook_type: str):
    """
    フック関数をフェールセーフでラップするデコレータ

    使用例:
        @failsafe_hook("UserPromptSubmit")
        def main():
            # 本来の処理
            ...
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            import os
            script_name = Path(sys.argv[0]).name if sys.argv else "unknown"
            cwd = os.getcwd()

            try:
                return func(*args, **kwargs)
            except Exception as e:
                # エラーを記録してバグ報告を生成
                log_hook_error(hook_type, script_name, e, cwd)
                # 終了コード0で終了（フックをブロックしない）
                sys.exit(0)

        return wrapper
    return decorator


class FailsafeContext:
    """
    コンテキストマネージャ版のフェールセーフ

    使用例:
        with FailsafeContext("UserPromptSubmit", "inject_context.py"):
            # 本来の処理
            ...
    """
    def __init__(self, hook_type: str, script_name: str = None):
        self.hook_type = hook_type
        self.script_name = script_name or (Path(sys.argv[0]).name if sys.argv else "unknown")
        import os
        self.cwd = os.getcwd()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            # エラーを記録してバグ報告を生成
            log_hook_error(self.hook_type, self.script_name, exc_val, self.cwd)
            # 例外を握りつぶして正常終了
            sys.exit(0)
        return False


if __name__ == "__main__":
    # テスト用
    print("hook_failsafe module loaded successfully")
    ensure_directories()
    print(f"Error log dir: {HOOK_ERROR_LOG_DIR}")
    print(f"Pending tasks dir: {PENDING_TASKS_DIR}")
