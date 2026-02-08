# Hooks Implementation Guide

How ChainCrew uses Claude Code's Hooks and stdin/stdout to achieve autonomous session state management and task control.

---

## How Hooks Work

Hooks are Claude Code's event-driven extension mechanism. They execute arbitrary commands at specific points in the session lifecycle, and their **stdout is automatically injected into Claude's context**.

Benefits:

1. **Language-agnostic**: Use Python, Bash, Node.js, or any language
2. **Stateful**: Persist state across sessions via the filesystem
3. **Dynamic**: Build context based on runtime conditions

---

## Hook Points

| Hook Point | Trigger | Implementation | Purpose |
|-----------|---------|----------------|---------|
| `SessionStart` | Session opens | [`session_start.py`](../../src/chaincrew/hooks/session_start.py) | Restore mission, pending tasks, violation history |
| `UserPromptSubmit` | Each user input | [`inject_context.py`](../../src/chaincrew/hooks/inject_context.py) | Intent detection, document lookup, task analysis |
| `PostToolUse` | After tool execution | [`post_edit.py`](../../src/chaincrew/hooks/post_edit.py) | Auto-staging, auto-commit, change logging |
| `Stop` | Session ends | [`session_end.py`](../../src/chaincrew/hooks/session_end.py) | State persistence, cleanup |

---

## Configuration

Hooks are configured in `.claude/settings.local.json` ([example](../../.claude/settings.local.json.example)).

```json
{
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 scripts/hooks/session_start.py",
            "timeout": 30
          }
        ]
      }
    ],
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 scripts/hooks/inject_context.py",
            "timeout": 10
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "python3 scripts/hooks/post_edit.py",
            "timeout": 10
          }
        ]
      },
      {
        "matcher": "Task",
        "hooks": [
          {
            "type": "command",
            "command": "python3 scripts/hooks/post_task.py",
            "timeout": 15
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 scripts/hooks/session_end.py",
            "timeout": 30
          }
        ]
      }
    ]
  }
}
```

### Parameters

| Parameter | Description | Notes |
|-----------|-------------|-------|
| `type` | Always `"command"` | Runs any shell command |
| `command` | Command to execute | Relative or absolute path |
| `timeout` | Timeout in seconds | SessionStart: 30s, UserPrompt: 10s |
| `matcher` | PostToolUse filter | Regex matching tool names |

`matcher` examples:
- `Edit|Write` — fire only on file edit tools
- `Task` — fire only on the Task tool
- omitted — fire on all tools

---

## Context Injection Mechanism

Hook output is inserted into the conversation history as plain text — no special format required.

```mermaid
sequenceDiagram
    participant User
    participant Hook as Hooks
    participant Claude as Claude (LLM)
    participant Tool as Tool (Bash/Edit)

    Note over User,Tool: Session start
    Hook->>Claude: SessionStart: MISSION, PENDING, etc.
    Note right of Claude: Recognized as system message

    User->>Hook: "Implement the OpenH264 decoder"
    Hook->>Claude: UserPromptSubmit: TASK_ANALYSIS, etc.
    Note right of Claude: Appended to user message

    Claude->>Tool: Edit tool execution
    Tool-->>Hook: Execution complete
    Hook->>Claude: PostToolUse: FILE-CHANGE notification
    Note right of Claude: Recognized as next-turn input
```

### Technical Constraints

| Constraint | Detail |
|-----------|--------|
| **stdout only** | stderr is not injected (reserved for error logging) |
| **Return value ignored** | Exit code has no effect (session continues regardless) |
| **Timeout required** | On timeout, hook is skipped (never blocks the session) |

### PreToolUse vs PostToolUse

| Hook Point | Recommended Use | Caveat |
|-----------|----------------|--------|
| PreToolUse | Block dangerous operations (`rm -rf`, `DROP TABLE`) | Can only block, not redirect |
| PostToolUse | Notify state changes, hint next actions | Use strong directives, but accept non-compliance |

PostToolUse output acts as "input for the next turn." It influences Claude's next action, but LLM responses have **stochastic variance** — a single injection does not guarantee compliance. The approach used here is to **inject the same message repeatedly** across SessionStart, UserPromptSubmit, and PostToolUse to stabilize behavior over multiple turns.

---

## Fail-Safe Design

All hook scripts follow these principles:

- Wrap everything in `try-except` and swallow exceptions
- Always `sys.exit(0)` (never block the session)
- Log errors to stderr (not injected, but preserved in logs)

This "never crash the session" design ensures that hook bugs don't break the user's workflow.

---

## SessionStart Hook

Automatically restores state when a session opens. Loads mission, pending tasks, and violation history, then outputs them to stdout for context injection.

Implementation: [`session_start.py`](../../src/chaincrew/hooks/session_start.py)

### Processing Flow

1. `check_mission()` — Load mission definition
2. `check_violation_history()` — Load past violations
3. `check_pending_tasks()` — Detect interrupted tasks
4. `check_task_stack_status()` — Check pending execution queue
5. `check_status_file_sizes()` — Monitor file sizes
6. stdout output → Injected into Claude's context

### Functions

#### check_mission()

Reads `config/mission.json` (create for your project) and outputs mission with `[MISSION]`, `[CORE_RULE_3]`, `[REMINDER]` tags. Placeholder values like `[YOUR_MISSION_HERE]` are skipped.

#### check_violation_history()

Loads past violations and outputs with `[VIOLATION:CRITICAL]` tags. Filtered to avoid information overload.

#### check_pending_tasks()

Detects interrupted tasks from `status/current.md` (auto-generated at runtime) and outputs `[PENDING_ISSUES]` to prompt resumption.

#### check_task_stack_status()

Reads pending tasks from `task_stack.json` and reports queue status with `[EXECUTION_QUEUE]` tag.

#### Additional Functions

| Function | Description |
|---------|-------------|
| `check_status_file_sizes()` | Monitor status/ file sizes; warn on bloat |
| `auto_process_pending()` | Auto-process decomposition queue |
| `trigger_chaincrew_background()` | Launch ChainCrew engine in background |

### Output Example

```
==================================================
SESSION START CHECK (Hook-driven)
==================================================
[MISSION] Self-healing — maintain and improve the AI agent system itself
[CORE_RULE_3] Execute self-repair — autonomously fix detected problems
[REMINDER] Fix problems immediately. Prefer working over perfect.

[VIOLATION:CRITICAL] 2026-01-15: Ambiguous instructions to subagent (repeated 2x)
  → Specify exact file paths and expected output

[PENDING_ISSUES] Resume interrupted tasks:
  - ISSUE-003: OpenH264 YUV444 decode test stopped
  → Prioritize and continue these

[EXECUTION_QUEUE] Pending tasks: 3
  - [auto] Fix Makefile architecture specification...
  - [auto] CI/CD pipeline configuration...
==================================================
```

---

## UserPromptSubmit Hook

Executes on every user input. Analyzes the input to find relevant documents, detect intent, assess task granularity, and append context to the user message.

Implementation: [`inject_context.py`](../../src/chaincrew/hooks/inject_context.py)

### Processing Flow

1. Read prompt from stdin
2. `check_strategy_keywords()` — Keyword matching
3. `search_relevant_qa()` — Related Q&A lookup
4. `search_relevant_docs()` — Related document search
5. `analyze_task_intent()` — Task intent analysis
6. `calculate_granularity_score()` — Granularity scoring (1–5)
7. `queue_for_decomposition()` — Decomposition queue decision
8. `detect_intent()` — Overall intent classification
9. stdout output → Appended to user message

### Key Functions

#### search_relevant_docs()

Automatically finds relevant documents based on keywords in the user input. Keyword-to-document mappings are stored in a JSON file, so updating the mapping requires only a config change.

```python
def search_relevant_docs(user_input: str) -> List[Dict[str, Any]]:
    """
    Search for documents relevant to the user input.

    Uses keyword mappings to identify documents that should
    be referenced before generating a response.
    """
    mapping_data = json.loads(KEYWORD_DOC_MAPPING_FILE.read_text())
    input_lower = user_input.lower()
    results = []

    for mapping in mapping_data.get("mappings", []):
        matched_keywords = [kw for kw in mapping.get("keywords", [])
                          if kw.lower() in input_lower]
        if matched_keywords:
            results.append({
                "document": mapping.get("document"),
                "description": mapping.get("description"),
                "matched_keywords": matched_keywords
            })
    return results
```

#### analyze_task_intent()

Analyzes the input to determine task intent. Considers multi-step indicators ("first..., then...") and abstract keywords ("system", "architecture") to compute a score.

#### calculate_granularity_score()

Rates task complexity on a scale of 1–5. Higher scores indicate greater need for decomposition.

#### queue_for_decomposition()

Adds high-granularity tasks to the decomposition queue. Only tasks meeting all three criteria are queued: 30+ characters, intent score >= 0.5, granularity score >= 3.

### Output Example

```
[RELATED_DOCS] Reference these documents before responding:
  → docs/openh264-architecture.md (codec design) [matched: h264, encoder]
  → docs/yuv-formats.md (YUV format spec) [matched: YUV444]

[TASK_ANALYSIS]
  Type: new_task
  Granularity: 5/5
  Recommended: decompose_both
  → Horizontal + vertical decomposition, then queue

[DECOMPOSE_QUEUED] Added to decomposition queue
  → Will be auto-registered on next processing cycle
```

---

## PostToolUse Hook

Fires immediately after Edit/Write tool execution. Automates file staging, periodic commits (every 5 minutes), and change logging.

Implementation: [`post_edit.py`](../../src/chaincrew/hooks/post_edit.py)

### Processing Flow

1. PostToolUse Hook fires (matcher: `Edit|Write`)
2. Read tool info from stdin
3. `should_track()` — Determine if file should be tracked
4. `record_file_change()` — Log the change
5. `git_add` — Stage the file
6. `should_auto_commit()` — Check if auto-commit is due
7. If conditions met, execute `git_commit`

### Key Functions

#### should_track()

Determines whether the edited file should be tracked. Excludes sensitive files like `.env` and `credentials.json`.

#### record_file_change()

Logs file changes to a per-session log file.

#### should_auto_commit()

Checks if 5+ minutes have passed since the last commit. Balances commit frequency against change persistence.

### Log Rotation

```python
LOG_RETENTION_DAYS = 7
LOG_MAX_SIZE_MB = 100

def rotate_old_logs() -> int:
    """Delete old log files."""
    deleted = 0
    cutoff = datetime.now().timestamp() - (LOG_RETENTION_DAYS * 24 * 60 * 60)

    for log_file in LOGS_PATH.glob("*.json"):
        if log_file.stat().st_mtime < cutoff:
            log_file.unlink()
            deleted += 1

    return deleted
```

Runs probabilistically (~10% of invocations) to avoid unnecessary I/O on every tool use.

### Output Example

```
[FILE-CHANGE] Edit: scripts/hooks/session_start.py
  - lines changed: 15
[AUTO-COMMIT] auto: 3 file(s) changed at 2026-01-29 10:30
```

### Effects

| Feature | Effect |
|---------|--------|
| Auto-staging | Prevents forgotten `git add` |
| Auto-commit | Persists changes every 5 minutes |
| Sensitive file exclusion | Prevents accidental `.env` / credential commits |
| Change logging | Per-session file change history |

---

## Stop Hook

Automatically executes when a session ends. Handles state persistence and cleanup. While SessionStart reads state, Stop **writes** state — forming a symmetric pair that enables cross-session continuity.

Implementation: [`session_end.py`](../../src/chaincrew/hooks/session_end.py)

### Processing Flow

1. `generate_queue_stub()` — Generate queue.md summary
2. `check_uncommitted_changes()` — Detect uncommitted changes
3. `check_unpushed_commits()` — Detect unpushed commits
4. `detect_completed_tasks()` — Find completed tasks
5. `record_completed_tasks()` — Record to completed/
6. `auto_move_completed_items()` — Move completed items
7. `check_status_file_sizes()` — Monitor file sizes
8. `check_session_reminders()` — End-of-session reminders
9. `generate_decisions_summary()` — Summarize design decisions
10. stdout output → Injected into Claude's context

### Key Functions

#### check_uncommitted_changes()

Detects uncommitted git changes and warns before session end. Limits detail display to 5 items to conserve context.

#### record_completed_tasks()

Detects completed tasks from `task_stack.json` and records them to `status/completed/`. Checks for duplicate IDs and splits files by week to prevent bloat.

#### auto_move_completed_items()

Moves completed items from `status/queue/p*.md` to `status/queue/closed/`. Produces no output when nothing moves (noise reduction).

#### check_status_file_sizes()

Checks whether files under status/ exceed the token limit (18,000 tokens). Suggests running the split script if overflow is detected.

### Output Example

```
==================================================
SESSION END CHECK (Hook-driven)
==================================================
[UNCOMMITTED] 3 files uncommitted
   M: src/main.py
   A: tests/test_new.py
   M: README.md

[UNPUSHED] 2 commits unpushed

[TASK-COMPLETE] t-001: Fix OpenH264 build config...
  → Appended 1 entry to 2026-01-w4.md

[AUTO_MOVE] Done: 2 moved, 1 deleted

[REMINDER] Active tasks in current.md — update before ending
[REMINDER] 1 P0 task pending — review it

[TODAY_DECISIONS_SUMMARY]
  Entries: 5
  Categories: architecture:2, implementation:2, test:1
  ---
  [architecture] Apply fail-safe design to all hooks...
  [implementation] Schema change for task_stack.json...
==================================================
```
