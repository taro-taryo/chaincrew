#!/usr/bin/env python3
"""
Checkpoint Manager Module

Manages session state checkpoints for crash recovery.
Saves lightweight state snapshots after each tool execution,
enabling recovery when sessions are interrupted (500 errors, crashes, etc.).

Usage:
    from checkpoint import CheckpointManager

    mgr = CheckpointManager()

    # Save checkpoint after tool execution
    checkpoint_id = mgr.save_checkpoint({
        "current_task": "task_123",
        "modified_files": ["src/main.py"],
        "pending_operations": [],
        "context_snapshot": {"tool_name": "Edit", "file_path": "src/main.py"}
    })

    # On session start, check for crash
    if mgr.detect_crash():
        state = mgr.load_latest_checkpoint()
        # Restore state...

    # On clean exit
    mgr.mark_clean_exit()
    mgr.cleanup_old_checkpoints()

Design document: /docs/plans/CRITICAL-005-implementation-plan.md
Related: CRITICAL-005 (Session state preservation)
"""

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from chaincrew.paths import get_project_root

# Path configuration
BASE_PATH = get_project_root()
DATA_PATH = BASE_PATH / "data"
CHECKPOINT_DIR = DATA_PATH / "session" / "checkpoints"

# Limits
CHECKPOINT_RETENTION_HOURS = 24
CHECKPOINT_MAX_FILES = 100

# Debug logging
HOOK_LOG_DIR = BASE_PATH / "logs" / "hooks" / "checkpoint"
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


class CheckpointManager:
    """
    Manages session state checkpoints for crash recovery.

    Checkpoints are saved after each tool execution (Edit, Write, Task)
    and used to detect/recover from session crashes.
    """

    VERSION = "1.0"

    def __init__(self, session_id: str = None):
        """
        Initialize CheckpointManager.

        Args:
            session_id: Session identifier. If None, uses SESSION_ID env var.
        """
        self.session_id = session_id or os.environ.get("SESSION_ID", "unknown")
        self._session_hash = hashlib.sha256(
            self.session_id.encode()
        ).hexdigest()[:8]

        # Ensure checkpoint directory exists
        CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)

    def _generate_checkpoint_id(self) -> str:
        """
        Generate unique checkpoint ID.

        Returns:
            ID in format: cp-{YYYYMMDD}_{HHMMSS}_{session_hash}
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"cp-{timestamp}_{self._session_hash}"

    def _get_session_checkpoint_file(self) -> Path:
        """
        Get path to current session's checkpoint file.

        Returns:
            Path to checkpoint file
        """
        return CHECKPOINT_DIR / f"session_{self._session_hash}_latest.json"

    def save_checkpoint(
        self,
        state: Dict[str, Any],
        hook_source: str = "unknown",
        tool_name: str = "unknown",
        file_path: str = None
    ) -> Optional[str]:
        """
        Save a checkpoint with current state.

        Args:
            state: State dictionary containing:
                - current_task: Optional[str] - Current task ID
                - modified_files: List[str] - Recently modified files
                - pending_operations: List[dict] - Pending operations
                - context_snapshot: dict - Additional context
            hook_source: Hook that triggered save ("post_edit", "post_task")
            tool_name: Tool that was executed ("Edit", "Write", "Task")
            file_path: File that was modified (if applicable)

        Returns:
            Checkpoint ID if successful, None otherwise
        """
        try:
            checkpoint_id = self._generate_checkpoint_id()
            now = datetime.now(timezone.utc)

            checkpoint_data = {
                "id": checkpoint_id,
                "version": self.VERSION,
                "timestamp": now.isoformat(),
                "session_id": self.session_id,
                "state": {
                    "current_task": state.get("current_task"),
                    "modified_files": state.get("modified_files", []),
                    "pending_operations": state.get("pending_operations", []),
                    "context_snapshot": state.get("context_snapshot", {}),
                    "task_progress": state.get("task_progress")  # 進捗スナップショット
                },
                "metadata": {
                    "hook_source": hook_source,
                    "tool_name": tool_name,
                    "file_path": file_path,
                    "cwd": os.getcwd(),
                    "pid": os.getpid()
                },
                "exit_status": "running"
            }

            # Save to session-specific file (overwrite)
            checkpoint_file = self._get_session_checkpoint_file()
            if _atomic_write(checkpoint_data, checkpoint_file):
                _log_debug("Checkpoint saved", {
                    "id": checkpoint_id,
                    "hook_source": hook_source,
                    "tool_name": tool_name
                })
                return checkpoint_id
            return None

        except Exception as e:
            _log_debug("Failed to save checkpoint", {"error": str(e)})
            return None

    def load_latest_checkpoint(self) -> Optional[Dict[str, Any]]:
        """
        Load the latest checkpoint for current session.

        Returns:
            Checkpoint data if found, None otherwise
        """
        checkpoint_file = self._get_session_checkpoint_file()

        if not checkpoint_file.exists():
            return None

        try:
            data = json.loads(checkpoint_file.read_text(encoding='utf-8'))
            _log_debug("Checkpoint loaded", {"id": data.get("id")})
            return data
        except Exception as e:
            _log_debug("Failed to load checkpoint", {"error": str(e)})
            return None

    def mark_clean_exit(self) -> bool:
        """
        Mark current session as cleanly exited.

        This should be called by session_end.py to indicate
        the session ended normally (not crashed).

        Returns:
            True if marked successfully, False otherwise
        """
        checkpoint_file = self._get_session_checkpoint_file()

        if not checkpoint_file.exists():
            # No checkpoint to mark - create a clean exit marker
            clean_data = {
                "id": f"cp-clean_{self._session_hash}",
                "version": self.VERSION,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "session_id": self.session_id,
                "state": None,
                "metadata": {
                    "hook_source": "session_end",
                    "tool_name": None,
                    "file_path": None
                },
                "exit_status": "clean"
            }
            return _atomic_write(clean_data, checkpoint_file)

        try:
            data = json.loads(checkpoint_file.read_text(encoding='utf-8'))
            data["exit_status"] = "clean"
            data["clean_exit_time"] = datetime.now(timezone.utc).isoformat()

            if _atomic_write(data, checkpoint_file):
                _log_debug("Clean exit marked", {"id": data.get("id")})
                return True
            return False

        except Exception as e:
            _log_debug("Failed to mark clean exit", {"error": str(e)})
            return False

    def detect_crash(self) -> bool:
        """
        Detect if previous session crashed (did not exit cleanly).

        Returns:
            True if crash detected, False if clean exit or no checkpoint
        """
        checkpoint_file = self._get_session_checkpoint_file()

        if not checkpoint_file.exists():
            return False

        try:
            data = json.loads(checkpoint_file.read_text(encoding='utf-8'))
            exit_status = data.get("exit_status", "unknown")

            # "running" means session was interrupted without clean exit
            is_crash = exit_status == "running"

            if is_crash:
                _log_debug("Crash detected", {
                    "checkpoint_id": data.get("id"),
                    "timestamp": data.get("timestamp")
                })

            return is_crash

        except Exception as e:
            _log_debug("Failed to detect crash", {"error": str(e)})
            return False

    def cleanup_old_checkpoints(self) -> Dict[str, Any]:
        """
        Remove old checkpoint files.

        Removes:
        - Files older than CHECKPOINT_RETENTION_HOURS
        - Files beyond CHECKPOINT_MAX_FILES limit

        Returns:
            {"cleaned": int, "remaining": int, "errors": list}
        """
        if not CHECKPOINT_DIR.exists():
            return {"cleaned": 0, "remaining": 0, "errors": []}

        cutoff = datetime.now().timestamp() - (CHECKPOINT_RETENTION_HOURS * 3600)
        cleaned = 0
        errors = []

        # Get all checkpoint files sorted by modification time
        checkpoint_files = sorted(
            CHECKPOINT_DIR.glob("session_*.json"),
            key=lambda f: f.stat().st_mtime
        )

        # Keep current session's file
        current_file = self._get_session_checkpoint_file()

        for file in checkpoint_files:
            try:
                # Skip current session's file
                if file == current_file:
                    continue

                # Check file age
                if file.stat().st_mtime < cutoff:
                    file.unlink()
                    cleaned += 1
                    _log_debug("Cleaned up old checkpoint", {"file": str(file)})

            except Exception as e:
                errors.append({"file": str(file), "error": str(e)})

        # Enforce max file limit
        remaining_files = list(CHECKPOINT_DIR.glob("session_*.json"))
        if len(remaining_files) > CHECKPOINT_MAX_FILES:
            # Sort by mtime and delete oldest
            remaining_files.sort(key=lambda f: f.stat().st_mtime)
            to_delete = remaining_files[:len(remaining_files) - CHECKPOINT_MAX_FILES]

            for file in to_delete:
                if file == current_file:
                    continue
                try:
                    file.unlink()
                    cleaned += 1
                except Exception as e:
                    errors.append({"file": str(file), "error": str(e)})

        remaining = len(list(CHECKPOINT_DIR.glob("session_*.json")))
        result = {"cleaned": cleaned, "remaining": remaining, "errors": errors}

        _log_debug("Cleanup completed", result)
        return result

    def get_recovery_summary(self) -> Optional[Dict[str, Any]]:
        """
        Get a summary of recovery information for display.

        Returns:
            Summary dict or None if no recovery needed
        """
        if not self.detect_crash():
            return None

        checkpoint = self.load_latest_checkpoint()
        if not checkpoint:
            return None

        state = checkpoint.get("state", {})
        metadata = checkpoint.get("metadata", {})

        return {
            "timestamp": checkpoint.get("timestamp"),
            "current_task": state.get("current_task"),
            "modified_files_count": len(state.get("modified_files", [])),
            "modified_files": state.get("modified_files", [])[:5],  # First 5
            "last_tool": metadata.get("tool_name"),
            "last_file": metadata.get("file_path"),
            "context": state.get("context_snapshot", {}),
            "task_progress": state.get("task_progress")  # 進捗スナップショット
        }


# Singleton instance for easy import
_manager_instance: Optional[CheckpointManager] = None


def get_checkpoint_manager() -> CheckpointManager:
    """
    Get singleton CheckpointManager instance.

    Returns:
        CheckpointManager instance
    """
    global _manager_instance
    if _manager_instance is None:
        _manager_instance = CheckpointManager()
    return _manager_instance


# CLI interface
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Checkpoint Manager CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # Save command (for testing)
    save_parser = subparsers.add_parser("save", help="Save test checkpoint")
    save_parser.add_argument("--task", help="Current task ID")
    save_parser.add_argument("--file", help="Modified file")

    # Load command
    load_parser = subparsers.add_parser("load", help="Load latest checkpoint")
    load_parser.add_argument("--json", action="store_true", help="Output as JSON")

    # Detect command
    detect_parser = subparsers.add_parser("detect", help="Detect crash")

    # Mark clean command
    mark_parser = subparsers.add_parser("mark-clean", help="Mark clean exit")

    # Cleanup command
    cleanup_parser = subparsers.add_parser("cleanup", help="Cleanup old checkpoints")

    # Status command
    status_parser = subparsers.add_parser("status", help="Show checkpoint status")

    args = parser.parse_args()

    mgr = CheckpointManager()

    if args.command == "save":
        state = {
            "current_task": args.task,
            "modified_files": [args.file] if args.file else [],
            "pending_operations": [],
            "context_snapshot": {}
        }
        checkpoint_id = mgr.save_checkpoint(
            state,
            hook_source="cli",
            tool_name="test",
            file_path=args.file
        )
        if checkpoint_id:
            print(f"Checkpoint saved: {checkpoint_id}")
        else:
            print("Failed to save checkpoint")

    elif args.command == "load":
        data = mgr.load_latest_checkpoint()
        if data:
            if args.json:
                print(json.dumps(data, ensure_ascii=False, indent=2))
            else:
                print(f"ID: {data['id']}")
                print(f"Timestamp: {data['timestamp']}")
                print(f"Exit Status: {data['exit_status']}")
                state = data.get('state', {})
                if state:
                    print(f"Current Task: {state.get('current_task')}")
                    print(f"Modified Files: {state.get('modified_files')}")
        else:
            print("No checkpoint found")

    elif args.command == "detect":
        if mgr.detect_crash():
            print("CRASH DETECTED - Previous session did not exit cleanly")
            summary = mgr.get_recovery_summary()
            if summary:
                print(f"  Last checkpoint: {summary['timestamp']}")
                print(f"  Current task: {summary['current_task']}")
                print(f"  Modified files: {summary['modified_files_count']}")
        else:
            print("No crash detected - Previous session exited cleanly")

    elif args.command == "mark-clean":
        if mgr.mark_clean_exit():
            print("Clean exit marked")
        else:
            print("Failed to mark clean exit")

    elif args.command == "cleanup":
        result = mgr.cleanup_old_checkpoints()
        print(f"Cleaned: {result['cleaned']}")
        print(f"Remaining: {result['remaining']}")
        if result['errors']:
            print(f"Errors: {len(result['errors'])}")

    elif args.command == "status":
        checkpoint_file = mgr._get_session_checkpoint_file()
        print(f"Session ID: {mgr.session_id}")
        print(f"Session Hash: {mgr._session_hash}")
        print(f"Checkpoint File: {checkpoint_file}")
        print(f"File Exists: {checkpoint_file.exists()}")

        if checkpoint_file.exists():
            data = mgr.load_latest_checkpoint()
            if data:
                print(f"Exit Status: {data.get('exit_status')}")
                print(f"Last Update: {data.get('timestamp')}")

    else:
        parser.print_help()
