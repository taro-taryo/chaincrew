#!/usr/bin/env python3
"""
E2E Tests for Claude Code Hooks

These tests simulate the exact environment that Claude Code uses when invoking hooks:
- JSON input via stdin
- Exit code interpretation
- stdout capture
- Timeout enforcement

Run: pytest tests/e2e/test_hooks_e2e.py -v
"""

import json
import subprocess
import sys
import os
from pathlib import Path
from typing import Dict, Any, Optional, Tuple
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
HOOKS_DIR = PROJECT_ROOT / "scripts" / "hooks"
SETTINGS_FILE = PROJECT_ROOT / ".claude" / "settings.local.json"


class HookExecutor:
    """Execute hooks in production-equivalent environment."""

    def __init__(self, hook_script: str, timeout: int = 30):
        self.hook_script = HOOKS_DIR / hook_script
        self.timeout = timeout

    def execute(
        self,
        stdin_input: Optional[str] = None,
        env_overrides: Optional[Dict[str, str]] = None
    ) -> Tuple[int, str, str]:
        """
        Execute hook script with given input.

        Args:
            stdin_input: Input to pass via stdin (JSON string or plain text)
            env_overrides: Environment variables to override

        Returns:
            Tuple of (exit_code, stdout, stderr)
        """
        env = os.environ.copy()
        env["CHAINCREW_TEST_MODE"] = "1"
        if env_overrides:
            env.update(env_overrides)

        result = subprocess.run(
            [sys.executable, str(self.hook_script)],
            input=stdin_input,
            capture_output=True,
            text=True,
            timeout=self.timeout,
            cwd=str(PROJECT_ROOT),
            env=env
        )

        return result.returncode, result.stdout, result.stderr


def create_claude_code_input(prompt: str, **kwargs) -> str:
    """
    Create JSON input in Claude Code format.

    Claude Code passes hook input as JSON with these fields:
    - session_id: str
    - transcript_path: str
    - cwd: str
    - permission_mode: str
    - hook_event_name: str
    - prompt: str (for UserPromptSubmit)
    - tool_input: dict (for PostToolUse)
    """
    data = {
        "session_id": kwargs.get("session_id", "test-session-001"),
        "transcript_path": kwargs.get("transcript_path", "/tmp/test_transcript.jsonl"),
        "cwd": kwargs.get("cwd", str(PROJECT_ROOT)),
        "permission_mode": kwargs.get("permission_mode", "default"),
        "hook_event_name": kwargs.get("hook_event_name", "UserPromptSubmit"),
        "prompt": prompt
    }
    data.update(kwargs)
    return json.dumps(data)


def create_post_tool_use_input(tool_name: str, tool_input: Dict[str, Any]) -> str:
    """Create JSON input for PostToolUse hooks."""
    data = {
        "session_id": "test-session-001",
        "transcript_path": "/tmp/test_transcript.jsonl",
        "cwd": str(PROJECT_ROOT),
        "permission_mode": "default",
        "hook_event_name": "PostToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input
    }
    return json.dumps(data)


# =============================================================================
# E2E Test Cases: inject_context.py (UserPromptSubmit)
# =============================================================================

@pytest.mark.e2e
class TestInjectContextE2E:
    """E2E tests for inject_context.py hook."""

    @pytest.fixture
    def executor(self):
        return HookExecutor("inject_context.py", timeout=30)

    # -------------------------------------------------------------------------
    # CRITICAL-003: High granularity tasks should be blocked
    # -------------------------------------------------------------------------

    def test_complex_task_triggers_block(self, executor):
        """
        E2E: Complex multi-step task triggers soft block with /assign requirement.

        BUG-002 change: Hard block (exit 2) replaced with soft block (exit 0 + warning).
        This is the exact scenario that failed in CRITICAL-003.
        """
        complex_task = (
            "Create a new authentication system with OAuth2, JWT tokens, "
            "password reset, two-factor authentication, and session management."
        )

        stdin_input = create_claude_code_input(complex_task)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        # BUG-002: exit_code 0 (session continues) but with ASSIGN REQUIRED warning
        assert exit_code == 0, (
            f"Complex task should soft-block (exit 0), got {exit_code}\n"
            f"stdout: {stdout}\nstderr: {stderr}"
        )

        # Verify task handling message in stdout (BUG-007: soft block with /assign or directive)
        assert any(tag in stdout for tag in [
            "[TASK-BLOCKED]", "[TASK-REGISTERED]", "[COMPLY]",
            "[HIGH-COMPLEXITY]", "[DIRECTIVE]", "[FLOW:"
        ]), (
            f"Expected task handling tags in stdout:\n{stdout[:500]}"
        )

    def test_simple_task_not_blocked(self, executor):
        """E2E: Simple task passes through (exit code 0)."""
        simple_task = "Fix typo in README"

        stdin_input = create_claude_code_input(simple_task)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        # Exit code 0 = continue
        assert exit_code == 0, (
            f"Simple task should not be blocked, got exit code {exit_code}\n"
            f"stdout: {stdout}\nstderr: {stderr}"
        )

        assert "[BLOCKED]" not in stdout, (
            f"Simple task should not have blocking message:\n{stdout}"
        )

    # -------------------------------------------------------------------------
    # CRITICAL-004: System messages should NOT be blocked
    # -------------------------------------------------------------------------

    def test_task_notification_not_blocked(self, executor):
        """
        E2E: task-notification system message is not blocked.

        This is the exact scenario that failed in CRITICAL-004.
        """
        system_message = (
            "TASK-NOTIFICATION:\n"
            "The task has been completed. Please proceed to the next step.\n"
            "Create the configuration file and update settings.\n"
            "END-NOTIFICATION"
        )

        stdin_input = create_claude_code_input(system_message)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        # System messages should never be blocked
        assert exit_code == 0, (
            f"System message should not be blocked, got exit code {exit_code}\n"
            f"stdout: {stdout}\nstderr: {stderr}"
        )

    def test_system_reminder_not_blocked(self, executor):
        """E2E: system-reminder tag content is not blocked."""
        system_reminder = (
            "SYSTEM-REMINDER:\n"
            "Remember to create all required files.\n"
            "END-REMINDER"
        )

        stdin_input = create_claude_code_input(system_reminder)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        assert exit_code == 0, (
            f"System reminder should not be blocked, got exit code {exit_code}"
        )

    def test_xml_tags_not_blocked(self, executor):
        """E2E: XML-formatted system output is not blocked."""
        xml_output = (
            "<function-calls>\n"
            "<invoke name='Write'>\n"
            "<parameter name='file_path'>/path/to/file.py</parameter>\n"
            "</invoke>\n"
            "</function-calls>"
        )

        stdin_input = create_claude_code_input(xml_output)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        assert exit_code == 0, (
            f"XML system output should not be blocked, got exit code {exit_code}"
        )

    # -------------------------------------------------------------------------
    # Skip Mechanism Tests
    # -------------------------------------------------------------------------

    def test_skip_env_var_bypasses_block(self, executor):
        """E2E: SKIP_DECOMPOSE_BLOCK=1 bypasses blocking."""
        complex_task = (
            "Design and implement a complete e-commerce platform with "
            "product management, shopping cart, payment processing, and shipping."
        )

        stdin_input = create_claude_code_input(complex_task)
        exit_code, stdout, stderr = executor.execute(
            stdin_input,
            env_overrides={"SKIP_DECOMPOSE_BLOCK": "1"}
        )

        # With skip active, should not block
        assert exit_code == 0, (
            f"Skip env var should prevent blocking, got exit code {exit_code}"
        )

        # With skip active, should not block (SKIP_USED or HOOK-SUCCESS)
        assert "[SKIP_USED]" in stdout or "[HOOK-SUCCESS]" in stdout, (
            f"Expected skip usage or success message in stdout:\n{stdout[:500]}"
        )

    def test_skip_temp_file_bypasses_block(self, executor):
        """E2E: .skip_decompose temp file bypasses blocking."""
        skip_file = PROJECT_ROOT / ".skip_decompose"

        try:
            # Create skip file
            skip_file.touch()

            complex_task = (
                "Build a microservices architecture with API gateway, "
                "service discovery, load balancing, and circuit breakers."
            )

            stdin_input = create_claude_code_input(complex_task)
            exit_code, stdout, stderr = executor.execute(stdin_input)

            # With skip file, should not block
            assert exit_code == 0, (
                f"Skip file should prevent blocking, got exit code {exit_code}"
            )

        finally:
            # Cleanup
            if skip_file.exists():
                skip_file.unlink()

    # -------------------------------------------------------------------------
    # Normal Conversation Tests
    # -------------------------------------------------------------------------

    def test_simple_acknowledgment_passes(self, executor):
        """E2E: Simple acknowledgments are not blocked."""
        for response in ["OK", "Yes", "Understood", "Thanks"]:
            stdin_input = create_claude_code_input(response)
            exit_code, stdout, stderr = executor.execute(stdin_input)

            assert exit_code == 0, (
                f"'{response}' should not be blocked, got exit code {exit_code}"
            )

    def test_question_not_blocked(self, executor):
        """E2E: Questions are not blocked."""
        question = "What is the best approach for implementing this feature?"

        stdin_input = create_claude_code_input(question)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        assert exit_code == 0, (
            f"Question should not be blocked, got exit code {exit_code}"
        )

    def test_confirmation_request_not_blocked(self, executor):
        """E2E: Confirmation requests are not blocked."""
        confirmation = "Is this approach correct? Please verify the design."

        stdin_input = create_claude_code_input(confirmation)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        assert exit_code == 0, (
            f"Confirmation request should not be blocked, got exit code {exit_code}"
        )

    # -------------------------------------------------------------------------
    # Japanese Language Tests
    # -------------------------------------------------------------------------

    def test_japanese_complex_task_blocked(self, executor):
        """E2E: Complex Japanese task triggers blocking."""
        japanese_task = (
            "eコマースプラットフォームを設計して実装してください。"
            "プロジェクト管理、カート機能、決済システム、配送追跡を含めてください。"
        )

        stdin_input = create_claude_code_input(japanese_task)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        # BUG-002: Soft block with ASSIGN REQUIRED
        assert exit_code == 0, (
            f"Complex Japanese task should soft-block (exit 0), got exit code {exit_code}"
        )
        assert any(tag in stdout for tag in [
            "[TASK-BLOCKED]", "[TASK-REGISTERED]", "[COMPLY]",
            "[HIGH-COMPLEXITY]", "[DIRECTIVE]", "[FLOW:"
        ]), (
            f"Expected task handling tags:\n{stdout[:500]}"
        )

    def test_japanese_simple_task_not_blocked(self, executor):
        """E2E: Simple Japanese task is not blocked."""
        simple_task = "READMEのタイポを修正して"

        stdin_input = create_claude_code_input(simple_task)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        assert exit_code == 0, (
            f"Simple Japanese task should not be blocked, got exit code {exit_code}"
        )


# =============================================================================
# E2E Test Cases: session_start.py
# =============================================================================

@pytest.mark.e2e
@pytest.mark.slow
class TestSessionStartE2E:
    """E2E tests for session_start.py hook."""

    @pytest.fixture
    def executor(self):
        # session_start.py has many checks and subprocess calls, needs longer timeout
        return HookExecutor("session_start.py", timeout=90)

    def test_session_start_produces_output(self, executor):
        """E2E: Session start hook produces expected output."""
        exit_code, stdout, stderr = executor.execute()

        assert exit_code == 0, (
            f"Session start should succeed, got exit code {exit_code}\n"
            f"stderr: {stderr}"
        )

        # Should contain session start header or mission
        assert "SESSION" in stdout or "[MISSION]" in stdout or len(stdout) > 0, (
            f"Session start should produce output:\n{stdout}"
        )


# =============================================================================
# E2E Test Cases: post_edit.py (PostToolUse)
# =============================================================================

@pytest.mark.e2e
class TestPostEditE2E:
    """E2E tests for post_edit.py hook."""

    @pytest.fixture
    def executor(self):
        return HookExecutor("post_edit.py", timeout=30)

    def test_post_edit_with_valid_file(self, executor):
        """E2E: Post edit hook processes file path correctly."""
        # Use an existing file in the project
        stdin_input = create_post_tool_use_input(
            tool_name="Write",
            tool_input={
                "file_path": str(PROJECT_ROOT / "README.md")
            }
        )

        exit_code, stdout, stderr = executor.execute(stdin_input)

        # Should complete without error
        assert exit_code == 0, (
            f"Post edit should succeed, got exit code {exit_code}\n"
            f"stderr: {stderr}"
        )

    def test_post_edit_with_nonexistent_file(self, executor):
        """E2E: Post edit hook handles nonexistent file gracefully."""
        stdin_input = create_post_tool_use_input(
            tool_name="Write",
            tool_input={
                "file_path": "/nonexistent/path/file.py"
            }
        )

        exit_code, stdout, stderr = executor.execute(stdin_input)

        # Should complete without crashing (failsafe)
        assert exit_code == 0, (
            f"Post edit should handle missing file gracefully, got exit code {exit_code}"
        )


# =============================================================================
# E2E Test Cases: session_end.py (Stop)
# =============================================================================

@pytest.mark.e2e
class TestSessionEndE2E:
    """E2E tests for session_end.py hook."""

    @pytest.fixture
    def executor(self):
        return HookExecutor("session_end.py", timeout=30)

    def test_session_end_produces_output(self, executor):
        """E2E: Session end hook produces expected output."""
        exit_code, stdout, stderr = executor.execute()

        assert exit_code == 0, (
            f"Session end should succeed, got exit code {exit_code}\n"
            f"stderr: {stderr}"
        )

        # Should contain session end header or uncommitted check
        assert "SESSION" in stdout or "[UNCOMMITTED]" in stdout or "[OK]" in stdout, (
            f"Session end should produce relevant output:\n{stdout}"
        )


# =============================================================================
# Boundary and Edge Case Tests
# =============================================================================

@pytest.mark.e2e
class TestBoundaryConditionsE2E:
    """E2E tests for boundary conditions and edge cases."""

    @pytest.fixture
    def executor(self):
        return HookExecutor("inject_context.py", timeout=30)

    def test_granularity_3_boundary(self, executor):
        """E2E: Granularity 3 task (warning, not block)."""
        # Task that should score granularity 3 (medium complexity)
        # "Add a feature to export data and notify users" -> G=3, C=0.00
        medium_task = "Add a feature to export data and notify users"

        stdin_input = create_claude_code_input(medium_task)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        # Granularity 3 should warn but not block
        assert exit_code == 0, (
            f"Granularity 3 task should not be blocked, got exit code {exit_code}"
        )

    def test_granularity_4_boundary(self, executor):
        """E2E: Granularity 4 task (block threshold)."""
        # Task that should score granularity 4 (high complexity)
        complex_task = (
            "Design and implement user authentication with login, logout, "
            "password reset, and email verification"
        )

        stdin_input = create_claude_code_input(complex_task)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        # BUG-002: Granularity 4 should soft-block with ASSIGN REQUIRED
        assert exit_code == 0, (
            f"Granularity 4 task should soft-block (exit 0), got exit code {exit_code}\n"
            f"stdout: {stdout}"
        )
        assert any(tag in stdout for tag in [
            "[TASK-BLOCKED]", "[TASK-REGISTERED]", "[COMPLY]",
            "[HIGH-COMPLEXITY]", "[DIRECTIVE]", "[FLOW:"
        ]), (
            f"Expected task handling tags:\n{stdout[:500]}"
        )

    def test_empty_input(self, executor):
        """E2E: Empty input is handled gracefully."""
        stdin_input = create_claude_code_input("")
        exit_code, stdout, stderr = executor.execute(stdin_input)

        assert exit_code == 0, (
            f"Empty input should not crash hook, got exit code {exit_code}"
        )

    def test_very_long_input(self, executor):
        """E2E: Very long input is handled without timeout."""
        # Generate a very long task description
        long_task = "Please implement " + ", ".join([f"feature_{i}" for i in range(100)])

        stdin_input = create_claude_code_input(long_task)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        # Should complete within timeout (may be blocked, but shouldn't crash)
        assert exit_code in (0, 2), (
            f"Long input should not crash hook, got exit code {exit_code}"
        )

    def test_special_characters_in_input(self, executor):
        """E2E: Special characters are handled correctly."""
        special_task = 'Create file with "quotes" and \'apostrophes\' and $variables'

        stdin_input = create_claude_code_input(special_task)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        assert exit_code in (0, 2), (
            f"Special characters should not crash hook, got exit code {exit_code}"
        )

    def test_unicode_input(self, executor):
        """E2E: Unicode characters are handled correctly."""
        unicode_task = "Create emoji support for notifications: check, cross, warning"

        stdin_input = create_claude_code_input(unicode_task)
        exit_code, stdout, stderr = executor.execute(stdin_input)

        assert exit_code in (0, 2), (
            f"Unicode input should not crash hook, got exit code {exit_code}"
        )


# =============================================================================
# Timeout Tests
# =============================================================================

@pytest.mark.e2e
class TestTimeoutComplianceE2E:
    """E2E tests for timeout compliance."""

    def test_inject_context_within_timeout(self):
        """E2E: inject_context completes within configured timeout."""
        import time

        executor = HookExecutor("inject_context.py", timeout=10)
        complex_task = "Design a complete system architecture"

        stdin_input = create_claude_code_input(complex_task)

        start_time = time.time()
        try:
            exit_code, stdout, stderr = executor.execute(stdin_input)
            elapsed = time.time() - start_time

            # Should complete within 10 seconds
            assert elapsed < 10, (
                f"Hook took too long: {elapsed:.2f}s (limit: 10s)"
            )
        except subprocess.TimeoutExpired:
            pytest.fail("Hook exceeded timeout limit")

    @pytest.mark.slow
    def test_session_start_within_timeout(self):
        """E2E: session_start completes within configured timeout."""
        import time

        # session_start.py has many checks and subprocess calls
        executor = HookExecutor("session_start.py", timeout=90)

        start_time = time.time()
        try:
            exit_code, stdout, stderr = executor.execute()
            elapsed = time.time() - start_time

            # Should complete within 90 seconds (many checks and subprocess calls)
            assert elapsed < 90, (
                f"Hook took too long: {elapsed:.2f}s (limit: 90s)"
            )
        except subprocess.TimeoutExpired:
            pytest.fail("Hook exceeded timeout limit")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
