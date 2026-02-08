#!/usr/bin/env python3
"""
TASK-DIR-001: ディレクトリ強制機能のユニットテスト

対象: src/chaincrew/hooks/post_edit.py のディレクトリルール関連機能
ルール: config/rules/directory-rules.json
"""

import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, Any
from unittest.mock import patch, MagicMock

import pytest

# フックスクリプトのパスを追加
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
HOOK_DIR = PROJECT_ROOT / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

# post_edit.py からインポート（存在する場合のみ）
# 実際の実装は scripts/hooks/post_edit.py にあるため、そちらをインポート
SCRIPTS_HOOK_DIR = PROJECT_ROOT / "scripts" / "hooks"
sys.path.insert(0, str(SCRIPTS_HOOK_DIR))

from post_edit import (
    load_directory_rules,
    check_directory_rules_bypass,
    is_file_in_root,
    get_file_extension,
    get_file_name,
    check_directory_rules,
    get_recommended_path,
    log_directory_rule_violation,
    DIRECTORY_RULES_FILE,
    DIRECTORY_RULES_LOG,
    DIRECTORY_RULES_BYPASS_ENV,
    DIRECTORY_RULES_BYPASS_FILE,
    BASE_PATH,
)


# =============================================================================
# 1. ルール読み込みテスト
# =============================================================================

class TestLoadDirectoryRules:
    """load_directory_rules() のテスト"""

    def test_load_existing_rules(self):
        """既存ルールファイルを正常に読み込めること"""
        rules = load_directory_rules()

        # 基本構造の確認
        assert isinstance(rules, dict)
        # ルールが存在すれば、必須キーが含まれていること
        if rules:
            # 空でなければ基本的なキーがあるはず
            assert "root_prohibited_extensions" in rules or "root_allowed_files" in rules or "type_mapping" in rules

    def test_load_rules_returns_dict(self):
        """常に辞書を返すこと"""
        rules = load_directory_rules()
        assert isinstance(rules, dict)

    def test_load_rules_nonexistent_file(self, temp_dir):
        """ルールファイルが存在しない場合は空の辞書を返す"""
        nonexistent_path = temp_dir / "nonexistent_rules.json"

        with patch('post_edit.DIRECTORY_RULES_FILE', nonexistent_path):
            rules = load_directory_rules()
            assert rules == {}

    def test_load_rules_invalid_json(self, temp_dir):
        """不正なJSONの場合は空の辞書を返す"""
        invalid_json = temp_dir / "invalid_rules.json"
        invalid_json.write_text("not a valid json {{{")

        with patch('post_edit.DIRECTORY_RULES_FILE', invalid_json):
            rules = load_directory_rules()
            assert rules == {}

    def test_load_rules_empty_file(self, temp_dir):
        """空ファイルの場合は空の辞書を返す"""
        empty_json = temp_dir / "empty_rules.json"
        empty_json.write_text("")

        with patch('post_edit.DIRECTORY_RULES_FILE', empty_json):
            rules = load_directory_rules()
            assert rules == {}

    def test_load_valid_rules_structure(self, temp_dir):
        """有効なルール構造が読み込めること"""
        valid_rules = {
            "root_prohibited_extensions": {
                "extensions": [
                    {"ext": ".md", "reason": "test", "redirect_to": "docs/", "exceptions": ["README.md"]}
                ]
            },
            "root_allowed_files": {
                "files": [{"name": "README.md", "required": True}]
            },
            "type_mapping": {
                "mappings": [{"pattern": "E2E_*", "recommended_path": "docs/e2e/"}]
            }
        }
        rules_file = temp_dir / "directory-rules.json"
        rules_file.write_text(json.dumps(valid_rules), encoding='utf-8')

        with patch('post_edit.DIRECTORY_RULES_FILE', rules_file):
            rules = load_directory_rules()
            assert rules == valid_rules


# =============================================================================
# 2. バイパステスト
# =============================================================================

class TestCheckDirectoryRulesBypass:
    """check_directory_rules_bypass() のテスト"""

    def test_bypass_with_env_var_1(self):
        """環境変数 SKIP_DIRECTORY_RULES=1 でバイパス"""
        with patch.dict(os.environ, {DIRECTORY_RULES_BYPASS_ENV: "1"}):
            is_active, bypass_type = check_directory_rules_bypass()
            assert is_active is True
            assert bypass_type == "env_var"

    def test_bypass_with_env_var_true(self):
        """環境変数 SKIP_DIRECTORY_RULES=true でバイパス"""
        with patch.dict(os.environ, {DIRECTORY_RULES_BYPASS_ENV: "true"}):
            is_active, bypass_type = check_directory_rules_bypass()
            assert is_active is True
            assert bypass_type == "env_var"

    def test_bypass_with_env_var_yes(self):
        """環境変数 SKIP_DIRECTORY_RULES=yes でバイパス"""
        with patch.dict(os.environ, {DIRECTORY_RULES_BYPASS_ENV: "yes"}):
            is_active, bypass_type = check_directory_rules_bypass()
            assert is_active is True
            assert bypass_type == "env_var"

    def test_bypass_with_env_var_uppercase(self):
        """大文字でも動作すること"""
        with patch.dict(os.environ, {DIRECTORY_RULES_BYPASS_ENV: "TRUE"}):
            is_active, bypass_type = check_directory_rules_bypass()
            assert is_active is True
            assert bypass_type == "env_var"

    def test_no_bypass_with_env_var_0(self):
        """環境変数=0 ではバイパスしない"""
        with patch.dict(os.environ, {DIRECTORY_RULES_BYPASS_ENV: "0"}):
            is_active, bypass_type = check_directory_rules_bypass()
            assert is_active is False
            assert bypass_type == "none"

    def test_no_bypass_with_env_var_false(self):
        """環境変数=false ではバイパスしない"""
        with patch.dict(os.environ, {DIRECTORY_RULES_BYPASS_ENV: "false"}):
            is_active, bypass_type = check_directory_rules_bypass()
            assert is_active is False
            assert bypass_type == "none"

    def test_no_bypass_when_env_not_set(self):
        """環境変数未設定ではバイパスしない"""
        with patch.dict(os.environ, {}, clear=True):
            # スキップファイルもないことを確認
            with patch.object(Path, 'exists', return_value=False):
                is_active, bypass_type = check_directory_rules_bypass()
                assert is_active is False
                assert bypass_type == "none"

    def test_bypass_with_skip_file_simple(self, temp_dir):
        """スキップファイルが存在する場合バイパス（シンプルマーカー）"""
        skip_file = temp_dir / ".skip_directory_rules"
        skip_file.write_text("marker")  # 単純なマーカーファイル

        with patch.dict(os.environ, {}, clear=True), \
             patch('post_edit.DIRECTORY_RULES_BYPASS_FILE', skip_file):
            is_active, bypass_type = check_directory_rules_bypass()
            assert is_active is True
            assert bypass_type == "skip_file"

    def test_bypass_with_skip_file_valid_json(self, temp_dir):
        """スキップファイルが有効なJSONの場合バイパス"""
        skip_file = temp_dir / ".skip_directory_rules"
        skip_data = {
            "reason": "Testing",
            "created_by": "test",
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        skip_file.write_text(json.dumps(skip_data), encoding='utf-8')

        with patch.dict(os.environ, {}, clear=True), \
             patch('post_edit.DIRECTORY_RULES_BYPASS_FILE', skip_file):
            is_active, bypass_type = check_directory_rules_bypass()
            assert is_active is True
            assert bypass_type == "skip_file"

    def test_bypass_with_skip_file_valid_expiry(self, temp_dir):
        """スキップファイルの有効期限内ならバイパス"""
        skip_file = temp_dir / ".skip_directory_rules"
        future_time = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        skip_data = {
            "reason": "Testing",
            "expires_at": future_time
        }
        skip_file.write_text(json.dumps(skip_data), encoding='utf-8')

        with patch.dict(os.environ, {}, clear=True), \
             patch('post_edit.DIRECTORY_RULES_BYPASS_FILE', skip_file):
            is_active, bypass_type = check_directory_rules_bypass()
            assert is_active is True
            assert bypass_type == "skip_file"

    def test_no_bypass_with_skip_file_expired(self, temp_dir):
        """スキップファイルの有効期限切れならバイパスしない"""
        skip_file = temp_dir / ".skip_directory_rules"
        past_time = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        skip_data = {
            "reason": "Testing",
            "expires_at": past_time
        }
        skip_file.write_text(json.dumps(skip_data), encoding='utf-8')

        with patch.dict(os.environ, {}, clear=True), \
             patch('post_edit.DIRECTORY_RULES_BYPASS_FILE', skip_file):
            is_active, bypass_type = check_directory_rules_bypass()
            assert is_active is False
            assert bypass_type == "none"

    def test_env_var_takes_priority(self, temp_dir):
        """環境変数がスキップファイルより優先される"""
        skip_file = temp_dir / ".skip_directory_rules"
        skip_file.write_text("marker")

        with patch.dict(os.environ, {DIRECTORY_RULES_BYPASS_ENV: "1"}), \
             patch('post_edit.DIRECTORY_RULES_BYPASS_FILE', skip_file):
            is_active, bypass_type = check_directory_rules_bypass()
            assert is_active is True
            assert bypass_type == "env_var"  # スキップファイルではなく環境変数


# =============================================================================
# 3. ルートファイル判定テスト
# =============================================================================

class TestIsFileInRoot:
    """is_file_in_root() のテスト"""

    def test_file_in_root_returns_true(self):
        """ルート直下のファイルはTrue"""
        root_file = str(BASE_PATH / "TEST_FILE.md")
        result = is_file_in_root(root_file)
        assert result is True

    def test_file_in_subdir_returns_false(self):
        """サブディレクトリのファイルはFalse"""
        subdir_file = str(BASE_PATH / "docs" / "test.md")
        result = is_file_in_root(subdir_file)
        assert result is False

    def test_file_in_deep_subdir_returns_false(self):
        """深いサブディレクトリのファイルはFalse"""
        deep_file = str(BASE_PATH / "src" / "chaincrew" / "hooks" / "test.py")
        result = is_file_in_root(deep_file)
        assert result is False

    def test_readme_in_root(self):
        """README.mdがルートにあることを確認"""
        readme = str(BASE_PATH / "README.md")
        result = is_file_in_root(readme)
        assert result is True

    def test_file_outside_project(self, temp_dir):
        """プロジェクト外のファイルはルートではない"""
        outside_file = str(temp_dir / "external.py")
        result = is_file_in_root(outside_file)
        assert result is False

    def test_relative_path_handling(self):
        """相対パスでも動作すること（解決される）"""
        # 実際のBASE_PATHと同じ親を持つ相対パス
        result = is_file_in_root("./TEST.md")
        # 相対パスは resolve() されるので、カレントディレクトリ次第
        # テストとしてはエラーが発生しないことを確認
        assert result in (True, False)


# =============================================================================
# 4. ディレクトリルール検証テスト
# =============================================================================

class TestCheckDirectoryRules:
    """check_directory_rules() のテスト"""

    def test_allows_readme_md_in_root(self, temp_dir):
        """README.md はルート許可ファイル"""
        rules = {
            "root_allowed_files": {
                "files": [{"name": "README.md", "required": True}]
            },
            "root_prohibited_extensions": {
                "extensions": []
            }
        }
        rules_file = temp_dir / "rules.json"
        rules_file.write_text(json.dumps(rules), encoding='utf-8')

        readme_path = str(BASE_PATH / "README.md")

        with patch('post_edit.DIRECTORY_RULES_FILE', rules_file), \
             patch.dict(os.environ, {}, clear=True):
            allowed, output = check_directory_rules(readme_path, "test-session")
            assert allowed is True
            assert len(output) == 0

    def test_allows_claude_md_in_root(self, temp_dir):
        """CLAUDE.md はルート許可ファイル"""
        rules = {
            "root_allowed_files": {
                "files": [{"name": "CLAUDE.md", "required": False}]
            },
            "root_prohibited_extensions": {
                "extensions": []
            }
        }
        rules_file = temp_dir / "rules.json"
        rules_file.write_text(json.dumps(rules), encoding='utf-8')

        claude_md_path = str(BASE_PATH / "CLAUDE.md")

        with patch('post_edit.DIRECTORY_RULES_FILE', rules_file), \
             patch.dict(os.environ, {}, clear=True):
            allowed, output = check_directory_rules(claude_md_path, "test-session")
            assert allowed is True
            assert len(output) == 0

    def test_allows_file_in_correct_directory(self):
        """正しいディレクトリにあるファイルは許可"""
        correct_path = str(BASE_PATH / "docs" / "report.md")

        # サブディレクトリはチェック対象外
        with patch.dict(os.environ, {}, clear=True):
            allowed, output = check_directory_rules(correct_path, "test-session")
            assert allowed is True
            assert len(output) == 0

    def test_warns_for_scattered_md_in_root(self, temp_dir):
        """ルートに散乱するMDファイルに警告"""
        rules = {
            "root_allowed_files": {
                "files": [{"name": "README.md"}]
            },
            "root_prohibited_extensions": {
                "extensions": [
                    {"ext": ".md", "reason": "docs/に配置してください", "redirect_to": "docs/", "exceptions": ["README.md", "CLAUDE.md"]}
                ]
            },
            "type_mapping": {"mappings": []}
        }
        rules_file = temp_dir / "rules.json"
        rules_file.write_text(json.dumps(rules), encoding='utf-8')

        scattered_file = str(BASE_PATH / "MY_REPORT.md")

        with patch('post_edit.DIRECTORY_RULES_FILE', rules_file), \
             patch.dict(os.environ, {}, clear=True):
            allowed, output = check_directory_rules(scattered_file, "test-session")
            # Phase 1 では警告のみで続行可能
            assert allowed is True
            assert any("[DIRECTORY-RULE]" in line for line in output)
            assert any("docs/" in line for line in output)

    def test_warns_for_e2e_file_in_root(self, temp_dir):
        """E2E_* ファイルがルートにある場合に警告"""
        rules = {
            "root_allowed_files": {"files": []},
            "root_prohibited_extensions": {"extensions": []},
            "type_mapping": {
                "mappings": [
                    {"pattern": "E2E_*", "type": "e2e_test", "recommended_path": "docs/test-design/e2e/", "description": "E2E test docs"}
                ]
            }
        }
        rules_file = temp_dir / "rules.json"
        rules_file.write_text(json.dumps(rules), encoding='utf-8')

        e2e_file = str(BASE_PATH / "E2E_TEST_PLAN.md")

        with patch('post_edit.DIRECTORY_RULES_FILE', rules_file), \
             patch.dict(os.environ, {}, clear=True):
            allowed, output = check_directory_rules(e2e_file, "test-session")
            assert allowed is True
            assert any("[DIRECTORY-RULE]" in line for line in output)
            assert any("docs/test-design/e2e/" in line for line in output)

    def test_bypass_skips_check(self, temp_dir):
        """バイパス有効時はチェックをスキップ"""
        rules = {
            "root_allowed_files": {"files": []},
            "root_prohibited_extensions": {
                "extensions": [
                    {"ext": ".md", "reason": "test", "redirect_to": "docs/", "exceptions": []}
                ]
            }
        }
        rules_file = temp_dir / "rules.json"
        rules_file.write_text(json.dumps(rules), encoding='utf-8')

        scattered_file = str(BASE_PATH / "SCATTERED.md")

        with patch('post_edit.DIRECTORY_RULES_FILE', rules_file), \
             patch.dict(os.environ, {DIRECTORY_RULES_BYPASS_ENV: "1"}):
            allowed, output = check_directory_rules(scattered_file, "test-session")
            assert allowed is True
            assert any("[DIRECTORY-RULE-BYPASS]" in line for line in output)

    def test_no_rules_allows_all(self, temp_dir):
        """ルールがない場合はすべて許可"""
        empty_rules_file = temp_dir / "empty.json"
        empty_rules_file.write_text("{}", encoding='utf-8')

        any_file = str(BASE_PATH / "ANYTHING.md")

        with patch('post_edit.DIRECTORY_RULES_FILE', empty_rules_file), \
             patch.dict(os.environ, {}, clear=True):
            allowed, output = check_directory_rules(any_file, "test-session")
            assert allowed is True
            assert len(output) == 0


class TestGetRecommendedPath:
    """get_recommended_path() のテスト"""

    def test_get_path_for_e2e_pattern(self):
        """E2E_* パターンに対する推奨パスを取得"""
        rules = {
            "type_mapping": {
                "mappings": [
                    {"pattern": "E2E_*", "recommended_path": "docs/test-design/e2e/"}
                ]
            }
        }
        result = get_recommended_path("E2E_TEST_PLAN.md", rules)
        assert result == "docs/test-design/e2e/"

    def test_get_path_for_report_pattern(self):
        """*_REPORT* パターンに対する推奨パスを取得"""
        rules = {
            "type_mapping": {
                "mappings": [
                    {"pattern": "*_REPORT*", "recommended_path": "docs/reports/"}
                ]
            }
        }
        result = get_recommended_path("FACTCHECK_REPORT.md", rules)
        assert result == "docs/reports/"

    def test_get_path_for_test_file_pattern(self):
        """test_*.py パターンに対する推奨パスを取得"""
        rules = {
            "type_mapping": {
                "mappings": [
                    {"pattern": "test_*.py", "recommended_path": "tests/"}
                ]
            }
        }
        result = get_recommended_path("test_example.py", rules)
        assert result == "tests/"

    def test_returns_none_for_no_match(self):
        """マッチしない場合はNoneを返す"""
        rules = {
            "type_mapping": {
                "mappings": [
                    {"pattern": "E2E_*", "recommended_path": "docs/e2e/"}
                ]
            }
        }
        result = get_recommended_path("random_file.txt", rules)
        assert result is None

    def test_returns_none_for_empty_rules(self):
        """空のルールでNoneを返す"""
        rules = {}
        result = get_recommended_path("E2E_TEST.md", rules)
        assert result is None

    def test_first_match_wins(self):
        """複数マッチする場合は最初のマッチが優先"""
        rules = {
            "type_mapping": {
                "mappings": [
                    {"pattern": "E2E_*", "recommended_path": "docs/e2e/"},
                    {"pattern": "*_TEST*", "recommended_path": "docs/tests/"}
                ]
            }
        }
        result = get_recommended_path("E2E_TEST_PLAN.md", rules)
        assert result == "docs/e2e/"


# =============================================================================
# 5. ログ出力テスト
# =============================================================================

class TestLogDirectoryRuleViolation:
    """log_directory_rule_violation() のテスト"""

    def test_creates_log_directory(self, temp_dir):
        """ログディレクトリが作成されること"""
        log_dir = temp_dir / "logs" / "enforcement" / "directory-rules"

        with patch('post_edit.DIRECTORY_RULES_LOG', log_dir):
            log_directory_rule_violation(
                file_path="/project/TEST.md",
                file_name="TEST.md",
                reason="Test violation",
                recommended_path="docs/",
                session_id="test-session",
                bypassed=False
            )

            assert log_dir.exists()

    def test_creates_log_file(self, temp_dir):
        """ログファイルが作成されること"""
        log_dir = temp_dir / "logs" / "enforcement" / "directory-rules"

        with patch('post_edit.DIRECTORY_RULES_LOG', log_dir):
            log_directory_rule_violation(
                file_path="/project/TEST.md",
                file_name="TEST.md",
                reason="Test violation",
                recommended_path="docs/",
                session_id="test-session",
                bypassed=False
            )

            # 日付ベースのログファイルが作成される
            today = datetime.now().strftime('%Y-%m-%d')
            log_file = log_dir / f"{today}.jsonl"
            assert log_file.exists()

    def test_logs_violation_entry(self, temp_dir):
        """違反エントリがログに記録されること"""
        log_dir = temp_dir / "logs" / "enforcement" / "directory-rules"

        with patch('post_edit.DIRECTORY_RULES_LOG', log_dir):
            log_directory_rule_violation(
                file_path="/project/SCATTERED.md",
                file_name="SCATTERED.md",
                reason="Should be in docs/",
                recommended_path="docs/",
                session_id="test-session-001",
                bypassed=False
            )

            today = datetime.now().strftime('%Y-%m-%d')
            log_file = log_dir / f"{today}.jsonl"

            with open(log_file, 'r', encoding='utf-8') as f:
                line = f.readline()
                entry = json.loads(line)

                assert entry["file_name"] == "SCATTERED.md"
                assert entry["reason"] == "Should be in docs/"
                assert entry["recommended_path"] == "docs/"
                assert entry["session_id"] == "test-session-001"
                assert entry["bypassed"] is False
                assert entry["action"] == "warn"

    def test_logs_bypassed_violation(self, temp_dir):
        """バイパスされた違反もログに記録"""
        log_dir = temp_dir / "logs" / "enforcement" / "directory-rules"

        with patch('post_edit.DIRECTORY_RULES_LOG', log_dir):
            log_directory_rule_violation(
                file_path="/project/BYPASSED.md",
                file_name="BYPASSED.md",
                reason="Test",
                recommended_path="docs/",
                session_id="bypass-session",
                bypassed=True
            )

            today = datetime.now().strftime('%Y-%m-%d')
            log_file = log_dir / f"{today}.jsonl"

            with open(log_file, 'r', encoding='utf-8') as f:
                line = f.readline()
                entry = json.loads(line)

                assert entry["bypassed"] is True

    def test_appends_to_existing_log(self, temp_dir):
        """既存ログに追記できること"""
        log_dir = temp_dir / "logs" / "enforcement" / "directory-rules"
        log_dir.mkdir(parents=True)

        today = datetime.now().strftime('%Y-%m-%d')
        log_file = log_dir / f"{today}.jsonl"

        # 既存エントリを作成
        existing_entry = {"existing": True, "timestamp": "2026-01-01T00:00:00"}
        with open(log_file, 'w', encoding='utf-8') as f:
            f.write(json.dumps(existing_entry) + "\n")

        with patch('post_edit.DIRECTORY_RULES_LOG', log_dir):
            log_directory_rule_violation(
                file_path="/project/NEW.md",
                file_name="NEW.md",
                reason="New violation",
                recommended_path="docs/",
                session_id="new-session",
                bypassed=False
            )

            with open(log_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()
                assert len(lines) == 2

                # 最初のエントリは既存
                first = json.loads(lines[0])
                assert first.get("existing") is True

                # 2番目は新規
                second = json.loads(lines[1])
                assert second["file_name"] == "NEW.md"

    def test_handles_log_error_gracefully(self, temp_dir):
        """ログエラーが発生してもクラッシュしない"""
        # 書き込み不可能なパスを使用
        invalid_path = Path("/nonexistent/path/that/cannot/be/created")

        with patch('post_edit.DIRECTORY_RULES_LOG', invalid_path):
            # エラーが発生してもクラッシュしない
            log_directory_rule_violation(
                file_path="/project/TEST.md",
                file_name="TEST.md",
                reason="Test",
                recommended_path="docs/",
                session_id="test",
                bypassed=False
            )
            # 例外が発生しないことを確認


# =============================================================================
# ヘルパー関数テスト
# =============================================================================

class TestGetFileExtension:
    """get_file_extension() のテスト"""

    def test_returns_extension_lowercase(self):
        """拡張子を小文字で返す"""
        assert get_file_extension("test.MD") == ".md"
        assert get_file_extension("file.JSON") == ".json"
        assert get_file_extension("script.PY") == ".py"

    def test_returns_empty_for_no_extension(self):
        """拡張子なしの場合は空文字"""
        assert get_file_extension("Makefile") == ""
        assert get_file_extension("Dockerfile") == ""

    def test_handles_multiple_dots(self):
        """複数のドットがある場合は最後の拡張子"""
        assert get_file_extension("file.tar.gz") == ".gz"
        assert get_file_extension("test.config.json") == ".json"


class TestGetFileName:
    """get_file_name() のテスト"""

    def test_returns_filename(self):
        """ファイル名を返す"""
        assert get_file_name("/path/to/file.txt") == "file.txt"
        assert get_file_name("/project/docs/README.md") == "README.md"

    def test_handles_root_path(self):
        """ルートパスのファイル名を返す"""
        assert get_file_name("/file.txt") == "file.txt"

    def test_handles_relative_path(self):
        """相対パスでも動作"""
        assert get_file_name("./docs/test.md") == "test.md"
        assert get_file_name("file.py") == "file.py"


# =============================================================================
# 統合テスト
# =============================================================================

class TestDirectoryEnforcementIntegration:
    """ディレクトリ強制機能の統合テスト"""

    def test_full_workflow_allowed_file(self, temp_dir):
        """許可ファイルの完全ワークフロー"""
        rules = {
            "root_allowed_files": {
                "files": [{"name": "README.md", "required": True}]
            },
            "root_prohibited_extensions": {"extensions": []},
            "type_mapping": {"mappings": []}
        }
        rules_file = temp_dir / "rules.json"
        rules_file.write_text(json.dumps(rules), encoding='utf-8')

        readme_path = str(BASE_PATH / "README.md")

        with patch('post_edit.DIRECTORY_RULES_FILE', rules_file), \
             patch.dict(os.environ, {}, clear=True):
            # 1. ルート判定
            assert is_file_in_root(readme_path) is True

            # 2. ルールチェック
            allowed, output = check_directory_rules(readme_path, "integration-test")

            # 3. 許可されること
            assert allowed is True
            assert len(output) == 0

    def test_full_workflow_prohibited_file(self, temp_dir):
        """禁止ファイルの完全ワークフロー"""
        rules = {
            "root_allowed_files": {"files": []},
            "root_prohibited_extensions": {
                "extensions": [
                    {"ext": ".md", "reason": "MDファイルはdocs/へ", "redirect_to": "docs/", "exceptions": []}
                ]
            },
            "type_mapping": {"mappings": []}
        }
        rules_file = temp_dir / "rules.json"
        rules_file.write_text(json.dumps(rules), encoding='utf-8')

        log_dir = temp_dir / "logs"

        prohibited_path = str(BASE_PATH / "RANDOM_DOC.md")

        with patch('post_edit.DIRECTORY_RULES_FILE', rules_file), \
             patch('post_edit.DIRECTORY_RULES_LOG', log_dir), \
             patch.dict(os.environ, {}, clear=True):
            # 1. ルート判定
            assert is_file_in_root(prohibited_path) is True

            # 2. ルールチェック
            allowed, output = check_directory_rules(prohibited_path, "integration-test")

            # 3. Phase 1: 警告のみで続行可能
            assert allowed is True
            assert any("[DIRECTORY-RULE]" in line for line in output)
            assert any("docs/" in line for line in output)

            # 4. ログが記録されていること
            today = datetime.now().strftime('%Y-%m-%d')
            log_file = log_dir / f"{today}.jsonl"
            assert log_file.exists()

    def test_full_workflow_with_bypass(self, temp_dir):
        """バイパスありの完全ワークフロー"""
        rules = {
            "root_allowed_files": {"files": []},
            "root_prohibited_extensions": {
                "extensions": [
                    {"ext": ".md", "reason": "test", "redirect_to": "docs/", "exceptions": []}
                ]
            }
        }
        rules_file = temp_dir / "rules.json"
        rules_file.write_text(json.dumps(rules), encoding='utf-8')

        prohibited_path = str(BASE_PATH / "SHOULD_BE_BLOCKED.md")

        with patch('post_edit.DIRECTORY_RULES_FILE', rules_file), \
             patch.dict(os.environ, {DIRECTORY_RULES_BYPASS_ENV: "1"}):
            # バイパス確認
            bypass_active, bypass_type = check_directory_rules_bypass()
            assert bypass_active is True

            # ルールチェック
            allowed, output = check_directory_rules(prohibited_path, "bypass-test")

            # バイパスメッセージが表示される
            assert allowed is True
            assert any("[DIRECTORY-RULE-BYPASS]" in line for line in output)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
