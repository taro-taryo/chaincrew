#!/usr/bin/env python3
"""
python_env.py - Dynamic Python environment detection for ChainCrew

ChainCrew requires Python 3.10+ with claude_agent_sdk installed.
This module provides automatic Python executable detection for subprocess calls.

Detection Priority:
1. config/python_env.json (if python_executable is set)
2. Python with claude_agent_sdk installed (auto-detect)
3. Default "python3" fallback

Usage:
    from python_env import get_python_executable

    cmd = [get_python_executable(), "scripts/claude_org.py", ...]
    subprocess.run(cmd, ...)
"""

import json
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from typing import Optional

# Configuration file path
CONFIG_FILE = Path(__file__).parent.parent / "config" / "python_env.json"

# Minimum required Python version
MIN_PYTHON_VERSION = (3, 10)


def _check_python_has_claude_sdk(python_path: str) -> bool:
    """
    Check if the given Python has claude_agent_sdk installed.

    Args:
        python_path: Path to Python executable

    Returns:
        True if claude_agent_sdk is available, False otherwise
    """
    # Try claude_code_sdk (newer name)
    try:
        result = subprocess.run(
            [python_path, "-c", "import claude_code_sdk; print('ok')"],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0 and "ok" in result.stdout:
            return True
    except Exception:
        pass

    # Also try claude_agent_sdk (older name)
    try:
        result = subprocess.run(
            [python_path, "-c", "import claude_agent_sdk; print('ok')"],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0 and "ok" in result.stdout:
            return True
    except Exception:
        pass

    return False


def _check_python_version(python_path: str) -> Optional[tuple]:
    """
    Check Python version.

    Args:
        python_path: Path to Python executable

    Returns:
        Version tuple (major, minor) or None if check fails
    """
    try:
        result = subprocess.run(
            [python_path, "-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            version_str = result.stdout.strip()
            parts = version_str.split(".")
            return (int(parts[0]), int(parts[1]))
    except Exception:
        pass
    return None


def _find_python_candidates() -> list:
    """
    Find Python executable candidates.

    Returns:
        List of potential Python paths to check
    """
    candidates = []

    # Common Python paths
    common_paths = [
        "python3",
        "python",
        "/usr/bin/python3",
        "/usr/local/bin/python3",
        "/opt/homebrew/bin/python3",
    ]

    # pyenv versions (common location)
    pyenv_base = Path.home() / ".pyenv" / "versions"
    if pyenv_base.exists():
        for version_dir in sorted(pyenv_base.iterdir(), reverse=True):
            if version_dir.is_dir():
                python_bin = version_dir / "bin" / "python3"
                if python_bin.exists():
                    candidates.append(str(python_bin))

    # Add common paths
    candidates.extend(common_paths)

    # conda environments
    conda_base = Path.home() / "miniconda3" / "envs"
    if conda_base.exists():
        for env_dir in conda_base.iterdir():
            if env_dir.is_dir():
                python_bin = env_dir / "bin" / "python"
                if python_bin.exists():
                    candidates.append(str(python_bin))

    anaconda_base = Path.home() / "anaconda3" / "envs"
    if anaconda_base.exists():
        for env_dir in anaconda_base.iterdir():
            if env_dir.is_dir():
                python_bin = env_dir / "bin" / "python"
                if python_bin.exists():
                    candidates.append(str(python_bin))

    return candidates


def _detect_python_with_sdk() -> Optional[str]:
    """
    Auto-detect Python executable with claude_agent_sdk installed.

    Returns:
        Path to suitable Python or None if not found
    """
    candidates = _find_python_candidates()

    for python_path in candidates:
        # Check version first
        version = _check_python_version(python_path)
        if version is None:
            continue
        if version < MIN_PYTHON_VERSION:
            continue

        # Check if claude_agent_sdk is installed
        if _check_python_has_claude_sdk(python_path):
            return python_path

    return None


@lru_cache(maxsize=1)
def get_python_executable() -> str:
    """
    Get the correct Python executable path for ChainCrew.

    Detection priority:
    1. config/python_env.json (if python_executable is non-empty)
    2. Auto-detect Python with claude_agent_sdk
    3. Fallback to "python3"

    Returns:
        Path to Python executable
    """
    # Priority 1: Check config file
    try:
        if CONFIG_FILE.exists():
            config = json.loads(CONFIG_FILE.read_text())
            configured_path = config.get("python_executable", "")
            if configured_path and configured_path.strip():
                # Validate the configured path
                if _check_python_has_claude_sdk(configured_path):
                    return configured_path
                # Config path exists but SDK not found - continue to auto-detect
    except Exception:
        pass

    # Priority 2: Auto-detect Python with claude_agent_sdk
    detected = _detect_python_with_sdk()
    if detected:
        return detected

    # Priority 3: Fallback to python3
    # Check if current python has the SDK
    if _check_python_has_claude_sdk(sys.executable):
        return sys.executable

    return "python3"


def get_python_version() -> str:
    """Get the detected Python version string."""
    python_path = get_python_executable()
    version = _check_python_version(python_path)
    if version:
        return f"{version[0]}.{version[1]}"
    return "unknown"


def validate_environment() -> dict:
    """
    Validate the Python environment for ChainCrew.

    Returns:
        Dict with validation results
    """
    python_path = get_python_executable()
    version = _check_python_version(python_path)
    has_sdk = _check_python_has_claude_sdk(python_path)

    return {
        "python_executable": python_path,
        "python_version": f"{version[0]}.{version[1]}" if version else "unknown",
        "version_ok": version is not None and version >= MIN_PYTHON_VERSION,
        "sdk_installed": has_sdk,
        "ready": has_sdk and (version is not None and version >= MIN_PYTHON_VERSION)
    }


# Export for direct usage
PYTHON_EXECUTABLE = get_python_executable()

if __name__ == "__main__":
    print("=" * 50)
    print("Python Environment Detection for ChainCrew")
    print("=" * 50)

    validation = validate_environment()

    print(f"\nPython executable: {validation['python_executable']}")
    print(f"Python version: {validation['python_version']}")
    print(f"Version OK (>= 3.10): {validation['version_ok']}")
    print(f"claude_agent_sdk installed: {validation['sdk_installed']}")
    print(f"\nEnvironment ready: {validation['ready']}")

    if not validation['ready']:
        print("\n[WARNING] Environment is not ready!")
        if not validation['sdk_installed']:
            print("  - Install claude_agent_sdk: pip install claude-agent-sdk")
        if not validation['version_ok']:
            print("  - Python 3.10+ is required")
