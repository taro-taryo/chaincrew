"""
ChainCrew v3.24 - Constants Definition

v3.24 update (2026-01-18):
- Added autonomous execution runner settings (AUTONOMOUS_CONFIG)
- Uses --dangerously-skip-permissions flag
- Task ID: 2.29

v3.23 update (2026-01-17):
- TASK-044: Added triple_review settings to all flows
- Added 8-axis evaluation system support flag
- Extended FLOWS_WITH_TRIPLE_REVIEW to all flows

v3.20 update (2026-01-17):
- Added infra flow specialist agents
  - software-architect: Architecture review
  - flow-engineer: Flow design/modification
- Increased infra flow max_turns from 40 to 50

v3.19 update (2026-01-17):
- Added global test-required policy
- Flows with code changes require all tests to pass
- Block completion report when tests not executed or failed

v3.18 update (2026-01-17):
- Made test gate mandatory for infra flow

v3.5 update (2026-01-17):
- Major revision of DISALLOWED_TOOLS (critical bug fix)
- Removed WebSearch/WebFetch/Bash/mcp__* from ban list
- Reason: These tools are essential for market research, MCP integration, and test execution

v3.4 update (2026-01-15):
- Added ui-review flow (forced UI/UX review)
- Added UI/UX related keywords
"""

from pathlib import Path
from chaincrew.paths import get_project_root

# Path settings (resolved via chaincrew.paths)
BASE_PATH = get_project_root()
AGENTS_PATH = BASE_PATH / "agents"
LOGS_PATH = BASE_PATH / "logs" / "automation"
CLAUDE_MD_PATH = BASE_PATH / "CLAUDE.md"
STATUS_PATH = BASE_PATH / "status"
OUTPUTS_PATH = BASE_PATH / "outputs" / "tasks"

# Flow definitions
FLOWS = {
    "quick": {
        "agents": ["ceo"],
        "description": "Fast decision (CEO only)",
        "max_retries": 1,
        "max_turns": 10,
        # v3.23: Triple review settings
        "triple_review": False,  # Quick flow skips review
        "meta_evaluation": False,
    },
    "content": {
        "agents": ["copywriter", "human-voice-checker", "character-consistency-validator", "qa-lead"],
        "description": "Article/content production",
        "max_retries": 2,
        "max_turns": 30,
        # v3.23: Triple review settings
        "triple_review": True,
        "meta_evaluation": True,  # 8-axis evaluation enabled
    },
    "research": {
        "agents": ["trend-analyst", "strategy-director", "ceo"],
        "description": "Market research and analysis",
        "max_retries": 2,
        "max_turns": 50,
        # v3.23: Triple review settings
        "triple_review": True,
        "meta_evaluation": True,
    },
    "qa": {
        "agents": ["human-voice-checker", "qa-lead"],
        "description": "Quality check",
        "max_retries": 2,
        "max_turns": 20,
        # v3.23: Triple review settings
        "triple_review": True,
        "meta_evaluation": True,
    },
    "launch": {
        "agents": ["operations-lead", "ceo"],
        "description": "Listing/launch",
        "max_retries": 1,
        "max_turns": 30,
        # v3.23: Triple review settings
        "triple_review": True,  # Listing prioritizes quality
        "meta_evaluation": True,
    },
    "feasibility": {
        "agents": ["technical-feasibility-analyst", "operations-lead"],
        "description": "Technical verification",
        "max_retries": 1,
        "max_turns": 40,
        # v3.23: Triple review settings
        "triple_review": True,
        "meta_evaluation": True,
    },
    "infra": {
        # v3.20: Added specialist agents (2026-01-17)
        # Includes design review and flow design specialists
        "agents": [
            "chaincrew-lead",       # Management/policy decisions
            "software-architect",   # Architecture review
            "flow-engineer",        # Flow design/modification
            "component-developer",  # Component development
            "test-engineer",        # Test design/execution
            "code-reviewer",        # Code review
        ],
        "description": "ChainCrew infrastructure maintenance/modification",
        "max_retries": 2,
        "max_turns": 50,  # v3.20: Increased with specialist additions
        # v3.18: Made test gate mandatory (2026-01-17 defect fix)
        "test_required": True,
        "test_gate": {
            "agent": "test-engineer",
            "must_execute": True,  # Test execution required
            "must_pass": True,     # Test pass required
            "block_on_skip": True, # Block completion report on skip
        },
        # v3.23: Triple review settings
        "triple_review": True,
        "meta_evaluation": True,
    },
    "ui-review": {
        "agents": ["ui-designer", "ux-designer", "usability-tester"],
        "description": "UI/UX review and usability testing",
        "max_retries": 2,
        "max_turns": 30,
        # v3.23: Triple review settings
        "triple_review": True,
        "meta_evaluation": True,
    },
    # v3.17: 2-instance collaboration flow
    "dual-instance": {
        "agents": [],  # Determined dynamically (uses dual_instance_executor)
        "description": "Producer/Reviewer collaboration (eliminates self-bias)",
        "max_retries": 1,
        "max_turns": 50,
        "dual_instance": True,  # Collaboration mode flag
        "producer_agent": "copywriter",  # Default Producer
        "reviewer_agent": "qa-lead",  # Default Reviewer
        "max_rounds": 5,  # Maximum number of rounds
        # v3.23: Triple review settings (collaboration has separate Meta-Review integration)
        "triple_review": True,
        "meta_evaluation": True,
    },
}

# v3.17: Collaboration mode settings (2 instances)
DUAL_INSTANCE_CONFIG = {
    "default_producer": "copywriter",
    "default_reviewer": "qa-lead",
    "max_rounds": 5,
    # Producer/Reviewer settings per flow
    "flow_mappings": {
        "content": {"producer": "copywriter", "reviewer": "human-voice-checker"},
        "research": {"producer": "trend-analyst", "reviewer": "strategy-director"},
        "infra": {"producer": "component-developer", "reviewer": "code-reviewer"},
        "feasibility": {"producer": "technical-feasibility-analyst", "reviewer": "operations-lead"},
    },
}

# v3.21: Triple review system settings (TASK-032~034)
# Multi-perspective review by Producer/Reviewer/Meta-Reviewer
TRIPLE_INSTANCE_CONFIG = {
    # Default settings
    "default": {
        "producer": "copywriter",
        "reviewer": "qa-lead",
        "meta_reviewer": "ceo",
        "max_rounds": 3,
        "review_focus": [],
    },

    # Content production flow
    "content": {
        "producer": "copywriter",
        "reviewer": "human-voice-checker",
        "meta_reviewer": "editor",
        "max_rounds": 3,
        "review_focus": [
            "AI-tone check",
            "Character consistency",
            "Readability",
        ],
    },

    # Market research flow
    "research": {
        "producer": "trend-analyst",
        "reviewer": "strategy-director",
        "meta_reviewer": "ceo",
        "max_rounds": 2,
        "review_focus": [
            "Data accuracy",
            "Logical leaps",
            "Conclusion validity",
        ],
    },

    # Infrastructure development flow
    "infra": {
        "producer": "component-developer",
        "reviewer": "code-reviewer",
        "meta_reviewer": "software-architect",
        "max_rounds": 3,
        "review_focus": [
            "Code quality",
            "Test coverage",
            "Design validity",
        ],
    },

    # Technical verification flow
    "feasibility": {
        "producer": "technical-feasibility-analyst",
        "reviewer": "operations-lead",
        "meta_reviewer": "ceo",
        "max_rounds": 2,
        "review_focus": [
            "Technical feasibility",
            "Risk assessment",
            "Alternative exploration",
        ],
    },

    # QA flow
    "qa": {
        "producer": "qa-lead",
        "reviewer": "final-review-specialist",
        "meta_reviewer": "ceo",
        "max_rounds": 2,
        "review_focus": [
            "Quality criteria fulfillment",
            "Checklist coverage",
            "Edge case consideration",
        ],
    },

    # Launch flow
    "launch": {
        "producer": "operations-lead",
        "reviewer": "qa-lead",
        "meta_reviewer": "ceo",
        "max_rounds": 2,
        "review_focus": [
            "Listing preparation completeness",
            "Copy-paste file accuracy",
            "Risk confirmation",
        ],
    },
}

# v3.23: Flows with triple review enabled (all flows)
# Enable triple review for all flows except quick
FLOWS_WITH_TRIPLE_REVIEW = [
    "content",       # Content prioritizes quality
    "launch",        # Listing has zero tolerance for failure
    "research",      # Research result accuracy
    "qa",            # Quality of quality checks
    "feasibility",   # Technical verification validity
    "infra",         # Infrastructure code quality
    "ui-review",     # UI review quality
    "dual-instance", # Collaboration quality
]

# v3.23: 8-axis evaluation system settings
META_EVALUATION_CONFIG = {
    "enabled": True,
    "default_weights": {
        "specificity": 1.0,
        "evidence_based": 1.0,
        "prioritization": 0.8,
        "constructiveness": 0.9,
        "scope_fit": 1.2,
        "feasibility": 0.8,
        "consistency": 1.0,
        "completeness": 0.9,
    },
    "quality_thresholds": {
        "excellent": 14,
        "standard": 10,
        "needs_improvement": 6,
        "fail": 0,
    },
    # Quality thresholds per flow
    "flow_thresholds": {
        "content": 13,  # Content is stricter
        "launch": 14,   # Listing is strictest
        "infra": 12,    # Infrastructure is standard
        "research": 11, # Research is slightly relaxed
        "default": 12,
    },
}

# Task patterns that skip triple review
SKIP_TRIPLE_REVIEW_PATTERNS = [
    "urgent",
    "quick",
    "15-minute rule",
]

# v3.19: Global test-required policy
# Applies to all flows with code changes
TEST_POLICY = {
    "enabled": True,
    "rules": {
        # 1. Write tests for modified code
        "test_for_changes": True,
        # 2. All tests must pass
        "all_tests_must_pass": True,
        # 3. Do not complete if tests fail
        "block_completion_on_failure": True,
    },
    # Flows with code changes (tests required)
    "code_change_flows": ["infra", "feasibility", "dual-instance"],
    # Test detection patterns
    "test_patterns": {
        "pass_keywords": ["test passed", "PASS", "success", "OK", "all tests passed", "tests passed"],
        "fail_keywords": ["test failed", "FAIL", "error", "failure", "NG", "tests failed"],
    },
    # Error messages for tests not executed
    "error_messages": {
        "no_test": "Tests not executed: Please write tests for the modified code",
        "test_failed": "Tests failed: Cannot complete until all tests pass",
    },
}

# Tools prohibited for subagents
# v3.5 major revision: "dangerous" or "unstable" are not reasons for prohibition
# If needed, can confirm on a case-by-case basis (controllable via permission_mode settings)
DISALLOWED_TOOLS = [
    "KillShell",      # Force-terminating running processes is hard to recover from
]

# Flow selection keywords
# v3.24: Added technical document keywords (proper routing to feasibility/infra flows)
FLOW_KEYWORDS = {
    "content": ["article", "content", "writing", "draft", "text", "blog", "post"],
    "research": ["research", "analysis", "market", "competitor", "trend"],
    "qa": ["check", "verify", "quality"],
    "launch": ["listing", "publish", "release", "launch"],
    "feasibility": [
        "technical", "feasibility", "PoC", "MCP", "API",
        "design document", "specification", "architecture", "requirements", "technical verification"
    ],
    "quick": ["decision", "determination", "approval", "Go/NoGo"],
    "infra": [
        "ChainCrew", "bug fix", "infrastructure", "flow modification", "component",
        "review checklist", "system design", "deploy", "infra configuration"
    ],
    "ui-review": ["GUI", "UI", "screen", "window", "interface", "desktop app"],
    # v3.17: Collaboration mode
    "dual-instance": ["collaboration", "mutual check", "bias elimination", "Producer", "Reviewer"],
}

# AI-sounding phrases
AI_PHRASES = [
    "you can",
    "why not try",
    "feel free to",
    "it can be said that",
    "wouldn't you say",
]

# Critical error keywords
CRITICAL_ERRORS = [
    "structural issue",
    "requirements misunderstanding",
    "out of scope",
]

# v3.24: Autonomous execution runner settings
AUTONOMOUS_CONFIG = {
    # Basic settings
    "enabled": True,
    "max_turns_default": 50,
    "idle_timeout_seconds": 60,
    "check_interval_seconds": 5,

    # Claude CLI settings
    "cli_flags": [
        "--dangerously-skip-permissions",
    ],

    # Queue integration
    "queue_enabled": True,
    "continuous_mode_default": False,

    # Log settings
    "log_outputs": True,
    "log_retention_days": 7,

    # Safety settings
    "max_consecutive_failures": 3,  # Stop on consecutive failures
    "forbidden_task_patterns": [
        "pkill",
        "rm -rf",
        "DROP TABLE",
    ],
}

# v3.25: Critical Quality Auditor Gate settings (CRITICAL-001 support)
# Strict verification by Critical Quality Auditor at Gate review points
QUALITY_GATE_CONFIG = {
    # Auditor agent
    "auditor_agent": "brutal-critic",

    # Feature enable flag (for gradual rollout)
    "enabled": True,

    # Gate definitions
    "gates": {
        # Gate 0: After prototype completion
        "gate_0": {
            "trigger": "prototype_complete",
            "flows": ["feasibility"],
            "checks": [
                "execution_test",      # Does it actually work?
                "dependency_check",    # Are dependencies in place?
            ],
            "block_on_fail": True,
        },
        # Gate 3: After QA completion / before listing
        "gate_3": {
            "trigger": "qa_complete",
            "flows": ["content", "launch"],
            "checks": [
                "customer_usability",  # Can customers actually use it?
                "edge_cases",          # Are edge cases considered?
            ],
            "block_on_fail": True,
        },
        # Gate 4: After test success
        "gate_4": {
            "trigger": "test_success",
            "flows": ["infra"],
            "checks": [
                "production_readiness",  # Does it work in production?
                "integration_test",      # Are integration tests included?
            ],
            "block_on_fail": True,
        },
        # Gate 5: Before final approval
        "gate_5": {
            "trigger": "final_approval",
            "flows": ["launch"],
            "checks": [
                "full_process_review",  # Full process retrospective
            ],
            "block_on_fail": True,
        },
    },

    # Audit skip patterns (emergency only)
    "skip_patterns": [
        "urgent",
        "15-minute rule",
        "quick",
    ],

    # Audit retry settings
    "max_audit_retries": 2,

    # Audit result severity levels
    "severity_levels": {
        "CRITICAL": {"block": True, "escalate": True},
        "HIGH": {"block": True, "escalate": False},
        "MEDIUM": {"block": False, "escalate": False},
        "LOW": {"block": False, "escalate": False},
    },

    # Report output path
    "report_path": "data/quality-audit/reports",
}

# v3.26: Self-healing settings
# IMPROVE-001 support: Automatic repair pipeline for test failures
HEAL_CONFIG = {
    # Feature enable flag
    "enabled": True,

    # Maximum repair attempts
    "max_attempts": 3,

    # Timeout (seconds)
    "timeout_seconds": 300,

    # Auto-commit after repair
    "auto_commit": False,

    # Confirm before applying patches that require confirmation
    "require_confirmation": True,

    # Escalation threshold (escalate after this many failures)
    "escalation_threshold": 2,

    # Flows where self-healing applies
    "applicable_flows": ["infra", "feasibility", "dual-instance"],

    # Escalation settings
    "escalation": {
        "create_issue": True,       # Auto-create Issue
        "notify_slack": False,      # Slack notification (not implemented)
        "block_completion": True,   # Block completion
    },

    # Repair strategy settings
    "strategies": {
        "import_error": {
            "auto_install": True,   # Auto-execute pip install
        },
        "syntax_error": {
            "use_claude": True,     # Fix with Claude API
        },
        "assertion_failure": {
            "use_claude": True,     # Fix with Claude API
        },
    },

    # Report output path
    "report_path": "logs/heal_reports",
}
