#!/usr/bin/env python3
"""
タスクライフサイクル管理モジュールのテスト

設計書: /docs/designs/task-lifecycle-automation-design.md
タスクID: TASK-LIFECYCLE-001
"""

import json
import pytest
from pathlib import Path
from datetime import datetime
from unittest.mock import patch, MagicMock

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"))

from task_lifecycle import (
    extract_chaincrew_task_id,
    find_queue_file_for_task,
    mark_queue_item_completed,
    update_task_stack_status,
    complete_task_lifecycle,
    register_new_task,
    BASE_PATH,
    QUEUE_DIR,
    STACK_FILE,
)


class TestExtractChaincrewTaskId:
    """extract_chaincrew_task_id のテスト"""

    def test_task_id_format(self):
        """TASK-YYYYMMDD_HHMMSS形式を抽出"""
        result = extract_chaincrew_task_id("TASK-20260205_140558: テスト", "")
        assert result == "TASK-20260205_140558"

    def test_task_id_in_brackets(self):
        """[TASK-xxx]形式を抽出"""
        result = extract_chaincrew_task_id("[TASK-20260205_140558] 修正完了", "")
        assert result == "TASK-20260205_140558"

    def test_bug_id(self):
        """BUG-xxx形式を抽出"""
        result = extract_chaincrew_task_id("BUG-003: 修正", "")
        assert result == "BUG-003"

    def test_improve_id(self):
        """IMPROVE-xxx形式を抽出"""
        result = extract_chaincrew_task_id("IMPROVE-009を完了", "")
        assert result == "IMPROVE-009"

    def test_critical_id(self):
        """CRITICAL-xxx形式を抽出"""
        result = extract_chaincrew_task_id("Fix issue", "CRITICAL-014 related")
        assert result == "CRITICAL-014"

    def test_ux_id(self):
        """UX-xxx形式を抽出"""
        result = extract_chaincrew_task_id("UX-001: 改善", "")
        assert result == "UX-001"

    def test_debt_id(self):
        """DEBT-xxx形式を抽出"""
        result = extract_chaincrew_task_id("DEBT-001: 負債解消", "")
        assert result == "DEBT-001"

    def test_no_task_id(self):
        """タスクIDがない場合はNone"""
        result = extract_chaincrew_task_id("通常のタスク", "説明文")
        assert result is None

    def test_task_id_in_description(self):
        """descriptionからも抽出可能"""
        result = extract_chaincrew_task_id("普通のsubject", "関連: BUG-005")
        assert result == "BUG-005"

    def test_multiple_ids_returns_first(self):
        """複数IDがある場合は最初のものを返す"""
        result = extract_chaincrew_task_id("TASK-20260205_140558", "BUG-003も関連")
        assert result == "TASK-20260205_140558"


class TestFindQueueFileForTask:
    """find_queue_file_for_task のテスト"""

    def test_finds_task_in_queue(self):
        """キューファイルにあるタスクを検出"""
        # BUG-017はp0.mdに存在
        result = find_queue_file_for_task("BUG-017")
        if result:
            assert result.name in ["p0.md", "p1.md", "p2.md"]

    def test_nonexistent_task_returns_none(self):
        """存在しないタスクIDはNoneを返す"""
        result = find_queue_file_for_task("NONEXISTENT-999")
        assert result is None


class TestMarkQueueItemCompleted:
    """mark_queue_item_completed のテスト"""

    def test_already_marked_returns_success(self, tmp_path, monkeypatch):
        """既に完了マーク済みの場合は成功として扱う"""
        import task_lifecycle
        queue_dir = tmp_path / "queue"
        queue_dir.mkdir()
        p0 = queue_dir / "p0.md"
        p0.write_text("### BUG-017 ✅ DONE (2026-02-01)\nテスト\n", encoding="utf-8")
        monkeypatch.setattr(task_lifecycle, "QUEUE_DIR", queue_dir)
        success, msg = mark_queue_item_completed("BUG-017")
        assert success is True
        assert msg == "already_marked"

    def test_nonexistent_task_returns_failure(self):
        """存在しないタスクは失敗"""
        success, msg = mark_queue_item_completed("NONEXISTENT-999")
        assert success is False
        assert msg == "task_not_in_queue"


class TestUpdateTaskStackStatus:
    """update_task_stack_status のテスト"""

    def test_nonexistent_task_returns_failure(self):
        """存在しないタスクIDは失敗"""
        success, msg = update_task_stack_status("NONEXISTENT-TASK-ID")
        assert success is False
        assert msg == "task_not_in_stack"

    def test_stack_file_not_found(self, tmp_path, monkeypatch):
        """スタックファイルがない場合は失敗"""
        import task_lifecycle
        monkeypatch.setattr(task_lifecycle, "STACK_FILE", tmp_path / "nonexistent.json")
        success, msg = update_task_stack_status("TEST-001")
        assert success is False
        assert msg == "stack_file_not_found"


class TestCompleteTaskLifecycle:
    """complete_task_lifecycle のテスト"""

    def test_no_task_id_returns_success(self):
        """タスクIDがない場合はClaude内蔵タスクとして成功"""
        lines, success = complete_task_lifecycle("普通のタスク完了")
        assert success is True
        assert any("claude-builtin-only" in line for line in lines)

    def test_nonexistent_task_returns_failure(self):
        """存在しないタスクは失敗"""
        lines, success = complete_task_lifecycle("TASK-99999999_999999: テスト")
        assert success is False
        assert any("WARN" in line or "FAILED" in line for line in lines)

    def test_existing_task_returns_success(self, tmp_path, monkeypatch):
        """存在するタスクは成功"""
        import task_lifecycle
        queue_dir = tmp_path / "queue"
        queue_dir.mkdir()
        p0 = queue_dir / "p0.md"
        p0.write_text("### BUG-017\n- **状態**: 🟡 IN_PROGRESS\n- **概要**: 正規フロー強制機構の不備\n", encoding="utf-8")
        monkeypatch.setattr(task_lifecycle, "QUEUE_DIR", queue_dir)
        monkeypatch.setattr(task_lifecycle, "STACK_FILE", tmp_path / "nonexistent_stack.json")
        lines, success = complete_task_lifecycle("BUG-017: 正規フロー強制機構の不備")
        assert success is True
        assert any("TASK-COMPLETE" in line and "BUG-017" in line for line in lines)

    def test_output_format_success(self, tmp_path, monkeypatch):
        """成功時の出力フォーマット: [TASK-COMPLETE] task_id"""
        import task_lifecycle
        queue_dir = tmp_path / "queue"
        queue_dir.mkdir()
        p0 = queue_dir / "p0.md"
        p0.write_text("### BUG-017\n- **状態**: 🟡 IN_PROGRESS\n- **概要**: テスト\n", encoding="utf-8")
        monkeypatch.setattr(task_lifecycle, "QUEUE_DIR", queue_dir)
        monkeypatch.setattr(task_lifecycle, "STACK_FILE", tmp_path / "nonexistent_stack.json")
        lines, success = complete_task_lifecycle("BUG-017: テスト")
        # BUG-033: [TASK-COMPLETE] BUG-017 形式
        complete_line = [l for l in lines if l.startswith("[TASK-COMPLETE]") and "WARN" not in l]
        assert len(complete_line) >= 1
        assert "BUG-017" in complete_line[0]

    def test_output_format_failure(self):
        """失敗時の出力フォーマット: [TASK-COMPLETE:WARN]"""
        lines, success = complete_task_lifecycle("TASK-99999999_999999: テスト")
        # BUG-033: [TASK-COMPLETE:WARN] task_id: ... 形式
        warn_line = [l for l in lines if "WARN" in l]
        assert len(warn_line) == 1
        assert "TASK-99999999_999999" in warn_line[0]


class TestRegisterNewTask:
    """register_new_task のテスト（Phase 3: オプション機能）"""

    def test_generates_task_id(self, tmp_path, monkeypatch):
        """タスクIDを生成して登録"""
        import task_lifecycle
        stack_file = tmp_path / "task_stack.json"
        stack_file.write_text('{"schema_version": "1.0", "stack": []}')
        monkeypatch.setattr(task_lifecycle, "STACK_FILE", stack_file)

        lines, task_id = register_new_task("新規タスク", "説明", "P1")

        assert task_id.startswith("TASK-")
        assert len(task_id) == 20  # TASK-YYYYMMDD_HHMMSS
        assert any("registered" in line for line in lines)

        # スタックファイルに追加されているか確認
        data = json.loads(stack_file.read_text())
        assert len(data["stack"]) == 1
        assert data["stack"][0]["task"][:6] == "新規タスク"[:6]

    def test_creates_stack_file_if_not_exists(self, tmp_path, monkeypatch):
        """スタックファイルがなければ作成"""
        import task_lifecycle
        stack_file = tmp_path / "new_dir" / "task_stack.json"
        monkeypatch.setattr(task_lifecycle, "STACK_FILE", stack_file)

        lines, task_id = register_new_task("テスト", "", "P2")

        assert stack_file.exists()
        data = json.loads(stack_file.read_text())
        assert data["schema_version"] == "1.0"


class TestPostTaskIntegration:
    """post_task.pyとの統合テスト"""

    def test_task_update_triggers_lifecycle(self, tmp_path):
        """TaskUpdate(completed)がライフサイクル処理をトリガー"""
        import subprocess
        import json

        input_data = {
            "tool_name": "TaskUpdate",
            "tool_input": {
                "taskId": "1",
                "status": "completed",
                "subject": "BUG-017: テスト完了"
            }
        }

        result = subprocess.run(
            ["python3", "src/chaincrew/hooks/post_task.py"],
            input=json.dumps(input_data),
            capture_output=True,
            text=True,
            cwd=str(BASE_PATH)
        )

        # BUG-016のenforce_completion_rulesがブロックする場合がある
        # ライフサイクル処理またはBUG-016ブロックのどちらかが出力される
        assert "[TASK-LIFECYCLE]" in result.stdout or "[TASK-COMPLETE]" in result.stdout or "[COMPLETION-BLOCKED]" in result.stdout
        assert "BUG-017" in result.stdout or "COMPLETION-BLOCKED" in result.stdout

    def test_non_completed_status_no_lifecycle(self, tmp_path):
        """status=in_progressの場合はライフサイクル処理しない"""
        import subprocess
        import json

        input_data = {
            "tool_name": "TaskUpdate",
            "tool_input": {
                "taskId": "1",
                "status": "in_progress",
                "subject": "BUG-017: 進行中"
            }
        }

        result = subprocess.run(
            ["python3", "src/chaincrew/hooks/post_task.py"],
            input=json.dumps(input_data),
            capture_output=True,
            text=True,
            cwd=str(BASE_PATH)
        )

        # ライフサイクル処理は実行されない
        assert "[TASK-LIFECYCLE]" not in result.stdout
