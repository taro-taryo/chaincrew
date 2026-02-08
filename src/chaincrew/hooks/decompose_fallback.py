#!/usr/bin/env python3
"""
Decompose Fallback Handler - H-010 Implementation

Handles fallback processing when task decomposition fails.
Called from inject_context.py when exit code 2 is returned and auto-routing is enabled.

Fallback Strategy (4 levels):
- Level 1: Retry (max 3 times, exponential backoff)
- Level 2: Simplified decomposition (fallback method)
- Level 3: Save input + offer skip option
- Level 4: Escalate to human (User Ops Coordinator)

Usage:
    python3 scripts/hooks/decompose_fallback.py <blocked_input_file>

    Or programmatically:
    from decompose_fallback import attempt_decomposition
    result = attempt_decomposition("/path/to/blocked_input.json")
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple, TypeVar

from chaincrew.paths import get_project_root

# Path setup
SCRIPT_DIR = Path(__file__).resolve().parent
BASE_PATH = get_project_root()
SCRIPTS_PATH = BASE_PATH / "scripts"
CONFIG_PATH = BASE_PATH / "config"
DATA_PATH = BASE_PATH / "data"

# Blocked inputs directory
BLOCKED_INPUTS_DIR = DATA_PATH / "tmp" / "blocked_inputs"
FALLBACK_RESULTS_DIR = DATA_PATH / "tmp" / "fallback_results"
AUDIT_LOG_DIR = DATA_PATH / "audit" / "fallback"

# Fallback configuration
FALLBACK_CONFIG_FILE = CONFIG_PATH / "rules" / "fallback-strategies.json"

# task_decomp.py path
TASK_DECOMP_SCRIPT = SCRIPTS_PATH / "task_decomp.py"

# Failsafe module
sys.path.insert(0, str(SCRIPT_DIR))
try:
    from hook_failsafe import log_hook_error, ensure_directories
    FAILSAFE_AVAILABLE = True
except ImportError:
    FAILSAFE_AVAILABLE = False
    def ensure_directories():
        """Fallback directory creation"""
        BLOCKED_INPUTS_DIR.mkdir(parents=True, exist_ok=True)
        FALLBACK_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        AUDIT_LOG_DIR.mkdir(parents=True, exist_ok=True)

# Type variable for retry wrapper
T = TypeVar('T')


def load_fallback_config() -> Dict[str, Any]:
    """
    Load fallback strategy configuration.

    Returns:
        Configuration dictionary with retry settings, etc.
    """
    default_config = {
        "retry": {
            "max_retries": 3,
            "initial_delay_ms": 500,
            "max_delay_ms": 8000,
            "backoff_multiplier": 2.0
        },
        "simplified_decomposition": {
            "enabled": True,
            "max_subtasks": 5,
            "depth": "shallow"
        },
        "skip_option": {
            "enabled": True,
            "expiry_hours": 1,
            "audit_required": True
        },
        "escalation": {
            "enabled": True,
            "coordinator": "User Ops Coordinator",
            "notification_channel": "status/urgent.md"
        }
    }

    if FALLBACK_CONFIG_FILE.exists():
        try:
            config = json.loads(FALLBACK_CONFIG_FILE.read_text(encoding='utf-8'))
            # Merge with defaults
            for key in default_config:
                if key not in config:
                    config[key] = default_config[key]
            return config
        except (json.JSONDecodeError, IOError):
            pass

    return default_config


def log_fallback_attempt(
    input_file: str,
    level: int,
    action: str,
    success: bool,
    details: Dict[str, Any]
) -> None:
    """
    Log fallback attempt for audit purposes.

    Args:
        input_file: Path to the blocked input file
        level: Fallback level (1-4)
        action: Action taken (retry, simplified, skip, escalate)
        success: Whether the action succeeded
        details: Additional details
    """
    try:
        AUDIT_LOG_DIR.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now()
        log_entry = {
            "timestamp": timestamp.isoformat(),
            "input_file": input_file,
            "fallback_level": level,
            "action": action,
            "success": success,
            "details": details,
            "session_id": os.environ.get("SESSION_ID", "unknown"),
            "pid": os.getpid()
        }

        # Append to daily log file
        date_str = timestamp.strftime("%Y-%m-%d")
        log_file = AUDIT_LOG_DIR / f"fallback_{date_str}.jsonl"

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")

    except Exception:
        pass  # Logging failure should not break the fallback


def retry_with_backoff(
    func: Callable[..., T],
    max_retries: int = 3,
    initial_delay_ms: int = 500,
    max_delay_ms: int = 8000,
    backoff_multiplier: float = 2.0
) -> Tuple[bool, Optional[T], str]:
    """
    Retry a function with exponential backoff.

    Args:
        func: Function to retry (should return result on success, raise on failure)
        max_retries: Maximum number of retry attempts
        initial_delay_ms: Initial delay in milliseconds
        max_delay_ms: Maximum delay cap in milliseconds
        backoff_multiplier: Multiplier for exponential backoff

    Returns:
        Tuple of (success: bool, result: Optional[T], error_message: str)
    """
    delay_ms = initial_delay_ms
    last_error = ""

    for attempt in range(max_retries):
        try:
            result = func()
            return True, result, ""
        except Exception as e:
            last_error = str(e)

            if attempt < max_retries - 1:
                # Wait before next retry
                time.sleep(delay_ms / 1000.0)
                # Exponential backoff with cap
                delay_ms = min(int(delay_ms * backoff_multiplier), max_delay_ms)

    return False, None, last_error


def call_task_decomp(
    task: str,
    context: str = "",
    register: bool = True,
    depth: str = "standard"
) -> Tuple[bool, str]:
    """
    Call task_decomp.py subprocess.

    Args:
        task: Task description to decompose
        context: Additional context
        register: Whether to register results to queue
        depth: Decomposition depth (shallow, standard, deep)

    Returns:
        Tuple of (success: bool, output: str)
    """
    if not TASK_DECOMP_SCRIPT.exists():
        return False, f"task_decomp.py not found at {TASK_DECOMP_SCRIPT}"

    cmd = [
        sys.executable,
        str(TASK_DECOMP_SCRIPT),
        task,
        "--depth", depth
    ]

    if context:
        cmd.extend(["--context", context])

    if register:
        cmd.append("--register")

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=120,  # 2 minute timeout
            cwd=str(BASE_PATH)
        )

        output = result.stdout
        if result.returncode != 0:
            output += f"\nSTDERR: {result.stderr}"
            return False, output

        return True, output

    except subprocess.TimeoutExpired:
        return False, "Task decomposition timed out (120s)"
    except Exception as e:
        return False, f"Subprocess error: {e}"


def simplified_decomposition(user_input: str, config: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Perform simplified decomposition when full decomposition fails.

    This is a rule-based fallback that doesn't require external agents.
    It extracts obvious subtasks from the input text.

    Args:
        user_input: Original user input
        config: Simplified decomposition configuration

    Returns:
        Decomposition result dictionary
    """
    import re

    if config is None:
        config = {"max_subtasks": 5, "depth": "shallow"}

    max_subtasks = config.get("max_subtasks", 5)

    result = {
        "method": "simplified",
        "original_input": user_input,
        "subtasks": [],
        "warnings": [],
        "timestamp": datetime.now().isoformat()
    }

    # Extract numbered items (1. xxx, 2. xxx)
    numbered_pattern = r'(?:^|\n)\s*(\d+)[.)\s]+([^\n]+)'
    numbered_matches = re.findall(numbered_pattern, user_input)

    for _, item in numbered_matches[:max_subtasks]:
        result["subtasks"].append({
            "task": item.strip(),
            "source": "numbered_list",
            "priority": "P2"
        })

    # Extract bullet points (- xxx, * xxx)
    bullet_pattern = r'(?:^|\n)\s*[-*]\s+([^\n]+)'
    bullet_matches = re.findall(bullet_pattern, user_input)

    for item in bullet_matches[:max_subtasks - len(result["subtasks"])]:
        if item.strip() not in [t["task"] for t in result["subtasks"]]:
            result["subtasks"].append({
                "task": item.strip(),
                "source": "bullet_list",
                "priority": "P2"
            })

    # Extract verb phrases that indicate actions
    action_verbs = [
        "作成", "実装", "設計", "追加", "削除", "修正", "更新",
        "調査", "分析", "確認", "見直", "改善", "テスト", "検証",
        "レビュー", "公開", "投稿", "設定", "構築"
    ]

    for verb in action_verbs:
        if verb in user_input and len(result["subtasks"]) < max_subtasks:
            # Find context around the verb
            verb_pattern = rf'([^。、\n]*{verb}[^。、\n]*)'
            matches = re.findall(verb_pattern, user_input)
            for match in matches:
                task_text = match.strip()
                if (len(task_text) > 5 and
                    task_text not in [t["task"] for t in result["subtasks"]]):
                    result["subtasks"].append({
                        "task": task_text,
                        "source": "action_verb",
                        "priority": "P2"
                    })
                    break

    # If still no subtasks, create a single placeholder
    if not result["subtasks"]:
        result["subtasks"].append({
            "task": f"[要分解] {user_input[:100]}...",
            "source": "fallback",
            "priority": "P1"
        })
        result["warnings"].append("Could not extract subtasks, manual decomposition recommended")

    return result


def save_for_manual_processing(
    input_file_path: str,
    error: str,
    attempts: Dict[str, Any]
) -> str:
    """
    Save blocked input for manual processing (Level 3).

    Args:
        input_file_path: Path to the blocked input file
        error: Error message from failed attempts
        attempts: Record of all attempts made

    Returns:
        Path to the saved file
    """
    ensure_directories()
    FALLBACK_RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Load original input
    try:
        input_data = json.loads(Path(input_file_path).read_text(encoding='utf-8'))
    except Exception:
        input_data = {"file_path": input_file_path, "load_error": True}

    save_data = {
        "id": f"manual-{timestamp}",
        "status": "pending_manual",
        "created_at": datetime.now().isoformat(),
        "original_input": input_data,
        "error": error,
        "attempts": attempts,
        "skip_instructions": {
            "env_var": "SKIP_DECOMPOSE_BLOCK=1",
            "temp_file": str(BASE_PATH / ".skip_decompose"),
            "expiry": "1 hour"
        }
    }

    save_path = FALLBACK_RESULTS_DIR / f"manual_{timestamp}.json"
    save_path.write_text(json.dumps(save_data, ensure_ascii=False, indent=2), encoding='utf-8')

    return str(save_path)


def escalate_to_human(
    input_file_path: str,
    error: str,
    config: Dict[str, Any] = None
) -> str:
    """
    Escalate to human operator (Level 4).

    Creates an urgent notification for the User Ops Coordinator.

    Args:
        input_file_path: Path to the blocked input file
        error: Error message
        config: Escalation configuration

    Returns:
        Path to the escalation notification file
    """
    if config is None:
        config = {
            "coordinator": "User Ops Coordinator",
            "notification_channel": "status/urgent.md"
        }

    timestamp = datetime.now()
    notification_path = BASE_PATH / config.get("notification_channel", "status/urgent.md")
    notification_path.parent.mkdir(parents=True, exist_ok=True)

    # Load original input for context
    try:
        input_data = json.loads(Path(input_file_path).read_text(encoding='utf-8'))
        user_input_preview = input_data.get("user_input", "")[:200]
    except Exception:
        user_input_preview = f"[Could not load: {input_file_path}]"

    # Create or append to urgent notification
    notification_content = f"""
## URGENT: Task Decomposition Escalation

**Time:** {timestamp.isoformat()}
**For:** {config.get("coordinator", "User Ops Coordinator")}
**Status:** Requires human intervention

### Context
All automated fallback attempts have failed for the following input:

```
{user_input_preview}...
```

### Error
```
{error}
```

### Source File
`{input_file_path}`

### Required Action
1. Review the blocked input
2. Either:
   - Manually decompose the task
   - Use skip mechanism: `export SKIP_DECOMPOSE_BLOCK=1`
   - Reject the task with explanation

### Skip Instructions
```bash
# Temporary bypass (1 hour)
touch {BASE_PATH / ".skip_decompose"}

# Session bypass
export SKIP_DECOMPOSE_BLOCK=1
```

---
"""

    if notification_path.exists():
        existing = notification_path.read_text(encoding='utf-8')
        notification_path.write_text(existing + notification_content, encoding='utf-8')
    else:
        header = f"# Urgent Notifications\n\nGenerated: {timestamp.isoformat()}\n\n"
        notification_path.write_text(header + notification_content, encoding='utf-8')

    return str(notification_path)


def update_blocked_input_status(
    input_file_path: str,
    status: str,
    result: Dict[str, Any]
) -> bool:
    """
    Update the status of a blocked input file after processing.

    Args:
        input_file_path: Path to the blocked input file
        status: New status (processed, failed, escalated, skipped)
        result: Processing result details

    Returns:
        True if update succeeded
    """
    try:
        input_path = Path(input_file_path)
        if not input_path.exists():
            return False

        data = json.loads(input_path.read_text(encoding='utf-8'))
        data["status"] = status
        data["processed_at"] = datetime.now().isoformat()
        data["fallback_result"] = result

        input_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        return True

    except Exception:
        return False


def attempt_decomposition(input_file_path: str) -> Dict[str, Any]:
    """
    Main entry point for fallback processing.

    Attempts decomposition with progressive fallback levels:
    - Level 1: Retry with exponential backoff
    - Level 2: Simplified decomposition
    - Level 3: Save for manual processing
    - Level 4: Escalate to human

    Args:
        input_file_path: Path to the blocked input JSON file

    Returns:
        Result dictionary with status, level reached, and details
    """
    ensure_directories()
    config = load_fallback_config()

    result = {
        "input_file": input_file_path,
        "success": False,
        "level_reached": 0,
        "method": None,
        "output": None,
        "error": None,
        "timestamp": datetime.now().isoformat()
    }

    attempts = {
        "level_1_retry": [],
        "level_2_simplified": None,
        "level_3_saved": None,
        "level_4_escalated": None
    }

    # Load blocked input
    try:
        input_data = json.loads(Path(input_file_path).read_text(encoding='utf-8'))
        user_input = input_data.get("user_input", "")
        context = input_data.get("context", {})
    except Exception as e:
        result["error"] = f"Failed to load input file: {e}"
        log_fallback_attempt(input_file_path, 0, "load", False, {"error": str(e)})
        return result

    if not user_input:
        result["error"] = "No user_input found in blocked input file"
        return result

    # ===== Level 1: Retry with backoff =====
    result["level_reached"] = 1
    retry_config = config.get("retry", {})

    def decomp_func():
        success, output = call_task_decomp(
            task=user_input,
            context=json.dumps(context) if context else "",
            register=True,
            depth="standard"
        )
        if not success:
            raise RuntimeError(output)
        return output

    success, output, error = retry_with_backoff(
        decomp_func,
        max_retries=retry_config.get("max_retries", 3),
        initial_delay_ms=retry_config.get("initial_delay_ms", 500),
        max_delay_ms=retry_config.get("max_delay_ms", 8000),
        backoff_multiplier=retry_config.get("backoff_multiplier", 2.0)
    )

    attempts["level_1_retry"].append({
        "success": success,
        "output": output[:500] if output else None,
        "error": error
    })

    log_fallback_attempt(input_file_path, 1, "retry", success, {"error": error})

    if success:
        result["success"] = True
        result["method"] = "retry"
        result["output"] = output
        update_blocked_input_status(input_file_path, "processed", result)
        return result

    # ===== Level 2: Simplified decomposition =====
    result["level_reached"] = 2
    simplified_config = config.get("simplified_decomposition", {})

    if simplified_config.get("enabled", True):
        try:
            simplified_result = simplified_decomposition(user_input, simplified_config)
            attempts["level_2_simplified"] = simplified_result

            if simplified_result.get("subtasks"):
                result["success"] = True
                result["method"] = "simplified"
                result["output"] = simplified_result

                log_fallback_attempt(
                    input_file_path, 2, "simplified", True,
                    {"subtask_count": len(simplified_result["subtasks"])}
                )

                update_blocked_input_status(input_file_path, "processed", result)
                return result

        except Exception as e:
            log_fallback_attempt(input_file_path, 2, "simplified", False, {"error": str(e)})

    # ===== Level 3: Save for manual processing =====
    result["level_reached"] = 3
    skip_config = config.get("skip_option", {})

    if skip_config.get("enabled", True):
        try:
            saved_path = save_for_manual_processing(input_file_path, error, attempts)
            attempts["level_3_saved"] = saved_path

            result["method"] = "saved_for_manual"
            result["output"] = {
                "saved_path": saved_path,
                "skip_available": True
            }

            log_fallback_attempt(input_file_path, 3, "save", True, {"saved_path": saved_path})
            update_blocked_input_status(input_file_path, "pending_manual", result)

        except Exception as e:
            log_fallback_attempt(input_file_path, 3, "save", False, {"error": str(e)})

    # ===== Level 4: Escalate to human =====
    result["level_reached"] = 4
    escalation_config = config.get("escalation", {})

    if escalation_config.get("enabled", True):
        try:
            escalation_path = escalate_to_human(input_file_path, error, escalation_config)
            attempts["level_4_escalated"] = escalation_path

            result["method"] = "escalated"
            result["output"] = {
                "notification_path": escalation_path,
                "coordinator": escalation_config.get("coordinator", "User Ops Coordinator")
            }

            log_fallback_attempt(input_file_path, 4, "escalate", True, {"path": escalation_path})
            update_blocked_input_status(input_file_path, "escalated", result)

        except Exception as e:
            result["error"] = f"Escalation failed: {e}"
            log_fallback_attempt(input_file_path, 4, "escalate", False, {"error": str(e)})

    return result


def main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Fallback handler for task decomposition failures",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Fallback Levels:
  1. Retry with exponential backoff (3 attempts)
  2. Simplified rule-based decomposition
  3. Save input for manual processing + offer skip
  4. Escalate to User Ops Coordinator

Examples:
  python3 decompose_fallback.py /path/to/blocked_input.json
  python3 decompose_fallback.py --test
"""
    )

    parser.add_argument(
        "input_file",
        nargs="?",
        help="Path to blocked input JSON file"
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Run self-test"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be done without executing"
    )

    args = parser.parse_args()

    if args.test:
        # Self-test
        print("[decompose_fallback] Running self-test...")

        # Test simplified decomposition
        test_input = """
        以下のタスクを実行してください:
        1. データベースのバックアップを作成する
        2. APIエンドポイントを実装する
        3. テストを書く
        - ドキュメントを更新
        - コードレビューを依頼
        """
        result = simplified_decomposition(test_input)
        print(f"  Simplified decomposition: {len(result['subtasks'])} subtasks found")
        for st in result['subtasks']:
            print(f"    - [{st['source']}] {st['task']}")

        # Test config loading
        config = load_fallback_config()
        print(f"  Config loaded: {list(config.keys())}")

        print("[decompose_fallback] Self-test complete")
        return 0

    if not args.input_file:
        parser.print_help()
        return 1

    input_path = Path(args.input_file)
    if not input_path.exists():
        print(f"[ERROR] Input file not found: {args.input_file}", file=sys.stderr)
        return 1

    if args.dry_run:
        print(f"[DRY-RUN] Would process: {args.input_file}")
        config = load_fallback_config()
        print(f"[DRY-RUN] Retry config: max_retries={config['retry']['max_retries']}")
        print(f"[DRY-RUN] Simplified enabled: {config['simplified_decomposition']['enabled']}")
        print(f"[DRY-RUN] Escalation enabled: {config['escalation']['enabled']}")
        return 0

    # Run fallback processing
    print(f"[decompose_fallback] Processing: {args.input_file}")
    result = attempt_decomposition(args.input_file)

    print(f"[decompose_fallback] Result:")
    print(f"  Success: {result['success']}")
    print(f"  Level reached: {result['level_reached']}")
    print(f"  Method: {result['method']}")

    if result['error']:
        print(f"  Error: {result['error']}", file=sys.stderr)

    # Output result as JSON for programmatic use
    print("\n" + json.dumps(result, ensure_ascii=False, indent=2))

    return 0 if result['success'] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        if FAILSAFE_AVAILABLE:
            log_hook_error("Fallback", "decompose_fallback.py", e, os.getcwd())
        else:
            print(f"[FALLBACK ERROR] {e}", file=sys.stderr)
        sys.exit(1)
