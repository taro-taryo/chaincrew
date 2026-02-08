# Exit Code Specification for Hook Enforcement System

## Overview

This document defines the exit code patterns for the hook enforcement system in `inject_context.py`. The goal is to provide finer-grained status codes that enable appropriate handling of various hook outcomes.

---

## 1. Exit Code Definitions

### Exit Code Summary Table

| Code | Name | Category | Description | User Input | Auto-Routing |
|------|------|----------|-------------|------------|--------------|
| 0 | SUCCESS | Normal | No blocking, task can proceed | Preserved | None |
| 1 | WARNING | Normal | Partial success with advisory | Preserved | None |
| 2 | BLOCK_DECOMPOSITION | Block | Task decomposition required | **Saved** | task_decomp.py |
| 3 | RETRYABLE_ERROR | Error | Temporary failure, can retry | Preserved | Retry mechanism |
| 4 | FATAL_ERROR | Error | Manual intervention required | Preserved | Bug report |

---

### 1.1 Exit Code 0: SUCCESS

**Definition:** The hook completed successfully with no issues. Task execution can proceed normally.

**Triggers:**
- Task analysis score < threshold (not a complex task)
- Granularity score <= 2 (simple, direct task)
- Skip mechanism active (emergency bypass in effect)
- No strategy keyword violations detected

**Behavior:**
```
+------------------+     +-----------------+     +------------------+
|  User Input      | --> |  inject_context | --> |  Claude Code     |
+------------------+     |  exit_code = 0  |     |  (task proceeds) |
                         +-----------------+     +------------------+
```

**Output Example:**
```
[TASK_ANALYSIS]
  Type: new_task
  Granularity: 2/5
  Recommended: execute_directly
  -> Can be executed directly
```

**Integration:** No changes required in Claude Code. Standard flow continues.

---

### 1.2 Exit Code 1: WARNING

**Definition:** Task can proceed, but there are advisory notices that should be considered. This is a "soft block" that informs but does not prevent execution.

**Triggers:**
- Granularity score = 3 (medium complexity, decomposition beneficial but not required)
- Strategy keyword warnings (not blocks)
- Partial match on exclusion patterns
- Task confidence between 0.3 and 0.5 (uncertain task intent)

**Behavior:**
```
+------------------+     +-----------------+     +------------------+
|  User Input      | --> |  inject_context | --> |  Claude Code     |
+------------------+     |  exit_code = 1  |     |  (shows warning, |
                         |  [WARNINGS]     |     |   then proceeds) |
                         +-----------------+     +------------------+
```

**Output Example:**
```
[WARNING] Consider task decomposition
  Granularity: 3/5
  Confidence: 0.45

[STRATEGY_WARN] "詳しく説明します" detected (teacher_tone, MEDIUM)
  -> Alternative: "シェアする / 一緒に考える"

[PROCEED] Task will continue, but consider the above advisories.
```

**Integration Points:**
- Claude Code should display warnings prominently
- User can acknowledge and continue
- Warnings logged for pattern analysis

---

### 1.3 Exit Code 2: BLOCK_DECOMPOSITION

**Definition:** Task execution is blocked because decomposition is required. User input is saved and auto-routing to task_decomp.py is triggered.

**Triggers (ALL must be met):**
- Task confidence >= 0.7 (clearly a task)
- Granularity >= 4 (complex, multi-step task)
- Task type = "new_task" (not additional instruction or clarification)
- No skip mechanism active

**OR:**
- Strategy keyword block triggered (severity = CRITICAL in current phase)

**Behavior:**
```
+------------------+     +-----------------+     +--------------------+
|  User Input      | --> |  inject_context | --> |  [BLOCKED]         |
+------------------+     |  exit_code = 2  |     |  Input saved to    |
                         |  save_input()   |     |  pending/ua-*.json |
                         +-----------------+     +--------------------+
                                                          |
                                                          v
                                                 +--------------------+
                                                 |  task_decomp.py    |
                                                 |  (auto-triggered)  |
                                                 +--------------------+
                                                          |
                                                          v
                                                 +--------------------+
                                                 |  Decomposed tasks  |
                                                 |  -> queue.md       |
                                                 +--------------------+
```

**Output Example:**
```
[DECOMPOSE_QUEUED] Task queued for decomposition
  -> File: data/tasks/pending/ua-20260203_153000.json

[BLOCKED] Task decomposition required before execution.
  Granularity: 4/5
  Confidence: 85%

[OPTIONS]
  1. Run decomposition: python3 scripts/task_decomp.py "<task>" --register
  2. Use a flow command: /flow-content, /flow-research, /assign
  3. Ask clarifying questions or explore files

[EMERGENCY BYPASS]
  export SKIP_DECOMPOSE_BLOCK=1  # for current session
  touch /path/to/project/.skip_decompose  # expires in 1 hour

[NOTE] All bypasses are logged for audit purposes.
```

**Post-Block Routing:**
1. User input saved to `data/tasks/pending/ua-{timestamp}.json`
2. Optional: Auto-trigger task_decomp.py with --register flag
3. Decomposed tasks written to queue.md
4. Original complex task archived to `data/tasks/processed/`

**Integration Points:**
- `inject_context.py` Line 1195-1236: Block enforcement logic
- `task_decomp.py`: Receives saved input, performs decomposition
- `queue.md`: Receives decomposed subtasks

---

### 1.4 Exit Code 3: RETRYABLE_ERROR

**Definition:** A temporary error occurred that may be resolved by retrying. This is distinct from a block (code 2) because the issue is technical, not task-related.

**Triggers:**
- File system errors (temporary permission issues)
- JSON parsing errors on configuration files
- Network timeout (if hook accesses external resources)
- Race condition in reading/writing shared state files

**Behavior:**
```
+------------------+     +-----------------+     +--------------------+
|  User Input      | --> |  inject_context | --> |  exit_code = 3     |
+------------------+     |  (error occurs) |     |  [RETRYABLE_ERROR] |
                         +-----------------+     +--------------------+
                                                          |
                                                          v
                                                 +--------------------+
                                                 |  Retry Mechanism   |
                                                 |  (exponential      |
                                                 |   backoff)         |
                                                 +--------------------+
                                                          |
                              +---------------------------+---------------------------+
                              |                           |                           |
                        [Retry 1]                   [Retry 2]                   [Max Retries]
                              |                           |                           |
                              v                           v                           v
                        (attempt)                   (attempt)                   exit_code = 4
```

**Output Example:**
```
[RETRYABLE_ERROR] Temporary failure encountered
  Error: Permission denied reading config/rules/strategy_keywords.json
  Retry: 1/3

[RETRY_HINT] Will retry in 2 seconds...
```

**Retry Mechanism Design:**
```python
MAX_RETRIES = 3
RETRY_DELAYS = [1, 2, 4]  # seconds, exponential backoff

def execute_with_retry(func, *args, **kwargs):
    """Execute function with retry on exit code 3"""
    for attempt in range(MAX_RETRIES):
        exit_code = func(*args, **kwargs)
        if exit_code != 3:
            return exit_code
        if attempt < MAX_RETRIES - 1:
            time.sleep(RETRY_DELAYS[attempt])
    return 4  # Escalate to fatal after max retries
```

**Integration Points:**
- Wrapper function in Claude Code hook executor
- Retry state NOT persisted (per-execution only)
- After max retries, escalate to exit code 4

---

### 1.5 Exit Code 4: FATAL_ERROR

**Definition:** A non-recoverable error that requires manual intervention. The hook cannot complete its function and automatic recovery is not possible.

**Triggers:**
- Configuration files missing AND cannot be recreated
- Exit code 3 exhausted all retries
- Critical dependency unavailable (e.g., required module import fails)
- Data corruption detected (e.g., invalid JSON in task_stack.json)
- Unhandled exception that escapes failsafe wrapper

**Behavior:**
```
+------------------+     +-----------------+     +--------------------+
|  User Input      | --> |  inject_context | --> |  exit_code = 4     |
+------------------+     |  (fatal error)  |     |  [FATAL_ERROR]     |
                         +-----------------+     +--------------------+
                                                          |
                                                          v
                                                 +--------------------+
                                                 |  Bug Report Auto-  |
                                                 |  generated via     |
                                                 |  hook_failsafe.py  |
                                                 +--------------------+
                                                          |
                                                          v
                                                 +--------------------+
                                                 |  data/tasks/       |
                                                 |  pending/          |
                                                 |  hook-error-*.json |
                                                 +--------------------+
```

**Output Example:**
```
[FATAL_ERROR] Manual intervention required
  Error: Unable to load critical configuration
  Details: config/rules/strategy_keywords.json - File corrupted

[AUTO_REPORT] Bug report generated: hook-error-20260203_153000

[RECOVERY_HINT]
  1. Check file integrity: cat config/rules/strategy_keywords.json | jq .
  2. Restore from backup: git checkout config/rules/strategy_keywords.json
  3. If problem persists, disable hook: export DISABLE_HOOK_BLOCKING=1

[CONTINUE?] Task will proceed without hook protection.
```

**Distinction from Exit Code 2:**

| Aspect | Exit Code 2 (Block) | Exit Code 4 (Fatal) |
|--------|---------------------|---------------------|
| Cause | Task is too complex | System error |
| User Input | Saved for decomposition | Preserved (not saved) |
| Resolution | Run task_decomp.py | Fix system issue |
| Automatic Recovery | Yes (via decomposition) | No (manual required) |
| Should Block Task? | Yes | No (fail-open) |

**Integration Points:**
- `hook_failsafe.py`: Catches exceptions, generates bug reports
- `data/tasks/pending/hook-error-*.json`: Error reports
- `logs/hooks/errors/`: Detailed error logs

---

## 2. State Transition Diagram

```
                              +------------------+
                              |   User Input     |
                              +------------------+
                                       |
                                       v
                              +------------------+
                              |  inject_context  |
                              |  .py main()      |
                              +------------------+
                                       |
                       +---------------+---------------+
                       |               |               |
                  [Analysis]     [Error]          [Exception]
                       |               |               |
                       v               v               v
              +----------------+  +--------+    +------------+
              | Task Intent &  |  | Retry? |    | Failsafe   |
              | Granularity    |  +--------+    | Handler    |
              +----------------+       |        +------------+
                       |               |               |
         +-------------+-------------+ |               |
         |             |             | |               |
    [Simple]     [Medium]      [Complex] |             |
    gran<=2      gran=3        gran>=4   |             |
         |             |             |   |             |
         v             v             v   v             v
    +---------+  +---------+  +---------+ +---------+ +---------+
    | EXIT 0  |  | EXIT 1  |  | EXIT 2  | | EXIT 3  | | EXIT 4  |
    | SUCCESS |  | WARNING |  | BLOCK   | | RETRY   | | FATAL   |
    +---------+  +---------+  +---------+ +---------+ +---------+
         |             |             |         |           |
         v             v             |         |           v
    +---------+  +---------+         |         |     +---------+
    |  Task   |  |  Task   |         |         |     | Bug     |
    | Proceed |  | Proceed |         |    +----+     | Report  |
    +---------+  | (warn)  |         |    |          +---------+
                 +---------+         v    v               |
                              +--------------+            v
                              | Input Saved  |<-----+  +---------+
                              | to pending/  |      |  | Manual  |
                              +--------------+      |  | Fix     |
                                     |              |  +---------+
                                     v              |
                              +--------------+      |
                              | task_decomp  |------+
                              | .py          |  (if fails)
                              +--------------+
                                     |
                                     v
                              +--------------+
                              | Subtasks     |
                              | -> queue.md  |
                              +--------------+
                                     |
                                     v
                              +--------------+
                              | Resume with  |
                              | EXIT 0       |
                              +--------------+
```

---

## 3. Detailed State Transitions

### 3.1 From EXIT 0 (SUCCESS)

| From | Trigger | To | Action |
|------|---------|----|----- --|
| 0 | N/A | Terminal | Task proceeds normally |

### 3.2 From EXIT 1 (WARNING)

| From | Trigger | To | Action |
|------|---------|----|----- --|
| 1 | User acknowledges | Terminal | Task proceeds with warning logged |
| 1 | User requests decomposition | Manual | User runs task_decomp.py |

### 3.3 From EXIT 2 (BLOCK)

| From | Trigger | To | Action |
|------|---------|----|----- --|
| 2 | task_decomp.py succeeds | 0 | Subtasks queued, original archived |
| 2 | task_decomp.py fails | 4 | Error escalation, bug report |
| 2 | Skip mechanism activated | 0 | Bypass logged, task proceeds |
| 2 | User provides clarification | Re-evaluate | Re-analyze with new context |

### 3.4 From EXIT 3 (RETRYABLE)

| From | Trigger | To | Action |
|------|---------|----|----- --|
| 3 | Retry succeeds | 0 or 1 | Normal flow resumes |
| 3 | Retry fails (< max) | 3 | Increment counter, backoff delay |
| 3 | Max retries exhausted | 4 | Escalate to fatal |

### 3.5 From EXIT 4 (FATAL)

| From | Trigger | To | Action |
|------|---------|----|----- --|
| 4 | Manual fix applied | Re-run | User re-executes hook |
| 4 | Failsafe bypass | 0 | DISABLE_HOOK_BLOCKING=1 |

---

## 4. Integration Points in inject_context.py

### 4.1 Current Code Mapping

| Line Range | Current Code | Exit Code Usage |
|------------|--------------|-----------------|
| 1132 | `exit_code = 0` | Initial state |
| 1205-1210 | `should_hard_block` check | Determines EXIT 2 |
| 1211-1236 | Block enforcement | Sets EXIT 2 |
| 1276-1287 | Exception handler | Currently returns 0, should return 4 |

### 4.2 Proposed Changes

```python
# Constants at module level (add after line 54)
EXIT_SUCCESS = 0
EXIT_WARNING = 1
EXIT_BLOCK_DECOMPOSITION = 2
EXIT_RETRYABLE_ERROR = 3
EXIT_FATAL_ERROR = 4

# Warning logic (add in main() around line 1190)
if granularity == 3 and task_analysis.get("confidence", 0) >= 0.5:
    output.append("[WARNING] Consider task decomposition")
    output.append(f"  Granularity: {granularity}/5")
    exit_code = EXIT_WARNING

# Block logic (modify lines 1205-1236)
should_hard_block = (
    granularity >= 4 and
    task_analysis.get("confidence", 0) >= 0.7 and
    task_analysis.get("type") == "new_task"
)

if should_hard_block or strategy_block_triggered:
    skip_active, skip_type = check_skip_mechanisms()

    if skip_active:
        output.append(f"[SKIP_USED] Bypass active ({skip_type})")
        log_skip_usage(skip_type, user_input, task_analysis, granularity)
        # exit_code remains 0 or 1
    else:
        output.append("[BLOCKED] Task decomposition required")
        exit_code = EXIT_BLOCK_DECOMPOSITION

# Retryable error (add new function)
def execute_with_retry_handling(func):
    """Decorator for retryable operations"""
    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except (IOError, OSError) as e:
            # File system errors are retryable
            return EXIT_RETRYABLE_ERROR, str(e)
        except json.JSONDecodeError as e:
            # Config parsing errors might be retryable
            return EXIT_RETRYABLE_ERROR, str(e)
    return wrapper

# Fatal error handling (modify lines 1276-1287)
if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        if FAILSAFE_AVAILABLE:
            log_hook_error("UserPromptSubmit", "inject_context.py", e, os.getcwd())
        print(f"[FATAL_ERROR] {e}", file=sys.stderr)
        sys.exit(EXIT_FATAL_ERROR)  # Changed from 0 to 4
```

### 4.3 task_decomp.py Integration

```python
# In task_decomp.py, add status reporting

def process_pending_input(pending_file: Path) -> int:
    """
    Process a pending input file from inject_context.py block

    Returns:
        0: Success, tasks registered
        3: Retryable error (e.g., SDK unavailable temporarily)
        4: Fatal error (e.g., input file corrupted)
    """
    try:
        data = json.loads(pending_file.read_text())
        user_input = data.get("user_input", "")

        if not user_input:
            return EXIT_FATAL_ERROR

        # Run decomposition
        result = await main_async(args)

        if result == 0:
            # Move to processed
            processed_file = PROCESSED_DIR / pending_file.name
            pending_file.rename(processed_file)
            return EXIT_SUCCESS
        else:
            return EXIT_RETRYABLE_ERROR

    except json.JSONDecodeError:
        return EXIT_FATAL_ERROR
    except Exception as e:
        log_error(e)
        return EXIT_RETRYABLE_ERROR
```

---

## 5. Backward Compatibility

### 5.1 Current Behavior Preservation

| Current Code | Current Exit | New Exit | Change Impact |
|--------------|--------------|----------|---------------|
| Normal completion | 0 | 0 | None |
| Block triggered | 2 | 2 | None |
| Exception + failsafe | 0 | 0 (or 4) | See below |

### 5.2 Breaking Changes

**EXIT 4 on Fatal Errors:**

Previously, exceptions were caught by failsafe and returned exit code 0 (to avoid blocking). This is changing:

- **Old behavior:** All exceptions -> exit 0 (fail-open)
- **New behavior:** Recoverable exceptions -> exit 0, Fatal -> exit 4

**Mitigation:**
- `DISABLE_HOOK_BLOCKING=1` still provides complete bypass
- Exit 4 does NOT block task execution (fail-open preserved)
- Exit 4 only triggers bug report generation

### 5.3 Migration Path

1. **Phase 1 (Current):** Add EXIT_WARNING (1) for granularity=3
2. **Phase 2:** Add EXIT_RETRYABLE (3) with retry mechanism
3. **Phase 3:** Add EXIT_FATAL (4) with proper escalation
4. **Phase 4:** Update Claude Code hook executor to handle all codes

---

## 6. Implementation Checklist

### 6.1 inject_context.py Changes

- [ ] Add exit code constants (EXIT_SUCCESS, etc.)
- [ ] Implement EXIT_WARNING for granularity=3
- [ ] Add retry wrapper for file operations
- [ ] Change exception handler to return EXIT_FATAL
- [ ] Add structured output for each exit code type
- [ ] Update docstrings and comments

### 6.2 task_decomp.py Changes

- [ ] Add pending file processor
- [ ] Implement status reporting with exit codes
- [ ] Add auto-routing trigger mechanism
- [ ] Handle retry scenarios

### 6.3 hook_failsafe.py Changes

- [ ] Update to support exit code 4
- [ ] Add retry mechanism support
- [ ] Enhance error categorization (retryable vs fatal)

### 6.4 Tests

- [ ] test_exit_code_success()
- [ ] test_exit_code_warning_granularity_3()
- [ ] test_exit_code_block_granularity_4()
- [ ] test_exit_code_retryable_file_error()
- [ ] test_exit_code_fatal_corruption()
- [ ] test_retry_mechanism_success()
- [ ] test_retry_mechanism_exhausted()
- [ ] test_auto_routing_to_task_decomp()

---

## 7. Error Message Templates

### 7.1 Exit Code 0 (SUCCESS)
```
[TASK_ANALYSIS]
  Type: {task_type}
  Granularity: {granularity}/5
  Recommended: execute_directly
```

### 7.2 Exit Code 1 (WARNING)
```
[WARNING] Task decomposition recommended
  Granularity: {granularity}/5
  Confidence: {confidence:.0%}

[SUGGESTION]
  Consider breaking this task into smaller steps for better results.

[PROCEED] Continuing with execution...
```

### 7.3 Exit Code 2 (BLOCK)
```
[DECOMPOSE_QUEUED] Task queued for decomposition
  File: data/tasks/pending/{task_id}.json

[BLOCKED] Task decomposition required before execution.
  Granularity: {granularity}/5
  Confidence: {confidence:.0%}

[OPTIONS]
  1. Run decomposition: python3 scripts/task_decomp.py "<task>" --register
  2. Use a flow command: /flow-content, /flow-research, /assign
  3. Ask clarifying questions or explore files

[EMERGENCY BYPASS]
  export SKIP_DECOMPOSE_BLOCK=1  # for current session
  touch {project_root}/.skip_decompose  # expires in 1 hour

[NOTE] All bypasses are logged for audit purposes.
```

### 7.4 Exit Code 3 (RETRYABLE)
```
[RETRYABLE_ERROR] Temporary failure - will retry
  Error: {error_type}: {error_message}
  Attempt: {attempt}/{max_retries}

[RETRY] Waiting {delay} seconds before retry...
```

### 7.5 Exit Code 4 (FATAL)
```
[FATAL_ERROR] Manual intervention required
  Error: {error_type}: {error_message}
  Location: {file_path}:{line_number}

[AUTO_REPORT] Bug report generated
  Report ID: {report_id}
  Log file: logs/hooks/errors/{timestamp}.json

[RECOVERY OPTIONS]
  1. Check error details in log file
  2. Fix the underlying issue
  3. Bypass (unsafe): export DISABLE_HOOK_BLOCKING=1

[CONTINUE] Task will proceed without hook protection.
```

---

## 8. Appendix: Exit Code Decision Tree

```
START
  |
  v
Is there an exception during hook execution?
  |
  +--[Yes]-->Is it a file/network error?
  |            |
  |            +--[Yes]--> EXIT 3 (RETRYABLE)
  |            |             |
  |            |             v
  |            |           Retry up to 3 times
  |            |             |
  |            |             +--[Success]--> Continue flow
  |            |             |
  |            |             +--[Fail]--> EXIT 4 (FATAL)
  |            |
  |            +--[No]---> EXIT 4 (FATAL)
  |
  +--[No]---->Was task analysis successful?
               |
               +--[No]---> EXIT 0 (input too short or not a task)
               |
               +--[Yes]-->What is the granularity score?
                            |
                            +--[1-2]--> EXIT 0 (SUCCESS)
                            |
                            +--[3]----> EXIT 1 (WARNING)
                            |
                            +--[4-5]-->Is confidence >= 0.7?
                                         |
                                         +--[No]---> EXIT 1 (WARNING)
                                         |
                                         +--[Yes]-->Is skip mechanism active?
                                                      |
                                                      +--[Yes]--> EXIT 0 (log bypass)
                                                      |
                                                      +--[No]---> EXIT 2 (BLOCK)
```

---

*Document created: 2026-02-03*
*Author: Flow Engineer Agent*
*Task: H-006*
*Status: Design Complete*
