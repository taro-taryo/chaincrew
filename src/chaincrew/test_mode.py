#!/usr/bin/env python3
"""
E2E テストモード管理モジュール

実環境テスト時に本番データへの影響を防ぐためのテストモード管理。
テスト入力を検出し、隔離されたサンドボックスディレクトリにリダイレクトする。

検出方法（優先度順）:
1. [TEST] プレフィックス（ユーザー入力）
2. 【TEST】プレフィックス（全角括弧版）
3. /test-input スラッシュコマンド
4. CHAINCREW_TEST_MODE=1 環境変数（または TEST_MODE=1）
5. pytest/unittest 実行コンテキスト
6. CI環境変数（CI=true, GITHUB_ACTIONS=true等）

特徴:
- マルチレイヤー検出: 5つの検出方法をサポート
- 自動初期化: detect → initialize の自動化
- 完全分離: 本番ファイルシステムに影響なし
- 詳細ログ: test-run.json に全操作を記録
- 手動クリーンアップ不要: 自動ロールバック
- 並行実行対応: 複数テストが独立実行可能

Usage:
    from chaincrew.test_mode import TestMode, get_test_mode

    # 検出と初期化
    if TestMode.detect("[TEST] sample task"):
        TestMode.initialize()

    # パス参照
    status_path = TestMode.STATUS_PATH or production_path

    # クリーンアップ
    TestMode.cleanup()

    # シングルトンアクセス
    test_mode = get_test_mode()

Related: DESIGN_E2E_TEST_FRAMEWORK.md, E2E_IMPLEMENTATION_PLAN.md
"""

import json
import logging
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from chaincrew.paths import get_project_root

# Module-level logger
logger = logging.getLogger(__name__)

# Base path for the project
BASE_PATH = get_project_root()

# Debug logging for test mode operations
HOOK_LOG_DIR = BASE_PATH / "logs" / "hooks" / "test_mode"
DEBUG_ENABLED = os.environ.get("DEBUG", "").lower() in ("1", "true", "yes")


def _log_debug(message: str, data: dict = None) -> None:
    """
    Write debug log to file (not stdout).

    Args:
        message: Log message
        data: Additional data to log
    """
    if not DEBUG_ENABLED:
        return
    try:
        HOOK_LOG_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d")
        log_file = HOOK_LOG_DIR / f"debug_{timestamp}.log"

        log_entry = f"[{datetime.now().isoformat()}] {message}"
        if data:
            log_entry += f" | {json.dumps(data, ensure_ascii=False)}"
        log_entry += "\n"

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(log_entry)
    except Exception:
        pass  # Log failure is ignored


class TestMode:
    """
    テストモード管理クラス

    シングルトンパターンで実装。テストモードの検出、初期化、パス管理、
    ログ記録、クリーンアップを一元管理する。

    Attributes:
        STATUS_PATH: テストモード時のstatusディレクトリパス
        DATA_PATH: テストモード時のdataディレクトリパス
        QUEUE_DIR: テストモード時のqueueディレクトリパス
    """

    # 検出フラグ（クラス変数）
    _enabled: bool = False
    _test_id: Optional[str] = None
    _sandbox_root: Optional[Path] = None
    _test_log_path: Optional[Path] = None
    _operations_log: List[Dict[str, Any]] = []
    _detect_method: Optional[str] = None

    # パス参照（各フックから使用）
    STATUS_PATH: Optional[Path] = None
    DATA_PATH: Optional[Path] = None
    QUEUE_DIR: Optional[Path] = None

    @classmethod
    def detect(cls, user_input: str = "") -> bool:
        """
        テストモード検出（複数の方法をサポート）

        検出方法（優先度順）:
        1. [TEST] プレフィックス
        2. 【TEST】プレフィックス（全角括弧）
        3. /test-input スラッシュコマンド
        4. CHAINCREW_TEST_MODE=1 または TEST_MODE=1 環境変数
        5. pytest/unittest 実行コンテキスト
        6. CI環境変数（CI=true, GITHUB_ACTIONS=true, GITLAB_CI=true等）

        Args:
            user_input: ユーザー入力テキスト（オプション）

        Returns:
            テストモード有効ならTrue

        Examples:
            >>> TestMode.detect("[TEST] complex task")
            True
            >>> TestMode.detect("normal task")  # 環境変数未設定時
            False
        """
        # 既に有効な場合はキャッシュを返す
        if cls._enabled:
            return True

        # 方法1: [TEST] プレフィックス検出
        if user_input:
            stripped_input = user_input.strip()
            if stripped_input.startswith("[TEST]"):
                cls._enabled = True
                cls._detect_method = "prefix_bracket"
                _log_debug("Test mode detected", {"method": "prefix_bracket"})
                return True

            # 方法2: 【TEST】プレフィックス検出（全角括弧）
            if stripped_input.startswith("【TEST】"):
                cls._enabled = True
                cls._detect_method = "prefix_fullwidth"
                _log_debug("Test mode detected", {"method": "prefix_fullwidth"})
                return True

            # 方法3: /test-input スラッシュコマンド検出
            if stripped_input.startswith("/test-input "):
                cls._enabled = True
                cls._detect_method = "slash_command"
                _log_debug("Test mode detected", {"method": "slash_command"})
                return True

        # 方法4: 環境変数検出
        # CHAINCREW_TEST_MODE=1 または TEST_MODE=1
        test_mode_env = os.getenv("CHAINCREW_TEST_MODE", "")
        test_mode_env_alt = os.getenv("TEST_MODE", "")
        if test_mode_env == "1" or test_mode_env_alt == "1":
            cls._enabled = True
            cls._detect_method = "env_var"
            _log_debug("Test mode detected", {"method": "env_var"})
            return True

        # 方法5: pytest/unittest 実行コンテキスト検出
        if "pytest" in sys.modules:
            cls._enabled = True
            cls._detect_method = "pytest"
            _log_debug("Test mode detected", {"method": "pytest"})
            return True

        if "unittest" in sys.modules:
            cls._enabled = True
            cls._detect_method = "unittest"
            _log_debug("Test mode detected", {"method": "unittest"})
            return True

        # 方法6: CI環境検出（GitHub Actions等）
        ci_env_vars = ["CI", "GITHUB_ACTIONS", "GITLAB_CI", "CIRCLECI", "TRAVIS"]
        for env_var in ci_env_vars:
            if os.getenv(env_var) == "true":
                cls._enabled = True
                cls._detect_method = f"ci_env_{env_var.lower()}"
                _log_debug("Test mode detected", {"method": f"ci_env_{env_var.lower()}"})
                return True

        return False

    @classmethod
    def initialize(cls, test_id: str = None) -> bool:
        """
        テスト環境初期化

        サンドボックスディレクトリを作成し、パス参照を設定する。
        detect()がTrueを返した後に呼び出す。

        Args:
            test_id: テスト識別子（オプション、デフォルト: タイムスタンプ）

        Returns:
            初期化成功したらTrue

        Examples:
            >>> TestMode.detect("[TEST] task")
            True
            >>> TestMode.initialize("my_test_001")
            True
            >>> TestMode.get_sandbox_root()
            PosixPath('/tmp/chaincrew-test-my_test_001')
        """
        if not cls._enabled:
            _log_debug("Initialize called but test mode not enabled")
            return False

        # 既に初期化済みの場合はスキップ
        if cls._sandbox_root is not None:
            _log_debug("Already initialized", {"sandbox_root": str(cls._sandbox_root)})
            return True

        # テストIDの生成
        cls._test_id = test_id or datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        cls._sandbox_root = Path(f"/tmp/chaincrew-test-{cls._test_id}")

        try:
            # サンドボックスディレクトリ作成
            cls._sandbox_root.mkdir(parents=True, exist_ok=True)

            # テストログファイルパス
            cls._test_log_path = cls._sandbox_root / "test-run.json"

            # パス設定（フック層で使用）
            cls.STATUS_PATH = cls._sandbox_root / "status"
            cls.DATA_PATH = cls._sandbox_root / "data"
            cls.QUEUE_DIR = cls.STATUS_PATH / "queue"

            # ディレクトリ作成
            cls.STATUS_PATH.mkdir(parents=True, exist_ok=True)
            cls.DATA_PATH.mkdir(parents=True, exist_ok=True)
            cls.QUEUE_DIR.mkdir(parents=True, exist_ok=True)

            # 初期ログエントリ
            cls._log_operation("initialize", {
                "test_id": cls._test_id,
                "detect_method": cls._detect_method or "unknown",
                "sandbox_root": str(cls._sandbox_root),
                "pid": os.getpid(),
                "cwd": os.getcwd(),
            })

            _log_debug("Test mode initialized", {
                "test_id": cls._test_id,
                "sandbox_root": str(cls._sandbox_root)
            })

            return True

        except Exception as e:
            _log_debug("Initialize failed", {"error": str(e)})
            # 失敗時はクリーンアップ
            cls._reset_state()
            return False

    @classmethod
    def is_enabled(cls) -> bool:
        """
        テストモードが有効かつ初期化済みか確認

        Returns:
            テストモード有効かつサンドボックス初期化済みならTrue

        Examples:
            >>> TestMode.detect("[TEST] task")
            True
            >>> TestMode.is_enabled()  # まだ初期化前
            False
            >>> TestMode.initialize()
            True
            >>> TestMode.is_enabled()
            True
        """
        return cls._enabled and cls._sandbox_root is not None

    @classmethod
    def get_test_id(cls) -> str:
        """
        テスト識別子を取得

        Returns:
            テスト識別子（未初期化の場合は "unknown"）

        Examples:
            >>> TestMode.initialize("test_123")
            True
            >>> TestMode.get_test_id()
            'test_123'
        """
        return cls._test_id or "unknown"

    @classmethod
    def get_sandbox_root(cls) -> Optional[Path]:
        """
        サンドボックスルートディレクトリを取得

        Returns:
            サンドボックスルートパス（未初期化の場合はNone）

        Examples:
            >>> TestMode.initialize()
            True
            >>> TestMode.get_sandbox_root()
            PosixPath('/tmp/chaincrew-test-...')
        """
        return cls._sandbox_root

    @classmethod
    def get_detect_method(cls) -> Optional[str]:
        """
        テストモード検出方法を取得

        Returns:
            検出方法（"prefix_bracket", "prefix_fullwidth", "slash_command",
            "env_var", "pytest", "unittest", "ci_env_ci", "ci_env_github_actions",
            "ci_env_gitlab_ci", "ci_env_circleci", "ci_env_travis", または None）
        """
        return cls._detect_method

    @classmethod
    def strip_test_prefix(cls, user_input: str) -> str:
        """
        テストプレフィックスを除去したユーザー入力を返す

        Args:
            user_input: 元のユーザー入力

        Returns:
            プレフィックスを除去した入力（検出されなかった場合は元の入力）

        Examples:
            >>> TestMode.strip_test_prefix("[TEST] complex task")
            'complex task'
            >>> TestMode.strip_test_prefix("【TEST】 task")
            'task'
            >>> TestMode.strip_test_prefix("/test-input hello")
            'hello'
        """
        stripped = user_input.strip()

        if stripped.startswith("[TEST]"):
            return stripped[6:].strip()
        if stripped.startswith("【TEST】"):
            return stripped[6:].strip()
        if stripped.startswith("/test-input "):
            return stripped[12:].strip()

        return user_input

    @classmethod
    def _log_operation(cls, operation: str, data: Dict[str, Any]) -> None:
        """
        テスト操作をログに記録（内部用）

        Args:
            operation: 操作名
            data: 操作データ
        """
        entry = {
            "timestamp": datetime.now().isoformat(),
            "operation": operation,
            "data": data,
        }
        cls._operations_log.append(entry)

    @classmethod
    def log_write(cls, path: str, content: str) -> None:
        """
        ファイル書き込みをログに記録

        Args:
            path: 書き込み先パス
            content: 書き込み内容
        """
        cls._log_operation("write_file", {
            "path": path,
            "size_bytes": len(content),
            "content_preview": content[:200] if len(content) > 200 else content,
        })

    @classmethod
    def log_read(cls, path: str) -> None:
        """
        ファイル読み込みをログに記録

        Args:
            path: 読み込み元パス
        """
        cls._log_operation("read_file", {"path": path})

    @classmethod
    def log_task_queued(cls, task_id: str, task_desc: str) -> None:
        """
        タスクキューイングをログに記録

        Args:
            task_id: タスク識別子
            task_desc: タスク説明
        """
        cls._log_operation("task_queued", {
            "task_id": task_id,
            "description": task_desc[:100] if len(task_desc) > 100 else task_desc,
        })

    @classmethod
    def cleanup(cls, keep_sandbox: bool = False) -> bool:
        """
        テスト終了時のクリーンアップ

        サンドボックスディレクトリを削除し、状態をリセットする。
        keep_sandbox=Trueの場合、デバッグ用にサンドボックスを保持する。

        Args:
            keep_sandbox: Trueの場合、サンドボックスディレクトリを保持

        Returns:
            クリーンアップ成功したらTrue

        Examples:
            >>> TestMode.cleanup()
            True
            >>> TestMode.is_enabled()
            False
        """
        if not cls._enabled:
            # 既に無効の場合も成功とみなす
            return True

        try:
            # テストログを書き込み
            if cls._test_log_path and cls._sandbox_root and cls._sandbox_root.exists():
                test_report = {
                    "test_id": cls._test_id,
                    "detect_method": cls._detect_method or "unknown",
                    "started_at": cls._operations_log[0]["timestamp"] if cls._operations_log else None,
                    "ended_at": datetime.now().isoformat(),
                    "operations_count": len(cls._operations_log),
                    "operations": cls._operations_log,
                    "cleanup_mode": "kept" if keep_sandbox else "deleted",
                }
                try:
                    cls._test_log_path.write_text(
                        json.dumps(test_report, ensure_ascii=False, indent=2),
                        encoding='utf-8'
                    )
                except Exception as e:
                    _log_debug("Failed to write test log", {"error": str(e)})

            # クリーンアップ
            if not keep_sandbox and cls._sandbox_root and cls._sandbox_root.exists():
                # リトライ付き削除（ファイルロック対策）
                max_retries = 3
                for attempt in range(max_retries):
                    try:
                        shutil.rmtree(cls._sandbox_root)
                        cls._log_operation("cleanup", {"status": "success", "attempt": attempt + 1})
                        break
                    except Exception as e:
                        if attempt == max_retries - 1:
                            _log_debug("Cleanup failed after retries", {"error": str(e)})
                            cls._log_operation("cleanup", {"status": "failed", "error": str(e)})
                        else:
                            import time
                            time.sleep(0.1)  # 少し待ってリトライ

            elif keep_sandbox:
                cls._log_operation("cleanup", {
                    "status": "kept_for_debug",
                    "path": str(cls._sandbox_root)
                })
                _log_debug("Sandbox kept for debug", {"path": str(cls._sandbox_root)})

            # 状態リセット
            cls._reset_state()

            return True

        except Exception as e:
            # クリーンアップ失敗でも例外を出さない
            _log_debug("Cleanup error", {"error": str(e)})
            cls._log_operation("cleanup_error", {"error": str(e)})
            cls._reset_state()
            return False

    @classmethod
    def _reset_state(cls) -> None:
        """内部状態をリセット"""
        cls._enabled = False
        cls._test_id = None
        cls._sandbox_root = None
        cls._test_log_path = None
        cls._operations_log = []
        cls._detect_method = None
        cls.STATUS_PATH = None
        cls.DATA_PATH = None
        cls.QUEUE_DIR = None

    @classmethod
    def get_report(cls) -> Dict[str, Any]:
        """
        テスト実行レポートを取得

        Returns:
            テスト実行情報を含むディクショナリ

        Examples:
            >>> report = TestMode.get_report()
            >>> report["enabled"]
            True
            >>> report["operations_count"]
            5
        """
        return {
            "test_id": cls._test_id,
            "enabled": cls._enabled,
            "detect_method": cls._detect_method,
            "sandbox_root": str(cls._sandbox_root) if cls._sandbox_root else None,
            "operations_count": len(cls._operations_log),
            "operations": cls._operations_log.copy(),
        }

    @classmethod
    def convert_path(cls, production_path: Path) -> Path:
        """
        本番パスをテストモード用パスに変換

        テストモードが有効な場合、本番パスをサンドボックス内の
        対応するパスに変換する。無効な場合は元のパスを返す。

        Args:
            production_path: 本番環境のパス

        Returns:
            テストモード時はサンドボックス内パス、そうでなければ元のパス

        Examples:
            >>> TestMode.initialize()
            True
            >>> prod_path = Path("/project/status/queue.md")
            >>> TestMode.convert_path(prod_path)
            PosixPath('/tmp/chaincrew-test-.../status/queue.md')
        """
        if not cls.is_enabled():
            return production_path

        # 本番パスの相対部分を抽出
        try:
            # statusディレクトリの場合
            if "status" in production_path.parts:
                idx = production_path.parts.index("status")
                relative_parts = production_path.parts[idx:]
                return cls._sandbox_root / Path(*relative_parts)

            # dataディレクトリの場合
            if "data" in production_path.parts:
                idx = production_path.parts.index("data")
                relative_parts = production_path.parts[idx:]
                return cls._sandbox_root / Path(*relative_parts)

            # その他の場合はそのまま返す
            return production_path

        except (ValueError, TypeError):
            return production_path


# シングルトンインスタンス
_test_mode_instance: Optional[TestMode] = None


def get_test_mode() -> TestMode:
    """
    シングルトンTestModeインスタンスを取得

    Returns:
        TestModeインスタンス（常に同じインスタンス）

    Examples:
        >>> tm = get_test_mode()
        >>> tm.detect("[TEST] task")
        True
    """
    global _test_mode_instance
    if _test_mode_instance is None:
        _test_mode_instance = TestMode()
    return _test_mode_instance


def initialize_test_mode_if_needed(user_input: str = "") -> bool:
    """
    ユーザー入力時に呼び出して、テストモード自動初期化

    検出と初期化を一括で行うヘルパー関数。
    フック層（inject_context.py, session_start.py等）から呼び出す。

    Args:
        user_input: ユーザー入力テキスト

    Returns:
        テストモードが有効化・初期化されたらTrue

    Examples:
        >>> initialize_test_mode_if_needed("[TEST] complex task")
        True
        >>> TestMode.is_enabled()
        True

    Usage in hooks:
        # inject_context.py
        from chaincrew.test_mode import initialize_test_mode_if_needed, TestMode

        def main():
            user_input = "..."
            initialize_test_mode_if_needed(user_input)

            # パス参照の動的切り替え
            STATUS_PATH = TestMode.STATUS_PATH or (BASE_PATH / "status")
    """
    if TestMode.detect(user_input):
        return TestMode.initialize()
    return False


# CLI interface for testing
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="TestMode CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # detect command
    detect_parser = subparsers.add_parser("detect", help="Detect test mode from input")
    detect_parser.add_argument("input", nargs="?", default="", help="User input to check")

    # init command
    init_parser = subparsers.add_parser("init", help="Initialize test mode")
    init_parser.add_argument("--id", help="Test ID")

    # status command
    status_parser = subparsers.add_parser("status", help="Show test mode status")

    # cleanup command
    cleanup_parser = subparsers.add_parser("cleanup", help="Cleanup test mode")
    cleanup_parser.add_argument("--keep", action="store_true", help="Keep sandbox for debug")

    args = parser.parse_args()

    if args.command == "detect":
        result = TestMode.detect(args.input)
        print(f"Test mode detected: {result}")
        if result:
            print(f"Detection method: {TestMode.get_detect_method()}")

    elif args.command == "init":
        if TestMode.detect():
            result = TestMode.initialize(args.id)
            print(f"Initialized: {result}")
            if result:
                print(f"Sandbox root: {TestMode.get_sandbox_root()}")
                print(f"Test ID: {TestMode.get_test_id()}")
        else:
            print("Test mode not detected. Set TEST_MODE=1 or use [TEST] prefix.")

    elif args.command == "status":
        print(f"Enabled: {TestMode._enabled}")
        print(f"Initialized: {TestMode.is_enabled()}")
        print(f"Test ID: {TestMode.get_test_id()}")
        print(f"Detection method: {TestMode.get_detect_method()}")
        print(f"Sandbox root: {TestMode.get_sandbox_root()}")
        if TestMode.is_enabled():
            print(f"STATUS_PATH: {TestMode.STATUS_PATH}")
            print(f"DATA_PATH: {TestMode.DATA_PATH}")
            print(f"QUEUE_DIR: {TestMode.QUEUE_DIR}")

    elif args.command == "cleanup":
        result = TestMode.cleanup(keep_sandbox=args.keep)
        print(f"Cleanup result: {result}")

    else:
        parser.print_help()
