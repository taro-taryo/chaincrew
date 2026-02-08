#!/usr/bin/env python3
"""
process_checker モジュールの単体テスト

v3.21: プロセス稼働確認ユーティリティのテスト
"""

import os
import sys
from pathlib import Path
from datetime import datetime

# パス追加
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from chaincrew.process_checker import (
    is_task_running,
    is_chaincrew_running,
    get_running_tasks,
    cleanup_stale_files
)


def test_is_task_running():
    """is_task_running関数のテスト"""
    print("=" * 60)
    print("is_task_running関数テスト")
    print("=" * 60)

    test_task_id = "test_process_checker_001"
    running_file = Path("/tmp") / f"chaincrew_running_{test_task_id}"

    # クリーンアップ
    if running_file.exists():
        running_file.unlink()

    # ケース1: ファイルなし → False
    assert not is_task_running(test_task_id), "ファイルなしなのにTrueを返した"
    print("✅ PASS: ファイルなし → False")

    # ケース2: ファイルあり → True
    running_file.write_text(f"{os.getpid()}\n{test_task_id}\n{datetime.now().isoformat()}")
    assert is_task_running(test_task_id), "ファイルありなのにFalseを返した"
    print("✅ PASS: ファイルあり → True")

    # クリーンアップ
    running_file.unlink()

    print()
    print("結果: 2/2 テスト合格")
    return True


def test_is_chaincrew_running():
    """is_chaincrew_running関数のテスト"""
    print("=" * 60)
    print("is_chaincrew_running関数テスト")
    print("=" * 60)

    test_task_id = "test_process_checker_002"
    running_file = Path("/tmp") / f"chaincrew_running_{test_task_id}"

    # クリーンアップ（他のテストファイルも含む）
    import glob
    for f in glob.glob("/tmp/chaincrew_running_test_process_checker_*"):
        os.unlink(f)

    # ケース1: ファイルなし → False（他のプロセスがなければ）
    # ※他のChainCrewプロセスが動いている可能性があるためスキップ
    # assert not is_chaincrew_running(), "ファイルなしなのにTrueを返した"

    # ケース2: テストファイル作成 → True
    running_file.write_text(f"{os.getpid()}\n{test_task_id}\n{datetime.now().isoformat()}")
    assert is_chaincrew_running(), "ファイルありなのにFalseを返した"
    print("✅ PASS: ファイルあり → True")

    # クリーンアップ
    running_file.unlink()

    print()
    print("結果: 1/1 テスト合格")
    return True


def test_get_running_tasks():
    """get_running_tasks関数のテスト"""
    print("=" * 60)
    print("get_running_tasks関数テスト")
    print("=" * 60)

    test_task_id = "test_process_checker_003"
    running_file = Path("/tmp") / f"chaincrew_running_{test_task_id}"

    # クリーンアップ
    if running_file.exists():
        running_file.unlink()

    # ファイル作成
    running_file.write_text(f"{os.getpid()}\n{test_task_id}\n{datetime.now().isoformat()}")

    # タスク取得
    tasks = get_running_tasks()

    # テストタスクが含まれているか確認
    test_tasks = [t for t in tasks if t['task_id'] == test_task_id]
    assert len(test_tasks) == 1, f"テストタスクが見つからない: {tasks}"
    print("✅ PASS: テストタスクを検出")

    task = test_tasks[0]
    assert task['pid'] == os.getpid(), f"PIDが一致しない: {task['pid']}"
    print(f"✅ PASS: PID一致 ({task['pid']})")

    assert task['process_exists'] == True, "プロセス存在フラグが不正"
    print("✅ PASS: プロセス存在確認")

    # クリーンアップ
    running_file.unlink()

    print()
    print("結果: 3/3 テスト合格")
    return True


def test_cleanup_stale_files():
    """cleanup_stale_files関数のテスト"""
    print("=" * 60)
    print("cleanup_stale_files関数テスト")
    print("=" * 60)

    test_task_id = "test_process_checker_004_stale"
    running_file = Path("/tmp") / f"chaincrew_running_{test_task_id}"

    # クリーンアップ
    if running_file.exists():
        running_file.unlink()

    # 存在しないPIDでファイル作成（stale状態をシミュレート）
    fake_pid = 999999999  # 存在しないPID
    running_file.write_text(f"{fake_pid}\n{test_task_id}\n{datetime.now().isoformat()}")

    assert running_file.exists(), "テストファイル作成失敗"
    print("✅ PASS: staleファイル作成")

    # クリーンアップ実行
    cleaned = cleanup_stale_files()

    # ファイルが削除されているか確認
    assert not running_file.exists(), "staleファイルが削除されていない"
    print(f"✅ PASS: staleファイル削除 (削除数: {cleaned})")

    print()
    print("結果: 2/2 テスト合格")
    return True


def run_all_tests():
    """全テスト実行"""
    print()
    print("=" * 60)
    print("process_checker モジュール 単体テスト")
    print("=" * 60)
    print()

    results = []

    try:
        results.append(("is_task_running", test_is_task_running()))
    except Exception as e:
        print(f"❌ is_task_runningテスト例外: {e}")
        results.append(("is_task_running", False))

    try:
        results.append(("is_chaincrew_running", test_is_chaincrew_running()))
    except Exception as e:
        print(f"❌ is_chaincrew_runningテスト例外: {e}")
        results.append(("is_chaincrew_running", False))

    try:
        results.append(("get_running_tasks", test_get_running_tasks()))
    except Exception as e:
        print(f"❌ get_running_tasksテスト例外: {e}")
        results.append(("get_running_tasks", False))

    try:
        results.append(("cleanup_stale_files", test_cleanup_stale_files()))
    except Exception as e:
        print(f"❌ cleanup_stale_filesテスト例外: {e}")
        results.append(("cleanup_stale_files", False))

    # サマリ
    print()
    print("=" * 60)
    print("テスト結果サマリ")
    print("=" * 60)

    all_passed = True
    for name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{status}: {name}")
        if not passed:
            all_passed = False

    print()
    if all_passed:
        print("🎉 全テスト合格")
        return 0
    else:
        print("⚠️ 一部テスト失敗")
        return 1


if __name__ == "__main__":
    exit_code = run_all_tests()
    sys.exit(exit_code)
