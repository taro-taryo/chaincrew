#!/bin/bash
#
# start.sh - セッション開始スクリプト v5.0
#
# 使い方:
#   ./start.sh           セッション開始
#   ./start.sh --new     新規セッション（確認あり）
#   ./start.sh -n -f     新規セッション（確認スキップ）
#   ./start.sh --status  セッション状態表示
#   ./start.sh --help    ヘルプ表示
#
# v5.0: WebSocket/モニター機能を削除、シンプル化
#

cd "$(dirname "$0")"

# =============================================================================
# Python環境検出
# =============================================================================

find_python_with_sdk() {
    # 1. config/python_env.json があればそれを使用
    if [ -f "config/python_env.json" ]; then
        configured_python=$(grep '"python_executable"' config/python_env.json | sed 's/.*: *"\([^"]*\)".*/\1/')
        if [ -n "$configured_python" ] && [ -x "$configured_python" ]; then
            if "$configured_python" -c "import claude_agent_sdk" &> /dev/null; then
                echo "$configured_python"
                return 0
            fi
        fi
    fi

    # 2. pyenv versions から claude_agent_sdk が使えるものを探す
    if command -v pyenv &> /dev/null; then
        for version in $(pyenv versions --bare 2>/dev/null | grep -E '^3\.11'); do
            pyenv_python="$HOME/.pyenv/versions/$version/bin/python3"
            if [ -x "$pyenv_python" ]; then
                if "$pyenv_python" -c "import claude_agent_sdk" &> /dev/null; then
                    echo "$pyenv_python"
                    return 0
                fi
            fi
        done
    fi

    # 3. システムの python3 をチェック
    if command -v python3 &> /dev/null; then
        if python3 -c "import claude_agent_sdk" &> /dev/null; then
            echo "python3"
            return 0
        fi
    fi

    # 4. 見つからなかった
    return 1
}

# 適切なPythonを検出（SDKありを優先）
PYTHON_CMD=$(find_python_with_sdk)
SDK_AVAILABLE=true

if [ -z "$PYTHON_CMD" ]; then
    SDK_AVAILABLE=false
    # SDKなしでも起動可能なPythonを探す
    if command -v python3 &> /dev/null; then
        PYTHON_CMD="python3"
    elif command -v python &> /dev/null; then
        PYTHON_CMD="python"
    fi

    if [ -z "$PYTHON_CMD" ]; then
        echo "[ERROR] Pythonが見つかりません"
        echo ""
        echo "解決方法:"
        echo "  macOS:   brew install python@3.11"
        echo "  Ubuntu:  sudo apt install python3"
        exit 1
    fi

    echo ""
    echo "┌─────────────────────────────────────────────────────────────┐"
    echo "│ ⚠️  警告: claude-agent-sdk が見つかりません                  │"
    echo "├─────────────────────────────────────────────────────────────┤"
    echo "│ ChainCrewの中核機能が制限されます:                         │"
    echo "│   ✗ フロー実行 (/flow-content, /flow-research等)           │"
    echo "│   ✗ エージェント連鎖 (AgentRunner)                         │"
    echo "│   ✗ 自律的タスク処理                                       │"
    echo "├─────────────────────────────────────────────────────────────┤"
    echo "│ インストール: pip install claude-agent-sdk                 │"
    echo "│ または:       ./setup.sh でセットアップをやり直す          │"
    echo "└─────────────────────────────────────────────────────────────┘"
    echo ""
fi

echo "[start.sh] 使用Python: $PYTHON_CMD"
if [ "$SDK_AVAILABLE" = true ]; then
    echo "[start.sh] claude-agent-sdk: ✓ 利用可能"
else
    echo "[start.sh] claude-agent-sdk: ✗ 未インストール（フロー実行制限）"
fi

# =============================================================================
# セットアップ完了チェック
# =============================================================================

if [ ! -f ".claude/settings.local.json" ]; then
    echo ""
    echo "[ERROR] セットアップが完了していません"
    echo ""
    echo "初回セットアップを実行してください:"
    echo "  ./setup.sh"
    echo ""
    exit 1
fi

# =============================================================================
# Git hooks自動設定
# =============================================================================

if [ -d ".git" ]; then
    git config core.hooksPath scripts/hooks 2>/dev/null || true
fi

# =============================================================================
# セッション開始
# =============================================================================

echo ""
echo "=== セッション開始 ==="
echo ""

# session_manager.py に委譲
$PYTHON_CMD scripts/session_manager.py "$@"
exit $?
