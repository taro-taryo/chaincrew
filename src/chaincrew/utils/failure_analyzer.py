"""
Failure Analyzer - テスト失敗の原因診断

IMPROVE-001対応: 自己修復メカニズムの一部として、
テスト失敗の原因を分類し、修復可能かどうかを判定する。

設計書: /docs/designs/self-healing-mechanism.md
"""

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Dict, Any, List
from pathlib import Path


class FailureCategory(Enum):
    """失敗カテゴリ"""
    SYNTAX_ERROR = "syntax_error"
    IMPORT_ERROR = "import_error"
    TYPE_ERROR = "type_error"
    ASSERTION_FAILURE = "assertion_failure"
    ATTRIBUTE_ERROR = "attribute_error"
    MISSING_FILE = "missing_file"
    CONFIG_ERROR = "config_error"
    EXTERNAL_DEPENDENCY = "external_dependency"
    PERMISSION_ERROR = "permission_error"
    TIMEOUT_ERROR = "timeout_error"
    UNKNOWN = "unknown"


# 修復可能なカテゴリ
HEALABLE_CATEGORIES = {
    FailureCategory.SYNTAX_ERROR,
    FailureCategory.IMPORT_ERROR,
    FailureCategory.TYPE_ERROR,
    FailureCategory.ASSERTION_FAILURE,
    FailureCategory.ATTRIBUTE_ERROR,
    FailureCategory.MISSING_FILE,
    FailureCategory.CONFIG_ERROR,
}

# 修復不可能（エスカレーション対象）
NON_HEALABLE_CATEGORIES = {
    FailureCategory.EXTERNAL_DEPENDENCY,
    FailureCategory.PERMISSION_ERROR,
    FailureCategory.TIMEOUT_ERROR,
    FailureCategory.UNKNOWN,
}


# 診断パターン（優先順位順）
DIAGNOSIS_PATTERNS: Dict[FailureCategory, List[Dict[str, Any]]] = {
    FailureCategory.SYNTAX_ERROR: [
        {
            "pattern": r"SyntaxError: (.+)",
            "extract": ["message"],
        },
        {
            "pattern": r"IndentationError: (.+)",
            "extract": ["message"],
        },
    ],
    FailureCategory.IMPORT_ERROR: [
        {
            "pattern": r"ModuleNotFoundError: No module named ['\"](.+)['\"]",
            "extract": ["module_name"],
        },
        {
            "pattern": r"ImportError: cannot import name ['\"](.+)['\"] from ['\"](.+)['\"]",
            "extract": ["import_name", "module_name"],
        },
        {
            "pattern": r"ImportError: (.+)",
            "extract": ["message"],
        },
    ],
    FailureCategory.TYPE_ERROR: [
        {
            "pattern": r"TypeError: (.+)\(\) (.+)",
            "extract": ["function", "message"],
        },
        {
            "pattern": r"TypeError: (.+)",
            "extract": ["message"],
        },
    ],
    FailureCategory.ASSERTION_FAILURE: [
        {
            "pattern": r"AssertionError: (.+)",
            "extract": ["message"],
        },
        {
            "pattern": r"assert (.+) == (.+)",
            "extract": ["actual", "expected"],
        },
        {
            "pattern": r"E\s+assert (.+) == (.+)",
            "extract": ["actual", "expected"],
        },
    ],
    FailureCategory.ATTRIBUTE_ERROR: [
        {
            "pattern": r"AttributeError: ['\"](.+)['\"] object has no attribute ['\"](.+)['\"]",
            "extract": ["object_type", "attribute_name"],
        },
        {
            "pattern": r"AttributeError: (.+)",
            "extract": ["message"],
        },
    ],
    FailureCategory.MISSING_FILE: [
        {
            "pattern": r"FileNotFoundError: \[Errno 2\] No such file or directory: ['\"](.+)['\"]",
            "extract": ["file_path"],
        },
        {
            "pattern": r"FileNotFoundError: (.+)",
            "extract": ["message"],
        },
    ],
    FailureCategory.CONFIG_ERROR: [
        {
            "pattern": r"KeyError: ['\"](.+)['\"]",
            "extract": ["key_name"],
        },
        {
            "pattern": r"json\.decoder\.JSONDecodeError: (.+)",
            "extract": ["message"],
        },
    ],
    FailureCategory.EXTERNAL_DEPENDENCY: [
        {
            "pattern": r"ConnectionError: (.+)",
            "extract": ["message"],
        },
        {
            "pattern": r"ConnectionRefusedError: (.+)",
            "extract": ["message"],
        },
        {
            "pattern": r"requests\.exceptions\.\w+: (.+)",
            "extract": ["message"],
        },
    ],
    FailureCategory.PERMISSION_ERROR: [
        {
            "pattern": r"PermissionError: (.+)",
            "extract": ["message"],
        },
    ],
    FailureCategory.TIMEOUT_ERROR: [
        {
            "pattern": r"TimeoutError: (.+)",
            "extract": ["message"],
        },
        {
            "pattern": r"asyncio\.TimeoutError",
            "extract": [],
        },
    ],
}


@dataclass
class Diagnosis:
    """診断結果"""
    category: FailureCategory
    is_healable: bool
    message: str
    extracted_info: Dict[str, Any] = field(default_factory=dict)
    file_path: Optional[str] = None
    line_number: Optional[int] = None
    test_name: Optional[str] = None
    stack_trace: Optional[str] = None
    confidence: float = 1.0
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """辞書形式に変換"""
        return {
            "category": self.category.value,
            "is_healable": self.is_healable,
            "message": self.message,
            "extracted_info": self.extracted_info,
            "file_path": self.file_path,
            "line_number": self.line_number,
            "test_name": self.test_name,
            "confidence": self.confidence,
            "reason": self.reason,
        }


@dataclass
class TestResult:
    """テスト結果"""
    passed: bool
    output: str
    error: str = ""
    test_files: List[str] = field(default_factory=list)
    failed_tests: List[str] = field(default_factory=list)
    duration_seconds: float = 0.0


class FailureAnalyzer:
    """
    テスト失敗の原因を診断するコンポーネント

    テスト出力を解析し、失敗カテゴリを分類、
    修復可能かどうかを判定する。
    """

    def __init__(self):
        self.patterns = DIAGNOSIS_PATTERNS

    def analyze(self, test_result: TestResult) -> Diagnosis:
        """
        テスト結果を解析して診断を生成

        Args:
            test_result: テスト実行結果

        Returns:
            Diagnosis: 診断結果
        """
        error_text = test_result.error or test_result.output

        # パターンマッチングで診断
        for category, patterns in self.patterns.items():
            for pattern_info in patterns:
                match = re.search(pattern_info["pattern"], error_text, re.MULTILINE)
                if match:
                    extracted = self._extract_info(match, pattern_info.get("extract", []))
                    file_path, line_number = self._extract_location(error_text)
                    test_name = self._extract_test_name(error_text)

                    return Diagnosis(
                        category=category,
                        is_healable=category in HEALABLE_CATEGORIES,
                        message=match.group(0),
                        extracted_info=extracted,
                        file_path=file_path,
                        line_number=line_number,
                        test_name=test_name,
                        stack_trace=self._extract_stack_trace(error_text),
                        confidence=0.9,
                        reason=self._get_reason(category),
                    )

        # パターンにマッチしない場合
        return Diagnosis(
            category=FailureCategory.UNKNOWN,
            is_healable=False,
            message=error_text[:500],
            confidence=0.3,
            reason="パターンにマッチする失敗原因が見つかりませんでした",
        )

    def _extract_info(self, match: re.Match, extract_keys: List[str]) -> Dict[str, Any]:
        """マッチ結果から情報を抽出"""
        result = {}
        for i, key in enumerate(extract_keys):
            if i + 1 <= len(match.groups()):
                result[key] = match.group(i + 1)
        return result

    def _extract_location(self, error_text: str) -> tuple[Optional[str], Optional[int]]:
        """エラーテキストからファイルパスと行番号を抽出"""
        # Python traceback形式
        pattern = r'File "(.+)", line (\d+)'
        matches = re.findall(pattern, error_text)
        if matches:
            # 最後のマッチ（通常は実際のエラー箇所）
            file_path, line_number = matches[-1]
            return file_path, int(line_number)

        # pytest形式
        pattern = r'(\S+\.py):(\d+):'
        match = re.search(pattern, error_text)
        if match:
            return match.group(1), int(match.group(2))

        return None, None

    def _extract_test_name(self, error_text: str) -> Optional[str]:
        """テスト名を抽出"""
        # pytest形式: FAILED tests/test_foo.py::TestClass::test_method
        pattern = r'FAILED (\S+::\S+)'
        match = re.search(pattern, error_text)
        if match:
            return match.group(1)

        # 別の形式: tests/test_foo.py::test_method FAILED
        pattern = r'(\S+::\S+) FAILED'
        match = re.search(pattern, error_text)
        if match:
            return match.group(1)

        return None

    def _extract_stack_trace(self, error_text: str) -> Optional[str]:
        """スタックトレースを抽出"""
        # Traceback開始から例外メッセージまで
        pattern = r'(Traceback \(most recent call last\):.*?(?=\n\n|\Z))'
        match = re.search(pattern, error_text, re.DOTALL)
        if match:
            return match.group(1)
        return None

    def _get_reason(self, category: FailureCategory) -> str:
        """カテゴリに対する説明を取得"""
        reasons = {
            FailureCategory.SYNTAX_ERROR: "構文エラー: コードの文法に問題があります",
            FailureCategory.IMPORT_ERROR: "インポートエラー: モジュールが見つからないか、インポートに問題があります",
            FailureCategory.TYPE_ERROR: "型エラー: 引数の型や数が正しくありません",
            FailureCategory.ASSERTION_FAILURE: "アサーション失敗: テストの期待値と実際の値が異なります",
            FailureCategory.ATTRIBUTE_ERROR: "属性エラー: オブジェクトに指定された属性がありません",
            FailureCategory.MISSING_FILE: "ファイル不足: 必要なファイルが見つかりません",
            FailureCategory.CONFIG_ERROR: "設定エラー: 設定ファイルやキーに問題があります",
            FailureCategory.EXTERNAL_DEPENDENCY: "外部依存エラー: 外部サービスへの接続に問題があります",
            FailureCategory.PERMISSION_ERROR: "権限エラー: ファイルやリソースへのアクセス権限がありません",
            FailureCategory.TIMEOUT_ERROR: "タイムアウト: 処理が時間内に完了しませんでした",
            FailureCategory.UNKNOWN: "原因不明: 失敗の原因を特定できませんでした",
        }
        return reasons.get(category, "")

    def get_healable_categories(self) -> List[FailureCategory]:
        """修復可能なカテゴリ一覧を取得"""
        return list(HEALABLE_CATEGORIES)

    def get_non_healable_categories(self) -> List[FailureCategory]:
        """修復不可能なカテゴリ一覧を取得"""
        return list(NON_HEALABLE_CATEGORIES)


def get_analyzer() -> FailureAnalyzer:
    """FailureAnalyzerインスタンスを取得"""
    return FailureAnalyzer()
