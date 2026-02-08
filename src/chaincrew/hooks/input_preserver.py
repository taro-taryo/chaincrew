#!/usr/bin/env python3
"""
Input Preservation Module

Preserves user input BEFORE the inject_context.py hook returns exit code 2 (blocking).
This ensures that user input is not lost when task decomposition blocking occurs.

Usage:
    from input_preserver import save_blocked_input, get_blocked_inputs, mark_as_decomposed

    # Save blocked input
    blocked_id = save_blocked_input(
        user_input="Create a comprehensive system...",
        task_analysis={"type": "new_task", "confidence": 0.85},
        granularity=5,
        strategy_block=False
    )

    # List blocked inputs
    inputs = get_blocked_inputs()

    # Get specific input
    data = get_blocked_input("bi-20260203_154530_a1b2c3d4_e5f6g7h8")

    # Mark as decomposed
    mark_as_decomposed(blocked_id, {"result_path": "/path/to/result", "subtask_count": 3})

Design document: /docs/designs/input-preservation-design.md
"""

import hashlib
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from chaincrew.paths import get_project_root

# Path configuration
BASE_PATH = get_project_root()
DATA_PATH = BASE_PATH / "data"
BLOCKED_INPUTS_DIR = DATA_PATH / "tmp" / "blocked_inputs"

# Limits
BLOCKED_INPUT_RETENTION_HOURS = 24
BLOCKED_INPUT_MAX_SIZE_BYTES = 100 * 1024  # 100KB
BLOCKED_INPUT_MAX_FILES = 100

# Deduplication window
DEDUP_WINDOW_SECONDS = 300  # 5 minutes

# Debug logging
HOOK_LOG_DIR = BASE_PATH / "logs" / "hooks" / "input_preserver"
DEBUG_ENABLED = os.environ.get("DEBUG", "").lower() in ("1", "true", "yes")


def _log_debug(message: str, data: dict = None) -> None:
    """
    Write debug log to file (not stdout).

    Args:
        message: Log message
        data: Additional data to log
    """
    if not DEBUG_ENABLED:
        return
    try:
        HOOK_LOG_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d")
        log_file = HOOK_LOG_DIR / f"debug_{timestamp}.log"

        log_entry = f"[{datetime.now().isoformat()}] {message}"
        if data:
            log_entry += f" | {json.dumps(data, ensure_ascii=False)}"
        log_entry += "\n"

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(log_entry)
    except Exception:
        pass  # Log failure is ignored


def _generate_blocked_input_id(session_id: str, user_input: str) -> str:
    """
    Generate unique ID for blocked input file.

    Uses timestamp + session hash + content hash to ensure uniqueness
    even with simultaneous executions.

    Args:
        session_id: Session identifier (or "unknown")
        user_input: User input text

    Returns:
        Unique ID in format: bi-{YYYYMMDD}_{HHMMSS}_{session_hash}_{content_hash}
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Session hash (8 chars)
    session_hash = hashlib.sha256(
        (session_id or "unknown").encode()
    ).hexdigest()[:8]

    # Content hash (8 chars) - for deduplication detection
    content_hash = hashlib.sha256(
        user_input.encode()
    ).hexdigest()[:8]

    return f"bi-{timestamp}_{session_hash}_{content_hash}"


def _find_existing_blocked_input(content_hash: str) -> Optional[Path]:
    """
    Check if input was already blocked recently (within deduplication window).

    Args:
        content_hash: First 8 chars of SHA256 hash of input content

    Returns:
        Path to existing file if found, None otherwise
    """
    if not BLOCKED_INPUTS_DIR.exists():
        return None

    cutoff = datetime.now().timestamp() - DEDUP_WINDOW_SECONDS

    for file in BLOCKED_INPUTS_DIR.glob(f"bi-*_{content_hash}.json"):
        try:
            if file.stat().st_mtime > cutoff:
                return file
        except OSError:
            continue

    return None


def _atomic_write(data: dict, file_path: Path) -> bool:
    """
    Atomically save data to prevent partial writes.

    Strategy:
    1. Write to temp file first
    2. Rename to final path (atomic on POSIX)

    Args:
        data: Dictionary to save as JSON
        file_path: Final destination path

    Returns:
        True if successful, False otherwise
    """
    temp_path = file_path.with_suffix('.tmp')

    try:
        # Write to temp file
        temp_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )

        # Atomic rename
        temp_path.rename(file_path)
        return True

    except Exception as e:
        _log_debug("Atomic write failed", {"error": str(e), "path": str(file_path)})
        # Cleanup temp file on failure
        try:
            if temp_path.exists():
                temp_path.unlink()
        except Exception:
            pass
        return False


def _should_preserve_input(user_input: str) -> bool:
    """
    Check if input should be preserved (size and file count limits).

    Args:
        user_input: User input text

    Returns:
        True if input can be preserved, False otherwise
    """
    # Size limit
    if len(user_input.encode('utf-8')) > BLOCKED_INPUT_MAX_SIZE_BYTES:
        _log_debug("Input too large", {
            "size": len(user_input.encode('utf-8')),
            "limit": BLOCKED_INPUT_MAX_SIZE_BYTES
        })
        return False

    # File count limit
    if BLOCKED_INPUTS_DIR.exists():
        existing_count = len(list(BLOCKED_INPUTS_DIR.glob("bi-*.json")))
        if existing_count >= BLOCKED_INPUT_MAX_FILES:
            # Trigger cleanup first
            cleanup_expired_inputs()
            # Re-check
            existing_count = len(list(BLOCKED_INPUTS_DIR.glob("bi-*.json")))
            if existing_count >= BLOCKED_INPUT_MAX_FILES:
                _log_debug("File count limit reached", {
                    "count": existing_count,
                    "limit": BLOCKED_INPUT_MAX_FILES
                })
                return False

    return True


def save_blocked_input(
    user_input: str,
    task_analysis: Dict[str, Any],
    granularity: int,
    strategy_block: bool = False
) -> Optional[str]:
    """
    Save user input before returning exit code 2.

    This is the main entry point for preserving blocked inputs.

    Args:
        user_input: Original user input
        task_analysis: Task analysis results from analyze_task_intent()
        granularity: Granularity score (1-5)
        strategy_block: Whether strategy violation triggered block

    Returns:
        Blocked input ID if saved successfully, None otherwise
    """
    try:
        # Pre-checks
        if not _should_preserve_input(user_input):
            return None

        # Generate content hash for deduplication
        content_hash = hashlib.sha256(user_input.encode()).hexdigest()[:8]

        # Check for existing (deduplication)
        existing = _find_existing_blocked_input(content_hash)
        if existing:
            _log_debug("Duplicate blocked input detected", {"existing": str(existing)})
            # Return existing ID
            return existing.stem

        # Get session ID from environment
        session_id = os.environ.get("SESSION_ID", "unknown")

        # Generate unique ID
        blocked_id = _generate_blocked_input_id(session_id, user_input)

        # Determine block reason
        if strategy_block and granularity >= 4:
            block_reason = "both"
        elif strategy_block:
            block_reason = "strategy_violation"
        else:
            block_reason = "high_granularity"

        # Build data structure following JSON schema
        now = datetime.now()
        data = {
            "id": blocked_id,
            "version": "1.0",
            "timestamp": now.isoformat(),
            "user_input": user_input,
            "context": {
                "session_id": session_id,
                "cwd": os.getcwd(),
                "pid": os.getpid()
            },
            "analysis": {
                "type": task_analysis.get("type"),
                "confidence": task_analysis.get("confidence"),
                "granularity": granularity,
                "block_reason": block_reason,
                "strategy_violations": task_analysis.get("strategy_violations", [])
            },
            "status": "blocked",
            "decomposition": None,
            "metadata": {
                "input_length": len(user_input),
                "input_hash": f"sha256:{hashlib.sha256(user_input.encode()).hexdigest()}",
                "expires_at": (now + timedelta(hours=BLOCKED_INPUT_RETENTION_HOURS)).isoformat()
            }
        }

        # Ensure directory exists
        BLOCKED_INPUTS_DIR.mkdir(parents=True, exist_ok=True)

        # Save atomically
        file_path = BLOCKED_INPUTS_DIR / f"{blocked_id}.json"
        if _atomic_write(data, file_path):
            _log_debug("Blocked input saved", {"id": blocked_id, "path": str(file_path)})
            return blocked_id
        else:
            return None

    except Exception as e:
        _log_debug("Failed to save blocked input", {"error": str(e)})
        return None


def get_blocked_inputs() -> List[Dict[str, Any]]:
    """
    List all blocked inputs with summary information.

    Returns:
        List of blocked input summaries, sorted by timestamp (newest first)
        Each item contains: id, status, timestamp, granularity, input_preview
    """
    if not BLOCKED_INPUTS_DIR.exists():
        return []

    results = []

    for file in BLOCKED_INPUTS_DIR.glob("bi-*.json"):
        try:
            data = json.loads(file.read_text(encoding='utf-8'))

            # Create summary
            user_input = data.get("user_input", "")
            preview = user_input[:50].replace("\n", " ")
            if len(user_input) > 50:
                preview += "..."

            results.append({
                "id": data.get("id"),
                "status": data.get("status"),
                "timestamp": data.get("timestamp"),
                "granularity": data.get("analysis", {}).get("granularity"),
                "block_reason": data.get("analysis", {}).get("block_reason"),
                "input_preview": preview,
                "input_length": data.get("metadata", {}).get("input_length"),
            })
        except Exception as e:
            _log_debug("Failed to read blocked input", {"file": str(file), "error": str(e)})
            continue

    # Sort by timestamp (newest first)
    results.sort(key=lambda x: x.get("timestamp", ""), reverse=True)

    return results


def get_blocked_input(input_id: str) -> Optional[Dict[str, Any]]:
    """
    Get specific blocked input by ID.

    Args:
        input_id: Blocked input ID (e.g., "bi-20260203_154530_a1b2c3d4_e5f6g7h8")

    Returns:
        Full blocked input data if found, None otherwise
    """
    if not BLOCKED_INPUTS_DIR.exists():
        return None

    # Handle both with and without .json extension
    if not input_id.endswith(".json"):
        file_path = BLOCKED_INPUTS_DIR / f"{input_id}.json"
    else:
        file_path = BLOCKED_INPUTS_DIR / input_id

    if not file_path.exists():
        return None

    try:
        return json.loads(file_path.read_text(encoding='utf-8'))
    except Exception as e:
        _log_debug("Failed to read blocked input", {"id": input_id, "error": str(e)})
        return None


def mark_as_decomposed(input_id: str, decomposition_result: Dict[str, Any]) -> bool:
    """
    Update blocked input status after successful decomposition.

    Args:
        input_id: Blocked input ID
        decomposition_result: Decomposition result containing:
            - result_path: Path to decomposition result file
            - subtask_count: Number of subtasks created

    Returns:
        True if updated successfully, False otherwise
    """
    if not BLOCKED_INPUTS_DIR.exists():
        return False

    # Handle both with and without .json extension
    if not input_id.endswith(".json"):
        file_path = BLOCKED_INPUTS_DIR / f"{input_id}.json"
    else:
        file_path = BLOCKED_INPUTS_DIR / input_id

    if not file_path.exists():
        _log_debug("Blocked input not found for decomposition", {"id": input_id})
        return False

    try:
        data = json.loads(file_path.read_text(encoding='utf-8'))

        # Update status and decomposition info
        data["status"] = "decomposed"
        data["decomposition"] = {
            "decomposed_at": datetime.now().isoformat(),
            "result_path": decomposition_result.get("result_path", ""),
            "subtask_count": decomposition_result.get("subtask_count", 0)
        }

        # Write back atomically
        if _atomic_write(data, file_path):
            _log_debug("Blocked input marked as decomposed", {
                "id": input_id,
                "result_path": decomposition_result.get("result_path"),
                "subtask_count": decomposition_result.get("subtask_count")
            })
            return True
        return False

    except Exception as e:
        _log_debug("Failed to mark as decomposed", {"id": input_id, "error": str(e)})
        return False


def mark_as_restored(input_id: str) -> bool:
    """
    Mark blocked input as restored (user retrieved the input).

    Args:
        input_id: Blocked input ID

    Returns:
        True if updated successfully, False otherwise
    """
    if not BLOCKED_INPUTS_DIR.exists():
        return False

    if not input_id.endswith(".json"):
        file_path = BLOCKED_INPUTS_DIR / f"{input_id}.json"
    else:
        file_path = BLOCKED_INPUTS_DIR / input_id

    if not file_path.exists():
        return False

    try:
        data = json.loads(file_path.read_text(encoding='utf-8'))
        data["status"] = "restored"
        return _atomic_write(data, file_path)
    except Exception as e:
        _log_debug("Failed to mark as restored", {"id": input_id, "error": str(e)})
        return False


def cleanup_expired_inputs() -> Dict[str, Any]:
    """
    Remove expired blocked inputs.

    Called by:
    1. session_end.py hook
    2. Manual cleanup script
    3. Automatically when file count limit is reached

    Returns:
        {"cleaned": int, "remaining": int, "errors": list}
    """
    if not BLOCKED_INPUTS_DIR.exists():
        return {"cleaned": 0, "remaining": 0, "errors": []}

    now = datetime.now()
    cutoff = now.timestamp() - (BLOCKED_INPUT_RETENTION_HOURS * 3600)

    cleaned = 0
    errors = []

    for file in BLOCKED_INPUTS_DIR.glob("bi-*.json"):
        try:
            # Check file age
            if file.stat().st_mtime < cutoff:
                # Read to check status
                data = json.loads(file.read_text(encoding='utf-8'))

                # Don't delete if decomposition might be in progress
                current_status = data.get("status")

                if current_status == "blocked":
                    # Mark as expired first
                    data["status"] = "expired"
                    _atomic_write(data, file)

                # Delete expired, decomposed, or restored files
                if current_status in ("expired", "decomposed", "restored"):
                    file.unlink()
                    cleaned += 1
                    _log_debug("Cleaned up blocked input", {
                        "id": data.get("id"),
                        "status": current_status
                    })

        except Exception as e:
            errors.append({"file": str(file), "error": str(e)})

    remaining = len(list(BLOCKED_INPUTS_DIR.glob("bi-*.json")))

    result = {"cleaned": cleaned, "remaining": remaining, "errors": errors}
    _log_debug("Cleanup completed", result)

    return result


def get_user_input(input_id: str) -> Optional[str]:
    """
    Get just the user input text from a blocked input.

    Convenience function for decomposition tools.

    Args:
        input_id: Blocked input ID

    Returns:
        User input text if found, None otherwise
    """
    data = get_blocked_input(input_id)
    if data:
        return data.get("user_input")
    return None


# CLI interface
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Input Preserver CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # List command
    list_parser = subparsers.add_parser("list", help="List blocked inputs")
    list_parser.add_argument("--json", action="store_true", help="Output as JSON")

    # Get command
    get_parser = subparsers.add_parser("get", help="Get specific blocked input")
    get_parser.add_argument("input_id", help="Blocked input ID")
    get_parser.add_argument("--json", action="store_true", help="Output as JSON")

    # Cleanup command
    cleanup_parser = subparsers.add_parser("cleanup", help="Clean up expired inputs")

    args = parser.parse_args()

    if args.command == "list":
        inputs = get_blocked_inputs()
        if args.json:
            print(json.dumps(inputs, ensure_ascii=False, indent=2))
        else:
            if not inputs:
                print("No blocked inputs found.")
            else:
                print(f"{'ID':<45} {'Status':<12} {'Gran':<5} {'Preview'}")
                print("-" * 100)
                for inp in inputs[:20]:
                    print(f"{inp['id']:<45} {inp['status']:<12} {inp['granularity']}/5   {inp['input_preview']}")

    elif args.command == "get":
        data = get_blocked_input(args.input_id)
        if data is None:
            print(f"Blocked input not found: {args.input_id}", file=sys.stderr)
            sys.exit(1)
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            print(f"ID: {data['id']}")
            print(f"Status: {data['status']}")
            print(f"Timestamp: {data['timestamp']}")
            print(f"Granularity: {data['analysis']['granularity']}/5")
            print(f"Block Reason: {data['analysis']['block_reason']}")
            print(f"Input Length: {data['metadata']['input_length']} chars")
            print("\n--- User Input ---\n")
            print(data['user_input'])

    elif args.command == "cleanup":
        result = cleanup_expired_inputs()
        print(f"Cleaned: {result['cleaned']}")
        print(f"Remaining: {result['remaining']}")
        if result['errors']:
            print(f"Errors: {len(result['errors'])}")
            for err in result['errors']:
                print(f"  - {err['file']}: {err['error']}")

    else:
        parser.print_help()
