#!/usr/bin/env python3
"""
ChainCrew監査スクリプト

ChainCrewコードベースの品質監査を実行する。

使用方法:
    # 全チェック実行
    python3 scripts/chaincrew_audit.py

    # カテゴリ指定
    python3 scripts/chaincrew_audit.py --category static
    python3 scripts/chaincrew_audit.py --category reference

    # 特定ファイル/ディレクトリのみ
    python3 scripts/chaincrew_audit.py --target scripts/chaincrew/

    # JSON出力（CI向け）
    python3 scripts/chaincrew_audit.py --json --quiet

    # HTMLレポート生成
    python3 scripts/chaincrew_audit.py --html --output data/audit/

    # 重要度フィルタ
    python3 scripts/chaincrew_audit.py --severity-threshold high

終了コード:
    0: 問題なし（警告のみの場合も含む）
    1: medium以上の問題あり
    2: critical/highの問題あり
"""

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

# プロジェクトルートをパスに追加
_SCRIPT_PARENT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_SCRIPT_PARENT / "src"))
sys.path.insert(0, str(_SCRIPT_PARENT / "scripts"))
from chaincrew.paths import get_project_root

PROJECT_ROOT = get_project_root()

from audit.models import AuditIssue, AuditSummary, AuditReport
from audit.static_analyzer import StaticAnalyzer
from audit.reference_checker import ReferenceChecker


class ChainCrewAuditor:
    """ChainCrew監査を実行するメインクラス"""

    def __init__(self, target: Optional[str] = None, project_root: Optional[Path] = None):
        """
        初期化

        Args:
            target: 監査対象のパス（省略時はプロジェクト全体）
            project_root: プロジェクトルート
        """
        self.project_root = project_root or PROJECT_ROOT
        self.target = self._resolve_target(target)

    def _resolve_target(self, target: Optional[str]) -> Path:
        """対象パスを解決"""
        if target is None:
            return self.project_root / "scripts"

        target_path = Path(target)
        if target_path.is_absolute():
            return target_path
        else:
            return self.project_root / target

    def run(
        self,
        category: str = "all",
        severity_threshold: str = "low"
    ) -> AuditReport:
        """
        監査を実行

        Args:
            category: 実行するカテゴリ（static, reference, all）
            severity_threshold: この重要度以上の課題のみ報告

        Returns:
            AuditReport: 監査レポート
        """
        start_time = time.time()

        report = AuditReport.create_empty(target_path=str(self.target))
        all_issues: List[AuditIssue] = []
        passed_checks: List[str] = []
        skipped_checks: List[str] = []

        # 静的解析
        if category in ("static", "all"):
            analyzer = StaticAnalyzer(
                target_paths=[self.target],
                project_root=self.project_root
            )
            all_issues.extend(analyzer.run_all())
            passed_checks.extend(analyzer.get_passed_checks())
            skipped_checks.extend(analyzer.get_skipped_checks())

        # 参照整合性チェック
        if category in ("reference", "all"):
            checker = ReferenceChecker(project_root=self.project_root)
            all_issues.extend(checker.run_all())
            passed_checks.extend(checker.get_passed_checks())
            skipped_checks.extend(checker.get_skipped_checks())

        # 重要度でフィルタ
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        threshold_level = severity_order.get(severity_threshold, 3)

        filtered_issues = [
            issue for issue in all_issues
            if severity_order.get(issue.severity, 3) <= threshold_level
        ]

        # レポート構築
        report.issues = filtered_issues
        report.summary = AuditSummary.from_issues(filtered_issues)
        report.passed_checks = list(set(passed_checks))
        report.skipped_checks = list(set(skipped_checks))
        report.execution_time_sec = time.time() - start_time
        report.timestamp = datetime.now().isoformat()

        return report


def print_summary(report: AuditReport, use_color: bool = True):
    """
    レポートのサマリーを標準出力に表示

    Args:
        report: 監査レポート
        use_color: カラー出力を使用するか
    """
    # ANSI カラーコード
    if use_color:
        RED = "\033[91m"
        YELLOW = "\033[93m"
        GREEN = "\033[92m"
        CYAN = "\033[96m"
        RESET = "\033[0m"
        BOLD = "\033[1m"
    else:
        RED = YELLOW = GREEN = CYAN = RESET = BOLD = ""

    print()
    print(f"{BOLD}{'=' * 60}{RESET}")
    print(f"{BOLD}ChainCrew Audit Report{RESET}")
    print(f"{'=' * 60}")
    print()

    # サマリー
    print(f"{BOLD}Summary:{RESET}")
    print(f"  Target: {report.target_path}")
    print(f"  Duration: {report.execution_time_sec:.2f}s")
    print()

    # 課題カウント
    s = report.summary
    print(f"  Total Issues: {s.total_issues}")
    if s.critical > 0:
        print(f"    {RED}Critical: {s.critical}{RESET}")
    else:
        print(f"    Critical: {s.critical}")

    if s.high > 0:
        print(f"    {YELLOW}High: {s.high}{RESET}")
    else:
        print(f"    High: {s.high}")

    print(f"    Medium: {s.medium}")
    print(f"    Low: {s.low}")
    print()

    # パスしたチェック
    if report.passed_checks:
        print(f"{BOLD}Passed Checks ({len(report.passed_checks)}):{RESET}")
        for check in sorted(report.passed_checks):
            print(f"  {GREEN}[PASS]{RESET} {check}")
        print()

    # スキップしたチェック
    if report.skipped_checks:
        print(f"{BOLD}Skipped Checks ({len(report.skipped_checks)}):{RESET}")
        for check in report.skipped_checks:
            print(f"  {CYAN}[SKIP]{RESET} {check}")
        print()

    # 課題詳細
    if report.issues:
        print(f"{BOLD}Issues ({len(report.issues)}):{RESET}")
        print()

        # 重要度でソート
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        sorted_issues = sorted(
            report.issues,
            key=lambda x: (severity_order.get(x.severity, 3), x.file)
        )

        for issue in sorted_issues:
            # 重要度に応じたカラー
            if issue.severity == "critical":
                color = RED
            elif issue.severity == "high":
                color = YELLOW
            else:
                color = RESET

            severity_label = f"[{issue.severity.upper()}]"
            line_info = f":{issue.line}" if issue.line else ""

            print(f"  {color}{severity_label}{RESET} {issue.id}")
            print(f"    File: {issue.file}{line_info}")
            print(f"    Message: {issue.message}")
            if issue.fix_hint:
                print(f"    Hint: {issue.fix_hint}")
            print()

    # 結果ステータス
    print(f"{'=' * 60}")
    if s.critical > 0 or s.high > 0:
        print(f"{RED}{BOLD}AUDIT FAILED{RESET} - Critical/High issues found")
    elif s.medium > 0:
        print(f"{YELLOW}{BOLD}AUDIT WARNING{RESET} - Medium issues found")
    elif s.total_issues > 0:
        print(f"{CYAN}{BOLD}AUDIT PASSED{RESET} - Only low severity issues")
    else:
        print(f"{GREEN}{BOLD}AUDIT PASSED{RESET} - No issues found")
    print(f"{'=' * 60}")


def get_exit_code(report: AuditReport) -> int:
    """
    終了コードを決定

    Args:
        report: 監査レポート

    Returns:
        0: 問題なし
        1: medium以上の問題あり
        2: critical/highの問題あり
    """
    if report.summary.critical > 0 or report.summary.high > 0:
        return 2
    elif report.summary.medium > 0:
        return 1
    else:
        return 0


def main():
    parser = argparse.ArgumentParser(
        description="ChainCrew監査スクリプト",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
例:
  python3 scripts/chaincrew_audit.py                    # 全チェック
  python3 scripts/chaincrew_audit.py --category static  # 静的解析のみ
  python3 scripts/chaincrew_audit.py --json --quiet     # CI向けJSON出力
  python3 scripts/chaincrew_audit.py --html             # HTMLレポート生成
"""
    )

    parser.add_argument(
        "--category", "-c",
        choices=["static", "reference", "all"],
        default="all",
        help="実行するチェックカテゴリ（デフォルト: all）"
    )

    parser.add_argument(
        "--target", "-t",
        type=str,
        default=None,
        help="監査対象のファイル/ディレクトリ（デフォルト: scripts/）"
    )

    parser.add_argument(
        "--json", "-j",
        action="store_true",
        help="JSON形式で出力"
    )

    parser.add_argument(
        "--html",
        action="store_true",
        help="HTMLレポートを生成"
    )

    parser.add_argument(
        "--output", "-o",
        type=str,
        default="data/audit",
        help="出力先ディレクトリ（デフォルト: data/audit）"
    )

    parser.add_argument(
        "--quiet", "-q",
        action="store_true",
        help="サマリー出力を抑制（--json, --htmlと併用）"
    )

    parser.add_argument(
        "--severity-threshold", "-s",
        choices=["critical", "high", "medium", "low"],
        default="low",
        help="報告する最低重要度（デフォルト: low）"
    )

    parser.add_argument(
        "--format", "-f",
        choices=["text", "json", "html"],
        default="text",
        help="出力形式（デフォルト: text）"
    )

    parser.add_argument(
        "--no-color",
        action="store_true",
        help="カラー出力を無効化"
    )

    args = parser.parse_args()

    # 監査実行
    auditor = ChainCrewAuditor(target=args.target)
    report = auditor.run(
        category=args.category,
        severity_threshold=args.severity_threshold
    )

    # 出力
    output_dir = Path(args.output)
    if not output_dir.is_absolute():
        output_dir = PROJECT_ROOT / args.output

    # JSON出力
    if args.json or args.format == "json":
        print(report.to_json())
        if not args.quiet:
            # ファイルにも保存
            output_dir.mkdir(parents=True, exist_ok=True)
            json_path = report.save_json(str(output_dir))
            print(f"\nJSON saved to: {json_path}", file=sys.stderr)

    # HTML出力
    elif args.html or args.format == "html":
        output_dir.mkdir(parents=True, exist_ok=True)
        html_path = report.save_html(str(output_dir))
        if not args.quiet:
            print(f"HTML report saved to: {html_path}")

    # テキスト出力
    else:
        if not args.quiet:
            use_color = not args.no_color and sys.stdout.isatty()
            print_summary(report, use_color=use_color)

    # 終了コード
    sys.exit(get_exit_code(report))


if __name__ == "__main__":
    main()
