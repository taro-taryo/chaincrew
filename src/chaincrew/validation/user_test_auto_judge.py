#!/usr/bin/env python3
"""
ユーザーテスト自動判定モジュール v2.0.0

設計原則:
- ユーザーに判断を求めない
- ユーザーはコマンド出力（生データ）をコピペするだけ
- AIが期待パターンと照合して自動判定

作成日: 2026-02-06
Design Critic指摘対応版
"""

import re
from pathlib import Path
from typing import Dict, List, Any, Optional

from chaincrew.paths import get_project_root

try:
    import yaml
    YAML_AVAILABLE = True
except ImportError:
    YAML_AVAILABLE = False


# パス設定
BASE_PATH = get_project_root()
PATTERNS_FILE = BASE_PATH / "config" / "user_test_patterns.yaml"


def load_patterns(task_type: str) -> Dict[str, List[str]]:
    """
    タスク種別に応じた期待パターンを読み込む

    Args:
        task_type: タスク種別 (hook_modification, ui_change, feature, bugfix, refactor)

    Returns:
        {
            "success_patterns": [...],
            "failure_patterns": [...],
            "required_outputs": [...]
        }
    """
    if not YAML_AVAILABLE or not PATTERNS_FILE.exists():
        return get_default_patterns(task_type)

    try:
        with open(PATTERNS_FILE, encoding="utf-8") as f:
            all_patterns = yaml.safe_load(f)

        patterns = all_patterns.get("patterns", {}).get(task_type)
        if patterns:
            return patterns
    except Exception:
        pass

    return get_default_patterns(task_type)


def get_default_patterns(task_type: str) -> Dict[str, List[str]]:
    """
    デフォルトの判定パターンを返す

    YAMLファイルがない場合や読み込みエラー時に使用
    """
    default_patterns = {
        "success_patterns": [
            r"exit_code:\s*0",
            r"\[SUCCESS\]",
            r"completed",
            r"passed",
        ],
        "failure_patterns": [
            r"exit_code:\s*[1-9]",
            r"\[ERROR\]",
            r"\[FAILED\]",
            r"Traceback",
            r"Exception",
            r"Error:",
            r"failed",
        ],
        "required_outputs": [
            r".+"  # 空でないこと
        ]
    }

    # タスク種別固有のパターン
    type_specific = {
        "hook_modification": {
            "success_patterns": [
                r"exit_code:\s*0",
                r"\[SUCCESS\]",
                r"\[PHASE-COMPLETE\]",
                r"Hook executed",
                r"\[COMPLY\]",
            ],
            "failure_patterns": default_patterns["failure_patterns"] + [
                r"FILE_NOT_FOUND",
                r"LOG_NOT_FOUND",
            ],
        },
        "ui_change": {
            "success_patterns": [
                r"status.*200",
                r"\"success\"\s*:\s*true",
            ],
            "failure_patterns": default_patterns["failure_patterns"] + [
                r"status.*4\d\d",
                r"status.*5\d\d",
                r"undefined",
                r"null",
            ],
        },
    }

    if task_type in type_specific:
        patterns = default_patterns.copy()
        patterns.update(type_specific[task_type])
        return patterns

    return default_patterns


def substitute_context_variables(
    patterns: Dict[str, List[str]],
    test_context: Dict[str, Any]
) -> Dict[str, List[str]]:
    """
    コンテキスト変数をパターンに置換

    Args:
        patterns: パターン辞書
        test_context: テストコンテキスト（期待値などを含む）

    Returns:
        置換後のパターン辞書
    """
    result = {}

    for key, pattern_list in patterns.items():
        result[key] = []
        for pattern in pattern_list:
            substituted = pattern
            for var_name, var_value in test_context.items():
                if isinstance(var_value, str):
                    placeholder = "{" + var_name.upper() + "}"
                    if placeholder in substituted:
                        substituted = substituted.replace(placeholder, re.escape(var_value))
            result[key].append(substituted)

    return result


def auto_judge_test_result(
    raw_output: str,
    task_type: str,
    test_context: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    生の出力データからテスト結果を自動判定

    【重要】ユーザーに判断を求めない。
    ユーザーがコピペした生のコマンド出力を分析して自動でOK/NG判定する。

    Args:
        raw_output: ユーザーがコピペした生データ（コマンド出力など）
        task_type: タスク種別 (hook_modification, ui_change, feature, bugfix, refactor)
        test_context: テストコンテキスト（オプション、期待値などを含む）

    Returns:
        {
            "verdict": "OK" | "NG" | "INCONCLUSIVE",
            "confidence": float (0.0-1.0),
            "matched_success_patterns": List[str],
            "matched_failure_patterns": List[str],
            "missing_required_outputs": List[str],
            "analysis": str
        }
    """
    if test_context is None:
        test_context = {}

    # パターン読み込み
    patterns = load_patterns(task_type)

    # コンテキスト変数で置換
    patterns = substitute_context_variables(patterns, test_context)

    result = {
        "verdict": "INCONCLUSIVE",
        "confidence": 0.0,
        "matched_success_patterns": [],
        "matched_failure_patterns": [],
        "missing_required_outputs": [],
        "analysis": ""
    }

    # 空入力チェック
    if not raw_output or not raw_output.strip():
        result["verdict"] = "INCONCLUSIVE"
        result["confidence"] = 0.1
        result["analysis"] = "入力が空です。コマンド出力をコピペしてください。"
        return result

    # 失敗パターンのチェック（優先）
    for pattern in patterns.get("failure_patterns", []):
        try:
            if re.search(pattern, raw_output, re.IGNORECASE | re.MULTILINE):
                result["matched_failure_patterns"].append(pattern)
        except re.error:
            # 無効な正規表現はスキップ
            pass

    # 成功パターンのチェック
    for pattern in patterns.get("success_patterns", []):
        try:
            if re.search(pattern, raw_output, re.IGNORECASE | re.MULTILINE):
                result["matched_success_patterns"].append(pattern)
        except re.error:
            pass

    # 必須出力のチェック
    for required in patterns.get("required_outputs", []):
        try:
            if not re.search(required, raw_output, re.IGNORECASE | re.MULTILINE):
                result["missing_required_outputs"].append(required)
        except re.error:
            pass

    # 判定ロジック
    has_failures = len(result["matched_failure_patterns"]) > 0
    has_successes = len(result["matched_success_patterns"]) > 0
    has_missing = len(result["missing_required_outputs"]) > 0

    if has_failures:
        # 失敗パターンが1つでもあればNG
        result["verdict"] = "NG"
        result["confidence"] = 0.9
        result["analysis"] = _build_failure_analysis(result)
    elif has_missing:
        # 必須出力がなければNG
        result["verdict"] = "NG"
        result["confidence"] = 0.7
        result["analysis"] = _build_missing_analysis(result)
    elif has_successes:
        # 成功パターンのみ
        result["verdict"] = "OK"
        # 複数の成功パターンにマッチすれば信頼度を上げる
        match_count = len(result["matched_success_patterns"])
        result["confidence"] = min(0.7 + (match_count * 0.1), 0.95)
        result["analysis"] = _build_success_analysis(result)
    else:
        # どのパターンにもマッチしない
        result["verdict"] = "INCONCLUSIVE"
        result["confidence"] = 0.3
        result["analysis"] = "判定に十分な情報がありません。追加の出力データをコピペしてください。"

    return result


def _build_failure_analysis(result: Dict[str, Any]) -> str:
    """失敗時の分析メッセージを生成"""
    parts = ["テスト失敗と判定しました。"]

    if result["matched_failure_patterns"]:
        parts.append(f"失敗パターン検出: {len(result['matched_failure_patterns'])}件")
        for p in result["matched_failure_patterns"][:3]:
            # パターンを読みやすく表示
            readable = p.replace(r"\s*", " ").replace(r"\[", "[").replace(r"\]", "]")
            parts.append(f"  - {readable}")

    return "\n".join(parts)


def _build_missing_analysis(result: Dict[str, Any]) -> str:
    """必須出力なしの分析メッセージを生成"""
    parts = ["必須出力が検出されませんでした。"]

    if result["missing_required_outputs"]:
        parts.append(f"不足項目: {len(result['missing_required_outputs'])}件")

    return "\n".join(parts)


def _build_success_analysis(result: Dict[str, Any]) -> str:
    """成功時の分析メッセージを生成"""
    match_count = len(result["matched_success_patterns"])
    return f"テスト成功と判定しました。成功パターン検出: {match_count}件"


# =========================================
# 便利関数
# =========================================

def judge_hook_test(raw_output: str, hook_name: str = "") -> Dict[str, Any]:
    """
    フック修正テストの判定ショートカット

    Args:
        raw_output: ユーザーがコピペしたフック実行出力
        hook_name: フック名（オプション）

    Returns:
        判定結果
    """
    context = {"hook_name": hook_name} if hook_name else {}
    return auto_judge_test_result(raw_output, "hook_modification", context)


def judge_ui_test(raw_output: str, expected_text: str = "") -> Dict[str, Any]:
    """
    UI変更テストの判定ショートカット

    Args:
        raw_output: ユーザーがコピペした画面表示内容/APIレスポンス
        expected_text: 期待されるテキスト（オプション）

    Returns:
        判定結果
    """
    context = {"expected_text": expected_text} if expected_text else {}
    return auto_judge_test_result(raw_output, "ui_change", context)


def judge_feature_test(raw_output: str) -> Dict[str, Any]:
    """
    機能テストの判定ショートカット

    Args:
        raw_output: ユーザーがコピペした機能実行結果

    Returns:
        判定結果
    """
    return auto_judge_test_result(raw_output, "feature")


def judge_bugfix_test(raw_output: str, original_error: str = "") -> Dict[str, Any]:
    """
    バグ修正テストの判定ショートカット

    Args:
        raw_output: ユーザーがコピペした実行結果
        original_error: 元のエラーメッセージ（オプション、再発検出用）

    Returns:
        判定結果
    """
    context = {"original_error": original_error} if original_error else {}
    return auto_judge_test_result(raw_output, "bugfix", context)
