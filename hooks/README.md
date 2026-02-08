# ChainCrew Hooks

Entry points for Claude Code hooks. Each file is a thin wrapper that imports from `src/chaincrew/hooks/`.

## Configuration

Hook registration is in `.claude/settings.json` (project-level). No manual setup needed.

## Entry Points

| File | Hook Event | Target Implementation |
|---|---|---|
| `session_start.py` | SessionStart | `src/chaincrew/hooks/session_start.py` |
| `post_tool_use.py` | UserPromptSubmit | `src/chaincrew/hooks/inject_context.py` |
| `post_task.py` | PostToolUse (Task) | `src/chaincrew/hooks/post_task.py` |
| `post_bash.py` | PostToolUse (Bash) | `src/chaincrew/hooks/post_bash.py` |
| `post_edit.py` | PostToolUse (Edit/Write) | `src/chaincrew/hooks/post_edit.py` |

## Architecture

```
hooks/              ← Entry points (thin wrappers, 5-6 lines each)
src/chaincrew/hooks/ ← Full implementations
.claude/settings.json ← Hook registration config
```

See [docs/en/hooks-reference.md](../docs/en/hooks-reference.md) for detailed documentation.
