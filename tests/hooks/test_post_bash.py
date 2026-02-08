"""
PostBashフック ユニットテスト

scripts/hooks/post_bash.py のテスト
ISSUE-008対応: Bashエラーがバグ自動起票対象外だった問題の修正テスト
"""

import pytest
import json
from pathlib import Path
from datetime import datetime
from unittest.mock import patch, MagicMock

import sys
HOOK_DIR = Path(__file__).parent.parent.parent / "scripts" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from post_bash import (
    should_check_for_bugs,
    extract_error_info,
    log_bash_error,
    EXCLUDE_COMMAND_PATTERNS,
)


class TestShouldCheckForBugs:
    """should_check_for_bugs関数のテスト"""

    def test_exit_code_0_returns_false(self):
        """終了コード0はスキップ"""
        assert should_check_for_bugs("python3 script.py", 0) is False

    def test_exit_code_1_returns_true(self):
        """終了コード1はチェック対象"""
        assert should_check_for_bugs("python3 script.py", 1) is True

    def test_pytest_excluded(self):
        """pytestコマンドは除外"""
        assert should_check_for_bugs("pytest tests/", 1) is False

    def test_git_status_excluded(self):
        """git statusは除外"""
        assert should_check_for_bugs("git status", 1) is False

    def test_grep_excluded(self):
        """grepは除外（マッチなしでexit 1になる）"""
        assert should_check_for_bugs("grep pattern file.txt", 1) is False

    def test_echo_excluded(self):
        """echoは除外"""
        assert should_check_for_bugs("echo test", 1) is False

    def test_regular_command_not_excluded(self):
        """通常コマンドは除外されない"""
        assert should_check_for_bugs("python3 main.py", 1) is True

    def test_exit_code_127_command_not_found(self):
        """終了コード127（コマンド未発見）はチェック対象"""
        assert should_check_for_bugs("nonexistent_cmd", 127) is True


class TestExtractErrorInfo:
    """extract_error_info関数のテスト"""

    def test_extract_stdout_stderr(self):
        """stdout/stderrを正しく抽出"""
        tool_result = {
            "stdout": "Normal output",
            "stderr": "Error message",
            "exit_code": 1
        }
        info = extract_error_info(tool_result)
        assert info["stdout"] == "Normal output"
        assert info["stderr"] == "Error message"
        assert info["exit_code"] == 1
        assert "Normal output" in info["combined_output"]
        assert "Error message" in info["combined_output"]

    def test_extract_empty_result(self):
        """空の結果を処理"""
        tool_result = {}
        info = extract_error_info(tool_result)
        assert info["stdout"] == ""
        assert info["stderr"] == ""
        assert info["exit_code"] == 0

    def test_extract_nested_content(self):
        """ネストしたcontent形式を処理"""
        tool_result = {
            "content": "Command output here",
            "exit_code": 0
        }
        info = extract_error_info(tool_result)
        assert info["stdout"] == "Command output here"


class TestLogBashError:
    """log_bash_error関数のテスト"""

    def test_log_creates_file(self, temp_dir):
        """ログファイルが作成される"""
        logs_path = temp_dir / "bash_errors"

        with patch('post_bash.LOGS_PATH', logs_path):
            result = log_bash_error(
                session_id="test-session",
                command="python3 bad_script.py",
                error_info={"exit_code": 1, "stderr": "Error occurred"},
                bugs_detected=[{"description": "エラー発生"}]
            )
            assert result is True

            # ログファイル存在確認
            log_files = list(logs_path.glob("*.json"))
            assert len(log_files) == 1

            # 内容確認
            data = json.loads(log_files[0].read_text())
            assert len(data["errors"]) == 1
            assert data["errors"][0]["session_id"] == "test-session"
            assert data["errors"][0]["exit_code"] == 1
            assert data["errors"][0]["bugs_detected"] == 1

    def test_log_appends_to_existing(self, temp_dir):
        """既存ログに追記"""
        logs_path = temp_dir / "bash_errors"
        logs_path.mkdir(parents=True)

        # 既存ログを作成
        today_file = logs_path / f"{datetime.now().strftime('%Y%m%d')}.json"
        today_file.write_text('{"errors": [{"session_id": "old"}]}')

        with patch('post_bash.LOGS_PATH', logs_path):
            log_bash_error(
                session_id="new-session",
                command="cmd",
                error_info={"exit_code": 1},
                bugs_detected=[]
            )

            data = json.loads(today_file.read_text())
            assert len(data["errors"]) == 2

    def test_log_handles_long_command(self, temp_dir):
        """長いコマンドは切り詰め"""
        logs_path = temp_dir / "bash_errors"

        with patch('post_bash.LOGS_PATH', logs_path):
            long_command = "a" * 1000
            log_bash_error(
                session_id="test",
                command=long_command,
                error_info={"exit_code": 1},
                bugs_detected=[]
            )

            log_files = list(logs_path.glob("*.json"))
            data = json.loads(log_files[0].read_text())
            # コマンドは500文字に切り詰め
            assert len(data["errors"][0]["command"]) == 500


class TestBugDetectorIntegration:
    """bug_detectorとの統合テスト"""

    def test_detects_module_not_found(self):
        """ModuleNotFoundErrorを検出"""
        from bug_detector import detect_bugs

        output = """
        Traceback (most recent call last):
          File "script.py", line 1, in <module>
            import nonexistent_module
        ModuleNotFoundError: No module named 'nonexistent_module'
        """

        bugs = detect_bugs(output, source="bash:test")
        assert len(bugs) > 0
        descriptions = [b["description"] for b in bugs]
        assert "Pythonトレースバック" in descriptions or "モジュール未インストール" in descriptions

    def test_detects_syntax_error(self):
        """SyntaxErrorを検出"""
        from bug_detector import detect_bugs

        output = """
        SyntaxError: invalid syntax
        """

        bugs = detect_bugs(output, source="bash:test")
        assert len(bugs) > 0
        assert any("構文エラー" in b["description"] for b in bugs)

    def test_detects_permission_denied(self):
        """Permission deniedを検出"""
        from bug_detector import detect_bugs

        output = """
        Permission denied: /etc/passwd
        """

        bugs = detect_bugs(output, source="bash:test")
        assert len(bugs) > 0
        assert any("パーミッションエラー" in b["description"] for b in bugs)

    def test_detects_command_not_found(self):
        """command not foundを検出"""
        from bug_detector import detect_bugs

        output = """
        bash: nonexistent: command not found
        """

        bugs = detect_bugs(output, source="bash:test")
        assert len(bugs) > 0
        assert any("コマンド未発見" in b["description"] for b in bugs)

    def test_excludes_pytest_output(self):
        """pytest出力は除外"""
        from bug_detector import detect_bugs

        output = """
        ===== 10 passed in 0.5s =====
        """

        bugs = detect_bugs(output, source="bash:pytest")
        # passedと一緒なので除外される
        assert len(bugs) == 0


class TestMainFunction:
    """main関数のテスト"""

    def test_main_with_no_input(self, capsys):
        """入力なしで正常終了"""
        import io
        import post_bash

        with patch('sys.stdin', io.StringIO("")):
            result = post_bash.main()
            assert result == 0

    def test_main_with_successful_bash(self, capsys):
        """成功したBashはスキップ"""
        import io
        import post_bash

        input_data = {
            "session_id": "test",
            "tool_name": "Bash",
            "tool_input": {"command": "echo hello"},
            "tool_result": {"stdout": "hello", "exit_code": 0}
        }

        with patch('sys.stdin', io.StringIO(json.dumps(input_data))):
            result = post_bash.main()
            assert result == 0

    def test_main_with_error_bash(self, temp_dir, capsys):
        """エラーのBashは検出・記録"""
        import io
        import post_bash

        input_data = {
            "session_id": "test",
            "tool_name": "Bash",
            "tool_input": {"command": "python3 bad.py"},
            "tool_result": {
                "stdout": "",
                "stderr": "ModuleNotFoundError: No module named 'xyz'",
                "exit_code": 1
            }
        }

        logs_path = temp_dir / "bash_errors"

        with patch('sys.stdin', io.StringIO(json.dumps(input_data))), \
             patch('post_bash.LOGS_PATH', logs_path):
            result = post_bash.main()
            assert result == 0

    def test_main_skips_non_bash_tools(self, capsys):
        """Bash以外のツールはスキップ"""
        import io
        import post_bash

        input_data = {
            "session_id": "test",
            "tool_name": "Edit",
            "tool_input": {"file_path": "/test.py"},
            "tool_result": {}
        }

        with patch('sys.stdin', io.StringIO(json.dumps(input_data))):
            result = post_bash.main()
            assert result == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
