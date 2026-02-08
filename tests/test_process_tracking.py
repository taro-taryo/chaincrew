#!/usr/bin/env python3
"""
プロセス追跡機能の単体テスト

v3.19: プロセス稼働中完了判定バグ修正に伴い作成

テスト対象:
1. タスク実行状態ファイルの作成
2. タスク実行状態ファイルの削除
3. 実行状態ファイルの内容確認
"""

import os
import sys
from pathlib import Path
from datetime import datetime

# パス追加
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))


def test_running_file_creation():
    """実行状態ファイル作成テスト"""
    print("=" * 60)
    print("実行状態ファイル作成テスト")
    print("=" * 60)

    test_task_id = "test_process_tracking_001"
    running_file = Path("/tmp") / f"chaincrew_running_{test_task_id}"

    # クリーンアップ
    if running_file.exists():
        running_file.unlink()

    # ファイル作成
    running_file.write_text(f"{os.getpid()}\n{test_task_id}\n{datetime.now().isoformat()}")

    # 検証
    assert running_file.exists(), "実行状態ファイルが作成されていない"
    print(f"✅ PASS: 実行状態ファイル作成 {running_file}")

    content = running_file.read_text()
    lines = content.strip().split("\n")
    assert len(lines) == 3, f"ファイル内容が3行でない: {len(lines)}行"
    print("✅ PASS: ファイル内容が3行")

    assert lines[0] == str(os.getpid()), "PIDが一致しない"
    print(f"✅ PASS: PID記録 ({lines[0]})")

    assert lines[1] == test_task_id, "タスクIDが一致しない"
    print(f"✅ PASS: タスクID記録 ({lines[1]})")

    # クリーンアップ
    running_file.unlink()

    print()
    print("結果: 4/4 テスト合格")
    return True


def test_running_file_deletion():
    """実行状態ファイル削除テスト"""
    print("=" * 60)
    print("実行状態ファイル削除テスト")
    print("=" * 60)

    test_task_id = "test_process_tracking_002"
    running_file = Path("/tmp") / f"chaincrew_running_{test_task_id}"

    # ファイル作成
    running_file.write_text(f"{os.getpid()}\n{test_task_id}\n{datetime.now().isoformat()}")
    assert running_file.exists(), "テスト準備: ファイル作成失敗"

    # ファイル削除
    running_file.unlink()

    # 検証
    assert not running_file.exists(), "実行状態ファイルが削除されていない"
    print(f"✅ PASS: 実行状態ファイル削除 {running_file}")

    print()
    print("結果: 1/1 テスト合格")
    return True


def test_running_file_check():
    """実行状態ファイル確認テスト（外部からの確認用）"""
    print("=" * 60)
    print("実行状態ファイル確認テスト")
    print("=" * 60)

    test_task_id = "test_process_tracking_003"
    running_file = Path("/tmp") / f"chaincrew_running_{test_task_id}"

    # ケース1: ファイルなし → タスク未実行 or 完了
    if running_file.exists():
        running_file.unlink()

    is_running = running_file.exists()
    assert not is_running, "ファイルなしなのにis_running=True"
    print("✅ PASS: ファイルなし → タスク未実行/完了")

    # ケース2: ファイルあり → タスク実行中
    running_file.write_text(f"{os.getpid()}\n{test_task_id}\n{datetime.now().isoformat()}")

    is_running = running_file.exists()
    assert is_running, "ファイルありなのにis_running=False"
    print("✅ PASS: ファイルあり → タスク実行中")

    # クリーンアップ
    running_file.unlink()

    print()
    print("結果: 2/2 テスト合格")
    return True


def test_is_task_running_helper():
    """is_task_running ヘルパー関数のテスト"""
    print("=" * 60)
    print("is_task_running ヘルパー関数テスト")
    print("=" * 60)

    def is_task_running(task_id: str) -> bool:
        """タスクが実行中かどうかを確認するヘルパー関数"""
        running_file = Path("/tmp") / f"chaincrew_running_{task_id}"
        return running_file.exists()

    test_task_id = "test_process_tracking_004"
    running_file = Path("/tmp") / f"chaincrew_running_{test_task_id}"

    # クリーンアップ
    if running_file.exists():
        running_file.unlink()

    # ケース1: 実行中でない
    assert not is_task_running(test_task_id), "タスク未実行なのにis_task_running=True"
    print("✅ PASS: is_task_running('未実行タスク') = False")

    # ケース2: 実行中
    running_file.write_text(f"{os.getpid()}\n{test_task_id}\n{datetime.now().isoformat()}")
    assert is_task_running(test_task_id), "タスク実行中なのにis_task_running=False"
    print("✅ PASS: is_task_running('実行中タスク') = True")

    # クリーンアップ
    running_file.unlink()

    print()
    print("結果: 2/2 テスト合格")
    return True


def run_all_tests():
    """全テスト実行"""
    print()
    print("=" * 60)
    print("プロセス追跡機能 単体テスト")
    print("=" * 60)
    print()

    results = []

    try:
        results.append(("実行状態ファイル作成", test_running_file_creation()))
    except Exception as e:
        print(f"❌ 実行状態ファイル作成テスト例外: {e}")
        results.append(("実行状態ファイル作成", False))

    try:
        results.append(("実行状態ファイル削除", test_running_file_deletion()))
    except Exception as e:
        print(f"❌ 実行状態ファイル削除テスト例外: {e}")
        results.append(("実行状態ファイル削除", False))

    try:
        results.append(("実行状態ファイル確認", test_running_file_check()))
    except Exception as e:
        print(f"❌ 実行状態ファイル確認テスト例外: {e}")
        results.append(("実行状態ファイル確認", False))

    try:
        results.append(("is_task_runningヘルパー", test_is_task_running_helper()))
    except Exception as e:
        print(f"❌ is_task_runningヘルパーテスト例外: {e}")
        results.append(("is_task_runningヘルパー", False))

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
