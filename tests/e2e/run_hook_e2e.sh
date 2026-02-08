#!/bin/bash
#
# E2E Hook Test Runner
#
# Usage:
#   ./tests/e2e/run_hook_e2e.sh                    # Run all E2E tests
#   ./tests/e2e/run_hook_e2e.sh inject_context     # Run inject_context tests only
#   ./tests/e2e/run_hook_e2e.sh --quick            # Quick smoke test
#

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
HOOKS_DIR="$PROJECT_ROOT/scripts/hooks"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "========================================"
echo "E2E Hook Test Runner"
echo "========================================"
echo "Project Root: $PROJECT_ROOT"
echo ""

# Function to run a single hook test
run_hook_test() {
    local hook_name="$1"
    local input="$2"
    local expected_exit_code="$3"
    local description="$4"

    echo -n "Testing: $description... "

    if [ -n "$input" ]; then
        actual_exit_code=$(echo "$input" | python3 "$HOOKS_DIR/$hook_name" > /tmp/hook_output.txt 2>&1; echo $?)
    else
        actual_exit_code=$(python3 "$HOOKS_DIR/$hook_name" > /tmp/hook_output.txt 2>&1; echo $?)
    fi

    if [ "$actual_exit_code" -eq "$expected_exit_code" ]; then
        echo -e "${GREEN}PASS${NC} (exit: $actual_exit_code)"
        return 0
    else
        echo -e "${RED}FAIL${NC} (expected: $expected_exit_code, got: $actual_exit_code)"
        echo "  Output:"
        head -5 /tmp/hook_output.txt | sed 's/^/    /'
        return 1
    fi
}

# Quick smoke test
if [ "$1" = "--quick" ]; then
    echo "Running quick smoke test..."
    echo ""

    FAILED=0

    cd "$PROJECT_ROOT"

    # Test 1: Simple task should pass
    INPUT='{"prompt": "Fix typo", "session_id": "test", "cwd": "'$PROJECT_ROOT'"}'
    run_hook_test "inject_context.py" "$INPUT" 0 "Simple task passes" || FAILED=$((FAILED+1))

    # Test 2: Complex task should block
    INPUT='{"prompt": "Design and implement a complete authentication system with OAuth2, JWT, password reset, and 2FA", "session_id": "test", "cwd": "'$PROJECT_ROOT'"}'
    run_hook_test "inject_context.py" "$INPUT" 2 "Complex task blocks" || FAILED=$((FAILED+1))

    # Test 3: System message should NOT block
    INPUT='{"prompt": "TASK-NOTIFICATION:\nTask completed.\nEND-NOTIFICATION", "session_id": "test", "cwd": "'$PROJECT_ROOT'"}'
    run_hook_test "inject_context.py" "$INPUT" 0 "System message passes" || FAILED=$((FAILED+1))

    # Test 4: Session start works
    run_hook_test "session_start.py" "" 0 "Session start succeeds" || FAILED=$((FAILED+1))

    # Test 5: Session end works
    run_hook_test "session_end.py" "" 0 "Session end succeeds" || FAILED=$((FAILED+1))

    # Test 6: Skip mechanism works
    INPUT='{"prompt": "Design and implement complete microservices architecture with API gateway, service mesh, and distributed tracing", "session_id": "test", "cwd": "'$PROJECT_ROOT'"}'
    SKIP_DECOMPOSE_BLOCK=1 run_hook_test "inject_context.py" "$INPUT" 0 "Skip env var bypasses block" || FAILED=$((FAILED+1))

    echo ""
    echo "========================================"
    if [ $FAILED -eq 0 ]; then
        echo -e "${GREEN}All smoke tests passed!${NC}"
        exit 0
    else
        echo -e "${RED}$FAILED smoke test(s) failed${NC}"
        exit 1
    fi
fi

# Full E2E test suite
echo "Running full E2E test suite..."
echo ""

cd "$PROJECT_ROOT"

# Check if pytest is available
if ! python3 -c "import pytest" 2>/dev/null; then
    echo -e "${YELLOW}Warning: pytest not found. Installing...${NC}"
    pip3 install pytest
fi

# Run specific test class if argument provided
if [ -n "$1" ] && [ "$1" != "--quick" ]; then
    echo "Running tests for: $1"
    python3 -m pytest tests/e2e/test_hooks_e2e.py -v --tb=short -k "$1"
else
    python3 -m pytest tests/e2e/test_hooks_e2e.py -v --tb=short
fi
