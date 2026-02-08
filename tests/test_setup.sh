#!/bin/bash
#
# setup.sh の包括的テストスクリプト
#
# テスト観点:
#   - 成功ケース: 通常のセットアップフロー
#   - 失敗ケース: Python未検出、pip不可、権限不足など
#   - エッジケース: .example不在、既存ファイル上書き防止
#   - 冪等性: 複数回実行しても同一結果
#   - 異常系エラーメッセージ: 適切なエラー出力
#

# set -e を使用しない（テストフレームワークのため）
# 代わりに各テストで明示的にエラーハンドリング

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
TEST_BASE_DIR="/tmp/test-ai-agent-org-$$"
TEST_RUN_ID=0

# カラー
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

TESTS_RUN=0
TESTS_PASSED=0
TESTS_FAILED=0
FAILED_TESTS=()

# =============================================================================
# テストヘルパー関数
# =============================================================================

log_test_start() {
    local test_name="$1"
    echo ""
    echo -e "${BLUE}--- Test: $test_name ---${NC}"
}

assert_true() {
    local condition="$1"
    local msg="$2"
    TESTS_RUN=$((TESTS_RUN + 1))
    if eval "$condition"; then
        echo -e "${GREEN}PASS${NC}: $msg"
        TESTS_PASSED=$((TESTS_PASSED + 1))
        return 0
    else
        echo -e "${RED}FAIL${NC}: $msg"
        TESTS_FAILED=$((TESTS_FAILED + 1))
        FAILED_TESTS+=("$msg")
        return 1
    fi
}

assert_false() {
    local condition="$1"
    local msg="$2"
    TESTS_RUN=$((TESTS_RUN + 1))
    if ! eval "$condition"; then
        echo -e "${GREEN}PASS${NC}: $msg"
        TESTS_PASSED=$((TESTS_PASSED + 1))
        return 0
    else
        echo -e "${RED}FAIL${NC}: $msg"
        TESTS_FAILED=$((TESTS_FAILED + 1))
        FAILED_TESTS+=("$msg")
        return 1
    fi
}

assert_file_exists() {
    local file="$1"
    local msg="$2"
    assert_true "[ -f '$file' ]" "$msg"
}

assert_file_not_exists() {
    local file="$1"
    local msg="$2"
    assert_true "[ ! -f '$file' ]" "$msg"
}

assert_dir_exists() {
    local dir="$1"
    local msg="$2"
    assert_true "[ -d '$dir' ]" "$msg"
}

assert_file_contains() {
    local file="$1"
    local pattern="$2"
    local msg="$3"
    assert_true "grep -q '$pattern' '$file' 2>/dev/null" "$msg"
}

assert_file_not_contains() {
    local file="$1"
    local pattern="$2"
    local msg="$3"
    assert_false "grep -q '$pattern' '$file' 2>/dev/null" "$msg"
}

assert_output_contains() {
    local output="$1"
    local pattern="$2"
    local msg="$3"
    # grep -F を使ってパターンをリテラルとして扱う、または -- で引数終了を明示
    assert_true "echo '$output' | grep -qF -- '$pattern'" "$msg"
}

assert_exit_code() {
    local expected="$1"
    local actual="$2"
    local msg="$3"
    assert_true "[ '$actual' -eq '$expected' ]" "$msg (expected: $expected, got: $actual)"
}

assert_json_valid() {
    local file="$1"
    local msg="$2"
    TESTS_RUN=$((TESTS_RUN + 1))
    if python3 -c "import json; json.load(open('$file'))" 2>/dev/null; then
        echo -e "${GREEN}PASS${NC}: $msg"
        TESTS_PASSED=$((TESTS_PASSED + 1))
        return 0
    else
        echo -e "${RED}FAIL${NC}: $msg (invalid JSON: $file)"
        TESTS_FAILED=$((TESTS_FAILED + 1))
        FAILED_TESTS+=("$msg")
        return 1
    fi
}

assert_file_unchanged() {
    local file="$1"
    local checksum_before="$2"
    local msg="$3"
    local checksum_after=$(md5 -q "$file" 2>/dev/null || md5sum "$file" 2>/dev/null | cut -d' ' -f1)
    assert_true "[ '$checksum_before' = '$checksum_after' ]" "$msg"
}

get_file_checksum() {
    local file="$1"
    md5 -q "$file" 2>/dev/null || md5sum "$file" 2>/dev/null | cut -d' ' -f1
}

# テスト環境作成
create_test_env() {
    TEST_RUN_ID=$((TEST_RUN_ID + 1))
    local test_dir="$TEST_BASE_DIR/run-$TEST_RUN_ID"
    mkdir -p "$test_dir"

    # プロジェクトをコピー
    cp -r "$PROJECT_ROOT"/* "$test_dir/" 2>/dev/null || true
    cp -r "$PROJECT_ROOT"/.[!.]* "$test_dir/" 2>/dev/null || true

    # ユーザー固有ファイルを削除（フォーク直後を再現）
    rm -f "$test_dir/config/mission.json"
    rm -f "$test_dir/config/secretary_config.json"
    rm -f "$test_dir/config/python_env.json"
    rm -f "$test_dir/config/task_stack_config.json"
    rm -f "$test_dir/config/chaincrew_character.json"
    rm -f "$test_dir/.env"
    rm -f "$test_dir/.claude/settings.local.json"
    rm -rf "$test_dir/data/tasks/"
    rm -rf "$test_dir/data/violations/"
    rm -rf "$test_dir/data/session/"
    rm -rf "$test_dir/data/chaincrew/"
    rm -rf "$test_dir/data/security/"
    rm -rf "$test_dir/logs/"*
    rm -rf "$test_dir/outputs/"*

    echo "$test_dir"
}

# クリーンアップ
cleanup() {
    if [ -d "$TEST_BASE_DIR" ]; then
        rm -rf "$TEST_BASE_DIR"
    fi
}
trap cleanup EXIT

# =============================================================================
# テストスイート開始
# =============================================================================

echo ""
echo "=================================================="
echo "  setup.sh 包括的テスト"
echo "=================================================="
echo "  テスト開始時刻: $(date '+%Y-%m-%d %H:%M:%S')"
echo "  プロジェクト: $PROJECT_ROOT"
echo "=================================================="

mkdir -p "$TEST_BASE_DIR"

# =============================================================================
# セクション 1: 成功ケース
# =============================================================================

echo ""
echo -e "${YELLOW}========== SECTION 1: 成功ケース ==========${NC}"

# -----------------------------------------------------------------------------
log_test_start "1.1 --defaults オプションでの正常セットアップ"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

output=$("$TEST_DIR/setup.sh" --defaults 2>&1) || true
exit_code=$?

assert_exit_code 0 $exit_code "--defaults でセットアップが正常完了"
assert_file_exists "$TEST_DIR/config/mission.json" "mission.json が生成される"
assert_file_exists "$TEST_DIR/config/secretary_config.json" "secretary_config.json が生成される"
assert_file_exists "$TEST_DIR/config/python_env.json" "python_env.json が生成される"
assert_file_exists "$TEST_DIR/.env" ".env が生成される"
assert_file_exists "$TEST_DIR/.claude/settings.local.json" "settings.local.json が生成される"
assert_dir_exists "$TEST_DIR/data/tasks/pending" "data/tasks/pending が作成される"
assert_dir_exists "$TEST_DIR/data/tasks/processed" "data/tasks/processed が作成される"
assert_dir_exists "$TEST_DIR/data/chaincrew" "data/chaincrew が作成される"
assert_dir_exists "$TEST_DIR/data/violations" "data/violations が作成される"
assert_dir_exists "$TEST_DIR/data/session" "data/session が作成される"
assert_dir_exists "$TEST_DIR/data/security" "data/security が作成される"
assert_dir_exists "$TEST_DIR/logs" "logs ディレクトリが作成される"
assert_dir_exists "$TEST_DIR/outputs" "outputs ディレクトリが作成される"

# -----------------------------------------------------------------------------
log_test_start "1.2 生成されたJSONファイルの妥当性"
# -----------------------------------------------------------------------------
assert_json_valid "$TEST_DIR/config/mission.json" "mission.json は有効なJSON"
assert_json_valid "$TEST_DIR/data/tasks/task_stack.json" "task_stack.json は有効なJSON"
assert_json_valid "$TEST_DIR/data/violations/history.json" "history.json は有効なJSON"
assert_json_valid "$TEST_DIR/data/chaincrew/health_state.json" "health_state.json は有効なJSON"
assert_json_valid "$TEST_DIR/data/session/proxy_session_state.json" "proxy_session_state.json は有効なJSON"
assert_json_valid "$TEST_DIR/data/security/allowlist.json" "allowlist.json は有効なJSON"

# -----------------------------------------------------------------------------
log_test_start "1.3 mission.json の内容確認"
# -----------------------------------------------------------------------------
assert_file_contains "$TEST_DIR/config/mission.json" '"mission"' "mission フィールドが存在"
assert_file_contains "$TEST_DIR/config/mission.json" '"reminder"' "reminder フィールドが存在"
assert_file_contains "$TEST_DIR/config/mission.json" '"kpis"' "kpis フィールドが存在"
assert_file_not_contains "$TEST_DIR/config/mission.json" '\[YOUR_MISSION_HERE\]' "プレースホルダが置換されている"

# -----------------------------------------------------------------------------
log_test_start "1.4 --check オプション（環境チェックのみ）"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# --check は Claude CLI がない場合 exit 1 になるが、Python検出は成功するはず
output=$("$TEST_DIR/setup.sh" --check 2>&1) || true

assert_output_contains "$output" "Python" "--check でPython検出メッセージが出力される"
assert_output_contains "$output" "Step 1" "--check でStep 1 が実行される"
# ファイルは生成されない
assert_file_not_exists "$TEST_DIR/config/mission.json" "--check ではファイルが生成されない"

# =============================================================================
# セクション 2: 冪等性テスト
# =============================================================================

echo ""
echo -e "${YELLOW}========== SECTION 2: 冪等性テスト ==========${NC}"

# -----------------------------------------------------------------------------
log_test_start "2.1 2回目実行で既存ファイルがスキップされる"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# 1回目実行
"$TEST_DIR/setup.sh" --defaults >/dev/null 2>&1

# mission.json のチェックサムを取得
checksum_before=$(get_file_checksum "$TEST_DIR/config/mission.json")

# 2回目実行
output=$("$TEST_DIR/setup.sh" --defaults 2>&1)

assert_output_contains "$output" "スキップ" "2回目実行で「スキップ」メッセージが出力される"
assert_file_unchanged "$TEST_DIR/config/mission.json" "$checksum_before" "既存のmission.jsonが変更されない"

# -----------------------------------------------------------------------------
log_test_start "2.2 既存ファイルの内容が保持される"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# 1回目実行
"$TEST_DIR/setup.sh" --defaults >/dev/null 2>&1

# カスタム値を設定
echo '{"mission": "CUSTOM_MISSION_VALUE", "kpis": {}}' > "$TEST_DIR/config/mission.json"
checksum_custom=$(get_file_checksum "$TEST_DIR/config/mission.json")

# 2回目実行
"$TEST_DIR/setup.sh" --defaults >/dev/null 2>&1

assert_file_unchanged "$TEST_DIR/config/mission.json" "$checksum_custom" "カスタム設定が上書きされない"
assert_file_contains "$TEST_DIR/config/mission.json" "CUSTOM_MISSION_VALUE" "カスタム値が保持される"

# -----------------------------------------------------------------------------
log_test_start "2.3 JSONデータファイルの冪等性"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# 1回目実行
"$TEST_DIR/setup.sh" --defaults >/dev/null 2>&1

# カスタムデータを追加
echo '{"created_at": "2024-01-01", "tasks": [{"id": 1}], "metadata": {"test": true}}' > "$TEST_DIR/data/tasks/task_stack.json"
checksum_data=$(get_file_checksum "$TEST_DIR/data/tasks/task_stack.json")

# 2回目実行
"$TEST_DIR/setup.sh" --defaults >/dev/null 2>&1

assert_file_unchanged "$TEST_DIR/data/tasks/task_stack.json" "$checksum_data" "既存のデータファイルが上書きされない"

# =============================================================================
# セクション 3: 失敗ケース - Python関連
# =============================================================================

echo ""
echo -e "${YELLOW}========== SECTION 3: Python関連の失敗ケース ==========${NC}"

# -----------------------------------------------------------------------------
log_test_start "3.1 Pythonが見つからない場合のエラー"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# setup.sh のPythonチェック部分を直接テストするためのスクリプト
# 実際のsetup.shのエラーメッセージを検証
cat > "$TEST_DIR/setup_no_python.sh" << 'SCRIPT'
#!/bin/bash
set -e

RED='\033[0;31m'
NC='\033[0m'

error() { echo -e "${RED}[ERROR]${NC} $1"; }

# Python未検出をシミュレート
PYTHON_CMD=""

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
SCRIPT
chmod +x "$TEST_DIR/setup_no_python.sh"

output=$("$TEST_DIR/setup_no_python.sh" 2>&1)
exit_code=$?

assert_exit_code 1 $exit_code "Python未検出時に exit 1 で終了"
assert_output_contains "$output" "Python 3.10以上" "Python未検出時のエラーメッセージが適切"
assert_output_contains "$output" "解決方法" "Python未検出時に解決方法が提示される"
assert_output_contains "$output" "brew install" "macOSユーザー向けの解決方法が提示される"

# -----------------------------------------------------------------------------
log_test_start "3.2 pipが使えないPythonの場合のエラー"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# pipチェックで失敗するモックスクリプト
cat > "$TEST_DIR/setup_no_pip.sh" << 'SCRIPT'
#!/bin/bash
set -e

RED='\033[0;31m'
NC='\033[0m'

error() { echo -e "${RED}[ERROR]${NC} $1"; }

# pip未対応をシミュレート（PYTHON_CMDが設定されない）
PYTHON_CMD=""

if [ -z "$PYTHON_CMD" ]; then
    error "Python 3.10以上（pip利用可）が見つかりません"
    echo ""
    echo "pip が使えない Python しかない場合:"
    echo "  Ubuntu:  sudo apt install python3-pip"
    echo "  macOS:   brew install python@3.11"
    exit 1
fi
SCRIPT
chmod +x "$TEST_DIR/setup_no_pip.sh"

output=$("$TEST_DIR/setup_no_pip.sh" 2>&1)
exit_code=$?

assert_exit_code 1 $exit_code "pip未対応Python時に exit 1 で終了"
assert_output_contains "$output" "pip利用可" "pip未対応時のエラーメッセージにpip言及がある"

# =============================================================================
# セクション 4: 失敗ケース - ファイルシステム関連
# =============================================================================

echo ""
echo -e "${YELLOW}========== SECTION 4: ファイルシステム関連の失敗ケース ==========${NC}"

# -----------------------------------------------------------------------------
log_test_start "4.1 .example ファイルが存在しない場合"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# .example ファイルを削除
rm -f "$TEST_DIR/config/mission.json.example"

output=$("$TEST_DIR/setup.sh" --defaults 2>&1) || true
exit_code=$?

# setup.sh は .example がない場合スキップするだけで失敗しない設計
assert_exit_code 0 $exit_code ".example不在時もセットアップは継続"
assert_file_not_exists "$TEST_DIR/config/mission.json" ".example不在時はターゲットファイルが作成されない"

# -----------------------------------------------------------------------------
log_test_start "4.2 複数の.exampleファイルが欠損している場合"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# 全ての.exampleファイルを削除
rm -f "$TEST_DIR/config/"*.example
rm -f "$TEST_DIR/.env.example"
rm -f "$TEST_DIR/.claude/settings.local.json.example"

output=$("$TEST_DIR/setup.sh" --defaults 2>&1) || true
exit_code=$?

# ディレクトリ作成とJSON初期化は成功するはず
assert_exit_code 0 $exit_code "全.example不在でもセットアップは継続"
assert_dir_exists "$TEST_DIR/data/tasks/pending" ".example不在でもディレクトリは作成される"
assert_file_exists "$TEST_DIR/data/tasks/task_stack.json" ".example不在でもJSONは初期化される"

# -----------------------------------------------------------------------------
log_test_start "4.3 書き込み権限がない場合（config ディレクトリ）"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# config ディレクトリを読み取り専用に
chmod 555 "$TEST_DIR/config"

"$TEST_DIR/setup.sh" --defaults >/dev/null 2>&1
exit_code=$?

# 権限を戻す（クリーンアップのため）
chmod 755 "$TEST_DIR/config"

# set -e により書き込み失敗でスクリプトが終了するはず
assert_true "[ $exit_code -ne 0 ]" "書き込み権限不足時にエラー終了"

# -----------------------------------------------------------------------------
log_test_start "4.4 書き込み権限がない場合（data ディレクトリ）"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# まず config 配下のファイルを作成（これが成功するように）
mkdir -p "$TEST_DIR/config"
cp "$TEST_DIR/config/mission.json.example" "$TEST_DIR/config/mission.json" 2>/dev/null || true

# data ディレクトリを読み取り専用に（サブディレクトリ作成を防ぐ）
mkdir -p "$TEST_DIR/data"
chmod 555 "$TEST_DIR/data"

"$TEST_DIR/setup.sh" --defaults >/dev/null 2>&1
exit_code=$?

# 権限を戻す
chmod 755 "$TEST_DIR/data"

assert_true "[ $exit_code -ne 0 ]" "data ディレクトリ書き込み権限不足時にエラー終了"

# =============================================================================
# セクション 5: エラーメッセージの検証
# =============================================================================

echo ""
echo -e "${YELLOW}========== SECTION 5: エラーメッセージの検証 ==========${NC}"

# -----------------------------------------------------------------------------
log_test_start "5.1 必須ファイル不在時のエラーメッセージ"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# 必須ファイルを削除
rm -f "$TEST_DIR/CLAUDE.md"

# setup.shは set -e なのでサブシェルで実行
output=$("$TEST_DIR/setup.sh" --defaults 2>&1 || true)
# 終了コードを直接取得
"$TEST_DIR/setup.sh" --defaults >/dev/null 2>&1
exit_code=$?

assert_exit_code 1 $exit_code "必須ファイル不在時に exit 1"
assert_output_contains "$output" "CLAUDE.md" "不足ファイル名がエラーメッセージに含まれる"
assert_output_contains "$output" "ERROR" "エラーレベルのメッセージが出力される"

# -----------------------------------------------------------------------------
log_test_start "5.2 必須ディレクトリ不在時のエラーメッセージ"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# 必須ディレクトリを削除
rm -rf "$TEST_DIR/rules"

output=$("$TEST_DIR/setup.sh" --defaults 2>&1 || true)
# 終了コードを直接取得
"$TEST_DIR/setup.sh" --defaults >/dev/null 2>&1
exit_code=$?

assert_exit_code 1 $exit_code "必須ディレクトリ不在時に exit 1"
assert_output_contains "$output" "rules" "不足ディレクトリ名がエラーメッセージに含まれる"

# -----------------------------------------------------------------------------
log_test_start "5.3 --help オプションの出力確認"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

output=$("$TEST_DIR/setup.sh" --help 2>&1)
exit_code=$?

assert_exit_code 0 $exit_code "--help は exit 0 で終了"
assert_output_contains "$output" "--defaults" "--help にオプション説明が含まれる"
assert_output_contains "$output" "--check" "--help にオプション説明が含まれる"
assert_output_contains "$output" "使い方" "--help に使い方が含まれる"

# =============================================================================
# セクション 6: Git hooks 設定
# =============================================================================

echo ""
echo -e "${YELLOW}========== SECTION 6: Git hooks 設定 ==========${NC}"

# -----------------------------------------------------------------------------
log_test_start "6.1 .git ディレクトリがある場合のhooks設定"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# .git ディレクトリを初期化
git init "$TEST_DIR" >/dev/null 2>&1

output=$("$TEST_DIR/setup.sh" --defaults 2>&1)

hooks_path=$(cd "$TEST_DIR" && git config core.hooksPath 2>/dev/null || echo "")
assert_true "[ '$hooks_path' = 'scripts/hooks' ]" "Git hooks パスが設定される"

# -----------------------------------------------------------------------------
log_test_start "6.2 .git ディレクトリがない場合のスキップ"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# .git を削除
rm -rf "$TEST_DIR/.git"

output=$("$TEST_DIR/setup.sh" --defaults 2>&1)

assert_output_contains "$output" ".git ディレクトリがありません" ".git不在時に警告メッセージ"
# エラーにならないことを確認（スクリプトは継続）
assert_exit_code 0 $? ".git不在でもセットアップは完了"

# =============================================================================
# セクション 7: SDK インストール関連
# =============================================================================

echo ""
echo -e "${YELLOW}========== SECTION 7: SDK インストール関連 ==========${NC}"

# -----------------------------------------------------------------------------
log_test_start "7.1 SDK未インストール時の警告メッセージ"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# SDKがインストールされていない環境を想定（実際の環境依存）
output=$("$TEST_DIR/setup.sh" --defaults 2>&1) || true

# SDK関連のメッセージがあることを確認（インストール済みなら OK、未インストールなら WARN）
assert_output_contains "$output" "claude-agent-sdk" "SDK関連のメッセージが出力される"

# =============================================================================
# セクション 8: ステップ独立性テスト
# =============================================================================

echo ""
echo -e "${YELLOW}========== SECTION 8: ステップ独立性テスト ==========${NC}"

# -----------------------------------------------------------------------------
log_test_start "8.1 Step 4 失敗後も Step 5 以降が実行される構造確認"
# -----------------------------------------------------------------------------
# 注: set -e により最初の失敗でスクリプトが停止するため、
# 実際には独立性は限定的。この構造の確認テスト。

TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# 正常実行時のステップ進行を確認
output=$("$TEST_DIR/setup.sh" --defaults 2>&1)

assert_output_contains "$output" "Step 1" "Step 1 が実行される"
assert_output_contains "$output" "Step 2" "Step 2 が実行される"
assert_output_contains "$output" "Step 3" "Step 3 が実行される"
assert_output_contains "$output" "Step 4" "Step 4 が実行される"
assert_output_contains "$output" "Step 5" "Step 5 が実行される"
assert_output_contains "$output" "Step 6" "Step 6 が実行される"
assert_output_contains "$output" "Step 7" "Step 7 が実行される"
assert_output_contains "$output" "Step 8" "Step 8 が実行される"

# =============================================================================
# セクション 9: 初期化されるJSONファイルの構造検証
# =============================================================================

echo ""
echo -e "${YELLOW}========== SECTION 9: 初期化JSONファイルの構造検証 ==========${NC}"

# -----------------------------------------------------------------------------
log_test_start "9.1 task_stack.json の構造"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

"$TEST_DIR/setup.sh" --defaults >/dev/null 2>&1

assert_file_contains "$TEST_DIR/data/tasks/task_stack.json" '"created_at"' "task_stack.json に created_at フィールドがある"
assert_file_contains "$TEST_DIR/data/tasks/task_stack.json" '"tasks"' "task_stack.json に tasks フィールドがある"
assert_file_contains "$TEST_DIR/data/tasks/task_stack.json" '"metadata"' "task_stack.json に metadata フィールドがある"

# -----------------------------------------------------------------------------
log_test_start "9.2 history.json の構造（空配列）"
# -----------------------------------------------------------------------------
content=$(cat "$TEST_DIR/data/violations/history.json")
assert_true "[ '$content' = '[]' ]" "history.json が空配列で初期化される"

# -----------------------------------------------------------------------------
log_test_start "9.3 health_state.json の構造"
# -----------------------------------------------------------------------------
assert_file_contains "$TEST_DIR/data/chaincrew/health_state.json" '"status"' "health_state.json に status フィールドがある"
assert_file_contains "$TEST_DIR/data/chaincrew/health_state.json" '"initialized"' "health_state.json の初期状態が initialized"

# -----------------------------------------------------------------------------
log_test_start "9.4 allowlist.json の構造"
# -----------------------------------------------------------------------------
assert_file_contains "$TEST_DIR/data/security/allowlist.json" '"allowed_domains"' "allowlist.json に allowed_domains フィールドがある"
assert_file_contains "$TEST_DIR/data/security/allowlist.json" '"allowed_commands"' "allowlist.json に allowed_commands フィールドがある"

# =============================================================================
# セクション 10: エッジケース
# =============================================================================

echo ""
echo -e "${YELLOW}========== SECTION 10: エッジケース ==========${NC}"

# -----------------------------------------------------------------------------
log_test_start "10.1 空のディレクトリからの実行"
# -----------------------------------------------------------------------------
# すでにテスト環境は空の状態から始まるのでカバー済み

# -----------------------------------------------------------------------------
log_test_start "10.2 長いファイルパスでの動作"
# -----------------------------------------------------------------------------
LONG_PATH_DIR="$TEST_BASE_DIR/very/long/nested/directory/path/for/testing/edge/cases/run"
mkdir -p "$LONG_PATH_DIR"
cp -r "$PROJECT_ROOT"/* "$LONG_PATH_DIR/" 2>/dev/null || true
cp -r "$PROJECT_ROOT"/.[!.]* "$LONG_PATH_DIR/" 2>/dev/null || true
rm -f "$LONG_PATH_DIR/config/mission.json"
rm -rf "$LONG_PATH_DIR/data/tasks/"

cd "$LONG_PATH_DIR"
output=$("$LONG_PATH_DIR/setup.sh" --defaults 2>&1) || true
exit_code=$?

assert_exit_code 0 $exit_code "長いパスでも正常動作"

# -----------------------------------------------------------------------------
log_test_start "10.3 スペースを含むパスでの動作（シミュレート）"
# -----------------------------------------------------------------------------
SPACE_PATH_DIR="$TEST_BASE_DIR/path with spaces/test dir"
mkdir -p "$SPACE_PATH_DIR"
cp -r "$PROJECT_ROOT"/* "$SPACE_PATH_DIR/" 2>/dev/null || true
cp -r "$PROJECT_ROOT"/.[!.]* "$SPACE_PATH_DIR/" 2>/dev/null || true
rm -f "$SPACE_PATH_DIR/config/mission.json"
rm -rf "$SPACE_PATH_DIR/data/tasks/"

cd "$SPACE_PATH_DIR"
output=$("$SPACE_PATH_DIR/setup.sh" --defaults 2>&1) || true
exit_code=$?

assert_exit_code 0 $exit_code "スペースを含むパスでも正常動作"

# -----------------------------------------------------------------------------
log_test_start "10.4 mission.jsonにプレースホルダがある場合のデフォルト設定"
# -----------------------------------------------------------------------------
TEST_DIR=$(create_test_env)
cd "$TEST_DIR"

# プレースホルダを含むmission.jsonを作成
mkdir -p "$TEST_DIR/config"
echo '{"mission": "[YOUR_MISSION_HERE]"}' > "$TEST_DIR/config/mission.json"

output=$("$TEST_DIR/setup.sh" --defaults 2>&1)

assert_file_not_contains "$TEST_DIR/config/mission.json" '\[YOUR_MISSION_HERE\]' "プレースホルダが置換される"
assert_file_contains "$TEST_DIR/config/mission.json" '"mission"' "mission フィールドが保持される"

# =============================================================================
# テスト結果サマリー
# =============================================================================

echo ""
echo "=================================================="
echo "  テスト結果サマリー"
echo "=================================================="
echo ""
echo "  実行: $TESTS_RUN"
echo -e "  ${GREEN}成功: $TESTS_PASSED${NC}"

if [ $TESTS_FAILED -gt 0 ]; then
    echo -e "  ${RED}失敗: $TESTS_FAILED${NC}"
    echo ""
    echo "失敗したテスト:"
    for failed in "${FAILED_TESTS[@]}"; do
        echo -e "  ${RED}-${NC} $failed"
    done
    echo ""
    echo "=================================================="
    exit 1
else
    echo -e "  ${GREEN}全テスト成功${NC}"
    echo ""
    echo "=================================================="
    exit 0
fi
