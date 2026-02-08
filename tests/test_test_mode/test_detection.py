#!/usr/bin/env python3
"""
TestMode detection tests

Tests for the 4 detection methods:
1. [TEST] prefix
2. Environment variable TEST_MODE=1 / CHAINCREW_TEST_MODE=1
3. /test-input command
4. pytest execution context
"""

import os
import sys
import pytest
from pathlib import Path

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from chaincrew.test_mode import TestMode


class TestDetection:
    """Test mode detection tests"""

    def setup_method(self):
        """Reset TestMode state before each test"""
        TestMode._reset_state()
        # Clear environment variables
        for key in ["CHAINCREW_TEST_MODE", "TEST_MODE"]:
            if key in os.environ:
                del os.environ[key]

    def teardown_method(self):
        """Cleanup after each test"""
        TestMode._reset_state()
        # Clear environment variables
        for key in ["CHAINCREW_TEST_MODE", "TEST_MODE"]:
            if key in os.environ:
                del os.environ[key]

    def test_detect_prefix_bracket(self):
        """[TEST] prefix detection"""
        result = TestMode.detect("[TEST] complex task")
        assert result is True
        assert TestMode._enabled is True
        assert TestMode.get_detect_method() == "prefix_bracket"

    def test_detect_prefix_bracket_with_space(self):
        """[TEST] prefix with leading space"""
        result = TestMode.detect("  [TEST] task with leading space")
        assert result is True
        assert TestMode.get_detect_method() == "prefix_bracket"

    def test_detect_prefix_fullwidth(self):
        """Full-width bracket prefix detection"""
        result = TestMode.detect("【TEST】 task description")
        assert result is True
        assert TestMode._enabled is True
        assert TestMode.get_detect_method() == "prefix_fullwidth"

    def test_detect_slash_command(self):
        """/test-input command detection"""
        result = TestMode.detect("/test-input hello world")
        assert result is True
        assert TestMode._enabled is True
        assert TestMode.get_detect_method() == "slash_command"

    def test_detect_env_var_chaincrew(self):
        """CHAINCREW_TEST_MODE=1 environment variable detection"""
        os.environ["CHAINCREW_TEST_MODE"] = "1"
        result = TestMode.detect()
        assert result is True
        assert TestMode._enabled is True
        assert TestMode.get_detect_method() == "env_var"

    def test_detect_env_var_test_mode(self):
        """TEST_MODE=1 environment variable detection"""
        os.environ["TEST_MODE"] = "1"
        result = TestMode.detect()
        assert result is True
        assert TestMode._enabled is True
        assert TestMode.get_detect_method() == "env_var"

    def test_detect_env_var_zero(self):
        """TEST_MODE=0 should not enable test mode"""
        os.environ["CHAINCREW_TEST_MODE"] = "0"
        result = TestMode.detect("normal task")
        # pytest is in sys.modules, so it will detect via pytest method
        # We check that env_var wasn't the detection method
        if result:
            assert TestMode.get_detect_method() != "env_var" or TestMode.get_detect_method() == "pytest"

    def test_detect_pytest_context(self):
        """pytest execution context detection"""
        # pytest is already in sys.modules since we're running under pytest
        result = TestMode.detect()
        assert result is True
        # Could be "pytest" if no other method matched first
        assert TestMode._enabled is True

    def test_disabled_by_default_no_pytest(self):
        """Default is disabled when no detection method matches"""
        # Remove pytest from modules temporarily
        original_modules = sys.modules.copy()
        if "pytest" in sys.modules:
            del sys.modules["pytest"]
        if "unittest" in sys.modules:
            del sys.modules["unittest"]

        try:
            TestMode._reset_state()
            result = TestMode.detect("normal task without test prefix")
            assert result is False
            assert TestMode._enabled is False
        finally:
            # Restore modules
            sys.modules.update(original_modules)

    def test_detect_caches_result(self):
        """Once detected, subsequent calls return cached True"""
        TestMode.detect("[TEST] first call")
        first_method = TestMode.get_detect_method()

        # Second call with different input should still return True (cached)
        result = TestMode.detect("normal input")
        assert result is True
        assert TestMode.get_detect_method() == first_method

    def test_detect_priority_prefix_over_env(self):
        """Prefix detection takes priority over env var"""
        os.environ["CHAINCREW_TEST_MODE"] = "1"
        result = TestMode.detect("[TEST] task")
        assert result is True
        # Prefix is checked first
        assert TestMode.get_detect_method() == "prefix_bracket"

    def test_strip_test_prefix_bracket(self):
        """Strip [TEST] prefix from input"""
        result = TestMode.strip_test_prefix("[TEST] complex task")
        assert result == "complex task"

    def test_strip_test_prefix_fullwidth(self):
        """Strip full-width prefix from input"""
        result = TestMode.strip_test_prefix("【TEST】 task")
        assert result == "task"

    def test_strip_test_prefix_slash_command(self):
        """Strip /test-input command from input"""
        result = TestMode.strip_test_prefix("/test-input hello")
        assert result == "hello"

    def test_strip_test_prefix_no_prefix(self):
        """No strip when no prefix present"""
        original = "normal input without prefix"
        result = TestMode.strip_test_prefix(original)
        assert result == original

    def test_empty_input(self):
        """Empty input detection - should check env vars and pytest context"""
        # With pytest in modules, should still detect
        result = TestMode.detect("")
        # Result depends on whether pytest is in sys.modules
        assert isinstance(result, bool)

    def test_whitespace_only_input(self):
        """Whitespace-only input"""
        result = TestMode.detect("   ")
        # Should check env vars and pytest context
        assert isinstance(result, bool)


class TestDetectionEdgeCases:
    """Edge cases for detection"""

    def setup_method(self):
        TestMode._reset_state()
        for key in ["CHAINCREW_TEST_MODE", "TEST_MODE"]:
            if key in os.environ:
                del os.environ[key]

    def teardown_method(self):
        TestMode._reset_state()
        for key in ["CHAINCREW_TEST_MODE", "TEST_MODE"]:
            if key in os.environ:
                del os.environ[key]

    def test_prefix_case_sensitive(self):
        """[TEST] prefix is case sensitive"""
        # Remove pytest detection temporarily
        original_modules = sys.modules.copy()
        if "pytest" in sys.modules:
            del sys.modules["pytest"]
        if "unittest" in sys.modules:
            del sys.modules["unittest"]

        try:
            TestMode._reset_state()
            result = TestMode.detect("[test] lowercase")
            assert result is False
            assert TestMode.get_detect_method() is None

            TestMode._reset_state()
            result = TestMode.detect("[Test] mixed case")
            assert result is False
        finally:
            sys.modules.update(original_modules)

    def test_prefix_in_middle_not_detected(self):
        """[TEST] in middle of input should not trigger detection"""
        original_modules = sys.modules.copy()
        if "pytest" in sys.modules:
            del sys.modules["pytest"]
        if "unittest" in sys.modules:
            del sys.modules["unittest"]

        try:
            TestMode._reset_state()
            result = TestMode.detect("This is a [TEST] in the middle")
            assert result is False
        finally:
            sys.modules.update(original_modules)

    def test_slash_command_requires_space(self):
        """/test-input requires space after command"""
        original_modules = sys.modules.copy()
        if "pytest" in sys.modules:
            del sys.modules["pytest"]
        if "unittest" in sys.modules:
            del sys.modules["unittest"]

        try:
            TestMode._reset_state()
            # Without space after /test-input
            result = TestMode.detect("/test-inputnospace")
            assert result is False
        finally:
            sys.modules.update(original_modules)

    def test_multiline_input_prefix_first_line(self):
        """Multiline input with prefix on first line"""
        result = TestMode.detect("[TEST] first line\nsecond line\nthird line")
        assert result is True
        assert TestMode.get_detect_method() == "prefix_bracket"
