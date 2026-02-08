# ChainCrew Hook-Driven Architecture: Core Design Principles

## Executive Summary

This document defines the foundational design principles for ChainCrew's hook-driven AI agent system. These principles acknowledge a fundamental truth: **LLMs forget rules over long conversations**. Rather than fighting this reality, the system enforces all critical rules through hooks—automated technical mechanisms that execute regardless of whether the AI remembers the rules.

This is not a limitation to work around, but a core design pattern that prevents rule violations at the technical layer.

---

## Axiom 1: Rule Forgetting is Fundamental

### The Reality

Large Language Models, including Claude:
- Operate on context windows (typically 100K-200K tokens)
- Exhibit recency bias (recent events weighted more heavily)
- Do not maintain persistent memory between sessions
- Cannot reliably "follow all the rules in this document" over long conversations
- Are susceptible to rule reinterpretation when instructions conflict

### Evidence from ChainCrew History

The `CLAUDE.md` file and various documentation files exist, but violations occur when:
- Tasks become complex and context fills up
- The AI must choose between conflicting priorities
- Rules are written in natural language, susceptible to reinterpretation
- No technical mechanism prevents violation

**Examples of rule violations that documentation couldn't prevent:**
- Solo work on complex tasks (should use subagents)
- Direct implementation without decomposition
- Role boundaries crossed (monitor agents editing code)
- Destructive operations without proper guards

### Design Implication

**Axiom 1**: Do not expect LLMs to follow documentation rules. The system must enforce all critical rules through technical hooks, not documentation.

---

## Principle 1: Hook-Driven Enforcement Over Documentation

### Core Concept

All rules that matter must be enforced by hooks—automatic code that runs at defined injection points and blocks violations before they occur.

### Rule Categories

#### Critical Rules (Enforced via Hooks)
These prevent system breakdown and must never be violated:
- `no_secrets_in_output` → Hook: `post_task.py` checks output before returning
- `no_solo_work_on_complex` → Hook: `inject_context.py` blocks without decomposition
- `role_boundaries` → Hook: `post_edit.py` blocks forbidden file edits
- `task_decomposition` → Hook: `inject_context.py` queues complex tasks
- `subagent_required` → Hook: Task system verifies delegation

#### Guidance Rules (Documented for Awareness)
These improve quality but don't block:
- `ai_tone_detection` → Hook: `post_task.py` warns on AI-sounding phrases
- `citation_required` → Hook: `post_task.py` warns on missing sources
- `character_consistency` → Hook: `post_task.py` warns on tone violations

### Architecture

```
User Input/Action
    ↓
╔═══════════════════════════════════════╗
║  INJECTION POINT (Hook Trigger)       ║
║  - UserPromptSubmit                   ║
║  - PostToolUse                        ║
║  - PostTaskCompletion                 ║
╚═════════════════════════════════════╤═╝
                                       ↓
                        ┌──────────────────────────┐
                        │  Load Rule Config        │
                        │  (agent-rules.json)      │
                        └──────────────────────────┘
                                       ↓
                        ┌──────────────────────────┐
                        │  Check Rules             │
                        │  - Severity level        │
                        │  - Applicable patterns   │
                        │  - Exceptions            │
                        └──────────────────────────┘
                                       ↓
                     ┌─────────────────────────────────┐
                     │                                 │
            [PASS]   │    Violation?                   │   [FAIL]
                     │                                 │
                     ↓                                 ↓
          Continue execution      ┌─────────────────────────────┐
                                  │  Action:                    │
                                  │  - block (exit 2)           │
                                  │  - warn_and_log (exit 0)    │
                                  │  - warn (exit 0)            │
                                  │  - log (exit 0)             │
                                  └─────────────────────────────┘
```

### Hook Injection Points

| Injection Point | Trigger | Purpose | Rules Enforced |
|---|---|---|---|
| `UserPromptSubmit` | New user input received | Task analysis, decomposition decision | `task_decomposition`, `subagent_required`, `strategy_alignment` |
| `PostToolUse` | Tool execution (Edit, Write, Read) | Role-based access control | `role_boundaries`, `no_secrets_in_output` |
| `PostTaskCompletion` | Task tool finishes | Output validation | `quality_gates`, `ai_tone_detection`, `no_secrets` |
| `SessionStart` | Session begins | Load state, verify prerequisites | `session_integrity`, `configuration_validation` |
| `SessionEnd` | Session ends | Persist state, cleanup | `session_persistence` |

### Configuration-Driven Rules

All rules are stored in JSON configuration files, not hardcoded:

**Primary:** `config/rules/agent-rules.json`
- Agent-specific rule sets
- Inheritance hierarchy (e.g., `copywriter` inherits `base` + `content_quality`)
- Severity levels and actions
- Applicable categories

**Supporting:**
- `config/rules/hook-enforcement-scope.json` → Enforcement boundaries
- `config/rules/freshness-rules.json` → Data freshness requirements
- `config/rules/code-quality.json` → Code standards
- etc.

### Why This Works

1. **No forgetting**: Rules executed by code, not remembered by LLM
2. **No reinterpretation**: Configuration is unambiguous (JSON schema)
3. **No context competition**: Hooks fire regardless of conversation state
4. **Auditable**: Every violation logged to `logs/agent-rules/`
5. **Debuggable**: Failed rules traceable to specific configuration entries

---

## Principle 2: CLAUDE.md is System Health, Not Rules

### Clear Separation of Concerns

#### What CLAUDE.md Contains (System Health Monitoring)
- Health check procedures for each automated system
- Expected behavior signatures (what to look for)
- Log locations to investigate when failures occur
- How to report system malfunction
- Self-diagnostic questions

#### What CLAUDE.md Does NOT Contain (Rules Are in Hooks)
- ~~Grammatical rules~~ (enforced by `agent-rules.json`)
- ~~Decomposition requirements~~ (enforced by `inject_context.py`)
- ~~Role restrictions~~ (enforced by `post_edit.py`)
- ~~Forbidden patterns~~ (enforced by quality gates)

### Rationale

Mixing rules and health checks creates ambiguity:
- When health check fails, is it because a rule was violated or the system is broken?
- If rules are in CLAUDE.md and system is broken, the AI can't rely on them
- Documentation becomes both prescriptive (rules) and diagnostic (health), causing confusion

**Clear separation ensures:**
1. Health checks are readable even if rules fail
2. Rules are enforced regardless of documentation state
3. CLAUDE.md is a diagnostic tool, not control mechanism

### New CLAUDE.md Structure

```markdown
# ChainCrew - System Health Monitoring

## Your Role: System Health Monitor

You are NOT expected to follow rules manually.
The system enforces rules through **automated hooks** (see config/rules/).

Your job is to **monitor that these systems are functioning correctly**.

## Automated Systems to Monitor

### 1. Task Decomposition System
**Enforcement:** inject_context.py (UserPromptSubmit hook)
**Location:** config/rules/hook-enforcement-scope.json

Health Check Procedure:
- For complex tasks (granularity >= 4), did [BLOCKED] appear?
- Did [DECOMPOSE_QUEUED] tag appear?
- Are tasks being registered to status/queue/?

If NOT working: Check logs/hooks/idea_flow/ for errors

### 2. Role Boundary System
**Enforcement:** post_edit.py (PostToolUse hook)
**Location:** config/rules/agent-rules.json#monitor_restrictions

Health Check Procedure:
- If system-monitor role attempted Edit/Write on src/, was it blocked?
- Check logs/agent-rules/ for violations

### 3. Output Quality Gates
**Enforcement:** post_task.py (PostTaskCompletion hook)
**Location:** config/rules/agent-rules.json#content_quality

Health Check Procedure:
- Did output pass semantic checks?
- Were AI tone violations detected?
- Check logs/agent-rules/ for warnings

---

## When Systems Fail

1. **Do NOT work around it manually** - Fix the system
2. **Check logs**: logs/hooks/, logs/agent-rules/
3. **Verify configuration**: config/rules/*.json valid?
4. **Report issue with evidence**: Configuration error? Hook not firing?
```

### Implementation Checklist for CLAUDE.md Refactoring

- [ ] Remove all prescriptive rules (move to config/rules/)
- [ ] Rewrite as health monitoring procedures
- [ ] Add configuration file references
- [ ] Add log location references
- [ ] Include "system failed to enforce rule" diagnostic guidance
- [ ] Test that AI understands distinction (system enforces, CLAUDE.md monitors)

---

## Principle 3: Injection Points Define Enforcement Scope

### Concept

Each rule must have a corresponding hook injection point. A rule without an enforcement point is a wish, not a rule.

### Enforcement Mapping

```
Rule Category          │ Injection Point    │ File                │ Config
───────────────────────┼────────────────────┼─────────────────────┼──────────────────
no_solo_work           │ UserPromptSubmit   │ inject_context.py   │ agent-rules.json
task_decomposition     │ UserPromptSubmit   │ inject_context.py   │ hook-enforcement-scope.json
role_boundaries        │ PostToolUse        │ post_edit.py        │ agent-rules.json
no_secrets_in_output   │ PostTaskCompletion │ post_task.py        │ agent-rules.json
ai_tone_detection      │ PostTaskCompletion │ post_task.py        │ agent-rules.json
subagent_delegation    │ PostToolUse        │ post_edit.py        │ agent-rules.json
code_quality           │ PostTaskCompletion │ post_task.py        │ code-quality.json
freshness_validation   │ UserPromptSubmit   │ inject_context.py   │ freshness-rules.json
```

### Adding a New Rule: Template

When adding a new rule, follow this pattern:

```
1. Define Rule in Config
   File: config/rules/[category].json
   Format: JSON schema with severity, pattern, action

2. Add Injection Point
   Hook: Choose appropriate trigger (see injection points table)
   File: scripts/hooks/[hook_name].py
   Logic: Call rule validation function

3. Implement Enforcement
   Function: Validate against rule pattern
   Action: block/warn/log based on severity

4. Document in CLAUDE.md
   NOT the rule itself
   BUT the health check to verify hook is firing

5. Add Tests
   Unit test: Rule validates correctly
   E2E test: Hook fires at injection point
   Negative test: Violation detected
```

### Example: Add "Max Task Depth" Rule

```json
{
  "rule_id": "max_task_depth_5",
  "description": "Tasks should not nest more than 5 levels deep",
  "severity": "warning",
  "check_type": "custom",
  "validator": "check_task_nesting_depth",
  "action": "warn",
  "threshold": 5
}
```

Hook implementation:
```python
# In inject_context.py, UserPromptSubmit handler
def check_task_depth(task_tree):
    depth = traverse_task_tree(task_tree)
    if depth > config['max_task_depth_5']['threshold']:
        return create_warning(
            rule_id="max_task_depth_5",
            message=f"Task nesting depth {depth} exceeds recommended level"
        )
```

Health check in CLAUDE.md:
```
### Max Task Nesting Depth System
**Enforcement:** inject_context.py (UserPromptSubmit hook)
**Location:** config/rules/task-complexity.json

Health Check:
- If task has 6+ nesting levels, did [WARNING] appear?
- Check logs/hooks/task_analysis/ for depth violations
```

---

## Principle 4: Enforcement Architecture Components

### Component 1: Rule Configuration (JSON)

**Purpose**: Machine-readable specification of what violations look like

```json
{
  "rule_id": "no_secrets_in_output",
  "description": "Prohibit outputting sensitive information",
  "severity": "critical",
  "check_type": "regex",
  "patterns": ["(api[_-]?key|secret|password)\\s*[:=]"],
  "action": "block",
  "exceptions": []
}
```

**Properties**:
- `rule_id`: Unique identifier (used in logs)
- `description`: Human-readable purpose
- `severity`: critical/error/warning/info
- `check_type`: regex/keyword/tool_usage/custom
- `patterns`: What to detect (severity-dependent)
- `action`: What to do (block/warn_and_log/warn/log)
- `exceptions`: Patterns that don't trigger rule

### Component 2: Hook Implementation (Python)

**Purpose**: Detect violations at runtime and enforce configured actions

```python
def validate_against_rules(agent_id, output, rules_config):
    """
    Validate output against all applicable rules for agent.

    Flow:
    1. Load rules for agent from config
    2. For each rule: validate output
    3. If violation: apply configured action
    4. Return violations with severity/action info
    """
    violations = []

    rules = rules_config['agent_overrides'].get(agent_id, {})
    applicable_rules = get_inherited_rules(rules, rules_config)

    for rule in applicable_rules:
        if validate_rule(output, rule):
            violations.append({
                'rule_id': rule['rule_id'],
                'severity': rule['severity'],
                'action': rule['action'],
                'matched': extract_match(output, rule)
            })

    return violations
```

**Responsibilities**:
- Load correct rule set for agent/context
- Execute pattern matching
- Handle exceptions
- Record violations
- Execute configured actions

### Component 3: Violation Logging (JSON Log)

**Purpose**: Audit trail for debugging and compliance

```json
{
  "timestamp": "2026-02-05T10:30:00Z",
  "hook": "post_task",
  "agent_id": "copywriter",
  "violations": [
    {
      "rule_id": "ai_smell_detection",
      "severity": "warning",
      "action": "warn",
      "matched": "['you can', 'I would like to']",
      "context": "First 500 chars of output"
    }
  ],
  "exit_code": 0,
  "session_id": "abc123"
}
```

**Logging Strategy**:
- Log to `logs/agent-rules/[YYYY]/[MM]/[DD]/[hook]_[timestamp].json`
- Retention: 30 days (configurable in agent-rules.json)
- Searchable by timestamp, agent, rule_id, severity
- Includes context for debugging

### Component 4: Action Execution

**Action: `block` (exit_code=2)**
- Immediately halt execution
- Display violation message
- Allow optional skip mechanisms (environment variable, file)
- Log to audit trail with bypass info

**Action: `warn_and_log` (exit_code=0)**
- Output warning to stdout
- Log to file
- Continue execution
- Used for errors that don't prevent work

**Action: `warn` (exit_code=0)**
- Output warning to stdout only
- Continue execution
- Used for informational violations

**Action: `log` (exit_code=0)**
- Log to file only (no stdout)
- Continue execution
- Used for metrics collection

---

## Principle 5: Skip Mechanism for Emergency Bypass

### Rationale

Sometimes technical emergencies require bypassing normal rules:
- Production incidents requiring immediate fix
- Time-critical security vulnerabilities
- System self-healing when normal flow breaks

Emergency bypass must:
1. **Not be natural language** (prevent AI self-justification)
2. **Be auditable** (all skips logged)
3. **Be time-limited** (prevent forgotten skips)
4. **Require explicit activation** (can't happen accidentally)

### Skip Methods

#### Method 1: Environment Variable (Session-Level)
```bash
export SKIP_DECOMPOSE_BLOCK=1
# Valid for current shell session only
```

Advantages:
- Explicit human action
- Session-scoped (expires naturally)
- Cannot be accidentally committed

Disadvantages:
- Requires shell access
- Session-scoped (need re-export if reconnect)

#### Method 2: Skip File (Temporary)
```bash
echo '{"reason":"production-incident","created_by":"operator","created_at":"2026-02-05T10:30:00Z"}' > .skip_decompose
# Auto-expires in 1 hour
```

Advantages:
- Quick activation without shell
- Time-limited (auto-cleanup)
- Persists across sessions (within 1 hour)

Disadvantages:
- File-based (could be forgotten)
- Must manually delete or wait for expiry

#### Method 3: Global Disable (Development Only)
```bash
export DISABLE_HOOK_BLOCKING=1
# Disables ALL hook blocking
```

**IMPORTANT**: This is for development/testing only. Not recommended for production.

### Skip Audit Logging

Every skip is logged to `logs/hook-enforcement/skips/`:

```json
{
  "timestamp": "2026-02-05T10:30:45Z",
  "skip_method": "env_var",
  "skip_variable": "SKIP_DECOMPOSE_BLOCK",
  "session_id": "abc123",
  "bypassed_task": {
    "task_type": "new_feature",
    "granularity": 4,
    "confidence": 0.8,
    "input_preview": "Implement authentication..."
  },
  "operator_id": "human_name_or_system",
  "reason": "production-incident",
  "planned_duration_minutes": 30,
  "actual_duration_minutes": null,
  "outcome": null,
  "post_skip_decomposition": false
}
```

### Skip Review Process

Daily automated checks:
- Alert if skip count > 3 in single day
- Alert if skip exceeded planned duration by 2x
- Alert if skip was never followed by proper decomposition

---

## Principle 6: Configuration is Law

### Single Source of Truth

All rules come from configuration files, never from code logic.

**Good**:
```python
# In hook code
severity_config = load_config('agent-rules.json')
if severity_config['critical']['exit_code'] == 2:
    sys.exit(2)
```

**Bad**:
```python
# Hardcoded in hook code
if VIOLATION_IS_CRITICAL:
    sys.exit(2)  # Magic number, not configurable
```

### Configuration Schema Validation

Every configuration file has a JSON schema:

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Agent Rules Configuration",
  "type": "object",
  "properties": {
    "rule_sets": {
      "type": "object",
      "properties": {
        "base": { "type": "object" }
      },
      "required": ["base"]
    }
  },
  "required": ["rule_sets", "agent_overrides"]
}
```

**Validation happens**:
- At system startup (config loading)
- On configuration file modification
- As part of pre-commit hooks
- As part of deployment validation

### Configuration Versioning

Each config file includes version tracking:

```json
{
  "version": "1.2.0",
  "created_at": "2026-01-17",
  "updated_at": "2026-02-04",
  "changelog": [
    "v1.2.0: Added monitor_restrictions rule set",
    "v1.1.0: Added software-architect agent"
  ]
}
```

**Benefits**:
- Track when rules changed
- Correlate issues with configuration versions
- Rollback capability
- Change audit trail

---

## Principle 7: Failure Modes and Graceful Degradation

### Fail-Open vs. Fail-Closed

**Rule of Thumb**: Security rules fail-closed (block), operational rules fail-open (allow)

| Rule Type | Failure Mode | Rationale |
|---|---|---|
| `no_secrets_in_output` | Fail-closed (block) | Secret leak is severe |
| `no_solo_work` | Fail-closed (block) | Quality degradation acceptable |
| `ai_tone_detection` | Fail-open (allow) | Tone detection is guidance, not law |
| `role_boundaries` | Fail-closed (block) | Architecture integrity critical |
| `task_decomposition` | Fail-open (allow) | Better one complex task than nothing |

### Configuration Load Failure

If `config/rules/agent-rules.json` is invalid:
1. Log error to stderr
2. Load fallback minimal rules (base safety rules only)
3. Allow execution with warning banner
4. Report configuration error

**Not acceptable**: Crashing because configuration is malformed

### Hook Execution Failure

If a hook crashes:
1. Catch exception
2. Log full exception to `logs/hooks/errors/`
3. Failsafe wrapper decides: block or allow
4. Output diagnostic message
5. Continue or halt based on severity

**Example**:
```python
try:
    violations = validate_against_rules(agent_id, output, config)
except Exception as e:
    log_error(f"Hook validation crashed: {e}")
    # For output validation, fail-closed
    violations = [
        {
            'rule_id': 'hook_error',
            'severity': 'critical',
            'action': 'block',
            'message': 'Safety validation system error'
        }
    ]
```

---

## Principle 8: Transparency and Debugging

### Rule Enforcement Transparency

When a rule blocks execution, the output must include:

```
[BLOCKED] {Rule ID}: {Human-readable reason}

{Detailed explanation of why this rule exists}

{Options to proceed:}
1. {Fix the underlying issue}
2. {Use skip mechanism if emergency}
3. {Decompose the task}

{Related rules:}
- {rule_id_2}
- {rule_id_3}

{See also:} config/rules/agent-rules.json#{rule_id}
```

### Debugging: Rule Matching

Every rule violation includes matched content:

```json
{
  "rule_id": "ai_smell_detection",
  "severity": "warning",
  "matched": [
    "you can",
    "I would like to"
  ],
  "context_snippet": "...you can easily integrate this... I would like to suggest..."
}
```

This allows developers to see exactly what triggered the rule.

### Debugging: Rule Configuration

Hook code logs which rules were actually loaded:

```
[DEBUG] agent_id=copywriter
  Loaded rule sets: base, content_quality, character_consistency
  Rule count: 12
  Applicable rules: [ai_smell_detection, no_markdown_tables, strong_assertions, ...]
  Disabled rules: code_quality
```

This helps diagnose "why didn't my rule fire?"

---

## Principle 9: Separation of Concerns

### Three Layers

```
Layer 1: Configuration (JSON)
├─ What rules exist
├─ When to apply them
├─ What actions to take
└─ No business logic

Layer 2: Hooks (Python)
├─ Detect violations
├─ Apply configured actions
├─ Log results
└─ No rule definition

Layer 3: Application (All)
├─ Make rule-aware decisions
├─ Call hooks at right points
├─ React to exit codes
└─ Calls hooks, doesn't enforce directly
```

### Violation of Separation: Antipattern

**Bad**:
```python
# In inject_context.py - mixing config and logic
if "sql injection" in user_input or "drop table" in user_input:
    if granularity > 3:
        # Dangerous SQL - block!
        sys.exit(2)
```

**Problems**:
- Rule hardcoded in Python
- Can't adjust thresholds without code changes
- Can't audit which version of rules applied
- Different from other rules (inconsistent)

**Good**:
```python
# In inject_context.py - load and apply config
rules = config['rule_sets']['security']
violations = validate_against_rules(user_input, rules)
for violation in violations:
    if violation['action'] == 'block':
        sys.exit(violation['exit_code'])
```

### Configuration: Single Responsibility

Each configuration file has one purpose:

| File | Purpose | Scope |
|---|---|---|
| `agent-rules.json` | What rules exist, agent mappings | All agents |
| `hook-enforcement-scope.json` | Decomposition enforcement boundary | Task decomposition |
| `code-quality.json` | Code quality standards | Operations agents |
| `freshness-rules.json` | Data freshness requirements | Research agents |

**Not**: A single `rules.json` with everything mixed together

---

## Implementation Checklist

Use this checklist when implementing hook-driven enforcement:

### 1. Define the Rule
- [ ] Rule ID is unique and descriptive
- [ ] Severity level is appropriate (critical/error/warning/info)
- [ ] Pattern/condition is testable
- [ ] Action is defined (block/warn_and_log/warn/log)
- [ ] Exceptions are documented
- [ ] Agent applicability is clear

### 2. Add to Configuration
- [ ] Add entry to appropriate config file (agent-rules.json, etc.)
- [ ] Follow JSON schema
- [ ] Include changelog entry with version number
- [ ] Validate JSON schema compliance

### 3. Implement Hook
- [ ] Choose injection point (UserPromptSubmit/PostToolUse/PostTaskCompletion)
- [ ] Add rule validation function
- [ ] Implement pattern matching
- [ ] Log violations to audit trail
- [ ] Execute configured action

### 4. Test Coverage
- [ ] Unit test: Pattern matches correctly
- [ ] Unit test: Pattern doesn't match exceptions
- [ ] Unit test: Correct action executed
- [ ] E2E test: Hook fires at injection point
- [ ] E2E test: Exit code correct
- [ ] E2E test: Audit log created
- [ ] Negative test: Violation is detected

### 5. Documentation
- [ ] Add health check procedure to CLAUDE.md
- [ ] Document rule rationale in config file
- [ ] Add user-facing error message
- [ ] Document skip procedure if applicable
- [ ] Add to relevant design documents

### 6. Monitoring
- [ ] Add alert if violation rate spikes
- [ ] Add metric for rule effectiveness
- [ ] Plan rule review cadence
- [ ] Document how to tune thresholds

### 7. Rollout
- [ ] Start in warning-only mode
- [ ] Monitor for false positives
- [ ] Collect user feedback
- [ ] Escalate to blocking if appropriate
- [ ] Document final enforcement level

---

## Key Files Reference

| File | Purpose | When to Edit |
|---|---|---|
| `CLAUDE.md` | System health procedures | When adding/removing automated systems |
| `config/rules/agent-rules.json` | Agent rules configuration | When defining new rules or agent roles |
| `config/rules/hook-enforcement-scope.json` | Task decomposition boundaries | When tuning decomposition triggers |
| `scripts/hooks/inject_context.py` | UserPromptSubmit hook impl | When adding injection-point logic |
| `scripts/hooks/post_edit.py` | PostToolUse hook impl | When adding tool-usage validation |
| `scripts/hooks/post_task.py` | PostTaskCompletion hook impl | When adding output validation |
| `logs/agent-rules/` | Rule violation logs | For auditing/debugging |
| `logs/hook-enforcement/` | Skip usage logs | For compliance review |

---

## Quick Reference: Rule vs. Non-Rule

### What Becomes a Hook-Enforced Rule

✓ Rules that prevent system breakdown
- "Never reveal secrets"
- "No solo work on complex tasks"
- "Role X cannot edit file Y"
- "Complex tasks must be decomposed"

✓ Rules that prevent dangerous operations
- "No pkill -f"
- "No rm -rf /"
- "No shell injection in subprocess"

✓ Rules that maintain architectural integrity
- "Monitor agents cannot edit code"
- "Subagent-required pattern must be respected"
- "Task decomposition must complete before execution"

### What Stays as Documentation

✗ Guidance and best practices
- "Use active voice in writing"
- "Include citations in research"
- "Write clear commit messages"

✗ Process recommendations
- "Consider breaking tasks into subtasks"
- "Double-check facts before publishing"
- "Test code before committing"

✗ Context/mission statements
- "Your role is..."
- "The goal of this session is..."
- "Please be aware that..."

**Key distinction**: "Must never do X" → Hook rule. "Should probably do X" → Documentation.

---

## Related Documents

- `/docs/designs/hook-enforcement-design.md` - Implementation details for decomposition blocking
- `/docs/designs/subagent-enforcement-design.md` - Subagent delegation enforcement
- `/docs/designs/exit-code-specification.md` - Exit code meanings and handling
- `/docs/enforcement/role-enforcement-guide.md` - Role-based access control
- `/config/rules/agent-rules.json` - Agent rule configuration
- `/config/rules/hook-enforcement-scope.json` - Enforcement scope configuration

---

## Version History

| Version | Date | Author | Changes |
|---|---|---|---|
| 1.0.0 | 2026-02-05 | Organization Designer | Initial design principles |

*Last updated: 2026-02-05*
