"""
FailureAnalyzer テスト

IMPROVE-001対応: 自己修復メカニズムの失敗原因診断テスト
"""

import pytest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from chaincrew.failure_analyzer import (
    FailureAnalyzer,
    FailureCategory,
    Diagnosis,
    TestResult,
    HEALABLE_CATEGORIES,
    NON_HEALABLE_CATEGORIES,
    get_analyzer,
)


class TestFailureAnalyzerInit:
    """FailureAnalyzer初期化テスト"""

    def test_init_creates_analyzer(self):
        """初期化が正常に完了する"""
        analyzer = FailureAnalyzer()
        assert analyzer is not None
        assert analyzer.patterns is not None

    def test_get_analyzer_returns_instance(self):
        """get_analyzer()がインスタンスを返す"""
        analyzer = get_analyzer()
        assert isinstance(analyzer, FailureAnalyzer)


class TestAnalyzeImportError:
    """インポートエラー診断テスト"""

    @pytest.fixture
    def analyzer(self):
        return FailureAnalyzer()

    def test_detect_module_not_found(self, analyzer):
        """ModuleNotFoundErrorを検出"""
        result = TestResult(
            passed=False,
            output="",
            error="ModuleNotFoundError: No module named 'requests'"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.IMPORT_ERROR
        assert diagnosis.is_healable is True
        assert diagnosis.extracted_info.get("module_name") == "requests"

    def test_detect_import_error_from_module(self, analyzer):
        """ImportErrorを検出（名前インポート）"""
        result = TestResult(
            passed=False,
            output="",
            error="ImportError: cannot import name 'foo' from 'bar'"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.IMPORT_ERROR
        assert diagnosis.extracted_info.get("import_name") == "foo"
        assert diagnosis.extracted_info.get("module_name") == "bar"


class TestAnalyzeSyntaxError:
    """構文エラー診断テスト"""

    @pytest.fixture
    def analyzer(self):
        return FailureAnalyzer()

    def test_detect_syntax_error(self, analyzer):
        """SyntaxErrorを検出"""
        result = TestResult(
            passed=False,
            output="",
            error="SyntaxError: invalid syntax"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.SYNTAX_ERROR
        assert diagnosis.is_healable is True

    def test_detect_indentation_error(self, analyzer):
        """IndentationErrorを検出"""
        result = TestResult(
            passed=False,
            output="",
            error="IndentationError: unexpected indent"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.SYNTAX_ERROR
        assert diagnosis.is_healable is True


class TestAnalyzeTypeError:
    """型エラー診断テスト"""

    @pytest.fixture
    def analyzer(self):
        return FailureAnalyzer()

    def test_detect_type_error(self, analyzer):
        """TypeErrorを検出"""
        result = TestResult(
            passed=False,
            output="",
            error="TypeError: foo() takes 1 positional argument but 2 were given"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.TYPE_ERROR
        assert diagnosis.is_healable is True


class TestAnalyzeAssertionFailure:
    """アサーション失敗診断テスト"""

    @pytest.fixture
    def analyzer(self):
        return FailureAnalyzer()

    def test_detect_assertion_error(self, analyzer):
        """AssertionErrorを検出"""
        result = TestResult(
            passed=False,
            output="",
            error="AssertionError: expected 1 but got 2"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.ASSERTION_FAILURE
        assert diagnosis.is_healable is True

    def test_detect_pytest_assert(self, analyzer):
        """pytestのassert形式を検出"""
        result = TestResult(
            passed=False,
            output="",
            error="E       assert 1 == 2"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.ASSERTION_FAILURE


class TestAnalyzeAttributeError:
    """属性エラー診断テスト"""

    @pytest.fixture
    def analyzer(self):
        return FailureAnalyzer()

    def test_detect_attribute_error(self, analyzer):
        """AttributeErrorを検出"""
        result = TestResult(
            passed=False,
            output="",
            error="AttributeError: 'list' object has no attribute 'get'"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.ATTRIBUTE_ERROR
        assert diagnosis.is_healable is True
        assert diagnosis.extracted_info.get("object_type") == "list"
        assert diagnosis.extracted_info.get("attribute_name") == "get"


class TestAnalyzeMissingFile:
    """ファイル不足診断テスト"""

    @pytest.fixture
    def analyzer(self):
        return FailureAnalyzer()

    def test_detect_file_not_found(self, analyzer):
        """FileNotFoundErrorを検出"""
        result = TestResult(
            passed=False,
            output="",
            error="FileNotFoundError: [Errno 2] No such file or directory: '/path/to/file.txt'"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.MISSING_FILE
        assert diagnosis.is_healable is True
        assert diagnosis.extracted_info.get("file_path") == "/path/to/file.txt"


class TestAnalyzeExternalDependency:
    """外部依存エラー診断テスト"""

    @pytest.fixture
    def analyzer(self):
        return FailureAnalyzer()

    def test_detect_connection_error(self, analyzer):
        """ConnectionErrorを検出"""
        result = TestResult(
            passed=False,
            output="",
            error="ConnectionError: Unable to connect to database"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.EXTERNAL_DEPENDENCY
        assert diagnosis.is_healable is False

    def test_detect_connection_refused(self, analyzer):
        """ConnectionRefusedErrorを検出"""
        result = TestResult(
            passed=False,
            output="",
            error="ConnectionRefusedError: [Errno 111] Connection refused"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.EXTERNAL_DEPENDENCY
        assert diagnosis.is_healable is False


class TestAnalyzeUnknown:
    """不明エラー診断テスト"""

    @pytest.fixture
    def analyzer(self):
        return FailureAnalyzer()

    def test_unknown_error_not_healable(self, analyzer):
        """不明なエラーは修復不可"""
        result = TestResult(
            passed=False,
            output="",
            error="Something went wrong"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.category == FailureCategory.UNKNOWN
        assert diagnosis.is_healable is False


class TestExtractLocation:
    """ファイル位置抽出テスト"""

    @pytest.fixture
    def analyzer(self):
        return FailureAnalyzer()

    def test_extract_from_traceback(self, analyzer):
        """Pythonトレースバックから位置を抽出"""
        result = TestResult(
            passed=False,
            output="",
            error='''Traceback (most recent call last):
  File "/path/to/test.py", line 42, in test_foo
    assert foo() == bar()
AssertionError'''
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.file_path == "/path/to/test.py"
        assert diagnosis.line_number == 42

    def test_extract_from_pytest_format(self, analyzer):
        """pytest形式から位置を抽出"""
        result = TestResult(
            passed=False,
            output="",
            error="""tests/test_foo.py:25: AssertionError: expected 1 but got 2"""
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.file_path == "tests/test_foo.py"
        assert diagnosis.line_number == 25


class TestExtractTestName:
    """テスト名抽出テスト"""

    @pytest.fixture
    def analyzer(self):
        return FailureAnalyzer()

    def test_extract_pytest_failed_format(self, analyzer):
        """FAILED形式からテスト名を抽出"""
        result = TestResult(
            passed=False,
            output="",
            error="FAILED tests/test_foo.py::TestClass::test_method - AssertionError: expected True"
        )
        diagnosis = analyzer.analyze(result)
        assert diagnosis.test_name == "tests/test_foo.py::TestClass::test_method"


class TestDiagnosis:
    """Diagnosisモデルのテスト"""

    def test_to_dict(self):
        """辞書変換"""
        diagnosis = Diagnosis(
            category=FailureCategory.IMPORT_ERROR,
            is_healable=True,
            message="ModuleNotFoundError",
            extracted_info={"module_name": "foo"},
            file_path="/path/to/file.py",
            line_number=10,
        )
        d = diagnosis.to_dict()
        assert d["category"] == "import_error"
        assert d["is_healable"] is True
        assert d["extracted_info"]["module_name"] == "foo"


class TestCategories:
    """カテゴリ定義のテスト"""

    def test_healable_categories_not_empty(self):
        """修復可能カテゴリが空でない"""
        assert len(HEALABLE_CATEGORIES) > 0

    def test_non_healable_categories_not_empty(self):
        """修復不可能カテゴリが空でない"""
        assert len(NON_HEALABLE_CATEGORIES) > 0

    def test_no_overlap_between_categories(self):
        """修復可能/不可能に重複がない"""
        overlap = HEALABLE_CATEGORIES & NON_HEALABLE_CATEGORIES
        assert len(overlap) == 0

    def test_get_healable_categories(self):
        """修復可能カテゴリ一覧取得"""
        analyzer = FailureAnalyzer()
        categories = analyzer.get_healable_categories()
        assert FailureCategory.IMPORT_ERROR in categories
        assert FailureCategory.SYNTAX_ERROR in categories

    def test_get_non_healable_categories(self):
        """修復不可能カテゴリ一覧取得"""
        analyzer = FailureAnalyzer()
        categories = analyzer.get_non_healable_categories()
        assert FailureCategory.EXTERNAL_DEPENDENCY in categories
        assert FailureCategory.UNKNOWN in categories
