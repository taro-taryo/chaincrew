"""
test_log_enrichment.py - UX-004v3: log_enrichment.py utility tests

Target: src/chaincrew/utils/log_enrichment.py

Tests:
1. get_task_id: TASK_ID env var, status/current.md fallback, None fallback
2. get_flow_info: FLOW_ID/FLOW_PHASE env vars, None when absent
3. classify_bash_purpose: grep, pytest, git, unknown, description override
4. classify_edit_purpose: src/, tests/, docs/
5. resolve_agent_display_name: known agent, unknown agent
6. build_agent_chain_display: normal chain, truncation at 80 chars
"""

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from chaincrew.utils.log_enrichment import (
    get_task_id,
    get_flow_info,
    classify_bash_purpose,
    classify_edit_purpose,
    resolve_agent_display_name,
    build_agent_chain_display,
    MAX_CHAIN_DISPLAY_LENGTH,
    _display_names_cache,
)

import chaincrew.utils.log_enrichment as log_enrichment_module


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def tmp_display_names(tmp_path):
    """Create a temporary agent_display_names.json for testing."""
    names = {
        "cto": "CTO (Chief Technology Officer)",
        "backend-engineer": "Backend Engineer",
        "qa-engineer": "QA Engineer (Quality Assurance)",
    }
    names_file = tmp_path / "agent_display_names.json"
    names_file.write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
    return names_file


@pytest.fixture(autouse=True)
def reset_display_names_cache():
    """Reset the module-level cache before each test."""
    log_enrichment_module._display_names_cache = None
    log_enrichment_module._display_names_mtime = 0.0
    yield
    log_enrichment_module._display_names_cache = None
    log_enrichment_module._display_names_mtime = 0.0


# =============================================================================
# Test: get_task_id
# =============================================================================

class TestGetTaskId:

    def test_get_task_id_from_env(self, monkeypatch):
        """TASK_ID environment variable is used when available."""
        monkeypatch.setenv("TASK_ID", "UX-004v3")
        result = get_task_id()
        assert result == "UX-004v3"

    def test_get_task_id_from_current_md(self, monkeypatch, tmp_path):
        """Task ID is extracted from status/current.md via regex."""
        monkeypatch.delenv("TASK_ID", raising=False)
        status_dir = tmp_path / "status"
        status_dir.mkdir(parents=True)
        current_md = status_dir / "current.md"
        current_md.write_text("# Current Task\nTask: BUG-007 fix session handling\n", encoding="utf-8")

        result = get_task_id(base_path=tmp_path)
        assert result == "BUG-007"

    def test_get_task_id_none_when_unavailable(self, monkeypatch, tmp_path):
        """Returns None when no TASK_ID env and no current.md."""
        monkeypatch.delenv("TASK_ID", raising=False)
        result = get_task_id(base_path=tmp_path)
        assert result is None


# =============================================================================
# Test: get_flow_info
# =============================================================================

class TestGetFlowInfo:

    def test_get_flow_info_with_env(self, monkeypatch):
        """Returns FLOW_ID/FLOW_PHASE when both env vars are set."""
        monkeypatch.setenv("FLOW_ID", "flow-content")
        monkeypatch.setenv("FLOW_PHASE", "research")
        result = get_flow_info()
        assert result == "flow-content/research"

    def test_get_flow_info_flow_id_only(self, monkeypatch):
        """Returns FLOW_ID alone when FLOW_PHASE is not set."""
        monkeypatch.setenv("FLOW_ID", "flow-research")
        monkeypatch.delenv("FLOW_PHASE", raising=False)
        result = get_flow_info()
        assert result == "flow-research"

    def test_get_flow_info_none(self, monkeypatch):
        """Returns None when FLOW_ID is not set."""
        monkeypatch.delenv("FLOW_ID", raising=False)
        monkeypatch.delenv("FLOW_PHASE", raising=False)
        result = get_flow_info()
        assert result is None


# =============================================================================
# Test: classify_bash_purpose
# =============================================================================

class TestClassifyBashPurpose:

    def test_classify_bash_purpose_grep(self):
        """grep command is classified as Search."""
        result = classify_bash_purpose("grep -r 'pattern' src/")
        assert result == "Search"

    def test_classify_bash_purpose_pytest(self):
        """pytest command is classified as Test execution."""
        result = classify_bash_purpose("pytest tests/test_example.py -v")
        assert result == "Test execution"

    def test_classify_bash_purpose_git(self):
        """git add command is classified as Version control."""
        result = classify_bash_purpose("git add src/main.py")
        assert result == "Version control"

    def test_classify_bash_purpose_unknown(self):
        """Unknown command falls back to Command execution."""
        result = classify_bash_purpose("my-custom-tool --run")
        assert result == "Command execution"

    def test_classify_bash_purpose_with_description(self):
        """When description is provided, it takes priority over command."""
        result = classify_bash_purpose("grep -r 'x' .", description="Search for configuration values")
        assert result == "Search for configuration values"


# =============================================================================
# Test: classify_edit_purpose
# =============================================================================

class TestClassifyEditPurpose:

    def test_classify_edit_purpose_src(self):
        """Files under src/ are classified as Implementation."""
        result = classify_edit_purpose("src/chaincrew/hooks/post_task.py")
        assert result == "Implementation"

    def test_classify_edit_purpose_tests(self):
        """Files under tests/ are classified as Test."""
        result = classify_edit_purpose("tests/test_post_task_hook.py")
        assert result == "Test"

    def test_classify_edit_purpose_docs(self):
        """Files under docs/ are classified as Documentation."""
        result = classify_edit_purpose("docs/designs/UX-004v3-detail-design.md")
        assert result == "Documentation"

    def test_classify_edit_purpose_unknown(self):
        """Files with no matching pattern fall back to Edit."""
        result = classify_edit_purpose("Makefile")
        assert result == "Edit"


# =============================================================================
# Test: resolve_agent_display_name
# =============================================================================

class TestResolveAgentDisplayName:

    def test_resolve_agent_display_name_known(self, tmp_display_names):
        """Known agent ID resolves to registered display name."""
        result = resolve_agent_display_name("cto", config_path=tmp_display_names)
        assert result == "CTO (Chief Technology Officer)"

    def test_resolve_agent_display_name_unknown(self, tmp_display_names):
        """Unknown agent ID falls back to title-cased name."""
        result = resolve_agent_display_name("unknown-agent", config_path=tmp_display_names)
        assert result == "Unknown Agent"

    def test_resolve_agent_display_name_no_file(self, tmp_path):
        """When config file does not exist, falls back to title-case."""
        nonexistent = tmp_path / "nonexistent.json"
        result = resolve_agent_display_name("backend-engineer", config_path=nonexistent)
        assert result == "Backend Engineer"


# =============================================================================
# Test: build_agent_chain_display
# =============================================================================

class TestBuildAgentChainDisplay:

    def test_build_agent_chain_display(self, tmp_display_names):
        """Normal chain produces breadcrumb with display names."""
        chain = ["main", "cto", "backend-engineer"]
        result = build_agent_chain_display(chain, config_path=tmp_display_names)
        assert result == "main > CTO (Chief Technology Officer) > Backend Engineer"
        assert " > " in result

    def test_build_agent_chain_display_truncation(self, tmp_display_names):
        """Chain exceeding MAX_CHAIN_DISPLAY_LENGTH is truncated to first > ... > last."""
        # Create a chain that will exceed 80 chars
        chain = ["main", "cto", "backend-engineer", "qa-engineer"]
        result = build_agent_chain_display(chain, config_path=tmp_display_names)

        full = "main > CTO (Chief Technology Officer) > Backend Engineer > QA Engineer (Quality Assurance)"
        if len(full) > MAX_CHAIN_DISPLAY_LENGTH:
            # Should be truncated
            assert "..." in result
            assert result.startswith("main")
            assert "QA Engineer" in result
            assert len(result) <= MAX_CHAIN_DISPLAY_LENGTH
        else:
            # If within limit, should be the full display
            assert result == full

    def test_build_agent_chain_display_empty(self, tmp_display_names):
        """Empty chain returns 'main'."""
        result = build_agent_chain_display([], config_path=tmp_display_names)
        assert result == "main"

    def test_build_agent_chain_display_single(self, tmp_display_names):
        """Single-element chain."""
        result = build_agent_chain_display(["main"], config_path=tmp_display_names)
        assert result == "main"
