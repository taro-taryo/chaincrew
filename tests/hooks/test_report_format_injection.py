#!/usr/bin/env python3
"""
Report Format Injection Hook Tests

TaskUpdate完了時のレポート形式リマインダー注入機能をテスト

設計: /docs/designs/subagent-config-interface-design.md
タスクID: REPORT-FORMAT-INJECTION
"""

import json
import subprocess
import sys
from pathlib import Path

BASE_PATH = Path(__file__).resolve().parent.parent.parent
POST_TASK_SCRIPT = BASE_PATH / "scripts" / "hooks" / "post_task.py"


def run_hook(tool_name: str, tool_input: dict, tool_result: dict = None) -> tuple[str, int]:
    """
    post_task.pyを実行して結果を取得

    Args:
        tool_name: ツール名 ("Task" または "TaskUpdate")
        tool_input: ツール入力
        tool_result: ツール結果（Taskの場合は必須）

    Returns:
        (stdout, exit_code)
    """
    input_data = {
        "session_id": "test-session-001",
        "tool_name": tool_name,
        "tool_input": tool_input
    }

    if tool_result is not None:
        input_data["tool_result"] = tool_result

    result = subprocess.run(
        [sys.executable, str(POST_TASK_SCRIPT)],
        input=json.dumps(input_data),
        capture_output=True,
        text=True,
        cwd=str(BASE_PATH)
    )

    return result.stdout.strip(), result.returncode


def test_taskupdate_completed_triggers_completion_guard():
    """TaskUpdate with status=completed triggers BUG-016 completion guard for unknown tasks"""
    stdout, exit_code = run_hook(
        tool_name="TaskUpdate",
        tool_input={
            "taskId": "task-123",
            "status": "completed"
        }
    )

    assert exit_code == 0, f"Expected exit 0, got {exit_code}"
    # BUG-016: Unknown task state triggers completion guard (blocks before reminder)
    assert "[COMPLETION-BLOCKED]" in stdout, f"Expected [COMPLETION-BLOCKED], got: {stdout}"
    assert "[COMPLY]" in stdout, f"Expected [COMPLY] directive, got: {stdout}"

    print("  [PASS] test_taskupdate_completed_triggers_completion_guard")


def test_taskupdate_in_progress_no_reminder():
    """TaskUpdate with status=in_progress does NOT inject reminder"""
    stdout, exit_code = run_hook(
        tool_name="TaskUpdate",
        tool_input={
            "taskId": "task-124",
            "status": "in_progress"
        }
    )

    assert exit_code == 0, f"Expected exit 0, got {exit_code}"
    assert "[REPORT REMINDER]" not in stdout, f"Unexpected reminder in: {stdout}"
    print("  [PASS] test_taskupdate_in_progress_no_reminder")


def test_taskupdate_pending_no_reminder():
    """TaskUpdate with status=pending does NOT inject reminder"""
    stdout, exit_code = run_hook(
        tool_name="TaskUpdate",
        tool_input={
            "taskId": "task-125",
            "status": "pending"
        }
    )

    assert exit_code == 0, f"Expected exit 0, got {exit_code}"
    assert "[REPORT REMINDER]" not in stdout, f"Unexpected reminder in: {stdout}"
    print("  [PASS] test_taskupdate_pending_no_reminder")


def test_taskupdate_deleted_no_reminder():
    """TaskUpdate with status=deleted does NOT inject reminder"""
    stdout, exit_code = run_hook(
        tool_name="TaskUpdate",
        tool_input={
            "taskId": "task-126",
            "status": "deleted"
        }
    )

    assert exit_code == 0, f"Expected exit 0, got {exit_code}"
    assert "[REPORT REMINDER]" not in stdout, f"Unexpected reminder in: {stdout}"
    print("  [PASS] test_taskupdate_deleted_no_reminder")


def test_task_tool_not_affected():
    """Task tool processing is not affected by TaskUpdate handling"""
    stdout, exit_code = run_hook(
        tool_name="Task",
        tool_input={
            "prompt": "You are a test agent"
        },
        tool_result={
            "output": "Task output"
        }
    )

    # Should process as Task, not inject TaskUpdate reminder
    assert "[REPORT REMINDER]" not in stdout, f"Task tool should not trigger reminder: {stdout}"
    # Exit code may vary based on rules, but should not be blocking
    print(f"  [PASS] test_task_tool_not_affected (exit code: {exit_code})")


def test_taskupdate_with_additional_fields():
    """TaskUpdate with additional fields still detects completion and triggers guard"""
    stdout, exit_code = run_hook(
        tool_name="TaskUpdate",
        tool_input={
            "taskId": "task-127",
            "status": "completed",
            "subject": "Important task",
            "description": "Task description",
            "owner": "agent-001",
            "metadata": {"key": "value"}
        }
    )

    assert exit_code == 0, f"Expected exit 0, got {exit_code}"
    # BUG-016: Unknown task state triggers completion guard
    assert "[COMPLETION-BLOCKED]" in stdout, f"Expected completion guard with additional fields: {stdout}"
    print("  [PASS] test_taskupdate_with_additional_fields")


def test_taskupdate_missing_status_no_reminder():
    """TaskUpdate without status field does NOT inject reminder"""
    stdout, exit_code = run_hook(
        tool_name="TaskUpdate",
        tool_input={
            "taskId": "task-128"
            # No status field
        }
    )

    assert exit_code == 0, f"Expected exit 0, got {exit_code}"
    assert "[REPORT REMINDER]" not in stdout, f"No reminder without status field: {stdout}"
    print("  [PASS] test_taskupdate_missing_status_no_reminder")


if __name__ == "__main__":
    print("\n=== Report Format Injection Tests ===\n")
    
    test_taskupdate_completed_triggers_completion_guard()
    test_taskupdate_in_progress_no_reminder()
    test_taskupdate_pending_no_reminder()
    test_taskupdate_deleted_no_reminder()
    test_task_tool_not_affected()
    test_taskupdate_with_additional_fields()
    test_taskupdate_missing_status_no_reminder()

    print("\n=== All tests passed! ===\n")
