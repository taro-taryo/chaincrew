"""
test_completion.py - CompletionChecker テスト

P0: コア実行系、完了判定の要
テスト対象: scripts/chaincrew/completion.py
"""

import pytest
from pathlib import Path
import sys

# プロジェクトルートをパスに追加
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from chaincrew.completion import CompletionChecker
from chaincrew.models import CompletionCondition


class TestCompletionCheckerInit:
    """初期化テスト"""

    def test_init_without_path(self):
        """パスなしで初期化"""
        checker = CompletionChecker()
        assert checker is not None
        assert checker.base_path is None

    def test_init_with_path(self, tmp_path):
        """パス付きで初期化"""
        checker = CompletionChecker(base_path=tmp_path)
        assert checker.base_path == tmp_path


class TestCheckFileExists:
    """file_exists条件テスト"""

    def test_file_exists_pass(self, tmp_path):
        """ファイルが存在する場合"""
        checker = CompletionChecker()

        # テストファイル作成
        test_file = tmp_path / "test.md"
        test_file.write_text("test content")

        conditions = [
            CompletionCondition(
                description="ファイル存在チェック",
                check_type="file_exists",
                params={"path": str(test_file)}
            )
        ]

        result = checker.check("", conditions)
        assert result.all_passed is True

    def test_file_exists_fail(self, tmp_path):
        """ファイルが存在しない場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="存在しないファイル",
                check_type="file_exists",
                params={"path": str(tmp_path / "nonexistent.md")}
            )
        ]

        result = checker.check("", conditions)
        assert result.all_passed is False
        assert "存在しないファイル" in result.failed_conditions


class TestCheckContentContains:
    """content_contains条件テスト"""

    def test_content_contains_pass(self):
        """指定文字列が含まれる場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="キーワード含む",
                check_type="content_contains",
                params={"target": "重要なキーワード"}
            )
        ]

        result = checker.check("これは重要なキーワードを含む出力です", conditions)
        assert result.all_passed is True

    def test_content_contains_fail(self):
        """指定文字列が含まれない場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="キーワード含む",
                check_type="content_contains",
                params={"target": "存在しないキーワード"}
            )
        ]

        result = checker.check("通常の出力", conditions)
        assert result.all_passed is False


class TestCheckContentNotContains:
    """content_not_contains条件テスト"""

    def test_content_not_contains_pass(self):
        """禁止文字列が含まれない場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="禁止語なし",
                check_type="content_not_contains",
                params={"target": "禁止ワード"}
            )
        ]

        result = checker.check("正常な出力", conditions)
        assert result.all_passed is True

    def test_content_not_contains_fail(self):
        """禁止文字列が含まれる場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="禁止語なし",
                check_type="content_not_contains",
                params={"target": "禁止ワード"}
            )
        ]

        result = checker.check("これは禁止ワードを含む", conditions)
        assert result.all_passed is False


class TestCheckNoTable:
    """no_table条件テスト"""

    def test_no_table_pass(self):
        """テーブルがない場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="テーブルなし",
                check_type="no_table",
                params={}
            )
        ]

        result = checker.check("通常のテキスト出力です", conditions)
        assert result.all_passed is True

    def test_no_table_fail(self):
        """テーブルがある場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="テーブルなし",
                check_type="no_table",
                params={}
            )
        ]

        markdown_with_table = """
これはテーブルを含む出力です:

| 列1 | 列2 |
|-----|-----|
| A   | B   |
"""

        result = checker.check(markdown_with_table, conditions)
        assert result.all_passed is False


class TestCheckWordCount:
    """word_count条件テスト"""

    def test_word_count_min_pass(self):
        """最小文字数以上の場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="最低100文字",
                check_type="word_count",
                params={"min": 100}
            )
        ]

        long_text = "あ" * 150
        result = checker.check(long_text, conditions)
        assert result.all_passed is True

    def test_word_count_min_fail(self):
        """最小文字数未満の場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="最低100文字",
                check_type="word_count",
                params={"min": 100}
            )
        ]

        result = checker.check("短い出力", conditions)
        assert result.all_passed is False

    def test_word_count_max_pass(self):
        """最大文字数以下の場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="最大50文字",
                check_type="word_count",
                params={"max": 50}
            )
        ]

        result = checker.check("短い出力", conditions)
        assert result.all_passed is True

    def test_word_count_range_pass(self):
        """文字数が範囲内の場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="10-100文字",
                check_type="word_count",
                params={"min": 10, "max": 100}
            )
        ]

        result = checker.check("適切な長さの出力テキスト", conditions)
        assert result.all_passed is True


class TestCheckRegex:
    """regex条件テスト"""

    def test_regex_match_pass(self):
        """正規表現にマッチする場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="日付形式を含む",
                check_type="regex_match",
                params={"pattern": r"\d{4}-\d{2}-\d{2}"}
            )
        ]

        result = checker.check("更新日: 2026-02-03", conditions)
        assert result.all_passed is True

    def test_regex_match_fail(self):
        """正規表現にマッチしない場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="日付形式を含む",
                check_type="regex_match",
                params={"pattern": r"\d{4}-\d{2}-\d{2}"}
            )
        ]

        result = checker.check("日付なしの出力", conditions)
        assert result.all_passed is False

    def test_regex_not_match_pass(self):
        """正規表現にマッチしない場合（期待通り）"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="エラーコードなし",
                check_type="regex_not_match",
                params={"pattern": r"ERROR-\d+"}
            )
        ]

        result = checker.check("正常な出力", conditions)
        assert result.all_passed is True


class TestMultipleConditions:
    """複数条件テスト"""

    def test_all_pass(self, tmp_path):
        """全条件パス"""
        checker = CompletionChecker()

        test_file = tmp_path / "result.md"
        test_file.write_text("test")

        conditions = [
            CompletionCondition(
                description="テーブルなし",
                check_type="no_table",
                params={}
            ),
            CompletionCondition(
                description="最低10文字",
                check_type="word_count",
                params={"min": 10}
            ),
            CompletionCondition(
                description="ファイル存在",
                check_type="file_exists",
                params={"path": str(test_file)}
            ),
        ]

        result = checker.check("これは十分な長さの出力です", conditions)
        assert result.all_passed is True
        assert len(result.passed_conditions) == 3
        assert len(result.failed_conditions) == 0

    def test_partial_fail(self):
        """一部条件失敗"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="テーブルなし",
                check_type="no_table",
                params={}
            ),
            CompletionCondition(
                description="最低1000文字",
                check_type="word_count",
                params={"min": 1000}
            ),
        ]

        result = checker.check("短い出力", conditions)
        assert result.all_passed is False
        assert "テーブルなし" in result.passed_conditions
        assert "最低1000文字" in result.failed_conditions


class TestCreateCondition:
    """条件作成ヘルパーテスト"""

    def test_create_condition(self):
        """条件作成"""
        checker = CompletionChecker()
        condition = checker.create_condition(
            description="テスト条件",
            check_type="word_count",
            min=50
        )

        assert condition.description == "テスト条件"
        assert condition.check_type == "word_count"
        assert condition.params["min"] == 50


class TestDefaultConditions:
    """デフォルト条件テスト"""

    def test_default_conditions(self):
        """デフォルト条件が正しく返される"""
        checker = CompletionChecker()
        conditions = checker.default_conditions()

        assert len(conditions) >= 2
        check_types = [c.check_type for c in conditions]
        assert "no_table" in check_types
        assert "word_count" in check_types


class TestCustomCheck:
    """カスタムチェックテスト"""

    def test_custom_check_pass(self):
        """カスタム関数でパス"""
        checker = CompletionChecker()

        def custom_validator(output: str) -> bool:
            return "OK" in output

        conditions = [
            CompletionCondition(
                description="OKを含む",
                check_type="custom",
                params={"function": custom_validator}
            )
        ]

        result = checker.check("結果: OK", conditions)
        assert result.all_passed is True

    def test_custom_check_fail(self):
        """カスタム関数で失敗"""
        checker = CompletionChecker()

        def custom_validator(output: str) -> bool:
            return "OK" in output

        conditions = [
            CompletionCondition(
                description="OKを含む",
                check_type="custom",
                params={"function": custom_validator}
            )
        ]

        result = checker.check("結果: NG", conditions)
        assert result.all_passed is False

    def test_custom_check_no_function(self):
        """カスタム関数がない場合"""
        checker = CompletionChecker()

        conditions = [
            CompletionCondition(
                description="関数なし",
                check_type="custom",
                params={}
            )
        ]

        result = checker.check("何でも", conditions)
        assert result.all_passed is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
