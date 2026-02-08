#!/usr/bin/env python3
"""
Interactive E2E Result Validator

テスト実行後の状態を検証し、レポートを生成します。

Usage:
  python3 result_validator.py <test_id> [PASS|FAIL] [--notes "Optional notes"]
  python3 result_validator.py --verify <test_id>
  python3 result_validator.py --report
  python3 result_validator.py --summary
"""

import sys
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Tuple, Optional

# YAMLがない環境でも動作するようにフォールバック
try:
    import yaml
    YAML_AVAILABLE = True
except ImportError:
    YAML_AVAILABLE = False

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
CASES_DIR = Path(__file__).resolve().parent / "cases"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


def load_yaml(path: Path) -> Dict[str, Any]:
    """YAMLファイルを読み込み（簡易パーサーフォールバック付き）"""
    content = path.read_text(encoding='utf-8')
    if YAML_AVAILABLE:
        return yaml.safe_load(content)
    else:
        # 簡易パーサー（test_input_generator.pyと共有すべきだが、
        # 単体で動作させるため重複定義）
        from test_input_generator import parse_yaml_simple
        return parse_yaml_simple(content)


class ResultValidator:
    """テスト結果検証器"""

    def __init__(self):
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    def verify_test_case(self, test_id: str) -> Tuple[bool, List[str]]:
        """
        テストケースの期待結果を自動検証

        Returns:
            Tuple[passed: bool, messages: List[str]]
        """
        test_case = self._find_test_case(test_id)
        if not test_case:
            return False, [f"Test case not found: {test_id}"]

        expected = test_case.get("expected", {})
        messages = []
        all_passed = True

        # ファイル存在チェック
        for file_check in expected.get("files", []):
            file_path = file_check.get("path", "")
            path = PROJECT_ROOT / file_path
            should_exist = file_check.get("exists", True)

            if should_exist and not path.exists():
                all_passed = False
                messages.append(f"FAIL: {file_path} should exist but doesn't")
            elif not should_exist and path.exists():
                all_passed = False
                messages.append(f"FAIL: {file_path} should not exist but does")
            else:
                status = "exists" if should_exist else "does not exist"
                messages.append(f"PASS: {file_path} {status}")

            # JSON内容チェック
            if path.exists() and file_check.get("json_contains"):
                try:
                    content = json.loads(path.read_text(encoding='utf-8'))
                    for key, expected_value in file_check["json_contains"].items():
                        actual_value = content.get(key)
                        if actual_value != expected_value:
                            all_passed = False
                            messages.append(
                                f"FAIL: {file_path}[{key}] = {actual_value}, expected {expected_value}"
                            )
                        else:
                            messages.append(f"PASS: {file_path}[{key}] = {expected_value}")
                except json.JSONDecodeError as e:
                    all_passed = False
                    messages.append(f"FAIL: Could not parse JSON {file_path}: {e}")
                except Exception as e:
                    all_passed = False
                    messages.append(f"FAIL: Error reading {file_path}: {e}")

            # テキスト内容チェック
            if path.exists() and file_check.get("content_contains"):
                try:
                    content = path.read_text(encoding='utf-8')
                    for expected_text in file_check["content_contains"]:
                        if expected_text in content:
                            messages.append(f"PASS: {file_path} contains '{expected_text[:30]}...'")
                        else:
                            all_passed = False
                            messages.append(f"FAIL: {file_path} missing '{expected_text[:30]}...'")
                except Exception as e:
                    all_passed = False
                    messages.append(f"FAIL: Could not read {file_path}: {e}")

        return all_passed, messages

    def record_result(
        self,
        test_id: str,
        passed: bool,
        notes: str = "",
        auto_verification: List[str] = None
    ) -> Path:
        """テスト結果を記録"""
        result = {
            "test_id": test_id,
            "timestamp": datetime.now().isoformat(),
            "result": "PASS" if passed else "FAIL",
            "notes": notes,
            "auto_verification": auto_verification or [],
            "environment": {
                "cwd": str(PROJECT_ROOT),
                "user": "interactive_test"
            }
        }

        # 結果ファイル保存
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        result_file = RESULTS_DIR / f"{test_id}_{timestamp}.json"
        result_file.write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )

        return result_file

    def get_latest_results(self) -> Dict[str, Dict[str, Any]]:
        """テストID別に最新結果を取得"""
        results = []
        for result_file in RESULTS_DIR.glob("*.json"):
            try:
                results.append(json.loads(result_file.read_text(encoding='utf-8')))
            except Exception:
                pass

        # テストID別に最新結果を取得
        latest_by_id = {}
        for r in results:
            test_id = r.get("test_id", "unknown")
            if test_id not in latest_by_id:
                latest_by_id[test_id] = r
            elif r.get("timestamp", "") > latest_by_id[test_id].get("timestamp", ""):
                latest_by_id[test_id] = r

        return latest_by_id

    def generate_report(self) -> str:
        """全テスト結果のレポートを生成"""
        latest_by_id = self.get_latest_results()

        # 全テストケースを取得
        all_cases = self._get_all_test_cases()
        all_test_ids = {tc["id"] for tc in all_cases}

        # 実行済みと未実行を分類
        executed_ids = set(latest_by_id.keys())
        not_executed_ids = all_test_ids - executed_ids

        pass_count = sum(1 for r in latest_by_id.values() if r.get('result') == 'PASS')
        fail_count = sum(1 for r in latest_by_id.values() if r.get('result') == 'FAIL')

        # レポート生成
        report = f"""# Interactive E2E Test Report

**Generated**: {datetime.now().isoformat()}
**Total Test Cases**: {len(all_test_ids)}
**Executed**: {len(executed_ids)}

## Summary

| Result | Count |
|--------|-------|
| PASS   | {pass_count} |
| FAIL   | {fail_count} |
| Not Executed | {len(not_executed_ids)} |

## Results by Test Case

"""
        # PASSした結果
        if pass_count > 0:
            report += "### PASS\n\n"
            for test_id, result in sorted(latest_by_id.items()):
                if result.get("result") == "PASS":
                    timestamp = result.get("timestamp", "unknown")
                    report += f"- **{test_id}** ({timestamp[:10]})\n"
            report += "\n"

        # FAILした結果
        if fail_count > 0:
            report += "### FAIL\n\n"
            for test_id, result in sorted(latest_by_id.items()):
                if result.get("result") == "FAIL":
                    timestamp = result.get("timestamp", "unknown")
                    notes = result.get("notes", "")
                    report += f"- **{test_id}** ({timestamp[:10]})\n"
                    if notes:
                        report += f"  - Notes: {notes}\n"
            report += "\n"

        # 未実行
        if not_executed_ids:
            report += "### Not Executed\n\n"
            for test_id in sorted(not_executed_ids):
                report += f"- {test_id}\n"
            report += "\n"

        # レポートファイル保存
        report_file = RESULTS_DIR / f"report_{datetime.now().strftime('%Y%m%d')}.md"
        report_file.write_text(report, encoding='utf-8')

        return report

    def print_summary(self):
        """サマリーを標準出力に表示"""
        latest_by_id = self.get_latest_results()
        all_cases = self._get_all_test_cases()
        all_test_ids = {tc["id"] for tc in all_cases}

        pass_count = sum(1 for r in latest_by_id.values() if r.get('result') == 'PASS')
        fail_count = sum(1 for r in latest_by_id.values() if r.get('result') == 'FAIL')
        not_executed = len(all_test_ids) - len(latest_by_id)

        print("=" * 50)
        print("Interactive E2E Test Summary")
        print("=" * 50)
        print(f"Total:        {len(all_test_ids)}")
        print(f"Executed:     {len(latest_by_id)}")
        print(f"  PASS:       {pass_count}")
        print(f"  FAIL:       {fail_count}")
        print(f"Not Executed: {not_executed}")
        print("=" * 50)

        if fail_count > 0:
            print("\nFailed tests:")
            for test_id, result in sorted(latest_by_id.items()):
                if result.get("result") == "FAIL":
                    print(f"  - {test_id}")

    def _find_test_case(self, test_id: str) -> Optional[Dict[str, Any]]:
        """テストケースを検索"""
        for case_file in CASES_DIR.glob("*.yaml"):
            try:
                suite = load_yaml(case_file)
                for tc in suite.get("test_cases", []):
                    if tc.get("id") == test_id:
                        return tc
            except Exception:
                pass
        return None

    def _get_all_test_cases(self) -> List[Dict[str, str]]:
        """全テストケースを取得"""
        cases = []
        for case_file in CASES_DIR.glob("*.yaml"):
            try:
                suite = load_yaml(case_file)
                for tc in suite.get("test_cases", []):
                    cases.append({
                        "id": tc.get("id", "unknown"),
                        "name": tc.get("name", ""),
                    })
            except Exception:
                pass
        return cases


def main():
    validator = ResultValidator()

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python3 result_validator.py <test_id> [PASS|FAIL] [--notes 'notes']")
        print("  python3 result_validator.py --verify <test_id>")
        print("  python3 result_validator.py --report")
        print("  python3 result_validator.py --summary")
        sys.exit(1)

    if sys.argv[1] == "--verify":
        if len(sys.argv) < 3:
            print("Missing test_id")
            sys.exit(1)
        test_id = sys.argv[2]

        print(f"Verifying test case: {test_id}")
        print("-" * 40)

        passed, messages = validator.verify_test_case(test_id)
        for msg in messages:
            print(msg)

        print("-" * 40)
        print(f"Overall: {'PASS' if passed else 'FAIL'}")

        # 結果を自動記録
        result_file = validator.record_result(test_id, passed, auto_verification=messages)
        print(f"\nResult saved: {result_file}")

        sys.exit(0 if passed else 1)

    elif sys.argv[1] == "--report":
        report = validator.generate_report()
        print(report)

    elif sys.argv[1] == "--summary":
        validator.print_summary()

    else:
        test_id = sys.argv[1]
        result_str = sys.argv[2].upper() if len(sys.argv) > 2 else "FAIL"

        if result_str not in ("PASS", "FAIL"):
            print(f"Invalid result: {result_str}. Use PASS or FAIL.")
            sys.exit(1)

        notes = ""
        if "--notes" in sys.argv:
            notes_idx = sys.argv.index("--notes")
            if notes_idx + 1 < len(sys.argv):
                notes = sys.argv[notes_idx + 1]

        passed = result_str == "PASS"
        result_file = validator.record_result(test_id, passed, notes=notes)
        print(f"Result recorded: {result_file}")
        print(f"  Test: {test_id}")
        print(f"  Result: {result_str}")
        if notes:
            print(f"  Notes: {notes}")


if __name__ == "__main__":
    main()
