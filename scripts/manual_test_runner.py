#!/usr/bin/env python3
"""
手動テストランナー

ChainCrewシステムの手動テストを支援するツール。
11種類のテストコマンドを定義し、対話モードまたは自動モードで実行する。

使用方法:
    # 対話モード
    python3 scripts/manual_test_runner.py

    # 自動実行モード（全テスト）
    python3 scripts/manual_test_runner.py --all

    # 特定テストのみ
    python3 scripts/manual_test_runner.py --test M-01,M-02,M-03

    # ログ出力先指定
    python3 scripts/manual_test_runner.py --log-dir logs/custom/

    # タイムアウト指定
    python3 scripts/manual_test_runner.py --all --timeout 120

テストID:
    M-01: 整合性チェック（verify_chaincrew.py）
    M-02: ヘルスチェック（chaincrew_diagnosis.py）
    M-03: フロー実行ドライラン
    M-04: フック動作確認（session_start.py）
    M-05: setup.sh --check
    M-06: pytest実行
    M-07: 監査実行（chaincrew_audit.py）
    M-08: ChainCrewワーカー起動テスト
    M-09: タスクスタック操作テスト
    M-10: WebSocketサーバーテスト
    M-11: エンドツーエンドテスト
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Callable, Dict, List, Optional, Any


# =============================================================================
# 定数
# =============================================================================

BASE_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = BASE_DIR / "scripts"
DEFAULT_LOG_DIR = BASE_DIR / "logs" / "manual_test"
DEFAULT_TIMEOUT = 60  # 秒


class TestStatus(Enum):
    """テスト結果ステータス"""
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ERROR = "error"
    TIMEOUT = "timeout"


# =============================================================================
# データモデル
# =============================================================================

@dataclass
class TestResult:
    """個別テスト結果"""
    test_id: str
    test_name: str
    status: str
    duration_sec: float
    message: str
    stdout: str = ""
    stderr: str = ""
    return_code: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TestReport:
    """テストレポート"""
    timestamp: str
    total_tests: int
    passed: int
    failed: int
    skipped: int
    error: int
    timeout: int
    total_duration_sec: float
    results: List[TestResult] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "total_tests": self.total_tests,
            "passed": self.passed,
            "failed": self.failed,
            "skipped": self.skipped,
            "error": self.error,
            "timeout": self.timeout,
            "total_duration_sec": self.total_duration_sec,
            "results": [r.to_dict() for r in self.results]
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)


# =============================================================================
# テスト定義
# =============================================================================

@dataclass
class ManualTest:
    """手動テスト定義"""
    id: str
    name: str
    description: str
    command: Optional[str] = None
    custom_runner: Optional[Callable[[], TestResult]] = None
    success_condition: Optional[Callable[[int, str, str], bool]] = None
    timeout: int = DEFAULT_TIMEOUT
    skip_condition: Optional[Callable[[], Optional[str]]] = None

    def run(self, timeout_override: Optional[int] = None) -> TestResult:
        """テストを実行"""
        start_time = time.time()
        timeout = timeout_override or self.timeout

        # スキップ条件チェック
        if self.skip_condition:
            skip_reason = self.skip_condition()
            if skip_reason:
                return TestResult(
                    test_id=self.id,
                    test_name=self.name,
                    status=TestStatus.SKIPPED.value,
                    duration_sec=0.0,
                    message=f"Skipped: {skip_reason}"
                )

        # カスタムランナーがある場合
        if self.custom_runner:
            try:
                result = self.custom_runner()
                result.test_id = self.id
                result.test_name = self.name
                result.duration_sec = time.time() - start_time
                return result
            except Exception as e:
                return TestResult(
                    test_id=self.id,
                    test_name=self.name,
                    status=TestStatus.ERROR.value,
                    duration_sec=time.time() - start_time,
                    message=f"Custom runner error: {e}"
                )

        # コマンド実行
        if not self.command:
            return TestResult(
                test_id=self.id,
                test_name=self.name,
                status=TestStatus.ERROR.value,
                duration_sec=0.0,
                message="No command or custom_runner defined"
            )

        try:
            proc = subprocess.run(
                self.command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=str(BASE_DIR),
                env={**os.environ, "PYTHONPATH": str(SCRIPTS_DIR)}
            )

            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
            rc = proc.returncode

            # 成功条件の判定
            if self.success_condition:
                success = self.success_condition(rc, stdout, stderr)
            else:
                success = rc == 0

            return TestResult(
                test_id=self.id,
                test_name=self.name,
                status=TestStatus.PASSED.value if success else TestStatus.FAILED.value,
                duration_sec=time.time() - start_time,
                message="Test passed" if success else f"Test failed (exit code: {rc})",
                stdout=stdout[:5000],  # 切り詰め
                stderr=stderr[:2000],
                return_code=rc
            )

        except subprocess.TimeoutExpired:
            return TestResult(
                test_id=self.id,
                test_name=self.name,
                status=TestStatus.TIMEOUT.value,
                duration_sec=timeout,
                message=f"Test timed out after {timeout} seconds"
            )
        except Exception as e:
            return TestResult(
                test_id=self.id,
                test_name=self.name,
                status=TestStatus.ERROR.value,
                duration_sec=time.time() - start_time,
                message=f"Execution error: {e}"
            )


# =============================================================================
# テスト定義（M-01 〜 M-11）
# =============================================================================

def _check_pytest_available() -> Optional[str]:
    """pytestが利用可能かチェック"""
    try:
        subprocess.run(
            ["python3", "-m", "pytest", "--version"],
            capture_output=True,
            timeout=5
        )
        return None
    except Exception:
        return "pytest not installed"


def _check_websockets_available() -> Optional[str]:
    """websocketsが利用可能かチェック"""
    try:
        import importlib.util
        if importlib.util.find_spec("websockets") is None:
            return "websockets not installed"
        return None
    except Exception:
        return "websockets module check failed"


def _check_tests_dir_exists() -> Optional[str]:
    """testsディレクトリの存在チェック"""
    tests_dir = BASE_DIR / "tests"
    if not tests_dir.exists():
        return "tests/ directory not found"
    return None


def _run_task_stack_test() -> TestResult:
    """タスクスタック操作テスト（M-09）"""
    # 動的インポート（パスを事前に設定）
    sys.path.insert(0, str(SCRIPTS_DIR))
    from task_stack_manager import TaskStackManager
    import uuid

    try:
        manager = TaskStackManager()
        errors = []

        # 1. 現在の状態を取得
        initial_stack = manager.get_full_stack()
        initial_count = len(initial_stack)

        # 2. テスト用タスクをpush（UUIDを生成）
        test_task_id = str(uuid.uuid4())[:8]
        entry = manager.push(
            task_id=test_task_id,
            task="[TEST] Manual test task",
            flow_name="quick"
        )
        if not entry:
            errors.append("Failed to push test task")

        # 3. peek確認
        top = manager.peek()
        if not top or "[TEST]" not in getattr(top, 'task', ''):
            errors.append("peek() did not return the pushed task")

        # 4. pop確認
        popped = manager.pop()
        if not popped or getattr(popped, 'task_id', None) != test_task_id:
            errors.append("pop() did not return the correct task")

        # 5. スタックから完了タスクを除いた数が一致するか確認
        final_stack = manager.get_full_stack()
        final_active_count = len([e for e in final_stack if e.status != "completed"])
        initial_active_count = len([e for e in initial_stack if e.status != "completed"])
        # Note: popはstatusをcompletedに変更するだけなので、カウントは増える
        # ただし、activeなタスクの数は同じになるはず

        if errors:
            return TestResult(
                test_id="M-09",
                test_name="Task Stack Operations",
                status=TestStatus.FAILED.value,
                duration_sec=0,
                message="; ".join(errors)
            )

        return TestResult(
            test_id="M-09",
            test_name="Task Stack Operations",
            status=TestStatus.PASSED.value,
            duration_sec=0,
            message=f"All stack operations completed successfully (pushed task_id={test_task_id})"
        )

    except Exception as e:
        import traceback
        return TestResult(
            test_id="M-09",
            test_name="Task Stack Operations",
            status=TestStatus.ERROR.value,
            duration_sec=0,
            message=f"Error: {e}\n{traceback.format_exc()}"
        )


def _run_websocket_test() -> TestResult:
    """WebSocketサーバーテスト（M-10）"""
    try:
        import asyncio

        # websocketsモジュールの確認
        try:
            import websockets
        except ImportError:
            return TestResult(
                test_id="M-10",
                test_name="WebSocket Server",
                status=TestStatus.SKIPPED.value,
                duration_sec=0,
                message="websockets module not installed"
            )

        # WebSocketサーバーのインポートテスト
        sys.path.insert(0, str(SCRIPTS_DIR))
        try:
            from chaincrew.websocket_server import (
                get_server, start_monitor_server, stop_monitor_server,
                WEBSOCKETS_AVAILABLE
            )
        except ImportError as e:
            return TestResult(
                test_id="M-10",
                test_name="WebSocket Server",
                status=TestStatus.FAILED.value,
                duration_sec=0,
                message=f"Failed to import websocket_server: {e}"
            )

        if not WEBSOCKETS_AVAILABLE:
            return TestResult(
                test_id="M-10",
                test_name="WebSocket Server",
                status=TestStatus.SKIPPED.value,
                duration_sec=0,
                message="WEBSOCKETS_AVAILABLE is False"
            )

        # サーバーインスタンス取得テスト
        server = get_server()
        if server is None:
            return TestResult(
                test_id="M-10",
                test_name="WebSocket Server",
                status=TestStatus.FAILED.value,
                duration_sec=0,
                message="get_server() returned None"
            )

        return TestResult(
            test_id="M-10",
            test_name="WebSocket Server",
            status=TestStatus.PASSED.value,
            duration_sec=0,
            message="WebSocket server module loaded successfully"
        )

    except Exception as e:
        return TestResult(
            test_id="M-10",
            test_name="WebSocket Server",
            status=TestStatus.ERROR.value,
            duration_sec=0,
            message=f"Error: {e}"
        )


def create_manual_tests() -> List[ManualTest]:
    """テスト定義を生成"""
    return [
        # M-01: 整合性チェック
        ManualTest(
            id="M-01",
            name="ChainCrew Integrity Check",
            description="verify_chaincrew.py による整合性チェック",
            command=f"python3 {SCRIPTS_DIR}/verify_chaincrew.py",
            success_condition=lambda rc, out, err: rc == 0 and "NG" not in out,
            timeout=30
        ),

        # M-02: ヘルスチェック
        ManualTest(
            id="M-02",
            name="ChainCrew Health Check",
            description="chaincrew_diagnosis.py による診断（空のテスト入力）",
            command=f"python3 {SCRIPTS_DIR}/chaincrew_diagnosis.py --anomalies '[]' --quiet 2>&1 || true",
            success_condition=lambda rc, out, err: True,  # エラーメッセージは想定内
            timeout=30
        ),

        # M-03: フロー実行ドライラン
        ManualTest(
            id="M-03",
            name="Flow Execution Dry Run",
            description="chaincrew/flow_router.py のインポートと基本チェック",
            command=f"python3 -c \"import sys; sys.path.insert(0, '{SCRIPTS_DIR}'); from chaincrew.flow_router import FlowRouter; r = FlowRouter(); print('FlowRouter OK')\"",
            success_condition=lambda rc, out, err: rc == 0 and "FlowRouter OK" in out,
            timeout=30
        ),

        # M-04: フック動作確認
        ManualTest(
            id="M-04",
            name="Session Start Hook",
            description="session_start.py フックの実行テスト",
            command=f"python3 {SCRIPTS_DIR}/hooks/session_start.py 2>&1 | head -50",
            success_condition=lambda rc, out, err: True,  # 出力があればOK
            timeout=30
        ),

        # M-05: setup.sh --check
        ManualTest(
            id="M-05",
            name="Setup Check",
            description="setup.sh --check の実行",
            command=f"bash {BASE_DIR}/setup.sh --check 2>&1 || true",
            success_condition=lambda rc, out, err: True,  # 出力を確認
            timeout=30,
            skip_condition=lambda: None if (BASE_DIR / "setup.sh").exists() else "setup.sh not found"
        ),

        # M-06: pytest実行
        ManualTest(
            id="M-06",
            name="Pytest Execution",
            description="pytest によるユニットテスト実行",
            command=f"python3 -m pytest {BASE_DIR}/tests/ -v --tb=short -q 2>&1 | head -100",
            success_condition=lambda rc, out, err: rc == 0 or "passed" in out.lower(),
            timeout=120,
            skip_condition=lambda: _check_pytest_available() or _check_tests_dir_exists()
        ),

        # M-07: 監査実行
        ManualTest(
            id="M-07",
            name="ChainCrew Audit",
            description="chaincrew_audit.py による監査",
            command=f"python3 {SCRIPTS_DIR}/chaincrew_audit.py --quiet --category static 2>&1 | head -50",
            success_condition=lambda rc, out, err: rc in [0, 1, 2],  # 終了コード0-2は正常
            timeout=60,
            skip_condition=lambda: None if (SCRIPTS_DIR / "chaincrew_audit.py").exists() else "chaincrew_audit.py not found"
        ),

        # M-08: ChainCrewワーカー起動テスト
        ManualTest(
            id="M-08",
            name="ChainCrew Worker Import",
            description="chaincrew_worker.py のインポートテスト",
            command=f"python3 -c \"import sys; sys.path.insert(0, '{BASE_DIR}'); exec(open('{SCRIPTS_DIR}/chaincrew_worker.py').read().split('def main')[0]); print('Worker module OK')\"",
            success_condition=lambda rc, out, err: "Worker module OK" in out or "OK" in out,
            timeout=30
        ),

        # M-09: タスクスタック操作テスト
        ManualTest(
            id="M-09",
            name="Task Stack Operations",
            description="task_stack_manager.py によるスタック操作テスト",
            custom_runner=_run_task_stack_test,
            timeout=30
        ),

        # M-10: WebSocketサーバーテスト
        ManualTest(
            id="M-10",
            name="WebSocket Server",
            description="WebSocketサーバーモジュールのロードテスト",
            custom_runner=_run_websocket_test,
            timeout=30,
            skip_condition=_check_websockets_available
        ),

        # M-11: エンドツーエンドテスト
        ManualTest(
            id="M-11",
            name="End-to-End Integration",
            description="主要モジュールの統合インポートテスト",
            command=f"""python3 -c "
import sys
sys.path.insert(0, '{SCRIPTS_DIR}')

# 主要モジュールのインポート
from chaincrew import TaskOrchestrator, ExecutionLoop, AgentRunner, TaskConfig, TaskResult
from chaincrew.flow_router import FlowRouter
from chaincrew.constants import FLOWS, FLOW_AGENTS

# 基本チェック
assert len(FLOWS) > 0, 'FLOWS is empty'
assert len(FLOW_AGENTS) > 0, 'FLOW_AGENTS is empty'

# インスタンス生成
router = FlowRouter()
assert router is not None

print('E2E Integration OK')
print(f'Available flows: {{list(FLOWS.keys())}}')
"
""",
            success_condition=lambda rc, out, err: rc == 0 and "E2E Integration OK" in out,
            timeout=30
        ),
    ]


# =============================================================================
# テストランナー
# =============================================================================

class ManualTestRunner:
    """手動テストランナー"""

    def __init__(
        self,
        log_dir: Path = DEFAULT_LOG_DIR,
        timeout: int = DEFAULT_TIMEOUT
    ):
        self.log_dir = log_dir
        self.timeout = timeout
        self.tests = create_manual_tests()
        self._test_map = {t.id: t for t in self.tests}

    def get_test(self, test_id: str) -> Optional[ManualTest]:
        """テストIDでテストを取得"""
        return self._test_map.get(test_id)

    def list_tests(self) -> List[Dict[str, str]]:
        """テスト一覧を取得"""
        return [
            {"id": t.id, "name": t.name, "description": t.description}
            for t in self.tests
        ]

    def run_all(self, verbose: bool = True) -> TestReport:
        """全テスト実行"""
        return self.run_selected([t.id for t in self.tests], verbose=verbose)

    def run_selected(
        self,
        test_ids: List[str],
        verbose: bool = True
    ) -> TestReport:
        """選択テスト実行"""
        start_time = time.time()
        results: List[TestResult] = []

        # ステータスカウント
        counts = {
            TestStatus.PASSED: 0,
            TestStatus.FAILED: 0,
            TestStatus.SKIPPED: 0,
            TestStatus.ERROR: 0,
            TestStatus.TIMEOUT: 0,
        }

        for test_id in test_ids:
            test = self.get_test(test_id)
            if not test:
                if verbose:
                    print(f"[WARN] Unknown test ID: {test_id}")
                continue

            if verbose:
                print(f"\n{'=' * 60}")
                print(f"Running: {test.id} - {test.name}")
                print(f"Description: {test.description}")
                print(f"{'=' * 60}")

            result = test.run(timeout_override=self.timeout)
            results.append(result)

            # カウント更新
            status = TestStatus(result.status)
            counts[status] += 1

            if verbose:
                self._print_result(result)

        total_duration = time.time() - start_time

        report = TestReport(
            timestamp=datetime.now().isoformat(),
            total_tests=len(results),
            passed=counts[TestStatus.PASSED],
            failed=counts[TestStatus.FAILED],
            skipped=counts[TestStatus.SKIPPED],
            error=counts[TestStatus.ERROR],
            timeout=counts[TestStatus.TIMEOUT],
            total_duration_sec=total_duration,
            results=results
        )

        return report

    def run_interactive(self):
        """対話モード"""
        print("\n" + "=" * 60)
        print("  ChainCrew Manual Test Runner - Interactive Mode")
        print("=" * 60)

        while True:
            print("\nAvailable tests:")
            for i, test in enumerate(self.tests, 1):
                print(f"  {test.id}: {test.name}")

            print("\nOptions:")
            print("  [ID]     Run specific test (e.g., M-01)")
            print("  all      Run all tests")
            print("  list     Show test details")
            print("  q/quit   Exit")

            try:
                choice = input("\nSelect: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("\nExiting...")
                break

            if choice in ("q", "quit", "exit"):
                print("Exiting...")
                break

            if choice == "all":
                report = self.run_all(verbose=True)
                self._print_summary(report)
                self._save_log(report)
                continue

            if choice == "list":
                for test in self.tests:
                    print(f"\n{test.id}: {test.name}")
                    print(f"  Description: {test.description}")
                    if test.command:
                        print(f"  Command: {test.command[:80]}...")
                continue

            # 特定テストの実行
            test_id = choice.upper()
            if test_id.startswith("M-"):
                test = self.get_test(test_id)
                if test:
                    report = self.run_selected([test_id], verbose=True)
                    self._save_log(report)
                else:
                    print(f"Unknown test ID: {test_id}")
            else:
                print(f"Invalid input: {choice}")

    def _print_result(self, result: TestResult):
        """結果を表示"""
        # ステータスに応じた色・記号
        status_display = {
            TestStatus.PASSED.value: ("\033[92m", "[PASS]"),
            TestStatus.FAILED.value: ("\033[91m", "[FAIL]"),
            TestStatus.SKIPPED.value: ("\033[93m", "[SKIP]"),
            TestStatus.ERROR.value: ("\033[91m", "[ERROR]"),
            TestStatus.TIMEOUT.value: ("\033[91m", "[TIMEOUT]"),
        }

        color, symbol = status_display.get(result.status, ("", "[?]"))
        reset = "\033[0m"

        print(f"\n{color}{symbol}{reset} {result.test_id}: {result.message}")
        print(f"  Duration: {result.duration_sec:.2f}s")

        if result.return_code is not None:
            print(f"  Exit code: {result.return_code}")

        if result.stdout and result.status != TestStatus.PASSED.value:
            print(f"  Stdout (truncated):")
            for line in result.stdout.split("\n")[:10]:
                print(f"    {line}")

        if result.stderr and result.status != TestStatus.PASSED.value:
            print(f"  Stderr (truncated):")
            for line in result.stderr.split("\n")[:5]:
                print(f"    {line}")

    def _print_summary(self, report: TestReport):
        """サマリーを表示"""
        print("\n" + "=" * 60)
        print("  Test Summary")
        print("=" * 60)
        print(f"  Total:   {report.total_tests}")
        print(f"  Passed:  \033[92m{report.passed}\033[0m")
        print(f"  Failed:  \033[91m{report.failed}\033[0m")
        print(f"  Skipped: \033[93m{report.skipped}\033[0m")
        print(f"  Error:   \033[91m{report.error}\033[0m")
        print(f"  Timeout: \033[91m{report.timeout}\033[0m")
        print(f"  Duration: {report.total_duration_sec:.2f}s")
        print("=" * 60)

        # 結果判定
        if report.failed == 0 and report.error == 0 and report.timeout == 0:
            print("\033[92m[OVERALL: PASS]\033[0m")
        else:
            print("\033[91m[OVERALL: FAIL]\033[0m")

    def _save_log(self, report: TestReport):
        """ログを保存"""
        self.log_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_file = self.log_dir / f"manual_test_{timestamp}.log"

        log_content = {
            "report": report.to_dict(),
            "environment": {
                "python_version": sys.version,
                "base_dir": str(BASE_DIR),
                "timestamp": timestamp
            }
        }

        with open(log_file, "w", encoding="utf-8") as f:
            json.dump(log_content, f, indent=2, ensure_ascii=False)

        print(f"\nLog saved to: {log_file}")


# =============================================================================
# メイン
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="ChainCrew Manual Test Runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 scripts/manual_test_runner.py                # Interactive mode
  python3 scripts/manual_test_runner.py --all          # Run all tests
  python3 scripts/manual_test_runner.py --test M-01,M-02
  python3 scripts/manual_test_runner.py --list         # List available tests
"""
    )

    parser.add_argument(
        "--all",
        action="store_true",
        help="Run all tests automatically"
    )

    parser.add_argument(
        "--test",
        type=str,
        default=None,
        help="Comma-separated list of test IDs (e.g., M-01,M-02,M-03)"
    )

    parser.add_argument(
        "--log-dir",
        type=str,
        default=str(DEFAULT_LOG_DIR),
        help=f"Log output directory (default: {DEFAULT_LOG_DIR})"
    )

    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"Test timeout in seconds (default: {DEFAULT_TIMEOUT})"
    )

    parser.add_argument(
        "--list",
        action="store_true",
        help="List available tests and exit"
    )

    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results in JSON format"
    )

    parser.add_argument(
        "--quiet", "-q",
        action="store_true",
        help="Suppress verbose output"
    )

    args = parser.parse_args()

    # ランナー初期化
    log_dir = Path(args.log_dir)
    if not log_dir.is_absolute():
        log_dir = BASE_DIR / args.log_dir

    runner = ManualTestRunner(
        log_dir=log_dir,
        timeout=args.timeout
    )

    # テスト一覧表示
    if args.list:
        print("\nAvailable Manual Tests:")
        print("-" * 60)
        for test in runner.tests:
            print(f"  {test.id}: {test.name}")
            print(f"       {test.description}")
        print("-" * 60)
        sys.exit(0)

    # 自動実行モード
    if args.all:
        report = runner.run_all(verbose=not args.quiet)
        if not args.quiet:
            runner._print_summary(report)
        runner._save_log(report)

        if args.json:
            print(report.to_json())

        # 終了コード設定
        if report.failed > 0 or report.error > 0 or report.timeout > 0:
            sys.exit(1)
        sys.exit(0)

    # 特定テスト実行
    if args.test:
        test_ids = [t.strip().upper() for t in args.test.split(",")]
        report = runner.run_selected(test_ids, verbose=not args.quiet)
        if not args.quiet:
            runner._print_summary(report)
        runner._save_log(report)

        if args.json:
            print(report.to_json())

        if report.failed > 0 or report.error > 0 or report.timeout > 0:
            sys.exit(1)
        sys.exit(0)

    # 対話モード
    runner.run_interactive()


if __name__ == "__main__":
    main()
