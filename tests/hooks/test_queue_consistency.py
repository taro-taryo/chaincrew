#!/usr/bin/env python3
"""
キュー整合性チェックモジュールのテスト

設計書: /docs/designs/BUG-014-test-design.md
タスクID: BUG-014
"""

import json
import pytest
from pathlib import Path
from datetime import datetime
from unittest.mock import patch, MagicMock

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"))

from queue_consistency import (
    InconsistencyRecord,
    QueueSection,
    parse_queue_file,
    extract_task_id_from_header,
    detect_completed_residual,
    detect_stack_queue_mismatch,
    detect_orphan_tasks,
    detect_ghost_references,
    repair_completed_residual,
    repair_stack_queue_mismatch,
    flag_orphan_tasks,
    flag_ghost_references,
    check_queue_consistency,
    QUEUE_DIR,
    CLOSED_DIR,
    STACK_FILE,
)


class TestExtractTaskIdFromHeader:
    """タスクID抽出テスト"""

    def test_extract_bug_id(self):
        """BUG-NNN形式のID抽出"""
        header = "### BUG-003: テスト修正 ✅ DONE (2026-02-05)"
        assert extract_task_id_from_header(header) == "BUG-003"

    def test_extract_task_id(self):
        """TASK-YYYYMMDD_HHMMSS形式のID抽出"""
        header = "### TASK-20260205_140558: 新機能実装"
        assert extract_task_id_from_header(header) == "TASK-20260205_140558"

    def test_extract_improve_id(self):
        """IMPROVE-NNN形式のID抽出"""
        header = "### IMPROVE-012: フロー改善"
        assert extract_task_id_from_header(header) == "IMPROVE-012"

    def test_no_id_found(self):
        """タスクIDが見つからない場合"""
        header = "### 概要セクション"
        assert extract_task_id_from_header(header) is None


class TestParseQueueFile:
    """キューファイルパーステスト"""

    def test_parse_single_section(self):
        """単一セクションのパース"""
        content = """# P1 - タスク

### BUG-001: テスト
- 状態: active
"""
        sections = parse_queue_file("p1.md", content)
        assert len(sections) == 1
        assert sections[0].task_id == "BUG-001"
        assert sections[0].status == "pending"

    def test_parse_completed_section(self):
        """完了マーク付きセクションのパース"""
        content = """### BUG-002: テスト ✅ DONE (2026-02-05)
- 状態: 完了
"""
        sections = parse_queue_file("p1.md", content)
        assert len(sections) == 1
        assert sections[0].status == "completed"

    def test_parse_multiple_sections(self):
        """複数セクションのパース"""
        content = """### BUG-001: 進行中
- 状態: active

### BUG-002: 完了 ✅ DONE (2026-02-05)
- 状態: 完了

### BUG-003: 監視中 🟡
- 状態: monitoring
"""
        sections = parse_queue_file("p1.md", content)
        assert len(sections) == 3
        assert sections[0].status == "pending"
        assert sections[1].status == "completed"
        assert sections[2].status == "monitoring"


class TestDetectCompletedResidual:
    """P1: 完了マーク残留検出テスト"""

    def test_detect_single_residual(self):
        """単一の完了マーク残留を検出"""
        queue_files = {
            "p1.md": """# P1 - タスク

### BUG-003: テスト ✅ DONE (2026-02-05)
- 状態: 完了
"""
        }
        records = detect_completed_residual(queue_files)

        assert len(records) == 1
        assert records[0].task_id == "BUG-003"
        assert records[0].pattern == "P1"
        assert records[0].auto_repairable is True
        assert records[0].source_file == "p1.md"

    def test_detect_multiple_residuals(self):
        """複数の完了マーク残留を検出"""
        queue_files = {
            "p1.md": """### BUG-001: テスト1 ✅ DONE (2026-02-05)
- 内容

### BUG-002: テスト2 ✅ DONE (2026-02-04)
- 内容
""",
            "p2.md": """### IMPROVE-001: 改善 ✅ DONE (2026-02-03)
- 内容
"""
        }
        records = detect_completed_residual(queue_files)

        assert len(records) == 3
        task_ids = {r.task_id for r in records}
        assert task_ids == {"BUG-001", "BUG-002", "IMPROVE-001"}

    def test_no_residual(self):
        """完了マークなしの場合は空リスト"""
        queue_files = {
            "p1.md": """### BUG-004: 進行中
- 状態: active

### BUG-005: 着手待ち
- 状態: pending
"""
        }
        records = detect_completed_residual(queue_files)
        assert len(records) == 0

    def test_abandoned_not_detected_as_residual(self):
        """ABANDONEDマークは完了残留として検出しない"""
        queue_files = {
            "p1.md": """### BUG-006: 中止タスク ❌ ABANDONED (2026-02-05)
- 状態: abandoned
"""
        }
        records = detect_completed_residual(queue_files)
        assert len(records) == 0


class TestDetectStackQueueMismatch:
    """P2: task_stack不整合検出テスト"""

    def test_detect_mismatch(self):
        """スタックで完了だがキューに完了マークなし"""
        queue_files = {
            "p1.md": """### BUG-005: テスト
- 状態: active
"""
        }
        task_stack = {
            "schema_version": "1.0",
            "stack": [
                {
                    "task_id": "BUG-005",
                    "status": "completed",
                    "context_snapshot": {"id": "BUG-005"}
                }
            ]
        }

        records = detect_stack_queue_mismatch(queue_files, task_stack)

        assert len(records) == 1
        assert records[0].pattern == "P2"
        assert records[0].task_id == "BUG-005"
        assert records[0].auto_repairable is True

    def test_no_mismatch_when_consistent(self):
        """スタックとキューが整合している場合"""
        queue_files = {
            "p1.md": """### BUG-007: テスト ✅ DONE (2026-02-05)
- 状態: 完了
"""
        }
        task_stack = {
            "schema_version": "1.0",
            "stack": [
                {
                    "task_id": "BUG-007",
                    "status": "completed",
                    "context_snapshot": {"id": "BUG-007"}
                }
            ]
        }

        records = detect_stack_queue_mismatch(queue_files, task_stack)
        assert len(records) == 0

    def test_in_progress_not_checked(self):
        """進行中タスクは対象外"""
        queue_files = {
            "p1.md": """### BUG-008: 進行中
- 状態: active
"""
        }
        task_stack = {
            "schema_version": "1.0",
            "stack": [
                {
                    "task_id": "BUG-008",
                    "status": "in_progress",
                    "context_snapshot": {"id": "BUG-008"}
                }
            ]
        }

        records = detect_stack_queue_mismatch(queue_files, task_stack)
        assert len(records) == 0


class TestDetectOrphanTasks:
    """P3: 孤児タスク検出テスト"""

    def test_detect_orphan(self):
        """孤児タスクを検出"""
        queue_files = {
            "p1.md": """### BUG-999: 古いタスク
- 状態: pending
"""
        }
        task_stack = {
            "schema_version": "1.0",
            "stack": []
        }

        records = detect_orphan_tasks(queue_files, task_stack)

        assert len(records) == 1
        assert records[0].pattern == "P3"
        assert records[0].task_id == "BUG-999"
        assert records[0].auto_repairable is False

    def test_no_orphan(self):
        """孤児タスクなし"""
        queue_files = {
            "p1.md": """### BUG-009: 登録済みタスク
- 状態: active
"""
        }
        task_stack = {
            "schema_version": "1.0",
            "stack": [
                {
                    "task_id": "BUG-009",
                    "status": "in_progress",
                    "context_snapshot": {"id": "BUG-009"}
                }
            ]
        }

        records = detect_orphan_tasks(queue_files, task_stack)
        assert len(records) == 0


class TestDetectGhostReferences:
    """P4: ゴースト参照検出テスト"""

    def test_detect_ghost(self):
        """ゴースト参照を検出"""
        queue_files = {
            "p1.md": """# P1 - タスク

---
"""
        }
        task_stack = {
            "schema_version": "1.0",
            "stack": [
                {
                    "task_id": "BUG-010",
                    "status": "in_progress",
                    "context_snapshot": {"id": "BUG-010"}
                }
            ]
        }

        records = detect_ghost_references(queue_files, task_stack)

        assert len(records) == 1
        assert records[0].pattern == "P4"
        assert records[0].auto_repairable is False

    def test_completed_not_ghost(self):
        """完了済みタスクはゴースト対象外"""
        queue_files = {
            "p1.md": "# P1\n---\n"
        }
        task_stack = {
            "schema_version": "1.0",
            "stack": [
                {
                    "task_id": "BUG-011",
                    "status": "completed",
                    "context_snapshot": {"id": "BUG-011"}
                }
            ]
        }

        records = detect_ghost_references(queue_files, task_stack)
        assert len(records) == 0


class TestFlagFunctions:
    """警告フラグ関数テスト"""

    def test_flag_orphan_tasks(self):
        """孤児タスク警告メッセージ生成"""
        records = [
            InconsistencyRecord(
                pattern="P3",
                task_id="LEGACY-001",
                source_file="p1.md",
                description="孤児タスク",
                auto_repairable=False
            )
        ]

        warnings = flag_orphan_tasks(records)

        assert len(warnings) == 2
        assert "[QUEUE_WARN] P3:" in warnings[0]
        assert "LEGACY-001" in warnings[0]

    def test_flag_ghost_references(self):
        """ゴースト参照警告メッセージ生成"""
        records = [
            InconsistencyRecord(
                pattern="P4",
                task_id="GHOST-001",
                source_file="task_stack.json",
                description="ゴースト参照",
                auto_repairable=False
            )
        ]

        warnings = flag_ghost_references(records)

        assert len(warnings) == 2
        assert "[QUEUE_WARN] P4:" in warnings[0]
        assert "GHOST-001" in warnings[0]


class TestCheckQueueConsistency:
    """check_queue_consistency() 統合テスト"""

    def test_returns_list(self):
        """戻り値がリストであること"""
        with patch('queue_consistency.load_queue_files', return_value={}):
            result = check_queue_consistency()
            assert isinstance(result, list)

    def test_no_queue_files_returns_empty(self):
        """キューファイルがない場合は空リスト"""
        with patch('queue_consistency.load_queue_files', return_value={}):
            result = check_queue_consistency()
            assert result == []

    def test_no_inconsistency_message(self):
        """不整合がない場合のメッセージ"""
        queue_files = {
            "p1.md": """### BUG-100: 進行中
- 状態: active
"""
        }
        task_stack = {
            "stack": [
                {"task_id": "BUG-100", "status": "in_progress", "context_snapshot": {"id": "BUG-100"}}
            ]
        }

        with patch('queue_consistency.load_queue_files', return_value=queue_files):
            with patch('queue_consistency.load_task_stack', return_value=task_stack):
                result = check_queue_consistency()

                assert any("不整合なし" in line for line in result)

    def test_error_handling_json_decode(self):
        """JSONDecodeError時のエラーハンドリング"""
        with patch('queue_consistency.load_queue_files', return_value={"p1.md": "test"}):
            with patch('queue_consistency.load_task_stack', side_effect=json.JSONDecodeError("test", "doc", 0)):
                result = check_queue_consistency()

                assert any("[QUEUE_CONSISTENCY:ERROR]" in line for line in result)
                assert any("JSONDecodeError" in line for line in result)


class TestInconsistencyRecord:
    """InconsistencyRecord データクラステスト"""

    def test_create_record(self):
        """レコード作成"""
        record = InconsistencyRecord(
            pattern="P1",
            task_id="BUG-001",
            source_file="p1.md",
            description="テスト",
            auto_repairable=True
        )

        assert record.pattern == "P1"
        assert record.task_id == "BUG-001"
        assert record.source_file == "p1.md"
        assert record.auto_repairable is True
        assert record.detected_at is not None

    def test_optional_fields(self):
        """オプションフィールド"""
        record = InconsistencyRecord(
            pattern="P1",
            task_id="BUG-001",
            source_file="p1.md",
            description="テスト",
            auto_repairable=True,
            section_content="### BUG-001: テスト\n"
        )

        assert record.section_content == "### BUG-001: テスト\n"
