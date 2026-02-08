#!/usr/bin/env python3
"""
ChainCrew プロセス稼働確認ユーティリティ

v3.21: プロセス稼働中に完了判定されるバグ対策

使用方法:
    # Pythonから
    from chaincrew.process_checker import is_chaincrew_running, get_running_tasks

    if is_chaincrew_running():
        print("ChainCrewタスクが実行中です")

    # コマンドラインから
    python3 scripts/chaincrew/process_checker.py
    python3 scripts/chaincrew/process_checker.py --task-id abc123
"""

import os
import sys
import glob
import json
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict


def is_task_running(task_id: str) -> bool:
    """
    特定のタスクが実行中かどうかを確認

    Args:
        task_id: タスクID

    Returns:
        bool: タスクが実行中ならTrue
    """
    running_file = Path("/tmp") / f"chaincrew_running_{task_id}"
    return running_file.exists()


def is_chaincrew_running() -> bool:
    """
    いずれかのChainCrewタスクが実行中かどうかを確認

    Returns:
        bool: タスクが実行中ならTrue
    """
    running_files = glob.glob("/tmp/chaincrew_running_*")
    return len(running_files) > 0


def get_running_tasks() -> List[Dict]:
    """
    実行中の全タスク情報を取得

    Returns:
        List[Dict]: 実行中タスクのリスト
            - task_id: タスクID
            - pid: プロセスID
            - started_at: 開始時刻
            - file_path: 追跡ファイルパス
    """
    running_tasks = []
    running_files = glob.glob("/tmp/chaincrew_running_*")

    for file_path in running_files:
        try:
            with open(file_path, 'r') as f:
                content = f.read().strip()

            lines = content.split('\n')
            if len(lines) >= 3:
                pid = int(lines[0])
                task_id = lines[1]
                started_at = lines[2]

                # プロセスが本当に存在するか確認
                process_exists = False
                try:
                    os.kill(pid, 0)  # シグナル0は何もしないがプロセス存在確認に使える
                    process_exists = True
                except OSError:
                    process_exists = False

                running_tasks.append({
                    'task_id': task_id,
                    'pid': pid,
                    'started_at': started_at,
                    'file_path': file_path,
                    'process_exists': process_exists
                })
        except Exception as e:
            # ファイル読み取りエラーは無視
            pass

    return running_tasks


def cleanup_stale_files() -> int:
    """
    古い（プロセスが存在しない）追跡ファイルを削除

    Returns:
        int: 削除したファイル数
    """
    cleaned = 0
    running_files = glob.glob("/tmp/chaincrew_running_*")

    for file_path in running_files:
        try:
            with open(file_path, 'r') as f:
                content = f.read().strip()

            lines = content.split('\n')
            if len(lines) >= 1:
                pid = int(lines[0])

                # プロセスが存在しなければ削除
                try:
                    os.kill(pid, 0)
                except OSError:
                    # プロセスが存在しない → ファイル削除
                    os.unlink(file_path)
                    cleaned += 1
        except Exception:
            pass

    return cleaned


def main():
    """コマンドライン実行"""
    import argparse

    parser = argparse.ArgumentParser(
        description='ChainCrewプロセス稼働確認'
    )
    parser.add_argument(
        '--task-id', '-t',
        help='特定のタスクIDを確認'
    )
    parser.add_argument(
        '--json', '-j',
        action='store_true',
        help='JSON形式で出力'
    )
    parser.add_argument(
        '--cleanup', '-c',
        action='store_true',
        help='古い追跡ファイルを削除'
    )

    args = parser.parse_args()

    if args.cleanup:
        cleaned = cleanup_stale_files()
        print(f"削除したファイル数: {cleaned}")
        return 0

    if args.task_id:
        running = is_task_running(args.task_id)
        if args.json:
            print(json.dumps({'task_id': args.task_id, 'running': running}))
        else:
            status = "実行中" if running else "未実行/完了"
            print(f"タスク {args.task_id}: {status}")
        return 0 if not running else 1

    # 全タスク確認
    tasks = get_running_tasks()

    if args.json:
        print(json.dumps({
            'running': len(tasks) > 0,
            'count': len(tasks),
            'tasks': tasks
        }, ensure_ascii=False, indent=2))
    else:
        if tasks:
            print(f"実行中のタスク: {len(tasks)}件")
            print("-" * 50)
            for task in tasks:
                status = "✓" if task['process_exists'] else "✗(stale)"
                print(f"  [{status}] {task['task_id']}")
                print(f"      PID: {task['pid']}")
                print(f"      開始: {task['started_at']}")
        else:
            print("実行中のタスクはありません")

    return 0 if not tasks else 1


if __name__ == "__main__":
    sys.exit(main())
