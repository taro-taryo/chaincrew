#!/bin/bash
#
# AI Agent Organization - 初期セットアップスクリプト
#
# フォーク後に1回だけ実行してください。
#
# 使い方:
#   ./setup.sh              対話モードでセットアップ
#   ./setup.sh --defaults   デフォルト設定で自動セットアップ
#   ./setup.sh --check      環境チェックのみ
#

set -e

cd "$(dirname "$0")"

# =============================================================================
# カラー定義
# =============================================================================

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# =============================================================================
# ヘルパー関数
# =============================================================================

info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

success() {
    echo -e "${GREEN}[OK]${NC} $1"
}

warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# =============================================================================
# オプション解析
# =============================================================================

USE_DEFAULTS=false
CHECK_ONLY=false

for arg in "$@"; do
    case "$arg" in
        --defaults)
            USE_DEFAULTS=true
            ;;
        --check)
            CHECK_ONLY=true
            ;;
        --help|-h)
            echo "AI Agent Organization - 初期セットアップ"
            echo ""
            echo "使い方:"
            echo "  ./setup.sh              対話モードでセットアップ"
            echo "  ./setup.sh --defaults   デフォルト設定で自動セットアップ"
            echo "  ./setup.sh --check      環境チェックのみ"
            echo ""
            exit 0
            ;;
    esac
done

# =============================================================================
# バナー
# =============================================================================

echo ""
echo "=================================================="
echo "  AI Agent Organization - Initial Setup"
echo "=================================================="
echo ""

# =============================================================================
# Step 1: Python環境チェック
# =============================================================================

info "Step 1: Python環境をチェック中..."

# Python 3.10+ が必要（pip も使えること）
PYTHON_CMD=""

# 有効なPythonかチェックする関数
check_python_valid() {
    local py="$1"
    # バージョンチェック
    local version=$("$py" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null)
    if [ -z "$version" ]; then
        return 1
    fi
    local major=$(echo "$version" | cut -d. -f1)
    local minor=$(echo "$version" | cut -d. -f2)
    if [ "$major" -lt 3 ] || ([ "$major" -eq 3 ] && [ "$minor" -lt 10 ]); then
        return 1
    fi
    # pip が使えるかチェック
    if ! "$py" -m pip --version &>/dev/null; then
        return 1
    fi
    echo "$version"
    return 0
}

# 1. pyenv から探す（推奨）
if command -v pyenv &> /dev/null; then
    for version in $(pyenv versions --bare 2>/dev/null | grep -E '^3\.(1[0-9]|[2-9][0-9])' | sort -rV); do
        pyenv_python="$HOME/.pyenv/versions/$version/bin/python3"
        if [ -x "$pyenv_python" ]; then
            py_version=$(check_python_valid "$pyenv_python")
            if [ -n "$py_version" ]; then
                PYTHON_CMD="$pyenv_python"
                success "pyenv Python $py_version が見つかりました（pip利用可）"
                break
            fi
        fi
    done
fi

# 2. Homebrew Python を探す
if [ -z "$PYTHON_CMD" ]; then
    for brew_py in /usr/local/bin/python3 /opt/homebrew/bin/python3; do
        if [ -x "$brew_py" ]; then
            py_version=$(check_python_valid "$brew_py")
            if [ -n "$py_version" ]; then
                PYTHON_CMD="$brew_py"
                success "Homebrew Python $py_version が見つかりました（pip利用可）"
                break
            fi
        fi
    done
fi

# 3. システムの python3 を探す（最後の手段）
if [ -z "$PYTHON_CMD" ]; then
    # which で見つかるものを試す
    sys_python=$(which python3 2>/dev/null)
    if [ -n "$sys_python" ] && [ -x "$sys_python" ]; then
        py_version=$(check_python_valid "$sys_python")
        if [ -n "$py_version" ]; then
            PYTHON_CMD="$sys_python"
            success "システム Python $py_version が見つかりました（pip利用可）"
        fi
    fi
fi

if [ -z "$PYTHON_CMD" ]; then
    error "Python 3.10以上（pip利用可）が見つかりません"
    echo ""
    echo "解決方法:"
    echo "  macOS:   brew install python@3.11"
    echo "  pyenv:   pyenv install 3.11"
    echo "  Ubuntu:  sudo apt install python3.11 python3-pip"
    echo ""
    exit 1
fi

# =============================================================================
# Step 2: claude-agent-sdk チェック
# =============================================================================

info "Step 2: claude-agent-sdk をチェック中..."

SDK_AVAILABLE=false
if $PYTHON_CMD -c "import claude_agent_sdk" &> /dev/null; then
    SDK_AVAILABLE=true
    success "claude-agent-sdk がインストール済み"
else
    warn "claude-agent-sdk が見つかりません"
    echo ""
    echo -e "${YELLOW}【重要】claude-agent-sdk はChainCrewの中核機能に必須です${NC}"
    echo "  - フロー実行（/flow-content, /flow-research等）"
    echo "  - エージェント連鎖（AgentRunner経由の自動タスク実行）"
    echo "  - 自律的タスク処理"
    echo ""

    if [ "$CHECK_ONLY" = true ]; then
        echo "インストールコマンド:"
        echo "  $PYTHON_CMD -m pip install claude-agent-sdk"
    elif [ "$USE_DEFAULTS" = true ]; then
        info "claude-agent-sdk をインストール中..."
        if $PYTHON_CMD -m pip install claude-agent-sdk 2>/dev/null; then
            SDK_AVAILABLE=true
            success "claude-agent-sdk をインストールしました"
        else
            error "claude-agent-sdk のインストールに失敗しました"
            echo ""
            echo "手動でインストールしてください:"
            echo "  $PYTHON_CMD -m pip install claude-agent-sdk"
            echo ""
            echo "SDKなしではChainCrewのフロー実行機能が使えません。"
        fi
    else
        read -p "claude-agent-sdkをインストールしますか？ (Y/n): " install_sdk
        if [ "$install_sdk" != "n" ] && [ "$install_sdk" != "N" ]; then
            info "claude-agent-sdk をインストール中..."
            if $PYTHON_CMD -m pip install claude-agent-sdk 2>/dev/null; then
                SDK_AVAILABLE=true
                success "claude-agent-sdk をインストールしました"
            else
                error "claude-agent-sdk のインストールに失敗しました"
                echo ""
                echo "手動でインストールしてください:"
                echo "  $PYTHON_CMD -m pip install claude-agent-sdk"
            fi
        else
            warn "SDKなしで続行"
            warn "ChainCrewのフロー実行機能（/flow-content等）は使用できません"
        fi
    fi
fi

# =============================================================================
# Step 3: Claude Code CLI チェック
# =============================================================================

info "Step 3: Claude Code CLI をチェック中..."

if command -v claude &> /dev/null; then
    success "Claude Code CLI がインストール済み"
else
    warn "Claude Code CLI が見つかりません"
    echo ""
    echo "インストール方法: https://docs.anthropic.com/claude-code/getting-started"

    if [ "$CHECK_ONLY" = true ]; then
        exit 1
    fi
fi

# チェックのみの場合はここで終了
if [ "$CHECK_ONLY" = true ]; then
    echo ""
    echo "=================================================="
    echo "  環境チェック完了"
    echo "=================================================="
    exit 0
fi

# =============================================================================
# Step 4: 設定ファイルのコピー
# =============================================================================

info "Step 4: 設定ファイルを初期化中..."

copy_if_not_exists() {
    local src="$1"
    local dest="$2"

    if [ -f "$dest" ]; then
        warn "スキップ: $dest は既に存在"
    else
        cp "$src" "$dest"
        success "作成: $dest"
    fi
}

# .example ファイルをコピー
if [ -f "config/mission.json.example" ]; then
    copy_if_not_exists "config/mission.json.example" "config/mission.json"
fi

if [ -f "config/secretary_config.json.example" ]; then
    copy_if_not_exists "config/secretary_config.json.example" "config/secretary_config.json"
fi

if [ -f "config/python_env.json.example" ]; then
    copy_if_not_exists "config/python_env.json.example" "config/python_env.json"
fi

if [ -f "config/task_stack_config.json.example" ]; then
    copy_if_not_exists "config/task_stack_config.json.example" "config/task_stack_config.json"
fi

if [ -f "config/chaincrew_character.json.example" ]; then
    copy_if_not_exists "config/chaincrew_character.json.example" "config/chaincrew_character.json"
fi

if [ -f ".env.example" ]; then
    copy_if_not_exists ".env.example" ".env"
fi

if [ -f ".claude/settings.local.json.example" ]; then
    copy_if_not_exists ".claude/settings.local.json.example" ".claude/settings.local.json"
fi

# =============================================================================
# Step 5: データディレクトリ初期化
# =============================================================================

info "Step 5: データディレクトリを初期化中..."

# 必要なディレクトリを作成
mkdir -p data/tasks/pending
mkdir -p data/tasks/processed
mkdir -p data/chaincrew
mkdir -p data/violations
mkdir -p data/session
mkdir -p data/security
mkdir -p logs
mkdir -p outputs

# 空のJSONファイルを初期化（存在しない場合のみ）
init_json_file() {
    local file="$1"
    local content="$2"

    if [ ! -f "$file" ]; then
        echo "$content" > "$file"
        success "初期化: $file"
    fi
}

init_json_file "data/tasks/task_stack.json" '{"schema_version": "1.0", "updated_at": "", "stack": [], "completed_today": 0, "stats": {"total_interrupts": 0, "active_count": 0, "suspended_count": 0}}'
init_json_file "data/violations/history.json" '[]'
init_json_file "data/chaincrew/health_state.json" '{"status": "initialized", "last_check": null}'
init_json_file "data/session/proxy_session_state.json" '{}'
init_json_file "data/security/allowlist.json" '{"allowed_domains": [], "allowed_commands": []}'

success "データディレクトリを初期化しました"

# =============================================================================
# Step 6: Git hooks 設定
# =============================================================================

info "Step 6: Git hooks を設定中..."

if [ -d ".git" ]; then
    git config core.hooksPath scripts/hooks 2>/dev/null || true
    success "Git hooks を設定しました"
else
    warn ".git ディレクトリがありません（Git hooks はスキップ）"
fi

# =============================================================================
# Step 7: ミッション設定
# =============================================================================

info "Step 7: ミッション設定..."

if [ -f "config/mission.json" ]; then
    # mission.json が既に設定済みかチェック
    if grep -q '\[YOUR_MISSION_HERE\]' config/mission.json 2>/dev/null; then
        if [ "$USE_DEFAULTS" = true ]; then
            # デフォルトのミッションを設定
            cat > config/mission.json << 'EOF'
{
  "_comment": "Your mission configuration. Edit this to define your AI agent organization's purpose.",
  "mission": "プロジェクト開発 - 高品質なソフトウェアを効率的に開発する",
  "reminder": "ユーザー価値を最優先。シンプルで動くコードを書け。",
  "core_rule_3": {
    "_comment": "Third core rule corresponding to CLAUDE.md",
    "title": "品質の維持",
    "description": "テスト可能で保守しやすいコードを書き、技術的負債を最小化する"
  },
  "kpis": {
    "primary_metric": "タスク完了率",
    "target_value": 100
  },
  "root_problems": [
    "要件の曖昧さ",
    "技術的負債の蓄積",
    "コミュニケーション不足"
  ]
}
EOF
            success "デフォルトミッションを設定しました"
        else
            echo ""
            echo "ミッションが未設定です。"
            echo ""
            echo "ミッション例:"
            echo "  1. プロジェクト開発 - ソフトウェア開発を自動化"
            echo "  2. コンテンツ制作 - ブログ記事の制作を自動化"
            echo "  3. システム自己修復 - システム自体の健全性を維持"
            echo ""
            read -p "ミッションを入力してください（空でデフォルト）: " user_mission

            if [ -z "$user_mission" ]; then
                user_mission="プロジェクト開発 - 高品質なソフトウェアを効率的に開発する"
            fi

            # mission.json を更新
            cat > config/mission.json << EOF
{
  "_comment": "Your mission configuration. Edit this to define your AI agent organization's purpose.",
  "mission": "$user_mission",
  "reminder": "ユーザー価値を最優先。シンプルで動くコードを書け。",
  "core_rule_3": {
    "title": "品質の維持",
    "description": "テスト可能で保守しやすいコードを書く"
  },
  "kpis": {
    "primary_metric": "タスク完了率",
    "target_value": 100
  },
  "root_problems": []
}
EOF
            success "ミッションを設定しました: $user_mission"
        fi
    else
        success "ミッションは既に設定済み"
    fi
fi

# =============================================================================
# Step 8: ChainCrew 整合性チェック
# =============================================================================

info "Step 8: ChainCrew の整合性をチェック中..."

CHAINCREW_OK=true

if [ -f "scripts/verify_chaincrew.py" ]; then
    if $PYTHON_CMD scripts/verify_chaincrew.py --quick 2>/dev/null; then
        success "ChainCrew の整合性チェック完了"
    else
        # SDKがない場合のフォールバック: 基本的なファイル存在チェックのみ
        if [ -d "scripts/chaincrew" ] && [ -f "scripts/chaincrew/__init__.py" ]; then
            warn "ChainCrew インポートテストはスキップ（依存関係不足）"
            warn "完全なチェックには claude-agent-sdk が必要です"
        else
            error "ChainCrew のファイルが不完全です"
            error "scripts/chaincrew ディレクトリを確認してください"
            CHAINCREW_OK=false
        fi
    fi
else
    warn "ChainCrew 検証スクリプトが見つかりません"
fi

# =============================================================================
# Step 9: 検証
# =============================================================================

info "Step 9: セットアップを検証中..."

ERRORS=0

# ChainCrew チェック失敗をカウント
if [ "$CHAINCREW_OK" = false ]; then
    ERRORS=$((ERRORS + 1))
fi

# 必須ファイルチェック
for file in "config/mission.json" "CLAUDE.md" "start.sh"; do
    if [ ! -f "$file" ]; then
        error "必須ファイルがありません: $file"
        ERRORS=$((ERRORS + 1))
    fi
done

# 必須ディレクトリチェック
for dir in "scripts" "rules" "status" "config" "data"; do
    if [ ! -d "$dir" ]; then
        error "必須ディレクトリがありません: $dir"
        ERRORS=$((ERRORS + 1))
    fi
done

# =============================================================================
# 完了
# =============================================================================

echo ""
echo "=================================================="

if [ $ERRORS -eq 0 ]; then
    echo -e "  ${GREEN}セットアップ完了！${NC}"
    echo "=================================================="
    echo ""
    echo "次のステップ:"
    echo ""
    echo "  1. ミッションを確認・編集:"
    echo "     vim config/mission.json"
    echo ""
    echo "  2. セッションを開始:"
    echo "     ./start.sh"
    echo ""
    echo "  3. または Claude Code を直接起動:"
    echo "     claude"
    echo ""
else
    echo -e "  ${RED}セットアップにエラーがあります（$ERRORS 件）${NC}"
    echo "=================================================="
    exit 1
fi
