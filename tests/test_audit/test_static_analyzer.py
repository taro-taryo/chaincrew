"""
StaticAnalyzer ユニットテスト

scripts/audit/static_analyzer.py のテスト
"""

import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from audit.static_analyzer import StaticAnalyzer
from audit.models import AuditIssue


class TestStaticAnalyzerInitialization:
    """StaticAnalyzer初期化のテスト"""

    def test_init_with_single_file(self, temp_dir):
        """単一ファイルで初期化できること"""
        py_file = temp_dir / "test.py"
        py_file.write_text("print('hello')")

        analyzer = StaticAnalyzer([py_file])
        assert len(analyzer.target_paths) == 1

    def test_init_with_directory(self, temp_dir):
        """ディレクトリで初期化できること"""
        py_file = temp_dir / "test.py"
        py_file.write_text("print('hello')")

        analyzer = StaticAnalyzer([temp_dir])
        files = analyzer._get_python_files()
        assert len(files) == 1

    def test_init_with_project_root(self, temp_dir):
        """プロジェクトルートを指定できること"""
        analyzer = StaticAnalyzer([temp_dir], project_root=temp_dir)
        assert analyzer.project_root == temp_dir


class TestCheckSyntax:
    """check_syntax (S-01) のテスト"""

    def test_valid_syntax(self, temp_dir):
        """有効な構文でissueなし"""
        py_file = temp_dir / "valid.py"
        py_file.write_text("""
def hello():
    print("Hello, World!")

if __name__ == "__main__":
    hello()
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_syntax()
        assert len(issues) == 0

    def test_invalid_syntax(self, temp_dir):
        """構文エラーでissue検出"""
        py_file = temp_dir / "invalid.py"
        py_file.write_text("""
def hello(
    print("Hello")  # 括弧が閉じていない
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_syntax()

        assert len(issues) == 1
        assert issues[0].check_id == "S-01"
        assert issues[0].severity == "critical"
        assert "構文エラー" in issues[0].message

    def test_encoding_error(self, temp_dir):
        """エンコーディングエラーでissue検出"""
        py_file = temp_dir / "encoding.py"
        # 無効なバイト列を書き込み
        py_file.write_bytes(b'\xff\xfe invalid bytes')

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_syntax()

        assert len(issues) == 1
        assert issues[0].check_id == "S-01"
        assert "エンコーディング" in issues[0].message


class TestCheckTypes:
    """check_types (S-02) のテスト"""

    def test_skips_when_mypy_not_installed(self, temp_dir):
        """mypyがない場合スキップ"""
        py_file = temp_dir / "test.py"
        py_file.write_text("x: int = 'string'")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)

        with patch('subprocess.run') as mock_run:
            mock_run.side_effect = FileNotFoundError()
            issues = analyzer.check_types()
            assert len(issues) == 0

    def test_detects_type_errors(self, temp_dir):
        """mypyで型エラーを検出"""
        py_file = temp_dir / "test.py"
        py_file.write_text("x: int = 'string'")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)

        with patch('subprocess.run') as mock_run:
            # mypy --version
            mock_run.side_effect = [
                MagicMock(returncode=0),  # version check
                MagicMock(  # actual check
                    returncode=1,
                    stdout="test.py:1: error: Incompatible types in assignment\n"
                ),
            ]
            issues = analyzer.check_types()
            assert len(issues) == 1
            assert issues[0].check_id == "S-02"


class TestCheckUnused:
    """check_unused (S-03) のテスト"""

    def test_detects_unused_import(self, temp_dir):
        """未使用インポートを検出"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
import os
import sys  # sysは使われていない

print(os.getcwd())
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_unused()

        # sysが未使用として検出される
        assert any(i.check_id == "S-03" and "sys" in i.message for i in issues)

    def test_no_issue_for_used_imports(self, temp_dir):
        """使用されているインポートはissueなし"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
import os
print(os.getcwd())
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_unused()

        # osは使用されているので検出されない
        assert not any("os" in i.message for i in issues)

    def test_handles_from_import(self, temp_dir):
        """from import形式を処理"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
from pathlib import Path
from typing import List  # 未使用

p = Path(".")
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_unused()

        assert any("List" in i.message for i in issues)

    def test_ignores_underscore_imports(self, temp_dir):
        """アンダースコアで始まるインポートは無視"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
from typing import TYPE_CHECKING as _TYPE_CHECKING
import os

print(os.getcwd())
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_unused()

        # _TYPE_CHECKINGは無視される
        assert not any("_TYPE_CHECKING" in i.message for i in issues)


class TestCheckCircularImports:
    """check_circular_imports (S-04) のテスト"""

    def test_detects_circular_import(self, temp_dir):
        """循環インポートを検出"""
        # a.py imports b
        (temp_dir / "a.py").write_text("from b import func_b\ndef func_a(): pass")
        # b.py imports a
        (temp_dir / "b.py").write_text("from a import func_a\ndef func_b(): pass")

        analyzer = StaticAnalyzer([temp_dir], project_root=temp_dir)
        issues = analyzer.check_circular_imports()

        assert len(issues) > 0
        assert any(i.check_id == "S-04" for i in issues)
        assert any("循環" in i.message for i in issues)

    def test_no_issue_for_linear_imports(self, temp_dir):
        """線形インポートではissueなし"""
        # a.py imports b
        (temp_dir / "a.py").write_text("from b import func_b")
        # b.py imports nothing from a
        (temp_dir / "b.py").write_text("def func_b(): pass")

        analyzer = StaticAnalyzer([temp_dir], project_root=temp_dir)
        issues = analyzer.check_circular_imports()

        # 循環なし
        circular_issues = [i for i in issues if i.check_id == "S-04"]
        assert len(circular_issues) == 0


class TestCheckSecurity:
    """check_security (S-06) のテスト"""

    def test_detects_eval(self, temp_dir):
        """eval使用を検出"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
user_input = input()
result = eval(user_input)
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_security()

        assert len(issues) >= 1
        assert any(i.check_id == "S-06" and "eval" in i.message for i in issues)

    def test_detects_exec(self, temp_dir):
        """exec使用を検出"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
code = "print('hello')"
exec(code)
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_security()

        assert any(i.check_id == "S-06" and "exec" in i.message for i in issues)

    def test_detects_hardcoded_password(self, temp_dir):
        """ハードコードされたパスワードを検出"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
PASSWORD = "supersecret123"
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_security()

        assert any(i.check_id == "S-06" and "パスワード" in i.message for i in issues)

    def test_detects_hardcoded_api_key(self, temp_dir):
        """ハードコードされたAPIキーを検出"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
API_KEY = "sk-1234567890abcdef"
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_security()

        assert any(i.check_id == "S-06" and "API" in i.message for i in issues)

    def test_ignores_comment_lines(self, temp_dir):
        """コメント行は無視"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
# password = "this is a comment"
import os
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_security()

        # コメント行はセキュリティ問題として検出されない
        password_issues = [i for i in issues if "パスワード" in i.message]
        assert len(password_issues) == 0

    def test_ignores_re_compile(self, temp_dir):
        """re.compile()は安全として無視"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
import re

pattern = re.compile(r'\\d+')
result = pattern.match('123')
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_security()

        # re.compile()はセキュリティ問題として検出されない
        compile_issues = [i for i in issues if "compile" in i.message]
        assert len(compile_issues) == 0

    def test_detects_raw_compile(self, temp_dir):
        """素のcompile()は検出"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
user_code = "print('hello')"
code_obj = compile(user_code, '<string>', 'exec')
exec(code_obj)
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_security()

        # compile()はセキュリティ問題として検出される
        compile_issues = [i for i in issues if "compile" in i.message]
        assert len(compile_issues) >= 1


class TestRunAll:
    """run_all メソッドのテスト"""

    def test_run_all_returns_combined_issues(self, temp_dir):
        """全チェックの結果を結合して返す"""
        py_file = temp_dir / "test.py"
        py_file.write_text("""
import unused_module
PASSWORD = "hardcoded"
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.run_all()

        # 複数のチェックからissueが来る
        check_ids = set(i.check_id for i in issues)
        # S-03 (未使用) と S-06 (セキュリティ) が含まれる
        assert "S-03" in check_ids or "S-06" in check_ids


class TestGetPassedChecks:
    """get_passed_checks メソッドのテスト"""

    def test_returns_checks_with_no_issues(self, temp_dir):
        """issueがないチェックを返す"""
        py_file = temp_dir / "clean.py"
        py_file.write_text("""
def hello():
    print("Hello")

hello()
""")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        analyzer.run_all()
        passed = analyzer.get_passed_checks()

        # いくつかのチェックがパスしているはず
        assert "S-01" in passed  # 構文エラーなし


class TestGetSkippedChecks:
    """get_skipped_checks メソッドのテスト"""

    def test_returns_skipped_when_mypy_not_available(self, temp_dir):
        """mypyがない場合S-02がスキップ"""
        py_file = temp_dir / "test.py"
        py_file.write_text("x = 1")

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)

        with patch('subprocess.run') as mock_run:
            mock_run.side_effect = FileNotFoundError()
            skipped = analyzer.get_skipped_checks()
            assert any("S-02" in s for s in skipped)


class TestIssueIdGeneration:
    """課題ID生成のテスト"""

    def test_sequential_issue_ids(self, temp_dir):
        """連番のissue IDが生成されること"""
        # 複数の構文エラーを含むファイル
        (temp_dir / "error1.py").write_text("def f(\n")
        (temp_dir / "error2.py").write_text("def g(\n")

        analyzer = StaticAnalyzer([temp_dir], project_root=temp_dir)
        issues = analyzer.check_syntax()

        # IDがユニークであること
        ids = [i.id for i in issues]
        assert len(ids) == len(set(ids))

        # S-01-001, S-01-002 のような形式
        assert all(i.startswith("S-01-") for i in ids)


class TestRelativePath:
    """相対パス変換のテスト"""

    def test_converts_to_relative_path(self, temp_dir):
        """相対パスに変換されること"""
        subdir = temp_dir / "src"
        subdir.mkdir()
        py_file = subdir / "test.py"
        py_file.write_text("def f(\n")  # 構文エラー

        analyzer = StaticAnalyzer([py_file], project_root=temp_dir)
        issues = analyzer.check_syntax()

        assert len(issues) == 1
        # 相対パスになっている
        assert issues[0].file == "src/test.py"
