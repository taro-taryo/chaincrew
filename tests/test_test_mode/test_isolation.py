#!/usr/bin/env python3
"""
TestMode isolation tests

Tests for sandbox directory creation and path isolation:
- Sandbox directory creation in /tmp
- Path references point to sandbox
- Production paths are not modified
"""

import os
import sys
import shutil
import pytest
from pathlib import Path

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from chaincrew.test_mode import TestMode


class TestIsolation:
    """Test mode isolation tests"""

    def setup_method(self):
        """Reset TestMode state before each test"""
        TestMode._reset_state()
        # Clear any existing test directories from previous runs
        for p in Path("/tmp").glob("chaincrew-test-test_*"):
            try:
                shutil.rmtree(p)
            except Exception:
                pass

    def teardown_method(self):
        """Cleanup after each test"""
        if TestMode.is_enabled():
            TestMode.cleanup(keep_sandbox=False)
        TestMode._reset_state()

    def test_sandbox_creation(self):
        """Sandbox directory is created on initialize"""
        TestMode.detect("[TEST] task")
        result = TestMode.initialize("test_sandbox_001")

        assert result is True
        assert TestMode._sandbox_root is not None
        assert TestMode._sandbox_root.exists()
        assert TestMode._sandbox_root.name == "chaincrew-test-test_sandbox_001"
        assert str(TestMode._sandbox_root).startswith("/tmp/")

    def test_sandbox_creation_auto_id(self):
        """Sandbox is created with auto-generated ID"""
        TestMode.detect("[TEST] task")
        result = TestMode.initialize()

        assert result is True
        assert TestMode._sandbox_root is not None
        assert TestMode._sandbox_root.exists()
        assert "chaincrew-test-" in str(TestMode._sandbox_root)

    def test_path_isolation_status(self):
        """STATUS_PATH points to sandbox"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("test_path_002")

        assert TestMode.STATUS_PATH is not None
        assert "/tmp/chaincrew-test-" in str(TestMode.STATUS_PATH)
        assert TestMode.STATUS_PATH.name == "status"
        assert TestMode.STATUS_PATH.exists()

    def test_path_isolation_data(self):
        """DATA_PATH points to sandbox"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("test_path_003")

        assert TestMode.DATA_PATH is not None
        assert "/tmp/chaincrew-test-" in str(TestMode.DATA_PATH)
        assert TestMode.DATA_PATH.name == "data"
        assert TestMode.DATA_PATH.exists()

    def test_path_isolation_queue(self):
        """QUEUE_DIR points to sandbox/status/queue"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("test_path_004")

        assert TestMode.QUEUE_DIR is not None
        assert "/tmp/chaincrew-test-" in str(TestMode.QUEUE_DIR)
        assert TestMode.QUEUE_DIR.name == "queue"
        assert TestMode.QUEUE_DIR.parent.name == "status"
        assert TestMode.QUEUE_DIR.exists()

    def test_directory_structure(self):
        """Sandbox has correct directory structure"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("test_structure_005")

        sandbox = TestMode._sandbox_root

        # Check all required directories exist
        assert (sandbox / "status").exists()
        assert (sandbox / "status").is_dir()
        assert (sandbox / "data").exists()
        assert (sandbox / "data").is_dir()
        assert (sandbox / "status" / "queue").exists()
        assert (sandbox / "status" / "queue").is_dir()

    def test_file_write_to_sandbox(self):
        """Files can be written to sandbox"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("test_write_006")

        test_file = TestMode.STATUS_PATH / "test_file.txt"
        test_file.write_text("test content")

        assert test_file.exists()
        assert test_file.read_text() == "test content"

    def test_initialize_requires_detection(self):
        """Initialize fails if detect() not called first"""
        # Don't call detect()
        result = TestMode.initialize("test_no_detect")

        assert result is False
        assert TestMode._sandbox_root is None

    def test_initialize_idempotent(self):
        """Multiple initialize() calls are safe"""
        TestMode.detect("[TEST] task")
        result1 = TestMode.initialize("test_idempotent_007")
        sandbox1 = TestMode._sandbox_root

        result2 = TestMode.initialize("different_id")  # Should be ignored
        sandbox2 = TestMode._sandbox_root

        assert result1 is True
        assert result2 is True
        assert sandbox1 == sandbox2  # Same sandbox

    def test_is_enabled_before_initialize(self):
        """is_enabled() returns False before initialize()"""
        TestMode.detect("[TEST] task")
        # detected but not initialized
        assert TestMode.is_enabled() is False

    def test_is_enabled_after_initialize(self):
        """is_enabled() returns True after initialize()"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("test_enabled_008")
        assert TestMode.is_enabled() is True

    def test_get_test_id(self):
        """get_test_id() returns correct ID"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("custom_test_id_009")

        assert TestMode.get_test_id() == "custom_test_id_009"

    def test_get_test_id_unknown(self):
        """get_test_id() returns 'unknown' if not initialized"""
        assert TestMode.get_test_id() == "unknown"

    def test_get_sandbox_root(self):
        """get_sandbox_root() returns correct path"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("test_root_010")

        root = TestMode.get_sandbox_root()
        assert root is not None
        assert root.exists()
        assert "chaincrew-test-test_root_010" in str(root)

    def test_get_sandbox_root_none(self):
        """get_sandbox_root() returns None if not initialized"""
        assert TestMode.get_sandbox_root() is None


class TestPathConversion:
    """Tests for path conversion functionality"""

    def setup_method(self):
        TestMode._reset_state()

    def teardown_method(self):
        if TestMode.is_enabled():
            TestMode.cleanup(keep_sandbox=False)
        TestMode._reset_state()

    def test_convert_path_status(self):
        """convert_path converts status paths"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("test_convert_011")

        prod_path = Path("/project/status/queue.md")
        converted = TestMode.convert_path(prod_path)

        assert "/tmp/chaincrew-test-" in str(converted)
        assert converted.name == "queue.md"
        assert "status" in str(converted)

    def test_convert_path_data(self):
        """convert_path converts data paths"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("test_convert_012")

        prod_path = Path("/project/data/tasks/task.json")
        converted = TestMode.convert_path(prod_path)

        assert "/tmp/chaincrew-test-" in str(converted)
        assert "data" in str(converted)

    def test_convert_path_not_enabled(self):
        """convert_path returns original path when not enabled"""
        prod_path = Path("/project/status/queue.md")
        converted = TestMode.convert_path(prod_path)

        assert converted == prod_path

    def test_convert_path_other(self):
        """convert_path returns original for non-status/data paths"""
        TestMode.detect("[TEST] task")
        TestMode.initialize("test_convert_013")

        prod_path = Path("/project/config/settings.json")
        converted = TestMode.convert_path(prod_path)

        # config paths are not converted
        assert converted == prod_path


class TestIsolationIntegrity:
    """Tests for isolation integrity - ensure production is not affected"""

    def setup_method(self):
        TestMode._reset_state()

    def teardown_method(self):
        if TestMode.is_enabled():
            TestMode.cleanup(keep_sandbox=False)
        TestMode._reset_state()

    def test_production_paths_unchanged(self):
        """Production path constants should remain unchanged"""
        # Get production base path
        from chaincrew.test_mode import BASE_PATH

        prod_status = BASE_PATH / "status"
        prod_data = BASE_PATH / "data"

        TestMode.detect("[TEST] task")
        TestMode.initialize("test_integrity_014")

        # Production paths should NOT be the same as test paths
        assert TestMode.STATUS_PATH != prod_status
        assert TestMode.DATA_PATH != prod_data

    def test_sandbox_isolated_from_production(self):
        """Files written to sandbox don't appear in production"""
        from chaincrew.test_mode import BASE_PATH

        prod_status = BASE_PATH / "status"
        test_filename = "test_isolation_check_xyz.txt"

        TestMode.detect("[TEST] task")
        TestMode.initialize("test_integrity_015")

        # Write to sandbox
        sandbox_file = TestMode.STATUS_PATH / test_filename
        sandbox_file.write_text("test data")

        # Verify file exists in sandbox
        assert sandbox_file.exists()

        # Verify file does NOT exist in production
        prod_file = prod_status / test_filename
        assert not prod_file.exists()
