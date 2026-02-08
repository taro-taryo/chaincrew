"""
Log enrichment utilities for UX-004v3.

Provides helper functions for enriching monitor log entries with:
- Task ID resolution
- Flow info resolution
- Bash command purpose classification
- File edit purpose classification
- Agent display name resolution
- Agent chain breadcrumb display

Module: src/chaincrew/utils/log_enrichment.py
Design: docs/designs/UX-004v3-detail-design.md Section 2.3
"""

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


# ============================================================
# Module-level constants
# ============================================================

# Path to the agent display names registry (relative to this module)
DISPLAY_NAMES_FILE = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "config"
    / "agent_display_names.json"
)

# Agent chain file directory ([REVISED: C-1] file-based chain propagation)
AGENT_CHAIN_DIR = Path.home() / ".chaincrew" / "agent_chain"

# [REVISED: M-5] Soft character limit for breadcrumb display
MAX_CHAIN_DISPLAY_LENGTH = 80


# ============================================================
# Module-level cache for display names
# ============================================================

_display_names_cache: Optional[Dict[str, str]] = None
_display_names_mtime: float = 0.0


# ============================================================
# 2.3.1 get_task_id
# ============================================================

def get_task_id(base_path: Optional[Path] = None) -> Optional[str]:
    """
    Resolve active task ID.

    Priority:
        1. TASK_ID environment variable (set by flow engine / /assign)
        2. status/current.md -> regex extract [A-Z]+-[0-9A-Za-z_]+

    Returns:
        Task ID string, or None if unavailable.
    """
    # 1. Environment variable (highest priority)
    task_id = os.environ.get("TASK_ID")
    if task_id:
        return task_id

    # 2. status/current.md regex extraction
    if base_path:
        current_md = base_path / "status" / "current.md"
        if current_md.exists():
            try:
                content = current_md.read_text(encoding="utf-8")[:500]
                match = re.search(r'([A-Z]+-[0-9A-Za-z_]+)', content)
                if match:
                    return match.group(1)
            except Exception:
                pass

    return None


# ============================================================
# 2.3.2 get_flow_info
# ============================================================

def get_flow_info() -> Optional[str]:
    """
    Resolve active workflow info from environment variables.

    Returns:
        "{FLOW_ID}/{FLOW_PHASE}" or None.
    """
    flow_id = os.environ.get("FLOW_ID")
    if not flow_id:
        return None

    flow_phase = os.environ.get("FLOW_PHASE", "")
    if flow_phase:
        return f"{flow_id}/{flow_phase}"
    return flow_id


# ============================================================
# 2.3.3 classify_bash_purpose
# ============================================================

# [REVISED: M-3] Command pattern dictionary -- ordered by specificity (most specific first)
# Within each group, longer patterns come before shorter ones.
# The FIRST match wins, so ordering matters.
BASH_PURPOSE_MAP = [
    # --- High specificity: multi-word compound patterns ---
    (["python -m pytest"],                              "Test execution"),
    (["python3 scripts/", "python scripts/",
      "bash scripts/", "sh scripts/"],                  "Script execution"),
    (["pip install", "npm install", "yarn add"],        "Dependency management"),
    (["git add", "git commit", "git push",
      "git merge", "git rebase", "git checkout",
      "git diff", "git log", "git status"],             "Version control"),
    (["docker-compose"],                                "Container operation"),

    # --- Medium specificity: single-word tool names ---
    (["pytest", "unittest"],                            "Test execution"),
    (["grep", "rg", "ag ", "find "],                    "Search"),
    (["docker"],                                        "Container operation"),
    (["curl", "wget"],                                  "Network request"),

    # --- Low specificity: short/common patterns ---
    (["ls ", "cat ", "head ", "tail ", "wc "],          "File inspection"),
    (["mkdir", "cp ", "mv ", "rm "],                    "File management"),
]


def classify_bash_purpose(command: str, description: Optional[str] = None) -> str:
    """
    Classify a bash command into a human-readable purpose category.

    Args:
        command: Raw command string.
        description: Optional description from tool_input (highest priority).

    Returns:
        Purpose string in English.
    """
    # 1. If tool_input.description is available, use it directly
    if description:
        return description[:80]

    # 2. Pattern matching (first match wins -- list is ordered by specificity)
    command_lower = command.lower().strip()
    for patterns, purpose in BASH_PURPOSE_MAP:
        for pattern in patterns:
            if pattern in command_lower:
                return purpose

    # 3. Fallback
    return "Command execution"


# ============================================================
# 2.3.4 classify_edit_purpose
# ============================================================

# Path pattern dictionary (Req 2, Req 9: English)
EDIT_PURPOSE_MAP = [
    (["src/", "scripts/"],      "Implementation"),
    (["tests/", "test_"],       "Test"),
    (["docs/"],                 "Documentation"),
    (["config/"],               "Configuration"),
    (["status/"],               "Status update"),
    ([".claude/"],              "Configuration"),
    (["agents/"],               "Agent definition"),
]


def classify_edit_purpose(file_path: str) -> str:
    """
    Classify a file edit into a purpose category based on the path.

    Args:
        file_path: Absolute or relative file path.

    Returns:
        Purpose string in English.
    """
    path_lower = file_path.lower()
    for patterns, purpose in EDIT_PURPOSE_MAP:
        for pattern in patterns:
            if pattern in path_lower:
                return purpose
    return "Edit"


# ============================================================
# 2.3.5 resolve_agent_display_name
# ============================================================

def resolve_agent_display_name(agent_id: str, config_path: Optional[Path] = None) -> str:
    """
    Look up human-readable display name for an agent.

    Args:
        agent_id: Technical agent identifier (e.g., "cto", "backend-engineer").
        config_path: Optional override for the display names file path.

    Returns:
        Display name (e.g., "CTO (Chief Technology Officer)").
        Falls back to title-cased agent_id if not in registry.
    """
    global _display_names_cache, _display_names_mtime

    names_file = config_path or DISPLAY_NAMES_FILE

    # Reload if file changed (stat check only, lightweight)
    try:
        current_mtime = names_file.stat().st_mtime
        if _display_names_cache is None or current_mtime != _display_names_mtime:
            _display_names_cache = json.loads(
                names_file.read_text(encoding="utf-8")
            )
            _display_names_mtime = current_mtime
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        if _display_names_cache is None:
            _display_names_cache = {}

    # Lookup
    if agent_id in _display_names_cache:
        return _display_names_cache[agent_id]

    # Fallback: title-case the agent_id
    return agent_id.replace("-", " ").title()


# ============================================================
# 2.3.6 build_agent_chain_display
# ============================================================

def build_agent_chain_display(agent_chain: List[str], config_path: Optional[Path] = None) -> str:
    """
    Build a breadcrumb display string from an agent chain.

    Args:
        agent_chain: List of agent_ids from root to leaf.
                     e.g., ["main", "cto", "backend-engineer"]
        config_path: Optional override for the display names file path.

    Returns:
        Breadcrumb string with display names, truncated to ~80 chars.
        e.g., "main > CTO (Chief Technology Officer) > Backend Engineer"

    [REVISED: M-5] If the full breadcrumb exceeds MAX_CHAIN_DISPLAY_LENGTH,
    intermediate agents are collapsed:
        "main > ... > Backend Engineer"
    The first and last agents are always preserved for context.
    """
    if not agent_chain:
        return "main"

    display_parts = []
    for agent_id in agent_chain:
        if agent_id == "main":
            display_parts.append("main")
        else:
            display_parts.append(resolve_agent_display_name(agent_id, config_path))

    full_display = " > ".join(display_parts)

    # If within limit, return as-is
    if len(full_display) <= MAX_CHAIN_DISPLAY_LENGTH:
        return full_display

    # Truncation: keep first and last, collapse middle
    if len(display_parts) <= 2:
        # Can't truncate further -- just hard-truncate the string
        return full_display[:MAX_CHAIN_DISPLAY_LENGTH - 3] + "..."

    # Try progressively removing middle elements
    first = display_parts[0]
    last = display_parts[-1]
    truncated = f"{first} > ... > {last}"

    # If even the truncated form is too long, hard-truncate
    if len(truncated) > MAX_CHAIN_DISPLAY_LENGTH:
        return truncated[:MAX_CHAIN_DISPLAY_LENGTH - 3] + "..."

    return truncated


# ============================================================
# 6.4 File-based agent chain helpers [REVISED: C-1]
# ============================================================

def read_agent_chain(session_id: str) -> Optional[List[str]]:
    """
    Read agent chain from the chain file.

    [REVISED: C-1] File-based approach replaces environment variables.

    Args:
        session_id: Current session ID.

    Returns:
        List of agent_ids in the chain, or None if file not found.
    """
    chain_file = AGENT_CHAIN_DIR / f"{session_id}.json"
    try:
        if chain_file.exists():
            data = json.loads(chain_file.read_text(encoding="utf-8"))
            return data.get("chain", ["main"])
    except (json.JSONDecodeError, OSError, KeyError):
        pass
    return None


def write_agent_chain(session_id: str, chain: List[str], depth: int) -> bool:
    """
    Write agent chain to the chain file.

    [REVISED: C-1] Called by post_task.py when a subagent is detected.

    Args:
        session_id: Current session ID.
        chain: Full agent chain.
        depth: Current nesting depth.

    Returns:
        True if write succeeded.
    """
    chain_file = AGENT_CHAIN_DIR / f"{session_id}.json"
    try:
        AGENT_CHAIN_DIR.mkdir(parents=True, exist_ok=True)
        data = {
            "session_id": session_id,
            "chain": chain,
            "depth": depth,
            "updated_at": datetime.now().isoformat(),
        }
        chain_file.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        return True
    except (OSError, TypeError):
        return False


def cleanup_agent_chain(session_id: str) -> None:
    """
    Remove the chain file when a session ends.

    Called by session_end.py.
    """
    chain_file = AGENT_CHAIN_DIR / f"{session_id}.json"
    try:
        if chain_file.exists():
            chain_file.unlink()
    except OSError:
        pass
