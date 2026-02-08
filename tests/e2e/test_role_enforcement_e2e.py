#!/usr/bin/env python3
"""
E2E Tests for Role Enforcement System (CRITICAL-013)

Tests the complete role enforcement flow including:
1. System Monitor attempting to edit src/ -> Block
2. Bypass mechanism -> Allow with logging
3. Normal role -> Allow
4. Audit log recording

Run: pytest tests/e2e/test_role_enforcement_e2e.py -v
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
HOOKS_DIR = PROJECT_ROOT / "src" / "chaincrew" / "hooks"
DATA_SESSION_DIR = PROJECT_ROOT / "data" / "session"
LOGS_ENFORCEMENT_DIR = PROJECT_ROOT / "logs" / "enforcement"
VIOLATIONS_FILE = LOGS_ENFORCEMENT_DIR / "violations.json"
CURRENT_AGENT_FILE = DATA_SESSION_DIR / "current_agent.json"

# Bypass environment variable name
BYPASS_ENV_VAR = "CHAINCREW_BYPASS_ENFORCEMENT"


class EnforcementTestHelper:
    """Helper class for role enforcement E2E tests."""

    def __init__(self, temp_dir: Path):
        self.temp_dir = temp_dir
        self.original_agent_file: Optional[str] = None
        self.original_violations: Optional[str] = None

    def setup(self):
        """Backup original state."""
        # Backup current_agent.json if exists
        if CURRENT_AGENT_FILE.exists():
            self.original_agent_file = CURRENT_AGENT_FILE.read_text(encoding='utf-8')

        # Backup violations.json if exists
        if VIOLATIONS_FILE.exists():
            self.original_violations = VIOLATIONS_FILE.read_text(encoding='utf-8')

    def teardown(self):
        """Restore original state."""
        # Restore current_agent.json
        if self.original_agent_file is not None:
            CURRENT_AGENT_FILE.parent.mkdir(parents=True, exist_ok=True)
            CURRENT_AGENT_FILE.write_text(self.original_agent_file, encoding='utf-8')
        elif CURRENT_AGENT_FILE.exists():
            CURRENT_AGENT_FILE.unlink()

        # Restore violations.json
        if self.original_violations is not None:
            VIOLATIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
            VIOLATIONS_FILE.write_text(self.original_violations, encoding='utf-8')

        # Clear bypass env var
        if BYPASS_ENV_VAR in os.environ:
            del os.environ[BYPASS_ENV_VAR]

    def set_agent_role(self, role: str, session_id: str = "e2e-test-session"):
        """Set the current agent role."""
        CURRENT_AGENT_FILE.parent.mkdir(parents=True, exist_ok=True)
        CURRENT_AGENT_FILE.write_text(json.dumps({
            "agent_role": role,
            "session_id": session_id
        }), encoding='utf-8')

    def clear_agent_role(self):
        """Clear the current agent role."""
        if CURRENT_AGENT_FILE.exists():
            CURRENT_AGENT_FILE.unlink()

    def clear_violations(self):
        """Clear the violations log."""
        VIOLATIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
        VIOLATIONS_FILE.write_text(json.dumps({
            "entries": [],
            "summary": {"total_violations": 0, "total_bypasses": 0}
        }), encoding='utf-8')

    def get_violations(self) -> List[Dict[str, Any]]:
        """Get current violations from log."""
        if not VIOLATIONS_FILE.exists():
            return []
        content = VIOLATIONS_FILE.read_text(encoding='utf-8')
        if not content.strip():
            return []
        data = json.loads(content)
        if isinstance(data, list):
            return data
        elif isinstance(data, dict) and "entries" in data:
            return data["entries"]
        return []

    def execute_enforcement(
        self,
        file_path: str,
        env_overrides: Optional[Dict[str, str]] = None
    ) -> Tuple[bool, List[str]]:
        """
        Execute the enforcement check directly.

        Args:
            file_path: Path to check
            env_overrides: Environment variables to set

        Returns:
            Tuple of (allowed, messages)
        """
        # Set environment variables
        original_env = {}
        if env_overrides:
            for key, value in env_overrides.items():
                original_env[key] = os.environ.get(key)
                os.environ[key] = value

        try:
            # Import and execute enforcement
            sys.path.insert(0, str(HOOKS_DIR))
            from monitor_enforcement import enforce_role_restriction
            return enforce_role_restriction(file_path)
        finally:
            # Restore environment
            for key, original_value in original_env.items():
                if original_value is None:
                    if key in os.environ:
                        del os.environ[key]
                else:
                    os.environ[key] = original_value


@pytest.fixture
def helper(temp_dir):
    """Create test helper with setup/teardown."""
    h = EnforcementTestHelper(temp_dir)
    h.setup()
    yield h
    h.teardown()


# =============================================================================
# E2E Test Scenario 1: System Monitor Blocked from src/
# =============================================================================

@pytest.mark.e2e
class TestSystemMonitorBlocked:
    """E2E: System Monitor attempting to edit src/ should be blocked."""

    def test_system_monitor_blocked_on_src_file(self, helper, temp_dir):
        """
        Scenario 1: System Monitor edits src/chaincrew/hooks/inject_context.py
        Expected: Operation is blocked (allowed=False)
        """
        # Setup: Set agent role to system-monitor
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        # Action: Attempt to edit a file in src/
        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "hooks" / "inject_context.py")
        allowed, messages = helper.execute_enforcement(src_file)

        # Verify: Operation should be blocked
        assert allowed is False, "System monitor should be blocked from editing src/"
        assert any("[ROLE-VIOLATION-BLOCK]" in msg for msg in messages), (
            f"Block message should be present. Got: {messages}"
        )

    def test_system_monitor_blocked_on_scripts_file(self, helper, temp_dir):
        """
        Scenario 1b: System Monitor edits scripts/hooks/post_edit.py
        Expected: Operation is blocked
        """
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        scripts_file = str(PROJECT_ROOT / "scripts" / "hooks" / "post_edit.py")
        allowed, messages = helper.execute_enforcement(scripts_file)

        assert allowed is False, "System monitor should be blocked from editing scripts/"

    def test_pmo_director_blocked_on_src(self, helper, temp_dir):
        """
        Scenario 1c: PMO Director edits src/
        Expected: Operation is blocked
        """
        helper.set_agent_role("pmo-director")
        helper.clear_violations()

        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "module.py")
        allowed, messages = helper.execute_enforcement(src_file)

        assert allowed is False, "PMO Director should be blocked from editing src/"


# =============================================================================
# E2E Test Scenario 2: Bypass Mechanism
# =============================================================================

@pytest.mark.e2e
class TestBypassMechanism:
    """E2E: Bypass mechanism should allow blocked operations with logging."""

    def test_bypass_allows_restricted_operation(self, helper, temp_dir):
        """
        Scenario 2: Bypass enabled, System Monitor edits src/
        Expected: Operation is allowed with bypass message
        """
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "hooks" / "inject_context.py")

        # Enable bypass
        allowed, messages = helper.execute_enforcement(
            src_file,
            env_overrides={BYPASS_ENV_VAR: "1"}
        )

        # Verify: Operation should be allowed
        assert allowed is True, "Bypass should allow the operation"
        assert any("[ROLE-VIOLATION-BYPASS]" in msg for msg in messages), (
            f"Bypass message should be present. Got: {messages}"
        )

    def test_bypass_with_true_value(self, helper, temp_dir):
        """
        Scenario 2b: Bypass with 'true' value
        """
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "module.py")

        allowed, messages = helper.execute_enforcement(
            src_file,
            env_overrides={BYPASS_ENV_VAR: "true"}
        )

        assert allowed is True, "Bypass with 'true' should allow the operation"

    def test_bypass_logs_violation(self, helper, temp_dir):
        """
        Scenario 2c: Bypass usage is logged
        """
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "module.py")

        allowed, messages = helper.execute_enforcement(
            src_file,
            env_overrides={BYPASS_ENV_VAR: "1"}
        )

        # Check that bypass was logged
        violations = helper.get_violations()
        assert len(violations) > 0, "Bypass should be logged"

        bypass_entries = [v for v in violations if v.get("bypass_used") is True]
        assert len(bypass_entries) > 0, "Bypass entry should have bypass_used=true"


# =============================================================================
# E2E Test Scenario 3: Normal Role Allowed
# =============================================================================

@pytest.mark.e2e
class TestNormalRoleAllowed:
    """E2E: Normal roles (developer, etc.) should be allowed."""

    def test_developer_role_allowed_on_src(self, helper, temp_dir):
        """
        Scenario 3: Developer role edits src/
        Expected: Operation is allowed
        """
        helper.set_agent_role("developer")
        helper.clear_violations()

        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "hooks" / "inject_context.py")
        allowed, messages = helper.execute_enforcement(src_file)

        assert allowed is True, "Developer should be allowed to edit src/"
        assert len(messages) == 0, "No messages expected for allowed operations"

    def test_unknown_role_allowed(self, helper, temp_dir):
        """
        Scenario 3b: Unknown role edits src/
        Expected: Operation is allowed (fail-open)
        """
        helper.set_agent_role("some-unknown-role")
        helper.clear_violations()

        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "module.py")
        allowed, messages = helper.execute_enforcement(src_file)

        assert allowed is True, "Unknown role should be allowed (fail-open)"

    def test_no_role_set_allowed(self, helper, temp_dir):
        """
        Scenario 3c: No role set
        Expected: Operation is allowed (fail-open)
        """
        helper.clear_agent_role()
        helper.clear_violations()

        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "module.py")
        allowed, messages = helper.execute_enforcement(src_file)

        assert allowed is True, "No role should be allowed (fail-open)"

    def test_system_monitor_allowed_on_status(self, helper, temp_dir):
        """
        Scenario 3d: System Monitor edits allowed path (status/)
        Expected: Operation is allowed
        """
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        status_file = str(PROJECT_ROOT / "status" / "current.md")
        allowed, messages = helper.execute_enforcement(status_file)

        assert allowed is True, "System Monitor should be allowed to edit status/"

    def test_system_monitor_allowed_on_docs(self, helper, temp_dir):
        """
        Scenario 3e: System Monitor edits allowed path (docs/)
        """
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        docs_file = str(PROJECT_ROOT / "docs" / "readme.md")
        allowed, messages = helper.execute_enforcement(docs_file)

        assert allowed is True, "System Monitor should be allowed to edit docs/"


# =============================================================================
# E2E Test Scenario 4: Audit Log Recording
# =============================================================================

@pytest.mark.e2e
class TestAuditLogRecording:
    """E2E: Violations should be recorded in audit log."""

    def test_blocked_operation_logged(self, helper, temp_dir):
        """
        Scenario 4: Blocked operation is logged
        """
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "module.py")
        allowed, messages = helper.execute_enforcement(src_file)

        # Verify log entry
        violations = helper.get_violations()
        assert len(violations) >= 1, "Violation should be logged"

        latest = violations[-1]
        assert latest["agent_role"] == "system-monitor"
        assert "src/" in latest["file_path"] or "module.py" in latest["file_path"]
        assert latest["action"] == "blocked"
        assert latest["bypass_used"] is False

    def test_multiple_violations_logged(self, helper, temp_dir):
        """
        Scenario 4b: Multiple violations are logged
        """
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        # Trigger multiple violations
        files = [
            str(PROJECT_ROOT / "src" / "file1.py"),
            str(PROJECT_ROOT / "src" / "file2.py"),
            str(PROJECT_ROOT / "scripts" / "file3.py"),
        ]

        for f in files:
            helper.execute_enforcement(f)

        violations = helper.get_violations()
        assert len(violations) >= 3, f"Expected at least 3 violations, got {len(violations)}"

    def test_log_contains_required_fields(self, helper, temp_dir):
        """
        Scenario 4c: Log entries contain all required fields
        """
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "module.py")
        helper.execute_enforcement(src_file)

        violations = helper.get_violations()
        assert len(violations) >= 1

        entry = violations[-1]
        required_fields = ["timestamp", "agent_role", "file_path", "action", "bypass_used", "session_id"]

        for field in required_fields:
            assert field in entry, f"Log entry missing required field: {field}"


# =============================================================================
# E2E Integration Tests
# =============================================================================

@pytest.mark.e2e
class TestEndToEndFlow:
    """Complete E2E flow tests."""

    def test_complete_block_flow(self, helper, temp_dir):
        """
        Complete flow: Setup -> Block -> Log -> Verify
        """
        # Setup
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        # Action: Attempt forbidden edit
        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "hooks" / "inject_context.py")
        allowed, messages = helper.execute_enforcement(src_file)

        # Verify: Blocked
        assert allowed is False

        # Verify: Message includes solution
        assert any("/assign" in msg for msg in messages), (
            "Block message should suggest /assign command"
        )

        # Verify: Logged
        violations = helper.get_violations()
        assert len(violations) >= 1
        assert violations[-1]["action"] == "blocked"

    def test_complete_bypass_flow(self, helper, temp_dir):
        """
        Complete flow: Setup -> Bypass -> Allow -> Log
        """
        # Setup
        helper.set_agent_role("system-monitor")
        helper.clear_violations()

        # Action: Attempt forbidden edit with bypass
        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "module.py")
        allowed, messages = helper.execute_enforcement(
            src_file,
            env_overrides={BYPASS_ENV_VAR: "1"}
        )

        # Verify: Allowed
        assert allowed is True

        # Verify: Bypass logged
        violations = helper.get_violations()
        assert len(violations) >= 1
        assert violations[-1]["bypass_used"] is True

    def test_graceful_degradation_corrupted_agent_file(self, helper, temp_dir):
        """
        Graceful degradation: Corrupted agent file -> Allow
        """
        # Write invalid JSON
        CURRENT_AGENT_FILE.parent.mkdir(parents=True, exist_ok=True)
        CURRENT_AGENT_FILE.write_text("not valid json {{{", encoding='utf-8')

        src_file = str(PROJECT_ROOT / "src" / "chaincrew" / "module.py")
        allowed, messages = helper.execute_enforcement(src_file)

        # Should allow due to graceful degradation
        assert allowed is True


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
