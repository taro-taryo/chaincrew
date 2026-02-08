#!/usr/bin/env python3
"""
ChainCrew検証スクリプト

chaincrew_fix.py の修正後に呼び出され、ChainCrewの整合性を検証する。

使用方法:
    python3 chaincrew_verify.py
    python3 chaincrew_verify.py --verbose

検証内容:
1. 構造テスト
   - 全エージェント定義ファイルの存在確認
   - FLOWS辞書の整合性確認
   - 参照切れがないか確認

2. インポートテスト
   - chaincrew/配下の全Pythonモジュールがインポート可能か
   - SyntaxError、ImportErrorがないか

3. 軽量機能テスト
   - FlowRouterが正常に動作するか
   - CompletionCheckerが正常に動作するか
"""

import json
import sys
import importlib
import traceback
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

# 定数
BASE_PATH = get_project_root()
CHAINCREW_PATH = BASE_PATH / "scripts" / "chaincrew"
AGENTS_PATH = BASE_PATH / "agents"
DATA_PATH = BASE_PATH / "data" / "chaincrew"
VERIFY_RESULT_PATH = DATA_PATH / "verify_result.json"
FIX_HISTORY_PATH = DATA_PATH / "fix_history.json"
LOG_PATH = BASE_PATH / "logs" / "chaincrew_verify.log"

# エスカレーション閾値
MAX_FIX_ATTEMPTS = 3


class VerifyResult:
    """検証結果を管理するクラス"""

    def __init__(self):
        self.passed: List[str] = []
        self.failed: List[Dict[str, Any]] = []
        self.warnings: List[str] = []
        self.start_time = datetime.now()
        self.end_time: Optional[datetime] = None

    def add_pass(self, test_name: str):
        self.passed.append(test_name)

    def add_fail(self, test_name: str, error: str, details: Optional[Dict] = None):
        self.failed.append({
            "test": test_name,
            "error": error,
            "details": details or {}
        })

    def add_warning(self, message: str):
        self.warnings.append(message)

    @property
    def success(self) -> bool:
        return len(self.failed) == 0

    def finalize(self):
        self.end_time = datetime.now()

    def to_dict(self) -> Dict[str, Any]:
        self.finalize()
        return {
            "success": self.success,
            "timestamp": self.end_time.isoformat() if self.end_time else datetime.now().isoformat(),
            "duration_seconds": (self.end_time - self.start_time).total_seconds() if self.end_time else 0,
            "passed_count": len(self.passed),
            "failed_count": len(self.failed),
            "warning_count": len(self.warnings),
            "passed_tests": self.passed,
            "failed_tests": self.failed,
            "warnings": self.warnings,
        }


def log_message(message: str, verbose: bool = False):
    """ログ出力"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_line = f"[{timestamp}] {message}"

    if verbose:
        print(log_line)

    # ファイルにも記録
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(log_line + "\n")


def check_fix_history(target: str) -> Dict[str, Any]:
    """
    修正履歴を確認し、同一対象への修正回数をチェック

    Args:
        target: 修正対象（ファイルパスやモジュール名）

    Returns:
        dict: 履歴情報とエスカレーション必要性
    """
    result = {
        "fix_count": 0,
        "needs_escalation": False,
        "history": []
    }

    if not FIX_HISTORY_PATH.exists():
        return result

    try:
        history = json.loads(FIX_HISTORY_PATH.read_text(encoding="utf-8"))

        # 同一対象の修正履歴を抽出
        target_history = [
            entry for entry in history.get("fixes", [])
            if entry.get("target") == target
        ]

        result["fix_count"] = len(target_history)
        result["history"] = target_history
        result["needs_escalation"] = len(target_history) >= MAX_FIX_ATTEMPTS

    except (json.JSONDecodeError, KeyError):
        pass

    return result


def verify_structure(result: VerifyResult, verbose: bool = False):
    """構造テスト"""
    log_message("=== 構造テスト開始 ===", verbose)

    # 1. FLOWSで参照されているエージェント定義ファイルの存在確認
    try:
        # chaincrew/constants.py からFLOWSを取得
        sys.path.insert(0, str(CHAINCREW_PATH.parent))
        from chaincrew.constants import FLOWS

        missing_agents = []
        for flow_name, flow_config in FLOWS.items():
            agents = flow_config.get("agents", [])
            for agent in agents:
                agent_file = AGENTS_PATH / f"{agent}.md"
                if not agent_file.exists():
                    missing_agents.append({
                        "flow": flow_name,
                        "agent": agent,
                        "expected_path": str(agent_file)
                    })

        if missing_agents:
            result.add_fail(
                "agent_definition_exists",
                f"{len(missing_agents)}件のエージェント定義が見つかりません",
                {"missing": missing_agents}
            )
        else:
            result.add_pass("agent_definition_exists")

    except ImportError as e:
        result.add_fail(
            "agent_definition_exists",
            f"FLOWSのインポートに失敗: {e}",
            {"traceback": traceback.format_exc()}
        )

    # 2. FLOWS辞書の整合性確認
    try:
        from chaincrew.constants import FLOWS

        invalid_flows = []
        for flow_name, flow_config in FLOWS.items():
            issues = []

            # 必須フィールド
            if "agents" not in flow_config:
                issues.append("agents フィールドがありません")
            elif not isinstance(flow_config["agents"], list):
                issues.append("agents は配列である必要があります")
            elif len(flow_config["agents"]) == 0:
                issues.append("agents が空です")

            if "description" not in flow_config:
                issues.append("description フィールドがありません")

            if issues:
                invalid_flows.append({
                    "flow": flow_name,
                    "issues": issues
                })

        if invalid_flows:
            result.add_fail(
                "flows_integrity",
                f"{len(invalid_flows)}件のフロー定義に問題があります",
                {"invalid": invalid_flows}
            )
        else:
            result.add_pass("flows_integrity")

    except ImportError as e:
        result.add_fail(
            "flows_integrity",
            f"FLOWSのインポートに失敗: {e}",
            {"traceback": traceback.format_exc()}
        )

    # 3. chaincrew/ 配下の必須ファイル存在確認
    required_files = [
        "__init__.py",
        "constants.py",
        "models.py",
        "flow_router.py",
        "completion.py",
        "orchestrator.py",
    ]

    missing_files = []
    for filename in required_files:
        filepath = CHAINCREW_PATH / filename
        if not filepath.exists():
            missing_files.append(str(filepath))

    if missing_files:
        result.add_fail(
            "required_files_exist",
            f"{len(missing_files)}件の必須ファイルが見つかりません",
            {"missing": missing_files}
        )
    else:
        result.add_pass("required_files_exist")

    log_message(f"構造テスト完了: passed={len([t for t in result.passed if t.startswith(('agent_', 'flows_', 'required_'))])} failed={len([t for t in result.failed if t['test'].startswith(('agent_', 'flows_', 'required_'))])}", verbose)


def verify_imports(result: VerifyResult, verbose: bool = False):
    """インポートテスト"""
    log_message("=== インポートテスト開始 ===", verbose)

    # chaincrew/ 配下の全Pythonモジュールをインポート
    sys.path.insert(0, str(CHAINCREW_PATH.parent))

    python_files = list(CHAINCREW_PATH.glob("*.py"))

    for py_file in python_files:
        if py_file.name.startswith("_") and py_file.name != "__init__.py":
            continue

        module_name = py_file.stem
        full_module_name = f"chaincrew.{module_name}" if module_name != "__init__" else "chaincrew"

        try:
            # 既存のキャッシュをクリアして再インポート
            if full_module_name in sys.modules:
                del sys.modules[full_module_name]

            importlib.import_module(full_module_name)
            result.add_pass(f"import_{module_name}")
            log_message(f"  OK: {full_module_name}", verbose)

        except SyntaxError as e:
            result.add_fail(
                f"import_{module_name}",
                f"SyntaxError: {e}",
                {
                    "file": str(py_file),
                    "line": e.lineno,
                    "traceback": traceback.format_exc()
                }
            )
            log_message(f"  FAIL: {full_module_name} - SyntaxError", verbose)

            # 修正履歴をチェック
            history = check_fix_history(str(py_file))
            if history["needs_escalation"]:
                result.add_warning(f"ESCALATION_REQUIRED: {py_file.name} は {history['fix_count']} 回修正済み（閾値超過）")

        except ImportError as e:
            result.add_fail(
                f"import_{module_name}",
                f"ImportError: {e}",
                {
                    "file": str(py_file),
                    "traceback": traceback.format_exc()
                }
            )
            log_message(f"  FAIL: {full_module_name} - ImportError", verbose)

            # 修正履歴をチェック
            history = check_fix_history(str(py_file))
            if history["needs_escalation"]:
                result.add_warning(f"ESCALATION_REQUIRED: {py_file.name} は {history['fix_count']} 回修正済み（閾値超過）")

        except Exception as e:
            result.add_fail(
                f"import_{module_name}",
                f"予期せぬエラー: {e}",
                {
                    "file": str(py_file),
                    "traceback": traceback.format_exc()
                }
            )
            log_message(f"  FAIL: {full_module_name} - {type(e).__name__}", verbose)

    log_message(f"インポートテスト完了: {len(python_files)}件", verbose)


def verify_functionality(result: VerifyResult, verbose: bool = False):
    """軽量機能テスト"""
    log_message("=== 機能テスト開始 ===", verbose)

    sys.path.insert(0, str(CHAINCREW_PATH.parent))

    # 1. FlowRouter テスト
    try:
        from chaincrew.flow_router import FlowRouter

        router = FlowRouter()

        # select_flow テスト
        test_cases = [
            ("記事を書いてください", "content"),
            ("市場調査をしてください", "research"),
            ("品質チェックしてください", "qa"),
            ("ランダムなタスク", "content"),  # デフォルト
        ]

        flow_router_ok = True
        for task, expected in test_cases:
            actual = router.select_flow(task)
            if actual != expected:
                result.add_fail(
                    "flow_router_select",
                    f"FlowRouter.select_flow 失敗: task='{task}' expected='{expected}' actual='{actual}'",
                    {"task": task, "expected": expected, "actual": actual}
                )
                flow_router_ok = False
                break

        if flow_router_ok:
            result.add_pass("flow_router_select")
            log_message("  OK: FlowRouter.select_flow", verbose)

        # get_flow_info テスト
        flow_info = router.get_flow_info("content")
        if "agents" in flow_info and "description" in flow_info:
            result.add_pass("flow_router_get_info")
            log_message("  OK: FlowRouter.get_flow_info", verbose)
        else:
            result.add_fail(
                "flow_router_get_info",
                "FlowRouter.get_flow_info が必須フィールドを返さない",
                {"returned": flow_info}
            )

    except Exception as e:
        result.add_fail(
            "flow_router_select",
            f"FlowRouter テスト失敗: {e}",
            {"traceback": traceback.format_exc()}
        )
        log_message(f"  FAIL: FlowRouter - {e}", verbose)

    # 2. CompletionChecker テスト
    try:
        from chaincrew.completion import CompletionChecker
        from chaincrew.models import CompletionCondition

        checker = CompletionChecker(base_path=BASE_PATH)

        # 基本チェック: content_contains
        condition = CompletionCondition(
            description="テスト条件",
            check_type="content_contains",
            params={"target": "成功"}
        )

        check_result = checker.check("タスク成功しました", [condition])
        if check_result.all_passed:
            result.add_pass("completion_checker_basic")
            log_message("  OK: CompletionChecker.check (content_contains)", verbose)
        else:
            result.add_fail(
                "completion_checker_basic",
                "CompletionChecker.check 失敗: content_contains が通過すべきなのに失敗",
                {"output": "タスク成功しました", "condition": "成功"}
            )

        # no_table チェック
        condition_no_table = CompletionCondition(
            description="テーブルなし",
            check_type="no_table",
            params={}
        )

        # テーブルなしの場合
        check_result_no_table = checker.check("これは普通のテキストです", [condition_no_table])
        if check_result_no_table.all_passed:
            result.add_pass("completion_checker_no_table")
            log_message("  OK: CompletionChecker.check (no_table)", verbose)
        else:
            result.add_fail(
                "completion_checker_no_table",
                "CompletionChecker.check 失敗: テーブルなしテキストが不合格",
                {}
            )

        # テーブルありの場合
        check_result_with_table = checker.check("| col1 | col2 |", [condition_no_table])
        if not check_result_with_table.all_passed:
            result.add_pass("completion_checker_detect_table")
            log_message("  OK: CompletionChecker.check (detect table)", verbose)
        else:
            result.add_fail(
                "completion_checker_detect_table",
                "CompletionChecker.check 失敗: テーブルを検出できていない",
                {}
            )

    except Exception as e:
        result.add_fail(
            "completion_checker_basic",
            f"CompletionChecker テスト失敗: {e}",
            {"traceback": traceback.format_exc()}
        )
        log_message(f"  FAIL: CompletionChecker - {e}", verbose)

    log_message("機能テスト完了", verbose)


def save_result(result: VerifyResult):
    """検証結果を保存"""
    DATA_PATH.mkdir(parents=True, exist_ok=True)

    result_dict = result.to_dict()
    VERIFY_RESULT_PATH.write_text(
        json.dumps(result_dict, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )


def main():
    import argparse

    parser = argparse.ArgumentParser(description="ChainCrew検証スクリプト")
    parser.add_argument("--verbose", "-v", action="store_true", help="詳細出力")
    args = parser.parse_args()

    verbose = args.verbose
    result = VerifyResult()

    log_message("=" * 60, verbose)
    log_message("ChainCrew検証スクリプト開始", verbose)
    log_message("=" * 60, verbose)

    try:
        # 1. 構造テスト
        verify_structure(result, verbose)

        # 2. インポートテスト
        verify_imports(result, verbose)

        # 3. 機能テスト
        verify_functionality(result, verbose)

    except Exception as e:
        result.add_fail(
            "unexpected_error",
            f"検証中に予期せぬエラー: {e}",
            {"traceback": traceback.format_exc()}
        )

    # 結果を保存
    result.finalize()
    save_result(result)

    # 結果出力
    print("=" * 60)
    if result.success:
        print("VERIFY_SUCCESS")
        print(f"全 {len(result.passed)} 件のテストに合格しました")
    else:
        print("VERIFY_FAILED")
        print(f"合格: {len(result.passed)} 件")
        print(f"失敗: {len(result.failed)} 件")
        print()
        print("=== 失敗詳細 ===")
        print(json.dumps(result.failed, ensure_ascii=False, indent=2))

    if result.warnings:
        print()
        print("=== 警告 ===")
        for warning in result.warnings:
            print(f"  - {warning}")

    print("=" * 60)
    print(f"結果保存先: {VERIFY_RESULT_PATH}")

    log_message(f"検証完了: success={result.success} passed={len(result.passed)} failed={len(result.failed)}", verbose)

    sys.exit(0 if result.success else 1)


if __name__ == "__main__":
    main()
