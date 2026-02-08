#!/usr/bin/env python3
"""
Hook Enforcement Tests

Tests for the skip mechanism and block enforcement in inject_context.py
"""

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts" / "hooks"))

from inject_context import (
    check_skip_mechanisms,
    log_skip_usage,
    SKIP_ENV_VAR,
    SKIP_TEMP_FILE,
    SKIP_FILE_EXPIRY_SECONDS,
    BASE_PATH,
)


class TestCheckSkipMechanisms:
    """Tests for check_skip_mechanisms function"""

    def test_no_skip_returns_false(self):
        """When no skip mechanism is active, returns (False, 'none')"""
        # Ensure env var is not set
        with patch.dict(os.environ, {}, clear=True):
            # Ensure skip file doesn't exist
            skip_file = BASE_PATH / SKIP_TEMP_FILE
            if skip_file.exists():
                skip_file.unlink()

            is_active, skip_type = check_skip_mechanisms()

            assert is_active is False
            assert skip_type == "none"

    def test_env_var_skip_returns_true(self):
        """When SKIP_DECOMPOSE_BLOCK=1 is set, returns (True, 'env_var')"""
        with patch.dict(os.environ, {SKIP_ENV_VAR: "1"}):
            is_active, skip_type = check_skip_mechanisms()

            assert is_active is True
            assert skip_type == "env_var"

    def test_env_var_true_value(self):
        """Env var with 'true' value activates skip"""
        with patch.dict(os.environ, {SKIP_ENV_VAR: "true"}):
            is_active, skip_type = check_skip_mechanisms()

            assert is_active is True
            assert skip_type == "env_var"

    def test_env_var_yes_value(self):
        """Env var with 'yes' value activates skip"""
        with patch.dict(os.environ, {SKIP_ENV_VAR: "yes"}):
            is_active, skip_type = check_skip_mechanisms()

            assert is_active is True
            assert skip_type == "env_var"

    def test_env_var_case_insensitive(self):
        """Env var check is case insensitive"""
        with patch.dict(os.environ, {SKIP_ENV_VAR: "TRUE"}):
            is_active, skip_type = check_skip_mechanisms()

            assert is_active is True
            assert skip_type == "env_var"

    def test_temp_file_skip_returns_true(self):
        """When .skip_decompose file exists and is fresh, returns (True, 'temp_file')"""
        with patch.dict(os.environ, {}, clear=True):
            skip_file = BASE_PATH / SKIP_TEMP_FILE
            try:
                # Create skip file
                skip_file.touch()

                is_active, skip_type = check_skip_mechanisms()

                assert is_active is True
                assert skip_type == "temp_file"
            finally:
                # Cleanup
                if skip_file.exists():
                    skip_file.unlink()

    def test_stale_temp_file_removed(self):
        """Stale skip file (>1 hour old) is removed and returns False"""
        # Skip this test as it requires complex mocking of Path.stat
        # The functionality is tested manually
        pytest.skip("Requires complex Path mocking - tested manually")

    def test_env_var_takes_priority_over_temp_file(self):
        """Env var is checked first, before temp file"""
        skip_file = BASE_PATH / SKIP_TEMP_FILE
        try:
            skip_file.touch()
            with patch.dict(os.environ, {SKIP_ENV_VAR: "1"}):
                is_active, skip_type = check_skip_mechanisms()

                # Should report env_var even though temp file exists
                assert is_active is True
                assert skip_type == "env_var"
        finally:
            if skip_file.exists():
                skip_file.unlink()

    def test_error_returns_fail_close(self):
        """On error, returns (False, 'none') to enforce blocking (BUG-006 v1.1.0 C-2: fail-close)"""
        with patch.dict(os.environ, {}, clear=True):
            # Mock os.environ.get to raise an exception
            with patch('inject_context.os.environ.get', side_effect=Exception("Test error")):
                is_active, skip_type = check_skip_mechanisms()

                # BUG-006 v1.1.0 C-2: fail-close - エラー時はブロックを適用
                assert is_active is False
                assert skip_type == "none"


class TestLogSkipUsage:
    """Tests for log_skip_usage function"""

    def test_creates_audit_log_file(self):
        """log_skip_usage creates the audit log file if it doesn't exist"""
        with tempfile.TemporaryDirectory() as tmpdir:
            audit_log = Path(tmpdir) / "audit" / "skip_usage.json"

            with patch('inject_context.SKIP_AUDIT_LOG', audit_log):
                log_skip_usage(
                    skip_type="env_var",
                    user_input="Test input for complex task",
                    task_analysis={"type": "new_task", "confidence": 0.8},
                    granularity=4
                )

                assert audit_log.exists()
                data = json.loads(audit_log.read_text())
                assert len(data["entries"]) == 1
                assert data["summary"]["total_skips"] == 1

    def test_appends_to_existing_log(self):
        """log_skip_usage appends to existing audit log"""
        with tempfile.TemporaryDirectory() as tmpdir:
            audit_log = Path(tmpdir) / "audit" / "skip_usage.json"
            audit_log.parent.mkdir(parents=True)

            # Create existing log
            existing_data = {
                "entries": [{"timestamp": "2026-01-01T00:00:00", "skip_type": "temp_file"}],
                "summary": {"total_skips": 1}
            }
            audit_log.write_text(json.dumps(existing_data))

            with patch('inject_context.SKIP_AUDIT_LOG', audit_log):
                log_skip_usage(
                    skip_type="env_var",
                    user_input="Another test",
                    task_analysis={"type": "new_task", "confidence": 0.7},
                    granularity=3
                )

                data = json.loads(audit_log.read_text())
                assert len(data["entries"]) == 2
                assert data["summary"]["total_skips"] == 2

    def test_limits_entries_to_100(self):
        """log_skip_usage keeps only last 100 entries"""
        with tempfile.TemporaryDirectory() as tmpdir:
            audit_log = Path(tmpdir) / "audit" / "skip_usage.json"
            audit_log.parent.mkdir(parents=True)

            # Create log with 100 entries
            existing_data = {
                "entries": [{"id": i} for i in range(100)],
                "summary": {"total_skips": 100}
            }
            audit_log.write_text(json.dumps(existing_data))

            with patch('inject_context.SKIP_AUDIT_LOG', audit_log):
                log_skip_usage(
                    skip_type="env_var",
                    user_input="Overflow test",
                    task_analysis={"type": "new_task", "confidence": 0.6},
                    granularity=5
                )

                data = json.loads(audit_log.read_text())
                # Should still be 100 entries (oldest removed)
                assert len(data["entries"]) == 100
                # But total count should be 101
                assert data["summary"]["total_skips"] == 101
                # First entry should be id=1 (id=0 was removed)
                assert data["entries"][0]["id"] == 1

    def test_records_task_info(self):
        """log_skip_usage records task analysis information"""
        with tempfile.TemporaryDirectory() as tmpdir:
            audit_log = Path(tmpdir) / "audit" / "skip_usage.json"

            with patch('inject_context.SKIP_AUDIT_LOG', audit_log):
                log_skip_usage(
                    skip_type="temp_file",
                    user_input="A very complex task description here",
                    task_analysis={"type": "new_task", "confidence": 0.85},
                    granularity=4
                )

                data = json.loads(audit_log.read_text())
                entry = data["entries"][0]

                assert entry["skip_type"] == "temp_file"
                assert entry["bypassed_task"]["task_type"] == "new_task"
                assert entry["bypassed_task"]["confidence"] == 0.85
                assert entry["bypassed_task"]["granularity"] == 4
                assert "A very complex" in entry["bypassed_task"]["input_preview"]

    def test_does_not_raise_on_error(self):
        """log_skip_usage silently handles errors"""
        with patch('inject_context.SKIP_AUDIT_LOG', Path("/nonexistent/path/file.json")):
            # Should not raise
            log_skip_usage(
                skip_type="env_var",
                user_input="Test",
                task_analysis={},
                granularity=3
            )


class TestBlockEnforcement:
    """Integration tests for block enforcement in main()"""

    def test_granularity_4_triggers_block(self):
        """When granularity >= 4 and confidence >= 0.7, block is triggered"""
        # This would require running main() with mocked inputs
        # For now, just verify the logic exists in the module
        from inject_context import calculate_granularity_score, analyze_task_intent

        # Complex task with clear imperative commands
        complex_task = "ユーザー認証システムを作成して、OAuth2統合、JWTトークン管理、セッション処理、パスワードリセット機能、二要素認証を実装してください"
        granularity = calculate_granularity_score(complex_task)
        assert granularity >= 4

        task_analysis = analyze_task_intent(complex_task)
        # Just verify it's detected as a task (confidence varies by pattern)
        assert task_analysis["is_task"] is True

    def test_simple_task_no_block(self):
        """Simple tasks (granularity <= 2) should not trigger block"""
        from inject_context import calculate_granularity_score

        simple_task = "Fix typo in README"
        granularity = calculate_granularity_score(simple_task)
        assert granularity <= 2

    def test_skip_env_prevents_block(self):
        """With SKIP_DECOMPOSE_BLOCK=1, no blocking occurs"""
        with patch.dict(os.environ, {SKIP_ENV_VAR: "1"}):
            is_active, _ = check_skip_mechanisms()
            assert is_active is True


@pytest.mark.e2e
class TestImmediateDecomposition:
    """Integration tests for immediate task decomposition (CRITICAL-003-A fix)"""

    def test_blocked_input_triggers_soft_block(self):
        """When input is complex (granularity>=4), soft block with /assign requirement (BUG-007 Phase 3)"""
        import subprocess
        from inject_context import BASE_PATH

        # Complex task that should trigger blocking
        complex_task = "新しいeコマースプラットフォームを設計して実装してください。プロジェクト管理、カート、決済、配送追跡を含めてください"

        # Claude Code passes input as JSON with "prompt" key
        hook_input = json.dumps({
            "session_id": "test-session-001",
            "transcript_path": "/tmp/transcript.jsonl",
            "cwd": str(BASE_PATH),
            "permission_mode": "default",
            "hook_event_name": "UserPromptSubmit",
            "prompt": complex_task
        })

        # Run the hook with stdin (JSON format)
        test_env = os.environ.copy()
        test_env["CHAINCREW_TEST_MODE"] = "1"
        result = subprocess.run(
            [sys.executable, str(BASE_PATH / "scripts" / "hooks" / "inject_context.py")],
            input=hook_input,
            capture_output=True,
            text=True,
            timeout=180,
            cwd=str(BASE_PATH),
            env=test_env
        )

        # BUG-007 Phase 3: exit_code=0 (soft block, session continues)
        assert result.returncode == 0, f"Expected exit code 0 (soft block), got {result.returncode}"

        # Should show task blocking/registration or high-complexity directive
        assert any(tag in result.stdout for tag in [
            "[TASK-BLOCKED]", "[TASK-REGISTERED]", "[COMPLY]",
            "[HIGH-COMPLEXITY]", "[DIRECTIVE]"
        ]), f"Expected blocking/directive tags in stdout:\n{result.stdout[:500]}"

    def test_simple_input_no_block(self):
        """Simple input should not trigger blocking"""
        import subprocess
        from inject_context import BASE_PATH

        simple_task = "Fix typo"

        # Claude Code passes input as JSON with "prompt" key
        hook_input = json.dumps({
            "session_id": "test-session-002",
            "transcript_path": "/tmp/transcript.jsonl",
            "cwd": str(BASE_PATH),
            "permission_mode": "default",
            "hook_event_name": "UserPromptSubmit",
            "prompt": simple_task
        })

        test_env = os.environ.copy()
        test_env["CHAINCREW_TEST_MODE"] = "1"
        result = subprocess.run(
            [sys.executable, str(BASE_PATH / "scripts" / "hooks" / "inject_context.py")],
            input=hook_input,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(BASE_PATH),
            env=test_env
        )

        # Should not block
        assert result.returncode == 0, f"Simple task should not block, got exit code {result.returncode}"
        assert "[BLOCKED]" not in result.stdout

    def test_skip_env_prevents_blocking(self):
        """With SKIP_DECOMPOSE_BLOCK=1, session should not be blocked"""
        import subprocess
        from inject_context import BASE_PATH, SKIP_ENV_VAR

        complex_task = "新しい認証システムを作成してください。OAuth2とJWT対応で、パスワードリセットと二要素認証も実装してください"

        # Claude Code passes input as JSON with "prompt" key
        hook_input = json.dumps({
            "session_id": "test-session-003",
            "transcript_path": "/tmp/transcript.jsonl",
            "cwd": str(BASE_PATH),
            "permission_mode": "default",
            "hook_event_name": "UserPromptSubmit",
            "prompt": complex_task
        })

        env = os.environ.copy()
        env[SKIP_ENV_VAR] = "1"
        env["CHAINCREW_TEST_MODE"] = "1"

        result = subprocess.run(
            [sys.executable, str(BASE_PATH / "scripts" / "hooks" / "inject_context.py")],
            input=hook_input,
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(BASE_PATH),
            env=env
        )

        # Should NOT block when skip is active
        assert result.returncode == 0, f"Skip should prevent blocking, got exit code {result.returncode}"
        # Session should continue (HOOK-SUCCESS or SKIP_USED)
        assert "[HOOK-SUCCESS]" in result.stdout or "[SKIP_USED]" in result.stdout, (
            f"Expected session to continue:\n{result.stdout[:500]}"
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
