#!/usr/bin/env python3
"""
CRITICAL-014: post_task.py タスク変更検証の統合テスト

post_task.py の validate_task_changes() と detect_and_validate_changes() のテスト

テストケース:
1. validate_task_changes() のテスト
   - 変更ファイルがない場合は何もしない
   - Pythonファイルの変更がテスト検証をトリガー
   - ルートへのファイル作成がディレクトリルール警告をトリガー
   - 禁止ロールによる編集がブロック

2. detect_and_validate_changes() のテスト
   - Task出力からファイル変更を検出して検証
   - 検出結果がない場合のハンドリング

3. バイパステスト
   - 環境変数によるバイパスが機能
"""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest

# テスト対象モジュールのパスを追加
HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from post_task import (
    validate_task_changes,
    detect_and_validate_changes,
    extract_agent_id,
    normalize_agent_id,
    get_applicable_rules,
    check_rule,
    format_output,
    load_agent_rules,
    BASE_PATH,
)


# =============================================================================
# Helper Fixtures
# =============================================================================

@pytest.fixture
def sample_rules_config():
    """サンプルルール設定"""
    return {
        "rule_sets": {
            "base": {
                "rules": [
                    {
                        "id": "output-not-empty",
                        "check_type": "custom",
                        "validator": "output_not_empty",
                        "description": "Output must not be empty",
                        "severity": "error",
                        "action": "warn"
                    }
                ]
            }
        },
        "default_rules": {
            "inherit": ["base"],
            "specific_rules": [],
            "disabled_rules": []
        },
        "agent_overrides": {},
        "output_format": {
            "templates": {
                "pass": "[POST-TASK] {agent_id}: Rule check PASS",
                "violation": "[POST-TASK] {agent_id}: {count}件の違反検出",
                "violation_detail": "  [{severity}] {rule_id}: {message}",
                "matched": "    検出: {matched}"
            }
        }
    }


@pytest.fixture
def mock_role_enforcement():
    """ロール制限エンフォースメントのモック"""
    def _mock(allowed=True, messages=None):
        if messages is None:
            messages = []
        return allowed, messages
    return _mock


# =============================================================================
# 1. validate_task_changes() のテスト
# =============================================================================

class TestValidateTaskChanges:
    """validate_task_changes() のテスト"""

    def test_no_changes_returns_empty(self):
        """変更ファイルがない場合は何もしない"""
        output_lines, should_block = validate_task_changes(
            changed_files=[],
            agent_id="test-agent",
            task_output="some output",
            session_id="test-session"
        )

        assert output_lines == []
        assert should_block is False

    def test_python_file_triggers_validation(self, temp_dir):
        """Pythonファイルの変更が検証をトリガー"""
        # 実際のファイルを作成
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        test_file = src_dir / "test_module.py"
        test_file.write_text("# test")

        with patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', False), \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', False):

            output_lines, should_block = validate_task_changes(
                changed_files=["src/test_module.py"],
                agent_id="test-agent",
                task_output="created new module",
                session_id="test-session"
            )

            # ファイル数検出メッセージが含まれること
            assert any("[TASK-CHANGES]" in line for line in output_lines)
            assert "1 file(s)" in output_lines[0]

    def test_root_file_triggers_directory_rules_warning(self, temp_dir):
        """ルートへのファイル作成がディレクトリルール警告をトリガー"""
        # ルートにファイルを作成
        root_file = temp_dir / "new_script.py"
        root_file.write_text("# script")

        # ディレクトリルールを設定
        config_dir = temp_dir / "config" / "rules"
        config_dir.mkdir(parents=True)
        rules_file = config_dir / "directory-rules.json"
        rules_file.write_text(json.dumps({
            "rules": {
                "default": "warn",
                "allowed_in_root": [".gitignore", "pyproject.toml"]
            }
        }))

        with patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', False), \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', True), \
             patch('post_task.check_directory_rules') as mock_dir_rules:

            mock_dir_rules.return_value = (True, ["[DIRECTORY-WARNING] Root file creation"])

            output_lines, should_block = validate_task_changes(
                changed_files=["new_script.py"],
                agent_id="test-agent",
                task_output="created script at root",
                session_id="test-session"
            )

            # ディレクトリルール警告が含まれること
            mock_dir_rules.assert_called()
            assert any("DIRECTORY" in line for line in output_lines)

    def test_forbidden_role_blocks_edit(self, temp_dir):
        """禁止ロールによる編集がブロック"""
        # ファイル設定
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        module_file = src_dir / "core.py"
        module_file.write_text("# core module")

        with patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', True), \
             patch('post_task.enforce_role_restriction') as mock_enforce, \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', False):

            # system-monitorロールがsrc/を編集しようとした場合をシミュレート
            mock_enforce.return_value = (False, [
                "[ROLE-VIOLATION-BLOCK] system-monitor cannot edit src/"
            ])

            output_lines, should_block = validate_task_changes(
                changed_files=["src/core.py"],
                agent_id="system-monitor",
                task_output="modified core module",
                session_id="test-session"
            )

            # ブロックされること
            assert should_block is True
            assert any("ROLE-VIOLATION-BLOCK" in line for line in output_lines)

    def test_multiple_files_all_validated(self, temp_dir):
        """複数ファイルがすべて検証される"""
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        (src_dir / "file1.py").write_text("# file1")
        (src_dir / "file2.py").write_text("# file2")

        with patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', False), \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', False):

            output_lines, should_block = validate_task_changes(
                changed_files=["src/file1.py", "src/file2.py"],
                agent_id="test-agent",
                task_output="modified files",
                session_id="test-session"
            )

            # 2ファイルが検出されること
            assert "2 file(s)" in output_lines[0]

    def test_test_policy_failure_blocks(self, temp_dir):
        """テストポリシー失敗時にブロック"""
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        (src_dir / "module.py").write_text("# module")

        with patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', False), \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', True), \
             patch('post_task.check_directory_rules', return_value=(True, [])), \
             patch('post_task.enforce_test_policy') as mock_test_policy:

            # テストがないためブロック
            mock_test_policy.return_value = (False, [
                "[TEST-REQUIRED] No test found for src/module.py"
            ])

            output_lines, should_block = validate_task_changes(
                changed_files=["src/module.py"],
                agent_id="test-agent",
                task_output="modified module",
                session_id="test-session"
            )

            assert should_block is True
            assert any("TEST-REQUIRED" in line for line in output_lines)

    def test_validation_pass_message(self, temp_dir):
        """検証パス時のメッセージ"""
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        (src_dir / "valid.py").write_text("# valid")

        with patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', False), \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', True), \
             patch('post_task.check_directory_rules', return_value=(True, [])), \
             patch('post_task.enforce_test_policy', return_value=(True, ["[TEST-PASSED]"])):

            output_lines, should_block = validate_task_changes(
                changed_files=["src/valid.py"],
                agent_id="test-agent",
                task_output="modified valid",
                session_id="test-session"
            )

            assert should_block is False
            # パスメッセージが含まれること
            assert any("PASS" in line for line in output_lines)


# =============================================================================
# 2. detect_and_validate_changes() のテスト
# =============================================================================

class TestDetectAndValidateChanges:
    """detect_and_validate_changes() のテスト"""

    def test_detector_unavailable_returns_empty(self):
        """検出モジュールが利用できない場合は空を返す"""
        with patch('post_task.TASK_CHANGE_DETECTOR_AVAILABLE', False):
            output_lines, should_block = detect_and_validate_changes(
                task_output="some output",
                agent_id="test-agent",
                session_id="test-session"
            )

            assert output_lines == []
            assert should_block is False

    def test_detects_files_from_task_output(self, temp_dir):
        """Task出力からファイル変更を検出して検証"""
        # ファイル設定
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        (src_dir / "edited_file.py").write_text("# edited")

        task_output = """
        [FILE-CHANGE] Edit: src/edited_file.py
        Modified the file successfully
        """

        with patch('post_task.TASK_CHANGE_DETECTOR_AVAILABLE', True), \
             patch('post_task.detect_changed_files_git', return_value={
                 "staged": [],
                 "unstaged": [],
                 "untracked": []
             }), \
             patch('post_task.extract_file_paths_from_output', return_value=["src/edited_file.py"]), \
             patch('post_task.merge_detected_files', return_value={
                 "all_files": ["src/edited_file.py"],
                 "verified_exists": ["src/edited_file.py"]
             }), \
             patch('post_task.get_python_source_files', return_value=["src/edited_file.py"]), \
             patch('post_task.validate_task_changes') as mock_validate:

            mock_validate.return_value = (["[VALIDATED]"], False)

            output_lines, should_block = detect_and_validate_changes(
                task_output=task_output,
                agent_id="test-agent",
                session_id="test-session"
            )

            # validate_task_changesが呼ばれること
            mock_validate.assert_called_once()
            call_args = mock_validate.call_args
            assert "src/edited_file.py" in call_args[0][0]

    def test_no_detected_files_returns_empty(self, temp_dir):
        """検出結果がない場合のハンドリング"""
        task_output = "No file changes in output"

        with patch('post_task.TASK_CHANGE_DETECTOR_AVAILABLE', True), \
             patch('post_task.detect_changed_files_git', return_value={
                 "staged": [],
                 "unstaged": [],
                 "untracked": []
             }), \
             patch('post_task.extract_file_paths_from_output', return_value=[]), \
             patch('post_task.merge_detected_files', return_value={
                 "all_files": [],
                 "verified_exists": []
             }), \
             patch('post_task.get_python_source_files', return_value=[]):

            output_lines, should_block = detect_and_validate_changes(
                task_output=task_output,
                agent_id="test-agent",
                session_id="test-session"
            )

            assert output_lines == []
            assert should_block is False

    def test_combines_git_and_output_detection(self, temp_dir):
        """Git差分と出力テキスト両方から検出"""
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        (src_dir / "git_changed.py").write_text("# git")
        (src_dir / "output_mentioned.py").write_text("# output")

        task_output = "Modified src/output_mentioned.py"

        with patch('post_task.TASK_CHANGE_DETECTOR_AVAILABLE', True), \
             patch('post_task.detect_changed_files_git', return_value={
                 "staged": ["src/git_changed.py"],
                 "unstaged": [],
                 "untracked": []
             }), \
             patch('post_task.extract_file_paths_from_output', return_value=["src/output_mentioned.py"]), \
             patch('post_task.merge_detected_files', return_value={
                 "all_files": ["src/git_changed.py", "src/output_mentioned.py"],
                 "verified_exists": ["src/git_changed.py", "src/output_mentioned.py"]
             }), \
             patch('post_task.get_python_source_files', return_value=[
                 "src/git_changed.py", "src/output_mentioned.py"
             ]), \
             patch('post_task.validate_task_changes') as mock_validate:

            mock_validate.return_value = (["[VALIDATED]"], False)

            output_lines, should_block = detect_and_validate_changes(
                task_output=task_output,
                agent_id="test-agent",
                session_id="test-session"
            )

            # 両方のファイルが検証に渡されること
            call_args = mock_validate.call_args
            assert len(call_args[0][0]) == 2

    def test_handles_exception_gracefully(self):
        """例外発生時のグレースフルハンドリング"""
        with patch('post_task.TASK_CHANGE_DETECTOR_AVAILABLE', True), \
             patch('post_task.detect_changed_files_git', side_effect=Exception("Git error")), \
             patch('post_task.log_error') as mock_log:

            output_lines, should_block = detect_and_validate_changes(
                task_output="some output",
                agent_id="test-agent",
                session_id="test-session"
            )

            # エラーがログされること
            mock_log.assert_called()
            # ブロックしないこと（フェールセーフ）
            assert should_block is False


# =============================================================================
# 3. バイパステスト
# =============================================================================

class TestBypassFunctionality:
    """環境変数によるバイパスのテスト"""

    def test_monitor_enforcement_bypass(self, temp_dir):
        """ロール制限バイパスが機能"""
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        (src_dir / "module.py").write_text("# module")

        BYPASS_ENV_VAR = "CHAINCREW_BYPASS_ENFORCEMENT"

        with patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', True), \
             patch('post_task.enforce_role_restriction') as mock_enforce, \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', False), \
             patch.dict('os.environ', {BYPASS_ENV_VAR: "1"}):

            # バイパス時は許可とバイパスメッセージを返す
            mock_enforce.return_value = (True, [
                "[ROLE-VIOLATION-BYPASS] Bypass active"
            ])

            output_lines, should_block = validate_task_changes(
                changed_files=["src/module.py"],
                agent_id="system-monitor",
                task_output="modified module",
                session_id="test-session"
            )

            # ブロックされないこと
            assert should_block is False
            # バイパスメッセージが含まれること
            assert any("BYPASS" in line for line in output_lines)

    def test_test_policy_bypass(self, temp_dir):
        """テストポリシーバイパスが機能"""
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        (src_dir / "untested.py").write_text("# untested")

        TEST_BYPASS_ENV = "SKIP_TEST_CHECK"

        with patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', False), \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', True), \
             patch('post_task.check_directory_rules', return_value=(True, [])), \
             patch('post_task.enforce_test_policy') as mock_test_policy, \
             patch.dict('os.environ', {TEST_BYPASS_ENV: "1"}):

            # バイパス時はパスとバイパスメッセージを返す
            mock_test_policy.return_value = (True, [
                "[TEST-CHECK-BYPASS] Skipping test check"
            ])

            output_lines, should_block = validate_task_changes(
                changed_files=["src/untested.py"],
                agent_id="test-agent",
                task_output="created untested file",
                session_id="test-session"
            )

            # ブロックされないこと
            assert should_block is False
            # バイパスメッセージが含まれること
            assert any("BYPASS" in line for line in output_lines)

    def test_directory_rules_bypass(self, temp_dir):
        """ディレクトリルールバイパスが機能"""
        root_file = temp_dir / "new_root_file.py"
        root_file.write_text("# root file")

        DIRECTORY_BYPASS_ENV = "SKIP_DIRECTORY_RULES"

        with patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', False), \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', True), \
             patch('post_task.check_directory_rules') as mock_dir_rules, \
             patch('post_task.enforce_test_policy', return_value=(True, [])), \
             patch.dict('os.environ', {DIRECTORY_BYPASS_ENV: "1"}):

            # バイパス時はパスとバイパスメッセージを返す
            mock_dir_rules.return_value = (True, [
                "[DIRECTORY-RULE-BYPASS] Bypass active"
            ])

            output_lines, should_block = validate_task_changes(
                changed_files=["new_root_file.py"],
                agent_id="test-agent",
                task_output="created root file",
                session_id="test-session"
            )

            # ブロックされないこと
            assert should_block is False


# =============================================================================
# 4. 統合テスト - E2Eシナリオ
# =============================================================================

class TestPostTaskValidationE2E:
    """E2Eシナリオテスト"""

    def test_e2e_valid_change_passes(self, temp_dir):
        """E2E: 有効な変更がパスする"""
        # ファイル構造を設定
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        tests_dir = temp_dir / "tests"
        tests_dir.mkdir()

        module_file = src_dir / "valid_module.py"
        module_file.write_text("def hello(): pass")

        test_file = tests_dir / "test_valid_module.py"
        test_file.write_text("def test_hello(): pass")

        task_output = "[FILE-CHANGE] Edit: src/valid_module.py"

        with patch('post_task.TASK_CHANGE_DETECTOR_AVAILABLE', True), \
             patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.detect_changed_files_git', return_value={
                 "staged": ["src/valid_module.py"],
                 "unstaged": [], "untracked": []
             }), \
             patch('post_task.extract_file_paths_from_output', return_value=["src/valid_module.py"]), \
             patch('post_task.merge_detected_files', return_value={
                 "all_files": ["src/valid_module.py"],
                 "verified_exists": ["src/valid_module.py"]
             }), \
             patch('post_task.get_python_source_files', return_value=["src/valid_module.py"]), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', False), \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', True), \
             patch('post_task.check_directory_rules', return_value=(True, [])), \
             patch('post_task.enforce_test_policy', return_value=(True, ["[TEST-PASSED]"])):

            output_lines, should_block = detect_and_validate_changes(
                task_output=task_output,
                agent_id="developer",
                session_id="e2e-session"
            )

            assert should_block is False
            assert any("PASS" in line for line in output_lines)

    def test_e2e_forbidden_role_blocked(self, temp_dir):
        """E2E: 禁止ロールによる変更がブロックされる"""
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        (src_dir / "protected.py").write_text("# protected")

        task_output = "[FILE-CHANGE] Edit: src/protected.py"

        with patch('post_task.TASK_CHANGE_DETECTOR_AVAILABLE', True), \
             patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.detect_changed_files_git', return_value={
                 "staged": ["src/protected.py"],
                 "unstaged": [], "untracked": []
             }), \
             patch('post_task.extract_file_paths_from_output', return_value=["src/protected.py"]), \
             patch('post_task.merge_detected_files', return_value={
                 "all_files": ["src/protected.py"],
                 "verified_exists": ["src/protected.py"]
             }), \
             patch('post_task.get_python_source_files', return_value=["src/protected.py"]), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', True), \
             patch('post_task.enforce_role_restriction', return_value=(
                 False, ["[ROLE-VIOLATION-BLOCK] system-monitor cannot edit src/"]
             )), \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', False):

            output_lines, should_block = detect_and_validate_changes(
                task_output=task_output,
                agent_id="system-monitor",
                session_id="e2e-session"
            )

            assert should_block is True
            assert any("BLOCK" in line for line in output_lines)

    def test_e2e_multiple_validation_failures(self, temp_dir):
        """E2E: 複数の検証失敗"""
        src_dir = temp_dir / "src"
        src_dir.mkdir()
        (src_dir / "bad_file.py").write_text("# bad")

        task_output = "[FILE-CHANGE] Edit: src/bad_file.py"

        with patch('post_task.TASK_CHANGE_DETECTOR_AVAILABLE', True), \
             patch('post_task.BASE_PATH', temp_dir), \
             patch('post_task.detect_changed_files_git', return_value={
                 "staged": ["src/bad_file.py"],
                 "unstaged": [], "untracked": []
             }), \
             patch('post_task.extract_file_paths_from_output', return_value=["src/bad_file.py"]), \
             patch('post_task.merge_detected_files', return_value={
                 "all_files": ["src/bad_file.py"],
                 "verified_exists": ["src/bad_file.py"]
             }), \
             patch('post_task.get_python_source_files', return_value=["src/bad_file.py"]), \
             patch('post_task.MONITOR_ENFORCEMENT_AVAILABLE', True), \
             patch('post_task.enforce_role_restriction', return_value=(True, [])), \
             patch('post_task.POST_EDIT_VALIDATION_AVAILABLE', True), \
             patch('post_task.check_directory_rules', return_value=(True, ["[DIR-WARNING]"])), \
             patch('post_task.enforce_test_policy', return_value=(
                 False, ["[TEST-REQUIRED] No test found"]
             )):

            output_lines, should_block = detect_and_validate_changes(
                task_output=task_output,
                agent_id="developer",
                session_id="e2e-session"
            )

            # テスト失敗でブロック
            assert should_block is True
            assert any("TEST-REQUIRED" in line for line in output_lines)


# =============================================================================
# 5. エージェント識別テスト
# =============================================================================

class TestExtractAgentId:
    """extract_agent_id() のテスト"""

    def test_japanese_format(self):
        """日本語フォーマットからのエージェント抽出"""
        # 日本語パターンはスペースを含まないエージェント名にマッチ
        prompt = "あなたはCopywriterです。コピーを書いてください。"
        agent_id = extract_agent_id(prompt)
        assert agent_id == "copywriter"

    def test_japanese_format_with_hyphen(self):
        """日本語フォーマット（ハイフン付き）からのエージェント抽出"""
        prompt = "あなたはqa-leadです。品質管理を担当してください。"
        agent_id = extract_agent_id(prompt)
        assert agent_id == "qa-lead"

    def test_english_format(self):
        """英語フォーマットからのエージェント抽出"""
        prompt = "You are a Copywriter. Write compelling content."
        agent_id = extract_agent_id(prompt)
        assert agent_id == "copywriter"

    def test_role_format(self):
        """Role指定フォーマットからの抽出"""
        prompt = "Role: QA Lead\nYour task is..."
        agent_id = extract_agent_id(prompt)
        assert agent_id == "qa-lead"

    def test_no_match_returns_none(self):
        """マッチしない場合はNone"""
        prompt = "Generic instruction without agent specification"
        agent_id = extract_agent_id(prompt)
        assert agent_id is None


class TestNormalizeAgentId:
    """normalize_agent_id() のテスト"""

    def test_lowercase_conversion(self):
        """小文字化"""
        assert normalize_agent_id("Copywriter") == "copywriter"
        assert normalize_agent_id("QA-Lead") == "qa-lead"

    def test_space_to_hyphen(self):
        """スペースをハイフンに変換"""
        assert normalize_agent_id("Copy Editor") == "copy-editor"
        assert normalize_agent_id("Test Engineer") == "test-engineer"


# =============================================================================
# 6. ルール検証テスト
# =============================================================================

class TestCheckRule:
    """check_rule() のテスト"""

    def test_regex_match_violation(self):
        """正規表現マッチで違反検出"""
        rule = {
            "id": "no-todo",
            "check_type": "regex",
            "patterns": [r"TODO:"],
            "description": "TODO comments not allowed",
            "severity": "warning",
            "action": "warn"
        }
        violation = check_rule(rule, "# TODO: fix this later")
        assert violation is not None
        assert violation["rule_id"] == "no-todo"

    def test_regex_no_match_no_violation(self):
        """正規表現にマッチしない場合は違反なし"""
        rule = {
            "id": "no-todo",
            "check_type": "regex",
            "patterns": [r"TODO:"],
            "description": "TODO comments not allowed",
            "severity": "warning",
            "action": "warn"
        }
        violation = check_rule(rule, "Clean code without todos")
        assert violation is None

    def test_keyword_match_violation(self):
        """キーワードマッチで違反検出"""
        rule = {
            "id": "no-secrets",
            "check_type": "keyword",
            "keywords": ["password", "secret_key"],
            "description": "Secrets in output",
            "severity": "error",
            "action": "block"
        }
        violation = check_rule(rule, "Setting password to 123456")
        assert violation is not None
        assert "password" in violation["matched_keywords"]

    def test_empty_output_custom_validator(self):
        """空出力カスタムバリデータ"""
        rule = {
            "id": "output-not-empty",
            "check_type": "custom",
            "validator": "output_not_empty",
            "description": "Output must not be empty",
            "severity": "error",
            "action": "warn"
        }
        violation = check_rule(rule, "")
        assert violation is not None

        # 空でない場合は違反なし
        no_violation = check_rule(rule, "Some output")
        assert no_violation is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
