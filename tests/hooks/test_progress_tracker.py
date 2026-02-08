#!/usr/bin/env python3
"""
test_progress_tracker.py - ProgressTrackerのテスト
"""

import json
import sys
from pathlib import Path
from datetime import datetime

import pytest

# モデルディレクトリをパスに追加（先に追加して一貫性を保つ）
MODELS_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "models"
HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(MODELS_DIR))
sys.path.insert(0, str(HOOK_DIR))

from task_progress import ProgressStatus
from progress_tracker import (
    ProgressTracker,
    get_progress_tracker,
)


class TestProgressTrackerInit:
    """初期化テスト"""

    def test_init_default(self, tmp_path):
        """デフォルト初期化"""
        tracker = ProgressTracker(data_dir=tmp_path)
        assert tracker.data_dir == tmp_path

    def test_init_creates_directory(self, tmp_path):
        """ディレクトリ作成"""
        progress_dir = tmp_path / "progress"
        tracker = ProgressTracker(data_dir=progress_dir)
        assert progress_dir.exists()


class TestProgressTrackerStartTask:
    """タスク開始テスト"""

    def test_start_task(self, tmp_path):
        """タスク開始"""
        tracker = ProgressTracker(data_dir=tmp_path)
        progress = tracker.start_task("TASK-001", "テストタスク")

        assert progress.task_id == "TASK-001"
        assert progress.title == "テストタスク"
        assert progress.status == ProgressStatus.PENDING

    def test_start_task_saves_file(self, tmp_path):
        """ファイル保存確認"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テストタスク")

        progress_file = tmp_path / "TASK-001.json"
        assert progress_file.exists()

    def test_start_task_with_subtasks(self, tmp_path):
        """サブタスク付きで開始"""
        tracker = ProgressTracker(data_dir=tmp_path)
        progress = tracker.start_task(
            "TASK-001",
            "テストタスク",
            subtasks=["Phase 1", "Phase 2", "Phase 3"]
        )

        assert len(progress.subtasks) == 3


class TestProgressTrackerUpdateProgress:
    """進捗更新テスト"""

    def test_update_progress(self, tmp_path):
        """進捗更新"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト")

        progress = tracker.update_progress("TASK-001", 50, "半分完了")

        assert progress.percent == 50
        assert progress.status == ProgressStatus.IN_PROGRESS_50
        assert progress.message == "半分完了"

    def test_update_progress_not_found(self, tmp_path):
        """存在しないタスク"""
        tracker = ProgressTracker(data_dir=tmp_path)
        progress = tracker.update_progress("NONEXISTENT", 50)

        assert progress is None

    def test_update_progress_persists(self, tmp_path):
        """永続化確認"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト")
        tracker.update_progress("TASK-001", 75)

        # 新しいトラッカーで読み込み
        tracker2 = ProgressTracker(data_dir=tmp_path)
        progress = tracker2.get_progress("TASK-001")

        assert progress.percent == 75


class TestProgressTrackerSubtasks:
    """サブタスク操作テスト"""

    def test_add_subtask(self, tmp_path):
        """サブタスク追加"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト")

        subtask_id = tracker.add_subtask("TASK-001", "新しいサブタスク")

        assert subtask_id is not None
        progress = tracker.get_progress("TASK-001")
        assert len(progress.subtasks) == 1

    def test_complete_subtask(self, tmp_path):
        """サブタスク完了"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト", subtasks=["Sub1", "Sub2"])

        progress = tracker.get_progress("TASK-001")
        subtask_id = progress.subtasks[0].id

        result = tracker.complete_subtask("TASK-001", subtask_id)

        assert result is True
        progress = tracker.get_progress("TASK-001")
        assert progress.subtasks[0].completed is True

    def test_complete_subtask_auto_progress(self, tmp_path):
        """サブタスク完了で進捗自動計算"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト", subtasks=["Sub1", "Sub2"])

        progress = tracker.get_progress("TASK-001")
        tracker.complete_subtask("TASK-001", progress.subtasks[0].id)

        progress = tracker.get_progress("TASK-001")
        assert progress.percent == 50

    def test_complete_all_subtasks(self, tmp_path):
        """全サブタスク完了"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト", subtasks=["Sub1", "Sub2"])

        progress = tracker.get_progress("TASK-001")
        for st in progress.subtasks:
            tracker.complete_subtask("TASK-001", st.id)

        progress = tracker.get_progress("TASK-001")
        assert progress.percent == 100
        assert progress.status == ProgressStatus.COMPLETED


class TestProgressTrackerGetProgress:
    """進捗取得テスト"""

    def test_get_progress(self, tmp_path):
        """進捗取得"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト")

        progress = tracker.get_progress("TASK-001")

        assert progress is not None
        assert progress.task_id == "TASK-001"

    def test_get_progress_not_found(self, tmp_path):
        """存在しないタスク"""
        tracker = ProgressTracker(data_dir=tmp_path)
        progress = tracker.get_progress("NONEXISTENT")

        assert progress is None

    def test_get_all_progress(self, tmp_path):
        """全進捗取得"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト1")
        tracker.start_task("TASK-002", "テスト2")
        tracker.start_task("TASK-003", "テスト3")

        all_progress = tracker.get_all_progress()

        assert len(all_progress) == 3


class TestProgressTrackerCompleteTask:
    """タスク完了テスト"""

    def test_complete_task(self, tmp_path):
        """タスク完了"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト")

        progress = tracker.complete_task("TASK-001")

        assert progress.percent == 100
        assert progress.status == ProgressStatus.COMPLETED

    def test_complete_task_not_found(self, tmp_path):
        """存在しないタスク"""
        tracker = ProgressTracker(data_dir=tmp_path)
        progress = tracker.complete_task("NONEXISTENT")

        assert progress is None


class TestProgressTrackerDeleteTask:
    """タスク削除テスト"""

    def test_delete_task(self, tmp_path):
        """タスク削除"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト")

        result = tracker.delete_task("TASK-001")

        assert result is True
        assert tracker.get_progress("TASK-001") is None

    def test_delete_task_not_found(self, tmp_path):
        """存在しないタスク"""
        tracker = ProgressTracker(data_dir=tmp_path)
        result = tracker.delete_task("NONEXISTENT")

        assert result is False


class TestProgressTrackerSnapshot:
    """スナップショットテスト"""

    def test_get_snapshot(self, tmp_path):
        """スナップショット取得"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト", subtasks=["Sub1", "Sub2"])
        tracker.update_progress("TASK-001", 50, "作業中")

        snapshot = tracker.get_snapshot("TASK-001")

        assert snapshot["task_id"] == "TASK-001"
        assert snapshot["percent"] == 50
        assert snapshot["message"] == "作業中"
        assert len(snapshot["subtasks"]) == 2

    def test_get_snapshot_not_found(self, tmp_path):
        """存在しないタスク"""
        tracker = ProgressTracker(data_dir=tmp_path)
        snapshot = tracker.get_snapshot("NONEXISTENT")

        assert snapshot is None

    def test_restore_from_snapshot(self, tmp_path):
        """スナップショットから復元"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "テスト", subtasks=["Sub1", "Sub2"])
        tracker.update_progress("TASK-001", 75, "ほぼ完了")

        # スナップショット取得
        snapshot = tracker.get_snapshot("TASK-001")

        # 削除
        tracker.delete_task("TASK-001")

        # スナップショットから復元
        progress = tracker.restore_from_snapshot(snapshot)

        assert progress.task_id == "TASK-001"
        assert progress.percent == 75
        assert len(progress.subtasks) == 2


class TestProgressTrackerSummary:
    """サマリーテスト"""

    def test_get_summary(self, tmp_path):
        """サマリー取得"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "タスク1")
        tracker.start_task("TASK-002", "タスク2")
        tracker.update_progress("TASK-001", 50)
        tracker.complete_task("TASK-002")

        summary = tracker.get_summary()

        assert summary["total"] == 2
        assert summary["in_progress"] == 1
        assert summary["completed"] == 1

    def test_get_active_tasks(self, tmp_path):
        """進行中タスク取得"""
        tracker = ProgressTracker(data_dir=tmp_path)
        tracker.start_task("TASK-001", "タスク1")
        tracker.start_task("TASK-002", "タスク2")
        tracker.update_progress("TASK-001", 50)
        tracker.complete_task("TASK-002")

        active = tracker.get_active_tasks()

        assert len(active) == 1
        assert active[0].task_id == "TASK-001"


class TestProgressTrackerIntegration:
    """統合テスト"""

    def test_full_workflow(self, tmp_path):
        """完全なワークフロー"""
        tracker = ProgressTracker(data_dir=tmp_path)

        # 1. タスク開始
        tracker.start_task(
            "IMPROVE-002",
            "進捗管理改善",
            subtasks=["Phase 1", "Phase 2", "Phase 3", "Phase 4"]
        )

        progress = tracker.get_progress("IMPROVE-002")
        assert progress.status == ProgressStatus.PENDING

        # 2. Phase 1 完了
        tracker.complete_subtask("IMPROVE-002", progress.subtasks[0].id)
        progress = tracker.get_progress("IMPROVE-002")
        assert progress.percent == 25

        # 3. スナップショット保存
        snapshot = tracker.get_snapshot("IMPROVE-002")
        assert snapshot["percent"] == 25

        # 4. Phase 2, 3 完了
        progress = tracker.get_progress("IMPROVE-002")
        tracker.complete_subtask("IMPROVE-002", progress.subtasks[1].id)
        tracker.complete_subtask("IMPROVE-002", progress.subtasks[2].id)
        progress = tracker.get_progress("IMPROVE-002")
        assert progress.percent == 75

        # 5. タスク完了
        tracker.complete_task("IMPROVE-002")
        progress = tracker.get_progress("IMPROVE-002")
        assert progress.status == ProgressStatus.COMPLETED

    def test_multi_task_workflow(self, tmp_path):
        """複数タスクワークフロー"""
        tracker = ProgressTracker(data_dir=tmp_path)

        # 複数タスク開始
        tracker.start_task("TASK-001", "タスク1", subtasks=["A", "B"])
        tracker.start_task("TASK-002", "タスク2", subtasks=["X", "Y", "Z"])
        tracker.start_task("TASK-003", "タスク3")

        # 各タスクの進捗更新
        progress1 = tracker.get_progress("TASK-001")
        tracker.complete_subtask("TASK-001", progress1.subtasks[0].id)  # 50%

        tracker.update_progress("TASK-003", 75)

        tracker.complete_task("TASK-002")  # 100%

        # サマリー確認
        summary = tracker.get_summary()
        assert summary["total"] == 3
        assert summary["in_progress"] == 2
        assert summary["completed"] == 1
