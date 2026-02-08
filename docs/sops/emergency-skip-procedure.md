# Emergency Skip Procedure

## Overview

The ChainCrew system enforces task decomposition for complex tasks (granularity >= 4). In emergency situations where immediate action is required, you can bypass this enforcement using the skip mechanism.

**Important**: All skips are logged for audit purposes. Use responsibly.

---

## When to Use Emergency Skip

### Valid Reasons
- **Production incident**: System is down or degraded, immediate fix required
- **Security vulnerability**: Active security issue needing immediate patch
- **Time-critical deadline**: External deadline that cannot be moved
- **15-minute rule**: Task is trivial and will complete in under 15 minutes
- **Testing hook system**: Debugging the enforcement mechanism itself

### Invalid Reasons (Do NOT skip for these)
- "The task seems simple enough"
- "Decomposition would take too long"
- "I already know what to do"
- "The user asked me to skip"
- "It's just a small change"

---

## Skip Methods

### Method 1: Environment Variable (Recommended for scripts)

```bash
# Enable skip for current session
export SKIP_DECOMPOSE_BLOCK=1

# Run Claude Code
claude

# Disable after emergency
unset SKIP_DECOMPOSE_BLOCK
```

**Duration**: Valid for current shell session only.

### Method 2: Temp File (Recommended for quick bypass)

```bash
# Create skip file (auto-expires in 1 hour)
echo '{"reason":"YOUR_REASON","created_by":"YOUR_NAME","created_at":"'$(date -u +%Y-%m-%dT%H:%M:%SZ)'"}' > .skip_decompose

# Run Claude Code
claude

# Remove after use (or wait for auto-expiry)
rm .skip_decompose
```

**Duration**: 1 hour (auto-expires).

---

## Audit Trail

All skip usage is logged to `data/audit/skip_usage.json`:

```json
{
  "entries": [
    {
      "timestamp": "2026-02-03T15:30:00",
      "skip_type": "env_var",
      "session_id": "abc123",
      "bypassed_task": {
        "input_preview": "Create a new feature...",
        "granularity": 4,
        "confidence": 0.75
      }
    }
  ],
  "summary": {
    "total_skips": 5,
    "last_skip": "2026-02-03T15:30:00"
  }
}
```

---

## Alerting Conditions

The following conditions trigger alerts:
1. **3+ skips in a single day** → Notify Operations Lead
2. **Skip duration exceeded 2x planned** → Notify QA Lead
3. **Complex task (granularity 4+) executed without follow-up decomposition** → Notify CEO

---

## Post-Skip Actions

After using the emergency skip:

1. **Complete the urgent work** as quickly as possible
2. **Document what was done** in status/current.md
3. **Create decomposition retroactively** if the task warrants it
4. **Review with team** if skip was due to recurring issue

---

## Troubleshooting

### Skip file not working
1. Check file is in project root (not subdirectory)
2. Check file is not older than 1 hour
3. Check file contains valid JSON

### Environment variable not working
1. Ensure `export` was used (not just assignment)
2. Restart Claude Code session after setting
3. Check spelling: `SKIP_DECOMPOSE_BLOCK=1`

### Still blocked after skip
1. Check `check_skip_mechanisms()` in logs
2. Verify no typos in skip file/env var
3. Use global disable as last resort: `export DISABLE_HOOK_BLOCKING=1`

---

## Related Documents

- `config/rules/hook-enforcement-scope.json` - Scope definition
- `docs/designs/hook-enforcement-design.md` - Technical design
- `rules/task-decomposition.md` - Task decomposition rules
- `rules/must-rules.md` - Mandatory rules

---

*Document created: 2026-02-03*
*Author: SOP Writer Agent*
*Status: Active*
