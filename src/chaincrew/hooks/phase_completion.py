#!/usr/bin/env python3
"""
phase_completion.py - Phase完了検出とE2Eテスト自動実行

IMPROVE-003: Phase完了時のE2Eテスト自動実行

機能:
1. Phase完了パターンの検出
2. Phase関連テストの自動実行
3. テスト失敗時の完了マーク禁止
4. ユーザーへのテスト入力依頼メッセージ生成

Usage:
    from phase_completion import (
        detect_phase_completion,
        run_phase_tests,
        generate_test_request_message
    )

    # Phase完了検出
    result = detect_phase_completion(output_text)
    if result:
        # テスト実行
        test_result = run_phase_tests(result["task_id"], result["phase"])
        if not test_result["passed"]:
            # 完了マーク禁止
            ...
"""

import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
TESTS_PATH = BASE_PATH / "tests"
LOG_PATH = BASE_PATH / "logs" / "phase_completion"

# ProgressTracker インポート
try:
    from progress_tracker import get_progress_tracker
    PROGRESS_TRACKER_AVAILABLE = True
except ImportError:
    PROGRESS_TRACKER_AVAILABLE = False

# TestMode インポート
try:
    from chaincrew.test_mode import TestMode
    TEST_MODE_AVAILABLE = True
except ImportError:
    TEST_MODE_AVAILABLE = False


# Phase完了検出パターン
PHASE_COMPLETION_PATTERNS = [
    # 英語パターン
    r"(?:Phase|PHASE)\s*(\d+)[\s:：]+(?:complete|completed|done|finished)",
    r"(?:Phase|PHASE)\s*(\d+)\s+(?:is\s+)?(?:now\s+)?(?:complete|done|finished)",
    r"(?:completed?|finished?)\s+(?:Phase|PHASE)\s*(\d+)",
    # 日本語パターン
    r"(?:Phase|フェーズ)\s*(\d+)[\s:：]*(?:完了|終了|達成)",
    r"(?:Phase|フェーズ)\s*(\d+)が(?:完了|終了)",
    # タスク完了パターン
    r"T(\d+)\.(\d+)[\s:：]+(?:DONE|完了|✅)",
    # サブタスク完了パターン
    r"\[x\]\s+T(\d+)\.(\d+)",
    r"✅\s+T(\d+)\.(\d+)",
]

# タスクID検出パターン
TASK_ID_PATTERNS = [
    r"(E2E-\d+)",
    r"(TASK-\d+)",
    r"(IMPROVE-\d+)",
    r"(CRITICAL-\d+)",
    r"(QA-\d+)",
]


def detect_phase_completion(text: str) -> Optional[Dict[str, Any]]:
    """
    テキストからPhase完了を検出

    Args:
        text: 検査対象テキスト（タスク出力等）

    Returns:
        検出結果の辞書、または None
        {
            "task_id": "E2E-001",
            "phase": 1,
            "subtask": "1.1",  # サブタスク完了の場合
            "detected_at": "2026-02-04T...",
            "pattern_matched": "Phase 1: complete"
        }
    """
    if not text:
        return None

    result = {
        "detected_at": datetime.now().isoformat(),
        "task_id": None,
        "phase": None,
        "subtask": None,
        "pattern_matched": None,
    }

    # タスクID検出
    for pattern in TASK_ID_PATTERNS:
        match = re.search(pattern, text)
        if match:
            result["task_id"] = match.group(1)
            break

    # Phase完了検出
    for pattern in PHASE_COMPLETION_PATTERNS:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            result["pattern_matched"] = match.group(0)
            groups = match.groups()

            if len(groups) == 2:
                # サブタスク形式 T1.1
                result["phase"] = int(groups[0])
                result["subtask"] = f"{groups[0]}.{groups[1]}"
            elif len(groups) == 1:
                result["phase"] = int(groups[0])

            # タスクIDが検出されていない場合はスキップ
            if result["task_id"] and result["phase"] is not None:
                return result

    return None


def find_phase_tests(task_id: str, phase: int) -> List[Path]:
    """
    Phase関連のテストファイルを検索

    Args:
        task_id: タスクID（E2E-001等）
        phase: フェーズ番号

    Returns:
        テストファイルパスのリスト
    """
    test_files = []

    if not TESTS_PATH.exists():
        return test_files

    # タスクIDから検索パターンを生成
    task_lower = task_id.lower().replace("-", "_")

    # 検索パターン
    patterns = [
        f"test_{task_lower}*.py",
        f"test_*phase{phase}*.py",
        f"test_*p{phase}*.py",
    ]

    for pattern in patterns:
        test_files.extend(TESTS_PATH.rglob(pattern))

    # 重複を除去
    return list(set(test_files))


def run_pytest(test_files: List[Path], timeout: int = 120) -> Dict[str, Any]:
    """
    pytest でテストを実行

    Args:
        test_files: テストファイルのリスト
        timeout: タイムアウト秒数

    Returns:
        実行結果の辞書
    """
    result = {
        "passed": False,
        "exit_code": -1,
        "output": "",
        "error": "",
        "test_count": 0,
        "failed_count": 0,
        "duration_seconds": 0,
    }

    if not test_files:
        result["error"] = "No test files found"
        return result

    start_time = datetime.now()

    try:
        # pytest 実行
        cmd = [
            sys.executable, "-m", "pytest",
            "-v", "--tb=short",
            *[str(f) for f in test_files]
        ]

        proc = subprocess.run(
            cmd,
            cwd=str(BASE_PATH),
            capture_output=True,
            text=True,
            timeout=timeout
        )

        result["exit_code"] = proc.returncode
        result["output"] = proc.stdout
        result["error"] = proc.stderr
        result["passed"] = proc.returncode == 0

        # テスト数を抽出
        count_match = re.search(r"(\d+)\s+passed", proc.stdout)
        if count_match:
            result["test_count"] = int(count_match.group(1))

        failed_match = re.search(r"(\d+)\s+failed", proc.stdout)
        if failed_match:
            result["failed_count"] = int(failed_match.group(1))

    except subprocess.TimeoutExpired:
        result["error"] = f"Test timeout after {timeout}s"
    except FileNotFoundError:
        result["error"] = "pytest not found"
    except Exception as e:
        result["error"] = str(e)

    result["duration_seconds"] = (datetime.now() - start_time).total_seconds()
    return result


def run_phase_tests(task_id: str, phase: int) -> Dict[str, Any]:
    """
    Phase完了時のテストを実行

    Args:
        task_id: タスクID
        phase: フェーズ番号

    Returns:
        テスト実行結果
    """
    result = {
        "task_id": task_id,
        "phase": phase,
        "passed": False,
        "test_files": [],
        "test_result": None,
        "user_test_required": False,
        "message": "",
    }

    # Phase関連テストを検索
    test_files = find_phase_tests(task_id, phase)
    result["test_files"] = [str(f) for f in test_files]

    if not test_files:
        # テストファイルがない場合はユーザーテストを要求
        result["user_test_required"] = True
        result["message"] = f"Phase {phase} のテストファイルが見つかりません。手動テストが必要です。"
        return result

    # テスト実行
    test_result = run_pytest(test_files)
    result["test_result"] = test_result
    result["passed"] = test_result["passed"]

    if not test_result["passed"]:
        result["message"] = f"Phase {phase} のテストが失敗しました。"
        if test_result["failed_count"] > 0:
            result["message"] += f" ({test_result['failed_count']}件失敗)"
    else:
        result["message"] = f"Phase {phase} のテストに成功しました。"
        if test_result["test_count"] > 0:
            result["message"] += f" ({test_result['test_count']}件パス)"

    # ログ記録
    _log_phase_test(result)

    return result


def generate_test_request_message(
    task_id: str,
    phase: int,
    test_result: Optional[Dict[str, Any]] = None
) -> str:
    """
    ユーザーへのテスト入力依頼メッセージを生成

    Args:
        task_id: タスクID
        phase: フェーズ番号
        test_result: テスト実行結果（オプション）

    Returns:
        依頼メッセージ文字列
    """
    lines = []
    lines.append("")
    lines.append("=" * 60)
    lines.append(f"[PHASE-COMPLETE] {task_id} Phase {phase} 完了確認")
    lines.append("=" * 60)
    lines.append("")

    # テスト結果があれば表示
    if test_result:
        if test_result.get("passed"):
            lines.append(f"✅ 自動テスト: PASSED ({test_result.get('test_result', {}).get('test_count', 0)}件)")
        elif test_result.get("test_result"):
            lines.append(f"❌ 自動テスト: FAILED ({test_result.get('test_result', {}).get('failed_count', 0)}件失敗)")
        elif test_result.get("user_test_required"):
            lines.append("⚠️ 自動テストファイルが見つかりません")
        lines.append("")

    # ユーザーテスト依頼
    lines.append("[USER TEST REQUEST]")
    lines.append("Phase完了を確定するには、以下のテスト入力をお試しください:")
    lines.append("")
    lines.append("  1. [TEST] をプレフィックスに付けてテスト入力を送信")
    lines.append("     例: [TEST] complex task description")
    lines.append("")
    lines.append("  2. /test-input コマンドを使用")
    lines.append("     例: /test-input sample input")
    lines.append("")
    lines.append("テスト入力はサンドボックス環境で実行され、本番に影響しません。")
    lines.append("")
    lines.append("=" * 60)

    return "\n".join(lines)


def validate_phase_completion(
    task_id: str,
    phase: int,
    allow_manual_override: bool = False
) -> Tuple[bool, List[str]]:
    """
    Phase完了の検証（完了マーク可否判定）

    Args:
        task_id: タスクID
        phase: フェーズ番号
        allow_manual_override: 手動オーバーライドを許可するか

    Returns:
        Tuple[完了マーク可能か, メッセージリスト]
    """
    messages = []
    can_complete = True

    # 1. Phase関連テストを実行
    test_result = run_phase_tests(task_id, phase)

    if not test_result["passed"]:
        if test_result.get("user_test_required"):
            # テストファイルがない場合
            if allow_manual_override:
                messages.append(f"[WARN] Phase {phase} のテストファイルが見つかりません。手動確認が必要です。")
            else:
                can_complete = False
                messages.append(f"[BLOCKED] Phase {phase} のテストファイルが見つかりません。")
        else:
            # テストが失敗した場合
            can_complete = False
            messages.append(f"[BLOCKED] Phase {phase} のテストが失敗しました。")
            if test_result.get("test_result", {}).get("failed_count", 0) > 0:
                messages.append(f"  失敗: {test_result['test_result']['failed_count']}件")
    else:
        messages.append(f"[PASSED] Phase {phase} のテストに成功しました。")

    # 2. ProgressTrackerで進捗確認
    if PROGRESS_TRACKER_AVAILABLE:
        try:
            tracker = get_progress_tracker()
            progress = tracker.get_progress(task_id)
            if progress:
                # サブタスク完了状況を確認
                uncompleted = [st for st in progress.subtasks if not st.completed]
                if uncompleted:
                    messages.append(f"[INFO] 未完了サブタスク: {len(uncompleted)}件")
        except Exception:
            pass

    # 3. ユーザーテスト依頼メッセージを追加
    if not can_complete or test_result.get("user_test_required"):
        messages.append("")
        messages.append(generate_test_request_message(task_id, phase, test_result))

    return can_complete, messages


def _log_phase_test(result: Dict[str, Any]) -> None:
    """テスト結果をログに記録"""
    try:
        LOG_PATH.mkdir(parents=True, exist_ok=True)
        log_file = LOG_PATH / f"{datetime.now().strftime('%Y-%m-%d')}.jsonl"

        entry = {
            "timestamp": datetime.now().isoformat(),
            "task_id": result.get("task_id"),
            "phase": result.get("phase"),
            "passed": result.get("passed"),
            "test_files_count": len(result.get("test_files", [])),
            "message": result.get("message"),
        }

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


# ========================================
# PostToolUse 統合用関数
# ========================================

def check_phase_completion_in_output(
    task_output: str,
    agent_id: str
) -> Tuple[List[str], bool]:
    """
    タスク出力からPhase完了を検出し、テストを実行

    post_task.py から呼び出される統合関数。

    Args:
        task_output: サブエージェントの出力
        agent_id: エージェント識別子

    Returns:
        Tuple[出力メッセージリスト, ブロックすべきか]
    """
    output_lines = []
    should_block = False

    # Phase完了検出
    detection = detect_phase_completion(task_output)
    if not detection:
        return output_lines, should_block

    task_id = detection.get("task_id")
    phase = detection.get("phase")

    if not task_id or phase is None:
        return output_lines, should_block

    output_lines.append(f"[PHASE-DETECTION] {task_id} Phase {phase} completion detected")

    # Phase完了検証
    can_complete, messages = validate_phase_completion(task_id, phase)
    output_lines.extend(messages)

    if not can_complete:
        should_block = True
        output_lines.append("")
        output_lines.append("[ACTION REQUIRED] テストに成功してからPhase完了をマークしてください")

    return output_lines, should_block


# ========================================
# CLI
# ========================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Phase Completion Checker")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # detect コマンド
    detect_parser = subparsers.add_parser("detect", help="Detect phase completion")
    detect_parser.add_argument("text", help="Text to check")

    # test コマンド
    test_parser = subparsers.add_parser("test", help="Run phase tests")
    test_parser.add_argument("task_id", help="Task ID (e.g., E2E-001)")
    test_parser.add_argument("phase", type=int, help="Phase number")

    # validate コマンド
    validate_parser = subparsers.add_parser("validate", help="Validate phase completion")
    validate_parser.add_argument("task_id", help="Task ID")
    validate_parser.add_argument("phase", type=int, help="Phase number")

    args = parser.parse_args()

    if args.command == "detect":
        result = detect_phase_completion(args.text)
        if result:
            print(f"✅ Phase completion detected:")
            print(f"   Task ID: {result.get('task_id')}")
            print(f"   Phase: {result.get('phase')}")
            print(f"   Pattern: {result.get('pattern_matched')}")
        else:
            print("❌ No phase completion detected")

    elif args.command == "test":
        result = run_phase_tests(args.task_id, args.phase)
        print(f"Task: {result['task_id']} Phase {result['phase']}")
        print(f"Passed: {result['passed']}")
        print(f"Message: {result['message']}")
        if result.get("test_files"):
            print(f"Test files: {len(result['test_files'])}")

    elif args.command == "validate":
        can_complete, messages = validate_phase_completion(args.task_id, args.phase)
        print(f"Can complete: {can_complete}")
        for msg in messages:
            print(msg)

    else:
        parser.print_help()
