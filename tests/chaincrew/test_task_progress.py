#!/usr/bin/env python3
"""
test_task_progress.py - TaskProgressモデルのテスト
"""

import json
import pytest
from datetime import datetime

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src" / "chaincrew"))

from models.task_progress import (
    ProgressStatus,
    SubTask,
    TaskProgress,
    calculate_progress_from_subtasks,
)


class TestProgressStatus:
    """進捗ステータスenumのテスト"""

    def test_status_values(self):
        """全ステータス値が存在する"""
        assert ProgressStatus.PENDING.value == "pending"
        assert ProgressStatus.IN_PROGRESS_10.value == "in_progress_10"
        assert ProgressStatus.IN_PROGRESS_25.value == "in_progress_25"
        assert ProgressStatus.IN_PROGRESS_50.value == "in_progress_50"
        assert ProgressStatus.IN_PROGRESS_75.value == "in_progress_75"
        assert ProgressStatus.IN_PROGRESS_90.value == "in_progress_90"
        assert ProgressStatus.COMPLETED.value == "completed"

    def test_status_from_percent_0(self):
        """0%はPENDING"""
        assert ProgressStatus.from_percent(0) == ProgressStatus.PENDING

    def test_status_from_percent_10(self):
        """10%はIN_PROGRESS_10"""
        assert ProgressStatus.from_percent(10) == ProgressStatus.IN_PROGRESS_10

    def test_status_from_percent_25(self):
        """25%はIN_PROGRESS_25"""
        assert ProgressStatus.from_percent(25) == ProgressStatus.IN_PROGRESS_25

    def test_status_from_percent_50(self):
        """50%はIN_PROGRESS_50"""
        assert ProgressStatus.from_percent(50) == ProgressStatus.IN_PROGRESS_50

    def test_status_from_percent_75(self):
        """75%はIN_PROGRESS_75"""
        assert ProgressStatus.from_percent(75) == ProgressStatus.IN_PROGRESS_75

    def test_status_from_percent_90(self):
        """90%はIN_PROGRESS_90"""
        assert ProgressStatus.from_percent(90) == ProgressStatus.IN_PROGRESS_90

    def test_status_from_percent_100(self):
        """100%はCOMPLETED"""
        assert ProgressStatus.from_percent(100) == ProgressStatus.COMPLETED

    def test_status_from_percent_boundary(self):
        """境界値テスト"""
        assert ProgressStatus.from_percent(9) == ProgressStatus.PENDING
        assert ProgressStatus.from_percent(24) == ProgressStatus.IN_PROGRESS_10
        assert ProgressStatus.from_percent(49) == ProgressStatus.IN_PROGRESS_25
        assert ProgressStatus.from_percent(74) == ProgressStatus.IN_PROGRESS_50
        assert ProgressStatus.from_percent(89) == ProgressStatus.IN_PROGRESS_75
        assert ProgressStatus.from_percent(99) == ProgressStatus.IN_PROGRESS_90

    def test_status_to_percent(self):
        """ステータスからパーセントへの変換"""
        assert ProgressStatus.PENDING.to_percent() == 0
        assert ProgressStatus.IN_PROGRESS_10.to_percent() == 10
        assert ProgressStatus.IN_PROGRESS_25.to_percent() == 25
        assert ProgressStatus.IN_PROGRESS_50.to_percent() == 50
        assert ProgressStatus.IN_PROGRESS_75.to_percent() == 75
        assert ProgressStatus.IN_PROGRESS_90.to_percent() == 90
        assert ProgressStatus.COMPLETED.to_percent() == 100

    def test_status_is_in_progress(self):
        """IN_PROGRESS系の判定"""
        assert ProgressStatus.PENDING.is_in_progress() is False
        assert ProgressStatus.IN_PROGRESS_10.is_in_progress() is True
        assert ProgressStatus.IN_PROGRESS_50.is_in_progress() is True
        assert ProgressStatus.COMPLETED.is_in_progress() is False


class TestSubTask:
    """サブタスクモデルのテスト"""

    def test_subtask_creation(self):
        """サブタスク作成"""
        st = SubTask(id="st-1", description="テスト用サブタスク")
        assert st.id == "st-1"
        assert st.description == "テスト用サブタスク"
        assert st.completed is False

    def test_subtask_complete(self):
        """サブタスク完了"""
        st = SubTask(id="st-1", description="テスト")
        st.complete()
        assert st.completed is True
        assert st.completed_at is not None

    def test_subtask_to_dict(self):
        """辞書変換"""
        st = SubTask(id="st-1", description="テスト")
        d = st.to_dict()
        assert d["id"] == "st-1"
        assert d["description"] == "テスト"
        assert d["completed"] is False

    def test_subtask_from_dict(self):
        """辞書から復元"""
        data = {"id": "st-1", "description": "テスト", "completed": True}
        st = SubTask.from_dict(data)
        assert st.id == "st-1"
        assert st.completed is True


class TestTaskProgress:
    """タスク進捗モデルのテスト"""

    def test_progress_creation(self):
        """進捗作成"""
        tp = TaskProgress(task_id="TASK-001", title="テストタスク")
        assert tp.task_id == "TASK-001"
        assert tp.title == "テストタスク"
        assert tp.status == ProgressStatus.PENDING
        assert tp.percent == 0
        assert len(tp.subtasks) == 0

    def test_add_subtask(self):
        """サブタスク追加"""
        tp = TaskProgress(task_id="TASK-001", title="テスト")
        st_id = tp.add_subtask("サブタスク1")
        assert len(tp.subtasks) == 1
        assert st_id is not None

    def test_complete_subtask(self):
        """サブタスク完了"""
        tp = TaskProgress(task_id="TASK-001", title="テスト")
        st_id = tp.add_subtask("サブタスク1")
        result = tp.complete_subtask(st_id)
        assert result is True
        assert tp.subtasks[0].completed is True

    def test_complete_subtask_not_found(self):
        """存在しないサブタスク"""
        tp = TaskProgress(task_id="TASK-001", title="テスト")
        result = tp.complete_subtask("nonexistent")
        assert result is False

    def test_calculate_progress_no_subtasks(self):
        """サブタスクなしの進捗計算"""
        tp = TaskProgress(task_id="TASK-001", title="テスト")
        tp.calculate_progress()
        assert tp.percent == 0

    def test_calculate_progress_with_subtasks(self):
        """サブタスクありの進捗計算"""
        tp = TaskProgress(task_id="TASK-001", title="テスト")
        st1 = tp.add_subtask("サブタスク1")
        st2 = tp.add_subtask("サブタスク2")
        tp.complete_subtask(st1)
        tp.calculate_progress()
        assert tp.percent == 50

    def test_calculate_progress_all_complete(self):
        """全サブタスク完了"""
        tp = TaskProgress(task_id="TASK-001", title="テスト")
        st1 = tp.add_subtask("サブタスク1")
        st2 = tp.add_subtask("サブタスク2")
        tp.complete_subtask(st1)
        tp.complete_subtask(st2)
        tp.calculate_progress()
        assert tp.percent == 100
        assert tp.status == ProgressStatus.COMPLETED

    def test_update_progress_manual(self):
        """手動進捗更新"""
        tp = TaskProgress(task_id="TASK-001", title="テスト")
        tp.update_progress(75)
        assert tp.percent == 75
        assert tp.status == ProgressStatus.IN_PROGRESS_75

    def test_update_progress_clamp(self):
        """進捗値クランプ"""
        tp = TaskProgress(task_id="TASK-001", title="テスト")
        tp.update_progress(150)
        assert tp.percent == 100
        tp.update_progress(-10)
        assert tp.percent == 0

    def test_to_dict(self):
        """辞書変換"""
        tp = TaskProgress(task_id="TASK-001", title="テスト")
        tp.add_subtask("サブタスク1")
        d = tp.to_dict()
        assert d["task_id"] == "TASK-001"
        assert d["title"] == "テスト"
        assert d["status"] == "pending"
        assert d["percent"] == 0
        assert len(d["subtasks"]) == 1

    def test_from_dict(self):
        """辞書から復元"""
        data = {
            "task_id": "TASK-001",
            "title": "テスト",
            "status": "in_progress_50",
            "percent": 50,
            "subtasks": [
                {"id": "st-1", "description": "サブ1", "completed": True}
            ],
            "created_at": "2026-02-04T12:00:00",
            "updated_at": "2026-02-04T12:00:00"
        }
        tp = TaskProgress.from_dict(data)
        assert tp.task_id == "TASK-001"
        assert tp.status == ProgressStatus.IN_PROGRESS_50
        assert tp.percent == 50
        assert len(tp.subtasks) == 1

    def test_to_json(self):
        """JSON変換"""
        tp = TaskProgress(task_id="TASK-001", title="テスト")
        json_str = tp.to_json()
        parsed = json.loads(json_str)
        assert parsed["task_id"] == "TASK-001"

    def test_from_json(self):
        """JSONから復元"""
        json_str = '{"task_id": "TASK-001", "title": "テスト", "status": "pending", "percent": 0, "subtasks": []}'
        tp = TaskProgress.from_json(json_str)
        assert tp.task_id == "TASK-001"


class TestCalculateProgressFromSubtasks:
    """サブタスク進捗計算関数のテスト"""

    def test_empty_subtasks(self):
        """空のサブタスクリスト"""
        assert calculate_progress_from_subtasks([]) == 0

    def test_no_completed(self):
        """完了なし"""
        subtasks = [
            SubTask(id="1", description="a"),
            SubTask(id="2", description="b"),
        ]
        assert calculate_progress_from_subtasks(subtasks) == 0

    def test_half_completed(self):
        """半分完了"""
        subtasks = [
            SubTask(id="1", description="a", completed=True),
            SubTask(id="2", description="b"),
        ]
        assert calculate_progress_from_subtasks(subtasks) == 50

    def test_all_completed(self):
        """全完了"""
        subtasks = [
            SubTask(id="1", description="a", completed=True),
            SubTask(id="2", description="b", completed=True),
        ]
        assert calculate_progress_from_subtasks(subtasks) == 100

    def test_three_of_four(self):
        """4つ中3つ完了"""
        subtasks = [
            SubTask(id="1", description="a", completed=True),
            SubTask(id="2", description="b", completed=True),
            SubTask(id="3", description="c", completed=True),
            SubTask(id="4", description="d"),
        ]
        assert calculate_progress_from_subtasks(subtasks) == 75


class TestTaskProgressIntegration:
    """統合テスト"""

    def test_full_workflow(self):
        """完全なワークフロー"""
        # 1. タスク作成
        tp = TaskProgress(task_id="IMPROVE-002", title="進捗管理改善")
        assert tp.status == ProgressStatus.PENDING

        # 2. サブタスク追加
        st1 = tp.add_subtask("Phase 1: データモデル")
        st2 = tp.add_subtask("Phase 2: 進捗追跡")
        st3 = tp.add_subtask("Phase 3: 検証システム")
        st4 = tp.add_subtask("Phase 4: スナップショット")

        # 3. Phase 1 完了
        tp.complete_subtask(st1)
        tp.calculate_progress()
        assert tp.percent == 25
        assert tp.status == ProgressStatus.IN_PROGRESS_25

        # 4. Phase 2, 3 完了
        tp.complete_subtask(st2)
        tp.complete_subtask(st3)
        tp.calculate_progress()
        assert tp.percent == 75
        assert tp.status == ProgressStatus.IN_PROGRESS_75

        # 5. 最終Phase完了
        tp.complete_subtask(st4)
        tp.calculate_progress()
        assert tp.percent == 100
        assert tp.status == ProgressStatus.COMPLETED

    def test_serialization_roundtrip(self):
        """シリアライズ往復"""
        # 作成
        tp = TaskProgress(task_id="TASK-001", title="テスト")
        tp.add_subtask("サブ1")
        st2 = tp.add_subtask("サブ2")
        tp.complete_subtask(st2)
        tp.calculate_progress()

        # JSON変換→復元
        json_str = tp.to_json()
        restored = TaskProgress.from_json(json_str)

        assert restored.task_id == tp.task_id
        assert restored.percent == tp.percent
        assert len(restored.subtasks) == 2
