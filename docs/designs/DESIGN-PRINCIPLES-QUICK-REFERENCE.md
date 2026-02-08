# Hook-Driven Architecture: Quick Reference

## The Core Truth

**LLMs forget rules in long conversations.**

Rather than fight this reality, ChainCrew enforces all critical rules through hooks—automated code that runs at predefined injection points and blocks violations before they occur.

---

## 9 Core Principles

### Axiom 1: Rule Forgetting is Fundamental
- LLMs operate on context windows
- Documentation rules are unreliable over long conversations
- **Solution**: Enforce rules through technical hooks, not documentation

### Principle 1: Hook-Driven Enforcement
- All critical rules → hooks with injection points
- All rules → JSON configuration (not hardcoded)
- Rules are machine-readable and unambiguous
- Every violation → auditable log entry

### Principle 2: CLAUDE.md is System Health, Not Rules
- **CLAUDE.md contains**: Health check procedures, log locations, diagnostics
- **CLAUDE.md does NOT contain**: Rules (rules are in config/rules/*.json)
- Clear separation: Prescriptive (configuration) vs. Diagnostic (documentation)

### Principle 3: Injection Points Define Scope
- Every rule must have an injection point
- Without a hook → it's a wish, not a rule
- Main injection points:
  - `UserPromptSubmit`: Task analysis, decomposition
  - `PostToolUse`: Role-based access control
  - `PostTaskCompletion`: Output validation
  - `SessionStart/End`: State management

### Principle 4: Enforcement Architecture
Four components work together:
1. **Rule Config** (JSON): What violations look like
2. **Hook Implementation** (Python): Detect violations
3. **Violation Logging** (JSON): Audit trail
4. **Action Execution**: block/warn_and_log/warn/log

### Principle 5: Skip Mechanism for Emergency Bypass
- Must be non-natural-language (prevent AI self-justification)
- Must be auditable (all skips logged)
- Must be time-limited (prevent forgotten bypasses)

Three methods:
```bash
export SKIP_DECOMPOSE_BLOCK=1              # Session-level
echo '{"reason":"..."}' > .skip_decompose  # 1-hour expiry
export DISABLE_HOOK_BLOCKING=1             # Dev only
```

### Principle 6: Configuration is Law
- Single source of truth: JSON config files
- All rules loaded from config, never hardcoded
- Config versioning and schema validation
- Configuration failures → graceful degradation

### Principle 7: Failure Modes and Graceful Degradation
- Security rules: fail-closed (block)
- Operational rules: fail-open (allow)
- Hook crash → catch exception, log error, continue safely

### Principle 8: Transparency and Debugging
- Violations include matched content and context
- Rules logged with which ones were loaded
- Helps answer: "Why didn't my rule fire?"
- Audit logs searchable by timestamp, agent, rule_id

### Principle 9: Separation of Concerns
Three layers never mixed:
- **Layer 1**: Configuration (JSON) - what rules exist
- **Layer 2**: Hooks (Python) - detect violations
- **Layer 3**: Application - react to exit codes

---

## Rule vs. Non-Rule Decision Matrix

| Type | Becomes Hook? | Example |
|---|---|---|
| **Prevent system breakdown** | ✓ YES | "Never reveal secrets" |
| **Prevent dangerous operations** | ✓ YES | "No rm -rf /" |
| **Maintain architecture** | ✓ YES | "Monitor agents can't edit code" |
| **Guidance/best practices** | ✗ NO | "Use active voice" |
| **Process recommendations** | ✗ NO | "Consider decomposing tasks" |
| **Mission statements** | ✗ NO | "Your role is..." |

**Rule of thumb**: "Must never do X" → Hook. "Should probably do X" → Documentation.

---

## Adding a New Rule: 7-Step Checklist

1. **Define** - rule_id, severity, pattern, action in JSON
2. **Configure** - add to config/rules/*.json with schema
3. **Implement** - add validation logic to hook
4. **Test** - unit + E2E + negative tests
5. **Document** - health check procedure in CLAUDE.md
6. **Monitor** - add alerts for violation spikes
7. **Rollout** - start warning-only, escalate if needed

---

## Key Injection Points

```
User Input
    ↓
[UserPromptSubmit] → inject_context.py
├─ Task analysis
├─ Decomposition decision
├─ Granularity scoring
└─ Queue for processing

Tool Use (Edit/Write/Read)
    ↓
[PostToolUse] → post_edit.py
├─ Role boundary enforcement
├─ Forbidden path detection
└─ Audit logging

Task Completion
    ↓
[PostTaskCompletion] → post_task.py
├─ Output validation
├─ Secrets detection
├─ Tone analysis
└─ Quality gates
```

---

## Configuration Files Reference

| File | Purpose |
|---|---|
| `config/rules/agent-rules.json` | Agent-specific rules, inheritance, severity levels |
| `config/rules/hook-enforcement-scope.json` | Decomposition trigger conditions and boundaries |
| `config/rules/code-quality.json` | Code standards and practices |
| `config/rules/freshness-rules.json` | Data freshness requirements |
| `config/rules/over-engineering.json` | Complexity avoidance rules |
| `config/rules/directory-rules.json` | Directory access and modification rules |

---

## Violation Audit Trail

All violations logged to:
- `logs/agent-rules/` - Rule enforcement logs
- `logs/enforcement/` - Role boundary violations
- `logs/hook-enforcement/skips/` - Skip mechanism usage

Format: JSON with timestamp, agent_id, rule_id, severity, matched content

---

## Common Debugging Scenarios

**"Why didn't the rule fire?"**
→ Check logs with agent_id + rule_id
→ Verify config loaded correctly (debug output)
→ Check if exception caught (logs/hooks/errors/)

**"Why was I blocked?"**
→ See [BLOCKED] message with rule_id
→ Check config/rules/ for that rule_id
→ Review matched content in audit log

**"How do I bypass for emergency?"**
→ Method 1: `export SKIP_DECOMPOSE_BLOCK=1` (session)
→ Method 2: `touch .skip_decompose` (1-hour expiry)
→ All skips logged to logs/hook-enforcement/skips/

---

## Architecture Diagram

```
┌─────────────────────┐
│   User Input        │
└──────────┬──────────┘
           │
           ↓
┌─────────────────────────────────────┐
│   Injection Point (Hook Trigger)    │
│   - UserPromptSubmit                │
│   - PostToolUse                     │
│   - PostTaskCompletion              │
└──────────┬──────────────────────────┘
           │
           ↓
┌─────────────────────────────────────┐
│   Load Rule Configuration           │
│   (config/rules/*.json)             │
└──────────┬──────────────────────────┘
           │
           ↓
┌─────────────────────────────────────┐
│   Check Rules                       │
│   - Pattern matching                │
│   - Agent applicability             │
│   - Exceptions                      │
└──────────┬──────────────────────────┘
           │
        ┌──┴──┐
        │     │
    PASS│     │FAIL
        │     │
        ↓     ↓
    Continue  Block/Warn/Log
                    │
                    ↓
            ┌───────────────┐
            │ Audit Logging │
            │ Exit Code     │
            └───────────────┘
```

---

## Essential Files by Role

### For Organization Designers
- `/docs/designs/DESIGN-PRINCIPLES.md` - Full design principles (this reference)
- `/docs/designs/hook-enforcement-design.md` - Enforcement implementation details

### For Hook Developers
- `scripts/hooks/inject_context.py` - UserPromptSubmit implementation
- `scripts/hooks/post_edit.py` - PostToolUse implementation
- `scripts/hooks/post_task.py` - PostTaskCompletion implementation
- `config/rules/agent-rules.json` - Rule definitions

### For Operators/Debuggers
- `logs/agent-rules/` - See what rules fired
- `logs/enforcement/` - See what boundaries were violated
- `logs/hook-enforcement/skips/` - See what bypasses were used

### For AI Agents Running in System
- `/CLAUDE.md` - Health monitoring procedures (NOT rules!)
- `config/rules/` - Rules are here, not in documentation

---

*Quick Reference Version 1.0*
*See full design document: /docs/designs/DESIGN-PRINCIPLES.md*
