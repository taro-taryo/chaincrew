# Role Enforcement Guide

Role-Based Access Control (RBAC) for ChainCrew Agent System

## Overview

The role enforcement system prevents monitoring/management agents (e.g., `system-monitor`, `pmo-director`) from directly editing implementation files. This enforces proper delegation patterns where monitoring agents must assign tasks to specialists rather than implementing changes themselves.

## ROLE_RESTRICTIONS Definition

### Restricted Roles

| Role | Forbidden Paths | Allowed Paths | Action |
|------|-----------------|---------------|--------|
| `system-monitor` | `src/`, `scripts/` | `status/`, `docs/`, `config/` | block |
| `pmo-director` | `src/` | `status/`, `docs/` | block |

### Configuration Location

The restrictions are defined in:
```
src/chaincrew/hooks/monitor_enforcement.py
```

### ROLE_RESTRICTIONS Structure

```python
ROLE_RESTRICTIONS: Dict[str, Dict] = {
    "system-monitor": {
        "forbidden_paths": ["src/", "scripts/"],
        "allowed_paths": ["status/", "docs/", "config/"],
        "action": "block",
        "reason": "system-monitor の役割は監視・報告であり、直接実装は禁止されています",
    },
    "pmo-director": {
        "forbidden_paths": ["src/"],
        "allowed_paths": ["status/", "docs/"],
        "action": "block",
        "reason": "pmo-director の役割はプロジェクト管理であり、直接実装は禁止されています",
    },
}
```

## How It Works

### Detection Flow

1. **Agent Role Detection**: Reads current agent role from `data/session/current_agent.json`
2. **Path Analysis**: Determines if the target file path matches forbidden patterns
3. **Bypass Check**: Checks for `CHAINCREW_BYPASS_ENFORCEMENT` environment variable
4. **Action**: Either blocks the operation (exit code 2) or allows it (exit code 0)

### Integration Point

The enforcement is integrated into `scripts/hooks/post_edit.py`, which runs as a Claude Code PostToolUse hook after every `Edit` or `Write` operation.

## Bypass Methods

### Method 1: Environment Variable (Recommended for Testing)

```bash
export CHAINCREW_BYPASS_ENFORCEMENT=1
```

To disable:
```bash
unset CHAINCREW_BYPASS_ENFORCEMENT
```

### Method 2: Programmatic Bypass

```python
import os
os.environ["CHAINCREW_BYPASS_ENFORCEMENT"] = "1"
# ... perform restricted operation ...
del os.environ["CHAINCREW_BYPASS_ENFORCEMENT"]
```

### Bypass Logging

All bypasses are logged to `logs/enforcement/violations.json` with:
- `bypass_used: true`
- `action: "bypassed"`

## Audit Log

### Location

```
logs/enforcement/violations.json
```

### Log Entry Format

```json
{
  "timestamp": "2026-02-04T12:34:56",
  "agent_role": "system-monitor",
  "file_path": "src/chaincrew/module.py",
  "action": "blocked",
  "bypass_used": false,
  "session_id": "abc12345"
}
```

### Querying Violations

Use the query tool:

```bash
# Summary of all violations
python scripts/enforcement/query_violations.py --summary

# Filter by role
python scripts/enforcement/query_violations.py --role system-monitor

# Filter by date
python scripts/enforcement/query_violations.py --date 2026-02-04

# Combine filters
python scripts/enforcement/query_violations.py --role system-monitor --date 2026-02-04 --summary
```

## Troubleshooting

### Symptom: Unexpected Block

**Check current agent role:**
```bash
cat data/session/current_agent.json
```

**Expected format:**
```json
{
  "agent_role": "system-monitor",
  "session_id": "..."
}
```

**Resolution:** If the role is incorrectly set, update `current_agent.json` or clear it.

### Symptom: Block Not Triggering

**Check if bypass is active:**
```bash
echo $CHAINCREW_BYPASS_ENFORCEMENT
```

**Check if role file exists:**
```bash
ls -la data/session/current_agent.json
```

**Check hook integration:**
```bash
cat .claude/settings.local.json | grep post_edit
```

### Symptom: Audit Logs Not Recording

**Check log directory permissions:**
```bash
ls -la logs/enforcement/
```

**Create if missing:**
```bash
mkdir -p logs/enforcement
```

### Symptom: Corrupted JSON in current_agent.json

The system gracefully degrades when:
- File doesn't exist (all operations allowed)
- File contains invalid JSON (all operations allowed)
- No `agent_role` key present (all operations allowed)

To reset:
```bash
rm data/session/current_agent.json
```

## Adding New Role Restrictions

1. Edit `src/chaincrew/hooks/monitor_enforcement.py`
2. Add entry to `ROLE_RESTRICTIONS` dictionary:

```python
ROLE_RESTRICTIONS["new-role"] = {
    "forbidden_paths": ["path1/", "path2/"],
    "allowed_paths": ["allowed1/", "allowed2/"],
    "action": "block",
    "reason": "Description of why this role is restricted",
}
```

3. Run tests to verify:
```bash
pytest tests/hooks/test_monitor_enforcement.py -v
```

## Security Considerations

- The bypass mechanism is intentional for emergency/testing situations
- All bypasses are logged for audit purposes
- The system fails open (allows operations) if configuration is corrupted
- This is defense-in-depth, not a security boundary

## Related Files

| File | Purpose |
|------|---------|
| `src/chaincrew/hooks/monitor_enforcement.py` | Core enforcement logic |
| `scripts/hooks/post_edit.py` | Hook integration point |
| `data/session/current_agent.json` | Current agent role |
| `logs/enforcement/violations.json` | Audit log |
| `scripts/enforcement/query_violations.py` | Log query tool |
| `tests/hooks/test_monitor_enforcement.py` | Unit tests |
| `tests/e2e/test_role_enforcement_e2e.py` | E2E tests |
