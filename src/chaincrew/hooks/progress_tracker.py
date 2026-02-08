#!/usr/bin/env python3
"""
progress_tracker.py - タスク進捗追跡モジュール

タスクの進捗状態を追跡・保存するための機能を提供。
session_start/session_endやcheckpoint.pyと連携して、
セッション間で進捗を保持する。

Usage:
    from progress_tracker import ProgressTracker, get_progress_tracker

    tracker = get_progress_tracker()

    # タスク開始
    tracker.start_task("TASK-001", "機能実装", subtasks=["設計", "実装", "テスト"])

    # サブタスク完了
    progress = tracker.get_progress("TASK-001")
    tracker.complete_subtask("TASK-001", progress.subtasks[0].id)

    # スナップショット取得（checkpoint連携用）
    snapshot = tracker.get_snapshot("TASK-001")
"""

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# TaskProgressモデルをインポート
# 複数のインポート方法に対応
_models_path = Path(__file__).resolve().parent.parent / "models"
if str(_models_path) not in sys.path:
    sys.path.insert(0, str(_models_path))

from task_progress import (
    ProgressStatus,
    SubTask,
    TaskProgress,
    calculate_progress_from_subtasks,
)


# デフォルトデータディレクトリ
DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent.parent.parent / "data" / "progress"


class ProgressTracker:
    """
    タスク進捗追跡クラス

    進捗データを個別のJSONファイルとして保存し、
    セッション間での進捗保持を可能にする。
    """

    def __init__(self, data_dir: Path = None):
        """
        初期化

        Args:
            data_dir: 進捗データ保存ディレクトリ（テスト用にオーバーライド可能）
        """
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self._ensure_directory()

    def _ensure_directory(self) -> None:
        """ディレクトリ存在確認・作成"""
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _get_progress_file(self, task_id: str) -> Path:
        """進捗ファイルパスを取得"""
        return self.data_dir / f"{task_id}.json"

    def _save_progress(self, progress: TaskProgress) -> None:
        """進捗を保存"""
        file_path = self._get_progress_file(progress.task_id)
        file_path.write_text(progress.to_json(), encoding="utf-8")

    def _load_progress(self, task_id: str) -> Optional[TaskProgress]:
        """進捗を読み込み"""
        file_path = self._get_progress_file(task_id)
        if not file_path.exists():
            return None

        try:
            return TaskProgress.from_json(file_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, KeyError):
            return None

    # ========================================
    # タスク操作
    # ========================================

    def start_task(
        self,
        task_id: str,
        title: str,
        subtasks: List[str] = None
    ) -> TaskProgress:
        """
        タスクを開始

        Args:
            task_id: タスクID（TASK-XXX, IMPROVE-XXX等）
            title: タスクタイトル
            subtasks: サブタスクリスト（オプション）

        Returns:
            作成されたTaskProgress
        """
        progress = TaskProgress(task_id=task_id, title=title)

        if subtasks:
            for desc in subtasks:
                progress.add_subtask(desc)

        self._save_progress(progress)
        return progress

    def update_progress(
        self,
        task_id: str,
        percent: int,
        message: str = ""
    ) -> Optional[TaskProgress]:
        """
        進捗を更新

        Args:
            task_id: タスクID
            percent: 進捗率（0-100）
            message: 進捗メッセージ

        Returns:
            更新されたTaskProgress（タスクが存在しない場合はNone）
        """
        progress = self._load_progress(task_id)
        if not progress:
            return None

        progress.update_progress(percent, message)
        self._save_progress(progress)
        return progress

    def get_progress(self, task_id: str) -> Optional[TaskProgress]:
        """
        進捗を取得

        Args:
            task_id: タスクID

        Returns:
            TaskProgress（存在しない場合はNone）
        """
        return self._load_progress(task_id)

    def get_all_progress(self) -> List[TaskProgress]:
        """
        全進捗を取得

        Returns:
            全TaskProgressのリスト
        """
        progress_list = []
        for file_path in self.data_dir.glob("*.json"):
            try:
                progress = TaskProgress.from_json(file_path.read_text(encoding="utf-8"))
                progress_list.append(progress)
            except (json.JSONDecodeError, KeyError):
                continue
        return progress_list

    def complete_task(self, task_id: str) -> Optional[TaskProgress]:
        """
        タスクを完了としてマーク

        Args:
            task_id: タスクID

        Returns:
            更新されたTaskProgress（存在しない場合はNone）
        """
        progress = self._load_progress(task_id)
        if not progress:
            return None

        progress.update_progress(100)
        self._save_progress(progress)
        return progress

    def delete_task(self, task_id: str) -> bool:
        """
        タスクを削除

        Args:
            task_id: タスクID

        Returns:
            削除成功ならTrue
        """
        file_path = self._get_progress_file(task_id)
        if not file_path.exists():
            return False

        file_path.unlink()
        return True

    # ========================================
    # サブタスク操作
    # ========================================

    def add_subtask(self, task_id: str, description: str) -> Optional[str]:
        """
        サブタスクを追加

        Args:
            task_id: タスクID
            description: サブタスクの説明

        Returns:
            追加されたサブタスクのID（タスクが存在しない場合はNone）
        """
        progress = self._load_progress(task_id)
        if not progress:
            return None

        subtask_id = progress.add_subtask(description)
        self._save_progress(progress)
        return subtask_id

    def complete_subtask(
        self,
        task_id: str,
        subtask_id: str,
        auto_calculate: bool = True
    ) -> bool:
        """
        サブタスクを完了としてマーク

        Args:
            task_id: タスクID
            subtask_id: サブタスクID
            auto_calculate: 自動で進捗率を計算するか

        Returns:
            成功ならTrue
        """
        progress = self._load_progress(task_id)
        if not progress:
            return False

        result = progress.complete_subtask(subtask_id)
        if not result:
            return False

        if auto_calculate:
            progress.calculate_progress()

        self._save_progress(progress)
        return True

    # ========================================
    # スナップショット（checkpoint連携）
    # ========================================

    def get_snapshot(self, task_id: str) -> Optional[Dict[str, Any]]:
        """
        スナップショットを取得（checkpoint連携用）

        Args:
            task_id: タスクID

        Returns:
            スナップショット辞書（存在しない場合はNone）
        """
        progress = self._load_progress(task_id)
        if not progress:
            return None

        return {
            "task_id": progress.task_id,
            "title": progress.title,
            "status": progress.status.value,
            "percent": progress.percent,
            "message": progress.message,
            "subtasks": [st.to_dict() for st in progress.subtasks],
            "snapshot_at": datetime.now().isoformat(),
        }

    def restore_from_snapshot(self, snapshot: Dict[str, Any]) -> Optional[TaskProgress]:
        """
        スナップショットから復元

        Args:
            snapshot: スナップショット辞書

        Returns:
            復元されたTaskProgress
        """
        if not snapshot:
            return None

        progress = TaskProgress(
            task_id=snapshot["task_id"],
            title=snapshot.get("title", ""),
        )

        # ステータスと進捗率を復元
        try:
            progress.status = ProgressStatus(snapshot.get("status", "pending"))
        except ValueError:
            progress.status = ProgressStatus.PENDING

        progress.percent = snapshot.get("percent", 0)
        progress.message = snapshot.get("message", "")

        # サブタスクを復元
        for st_data in snapshot.get("subtasks", []):
            subtask = SubTask.from_dict(st_data)
            progress.subtasks.append(subtask)

        self._save_progress(progress)
        return progress

    # ========================================
    # サマリー・統計
    # ========================================

    def get_summary(self) -> Dict[str, Any]:
        """
        進捗サマリーを取得

        Returns:
            サマリー辞書
        """
        all_progress = self.get_all_progress()

        pending = [p for p in all_progress if p.status == ProgressStatus.PENDING]
        in_progress = [p for p in all_progress if p.status.is_in_progress()]
        completed = [p for p in all_progress if p.status == ProgressStatus.COMPLETED]

        return {
            "total": len(all_progress),
            "pending": len(pending),
            "in_progress": len(in_progress),
            "completed": len(completed),
            "tasks": [
                {
                    "task_id": p.task_id,
                    "title": p.title,
                    "percent": p.percent,
                    "status": p.status.value,
                }
                for p in all_progress
            ]
        }

    def get_active_tasks(self) -> List[TaskProgress]:
        """
        進行中のタスクを取得

        Returns:
            進行中のタスクリスト
        """
        all_progress = self.get_all_progress()
        return [
            p for p in all_progress
            if p.status == ProgressStatus.PENDING or p.status.is_in_progress()
        ]

    def format_for_session_start(self) -> List[str]:
        """
        セッション開始時の表示用フォーマット

        Returns:
            表示用文字列リスト
        """
        active_tasks = self.get_active_tasks()
        if not active_tasks:
            return []

        lines = []
        lines.append("[PROGRESS] タスク進捗状況")

        for progress in active_tasks:
            status_emoji = {
                ProgressStatus.PENDING: "⬜",
                ProgressStatus.IN_PROGRESS_10: "🟨",
                ProgressStatus.IN_PROGRESS_25: "🟨",
                ProgressStatus.IN_PROGRESS_50: "🟧",
                ProgressStatus.IN_PROGRESS_75: "🟧",
                ProgressStatus.IN_PROGRESS_90: "🟩",
                ProgressStatus.COMPLETED: "✅",
            }.get(progress.status, "⬜")

            lines.append(f"  {status_emoji} {progress.task_id}: {progress.title} ({progress.percent}%)")

            # サブタスク表示（3つまで）
            if progress.subtasks:
                for st in progress.subtasks[:3]:
                    check = "✓" if st.completed else " "
                    lines.append(f"      [{check}] {st.description[:30]}")
                if len(progress.subtasks) > 3:
                    remaining = len(progress.subtasks) - 3
                    lines.append(f"      ... 他{remaining}件")

        return lines


# ========================================
# シングルトン
# ========================================

_tracker_instance: Optional[ProgressTracker] = None


def get_progress_tracker(data_dir: Path = None) -> ProgressTracker:
    """
    ProgressTrackerのシングルトンインスタンスを取得

    Args:
        data_dir: データディレクトリ（最初の呼び出し時のみ有効）

    Returns:
        ProgressTrackerインスタンス
    """
    global _tracker_instance
    if _tracker_instance is None:
        _tracker_instance = ProgressTracker(data_dir)
    return _tracker_instance


# ========================================
# CLI
# ========================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Progress Tracker CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # start コマンド
    start_parser = subparsers.add_parser("start", help="Start a new task")
    start_parser.add_argument("task_id", help="Task ID")
    start_parser.add_argument("title", help="Task title")
    start_parser.add_argument("--subtasks", nargs="*", help="Subtask descriptions")

    # update コマンド
    update_parser = subparsers.add_parser("update", help="Update progress")
    update_parser.add_argument("task_id", help="Task ID")
    update_parser.add_argument("percent", type=int, help="Progress percentage")
    update_parser.add_argument("--message", help="Progress message")

    # status コマンド
    status_parser = subparsers.add_parser("status", help="Show progress status")
    status_parser.add_argument("task_id", nargs="?", help="Task ID (optional)")

    # complete コマンド
    complete_parser = subparsers.add_parser("complete", help="Mark task as complete")
    complete_parser.add_argument("task_id", help="Task ID")

    # list コマンド
    list_parser = subparsers.add_parser("list", help="List all tasks")

    args = parser.parse_args()

    tracker = ProgressTracker()

    if args.command == "start":
        progress = tracker.start_task(
            args.task_id,
            args.title,
            subtasks=args.subtasks
        )
        print(f"✅ タスク開始: {progress.task_id}")
        print(f"   タイトル: {progress.title}")
        if progress.subtasks:
            print(f"   サブタスク: {len(progress.subtasks)}件")

    elif args.command == "update":
        progress = tracker.update_progress(
            args.task_id,
            args.percent,
            args.message or ""
        )
        if progress:
            print(f"✅ 進捗更新: {progress.task_id}")
            print(f"   進捗: {progress.percent}% ({progress.status.value})")
        else:
            print(f"❌ タスクが見つかりません: {args.task_id}")

    elif args.command == "status":
        if args.task_id:
            progress = tracker.get_progress(args.task_id)
            if progress:
                print(f"タスク: {progress.task_id}")
                print(f"タイトル: {progress.title}")
                print(f"進捗: {progress.percent}% ({progress.status.value})")
                if progress.subtasks:
                    print("サブタスク:")
                    for st in progress.subtasks:
                        check = "✓" if st.completed else " "
                        print(f"  [{check}] {st.description}")
            else:
                print(f"❌ タスクが見つかりません: {args.task_id}")
        else:
            summary = tracker.get_summary()
            print(f"総タスク数: {summary['total']}")
            print(f"  未着手: {summary['pending']}")
            print(f"  進行中: {summary['in_progress']}")
            print(f"  完了: {summary['completed']}")

    elif args.command == "complete":
        progress = tracker.complete_task(args.task_id)
        if progress:
            print(f"✅ タスク完了: {progress.task_id}")
        else:
            print(f"❌ タスクが見つかりません: {args.task_id}")

    elif args.command == "list":
        all_progress = tracker.get_all_progress()
        if not all_progress:
            print("タスクはありません")
        else:
            for p in all_progress:
                status_emoji = "✅" if p.status == ProgressStatus.COMPLETED else "🟨"
                print(f"{status_emoji} {p.task_id}: {p.title} ({p.percent}%)")

    else:
        parser.print_help()
