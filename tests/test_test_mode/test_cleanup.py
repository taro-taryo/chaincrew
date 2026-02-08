#!/usr/bin/env python3
"""
TestMode cleanup tests

Tests for cleanup functionality:
- Sandbox directory removal
- State reset
- Idempotent cleanup
- Keep sandbox option for debugging
"""

import os
import sys
import shutil
import json
import pytest
from pathlib import Path

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from chaincrew.test_mode import TestMode


class TestCleanup:
    """Test mode cleanup tests"""

    def setup_method(self):
        """Reset TestMode state before each test"""
        TestMode._reset_state()
        # Clear any existing test directories from previous runs
        for p in Path("/tmp").glob("chaincrew-test-cleanup_*"):
            try:
                shutil.rmtree(p)
            except Exception:
                pass

    def teardown_method(self):
        """Ensure cleanup after each test"""
        if TestMode._sandbox_root and TestMode._sandbox_root.exists():
            try:
                shutil.rmtree(TestMode._sandbox_root)
            except Exception:
                pass
        TestMode._reset_state()

    def test_cleanup_removes_sandbox(self):
        """cleanup() removes the sandbox directory"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_test_001")

        sandbox_path = TestMode._sandbox_root
        assert sandbox_path.exists()

        result = TestMode.cleanup(keep_sandbox=False)

        assert result is True
        assert not sandbox_path.exists()

    def test_cleanup_resets_state(self):
        """cleanup() resets all internal state"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_test_002")

        TestMode.cleanup(keep_sandbox=False)

        assert TestMode._enabled is False
        assert TestMode._test_id is None
        assert TestMode._sandbox_root is None
        assert TestMode.STATUS_PATH is None
        assert TestMode.DATA_PATH is None
        assert TestMode.QUEUE_DIR is None
        assert TestMode.is_enabled() is False

    def test_cleanup_idempotent(self):
        """Multiple cleanup() calls are safe"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_test_003")

        result1 = TestMode.cleanup(keep_sandbox=False)
        result2 = TestMode.cleanup(keep_sandbox=False)
        result3 = TestMode.cleanup(keep_sandbox=False)

        assert result1 is True
        assert result2 is True  # Should still return True
        assert result3 is True

    def test_cleanup_with_keep_flag(self):
        """cleanup(keep_sandbox=True) keeps the directory"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_test_004")

        sandbox_path = TestMode._sandbox_root

        # Write a test file
        test_file = TestMode.STATUS_PATH / "keep_test.txt"
        test_file.write_text("should persist")

        TestMode.cleanup(keep_sandbox=True)

        # Sandbox should still exist
        assert sandbox_path.exists()
        assert test_file.exists()
        assert test_file.read_text() == "should persist"

        # State should be reset though
        assert TestMode.is_enabled() is False

        # Manual cleanup
        shutil.rmtree(sandbox_path)

    def test_cleanup_writes_test_log(self):
        """cleanup() writes test-run.json before deletion"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_test_005")

        # Add some operations
        TestMode.log_write("/test/path.txt", "content")
        TestMode.log_read("/test/read.txt")

        sandbox_path = TestMode._sandbox_root
        log_path = sandbox_path / "test-run.json"

        # Use keep_sandbox to verify log was written
        TestMode.cleanup(keep_sandbox=True)

        assert log_path.exists()

        log_data = json.loads(log_path.read_text())
        assert log_data["test_id"] == "cleanup_test_005"
        assert log_data["operations_count"] >= 2  # At least init + our logs

        # Manual cleanup
        shutil.rmtree(sandbox_path)

    def test_cleanup_without_initialize(self):
        """cleanup() without prior initialize() is safe"""
        TestMode.detect("[TEST] task")
        # Don't initialize

        result = TestMode.cleanup()

        assert result is True  # Should succeed (no-op)

    def test_cleanup_without_detect(self):
        """cleanup() without prior detect() is safe"""
        # Don't detect or initialize

        result = TestMode.cleanup()

        assert result is True  # Should succeed (no-op)

    def test_cleanup_removes_nested_files(self):
        """cleanup() removes all nested files and directories"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_test_006")

        sandbox_path = TestMode._sandbox_root

        # Create nested structure
        deep_dir = TestMode.STATUS_PATH / "level1" / "level2" / "level3"
        deep_dir.mkdir(parents=True)
        (deep_dir / "deep_file.txt").write_text("deep content")

        # Create multiple files
        (TestMode.DATA_PATH / "file1.json").write_text("{}")
        (TestMode.DATA_PATH / "file2.json").write_text("{}")
        (TestMode.QUEUE_DIR / "task1.md").write_text("# Task 1")

        result = TestMode.cleanup(keep_sandbox=False)

        assert result is True
        assert not sandbox_path.exists()

    def test_is_enabled_false_after_cleanup(self):
        """is_enabled() returns False after cleanup()"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_test_007")

        assert TestMode.is_enabled() is True

        TestMode.cleanup()

        assert TestMode.is_enabled() is False


class TestCleanupLogging:
    """Tests for cleanup logging functionality"""

    def setup_method(self):
        TestMode._reset_state()

    def teardown_method(self):
        if TestMode._sandbox_root and TestMode._sandbox_root.exists():
            try:
                shutil.rmtree(TestMode._sandbox_root)
            except Exception:
                pass
        TestMode._reset_state()

    def test_log_operation_recorded(self):
        """Operations are recorded in operations log"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_log_001")

        TestMode.log_write("/path/to/file.txt", "test content here")
        TestMode.log_read("/path/to/read.txt")
        TestMode.log_task_queued("TASK-001", "Test task description")

        report = TestMode.get_report()

        # Should have init + 3 operations
        assert report["operations_count"] >= 4

        # Find our operations
        ops = report["operations"]
        op_types = [op["operation"] for op in ops]

        assert "write_file" in op_types
        assert "read_file" in op_types
        assert "task_queued" in op_types

    def test_log_write_content_preview(self):
        """log_write() truncates long content"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_log_002")

        long_content = "x" * 500
        TestMode.log_write("/path/to/file.txt", long_content)

        report = TestMode.get_report()
        write_op = next(op for op in report["operations"] if op["operation"] == "write_file")

        # Preview should be truncated to 200 chars
        assert len(write_op["data"]["content_preview"]) == 200

    def test_get_report(self):
        """get_report() returns complete report"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_log_003")

        report = TestMode.get_report()

        assert report["test_id"] == "cleanup_log_003"
        assert report["enabled"] is True
        assert report["detect_method"] == "prefix_bracket"
        assert report["sandbox_root"] is not None
        assert "operations_count" in report
        assert "operations" in report


class TestCleanupEdgeCases:
    """Edge cases for cleanup"""

    def setup_method(self):
        TestMode._reset_state()

    def teardown_method(self):
        if TestMode._sandbox_root and TestMode._sandbox_root.exists():
            try:
                shutil.rmtree(TestMode._sandbox_root)
            except Exception:
                pass
        TestMode._reset_state()

    def test_cleanup_with_readonly_file(self):
        """cleanup() handles readonly files gracefully"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_edge_001")

        sandbox_path = TestMode._sandbox_root

        # Create a readonly file
        readonly_file = TestMode.STATUS_PATH / "readonly.txt"
        readonly_file.write_text("readonly content")
        readonly_file.chmod(0o444)

        result = TestMode.cleanup(keep_sandbox=False)

        # Should still succeed (shutil.rmtree handles readonly)
        assert result is True

    def test_cleanup_preserves_external_tmp(self):
        """cleanup() only removes its own sandbox"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("cleanup_edge_002")

        # Create an external temp file
        external_file = Path("/tmp/external_test_file_xyz.txt")
        external_file.write_text("external")

        try:
            TestMode.cleanup(keep_sandbox=False)

            # External file should still exist
            assert external_file.exists()
        finally:
            external_file.unlink()

    def test_reset_allows_redetection(self):
        """After cleanup, can detect and initialize again"""
        TestMode.detect("[TEST] first task")
        TestMode.initialize("cleanup_edge_003")
        TestMode.cleanup()

        # Should be able to start fresh
        result = TestMode.detect("[TEST] second task")
        assert result is True

        result = TestMode.initialize("cleanup_edge_004")
        assert result is True
        assert TestMode.is_enabled() is True
        assert TestMode.get_test_id() == "cleanup_edge_004"
