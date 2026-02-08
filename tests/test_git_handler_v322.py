#!/usr/bin/env python3
"""
git_handler v3.22 自動分割コミット機能のテスト
"""

import sys
from pathlib import Path

# パス追加
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from chaincrew.git_handler import (
    GitHandler,
    CommitGranularity,
    CommitDecision
)


def test_decide_commit_granularity_thresholds():
    """閾値変更のテスト"""
    print("=" * 60)
    print("閾値テスト（v3.22）")
    print("=" * 60)

    handler = GitHandler()

    # テストケース1: 10件 → TASK
    files_10 = [f"dir{i}/file{j}.py" for i in range(2) for j in range(5)]
    decision_10 = handler.decide_commit_granularity(files_10)
    assert decision_10.granularity == CommitGranularity.TASK, f"10件でTASK期待: {decision_10.granularity}"
    assert not decision_10.requires_human, "10件でrequires_human=False期待"
    print(f"✅ PASS: 10件 → {decision_10.granularity.value}")

    # テストケース2: 250件 → AUTO_SPLIT（v3.22新規）
    files_250 = [f"dir{i}/file{j}.py" for i in range(10) for j in range(25)]
    decision_250 = handler.decide_commit_granularity(files_250)
    assert decision_250.granularity == CommitGranularity.AUTO_SPLIT, f"250件でAUTO_SPLIT期待: {decision_250.granularity}"
    assert not decision_250.requires_human, "250件でrequires_human=False期待"
    assert len(decision_250.split_groups) > 0, "split_groupsが設定されている"
    print(f"✅ PASS: 250件 → {decision_250.granularity.value} ({len(decision_250.split_groups)}グループ)")

    # テストケース3: 600件 → MANUAL
    files_600 = [f"dir{i}/file{j}.py" for i in range(20) for j in range(30)]
    decision_600 = handler.decide_commit_granularity(files_600)
    assert decision_600.granularity == CommitGranularity.MANUAL, f"600件でMANUAL期待: {decision_600.granularity}"
    assert decision_600.requires_human, "600件でrequires_human=True期待"
    print(f"✅ PASS: 600件 → {decision_600.granularity.value}")

    print()
    print("結果: 3/3 テスト合格")
    return True


def test_group_files_by_directory():
    """ディレクトリグループ化のテスト"""
    print("=" * 60)
    print("ディレクトリグループ化テスト")
    print("=" * 60)

    handler = GitHandler()

    files = [
        "scripts/chaincrew/execution.py",
        "scripts/chaincrew/constants.py",
        "tests/test_something.py",
        "docs/readme.md",
        "scripts/other.py",
    ]

    groups = handler._group_files_by_directory(files)

    assert "scripts" in groups, "scriptsグループが存在する"
    assert "tests" in groups, "testsグループが存在する"
    assert "docs" in groups, "docsグループが存在する"
    assert len(groups["scripts"]) == 3, f"scriptsに3件期待: {len(groups['scripts'])}"
    assert len(groups["tests"]) == 1, f"testsに1件期待: {len(groups['tests'])}"
    assert len(groups["docs"]) == 1, f"docsに1件期待: {len(groups['docs'])}"

    print(f"✅ PASS: グループ化成功 - {list(groups.keys())}")
    print()
    print("結果: 1/1 テスト合格")
    return True


def test_notification_file_creation():
    """通知ファイル作成のテスト"""
    print("=" * 60)
    print("通知ファイル作成テスト")
    print("=" * 60)

    import json
    from pathlib import Path

    handler = GitHandler()

    # 600件超のファイルをシミュレート
    files = [f"dir{i}/file{j}.py" for i in range(20) for j in range(30)]
    dir_groups = handler._group_files_by_directory(files)

    # 通知ファイル作成
    handler._create_manual_commit_notification(files, dir_groups)

    # 確認
    notification_file = Path("/tmp/chaincrew_manual_commit_required.json")
    assert notification_file.exists(), "通知ファイルが作成されている"

    content = json.loads(notification_file.read_text())
    assert content["total_files"] == 600, f"total_files=600期待: {content['total_files']}"
    assert "groups" in content, "groupsが含まれている"
    assert "message" in content, "messageが含まれている"

    print(f"✅ PASS: 通知ファイル作成成功")
    print(f"   - total_files: {content['total_files']}")
    print(f"   - groups: {len(content['groups'])}グループ")

    # クリーンアップ
    notification_file.unlink()

    print()
    print("結果: 1/1 テスト合格")
    return True


def run_all_tests():
    """全テスト実行"""
    print()
    print("=" * 60)
    print("git_handler v3.22 単体テスト")
    print("=" * 60)
    print()

    results = []

    try:
        results.append(("閾値テスト", test_decide_commit_granularity_thresholds()))
    except Exception as e:
        print(f"❌ 閾値テスト例外: {e}")
        results.append(("閾値テスト", False))

    try:
        results.append(("グループ化テスト", test_group_files_by_directory()))
    except Exception as e:
        print(f"❌ グループ化テスト例外: {e}")
        results.append(("グループ化テスト", False))

    try:
        results.append(("通知ファイルテスト", test_notification_file_creation()))
    except Exception as e:
        print(f"❌ 通知ファイルテスト例外: {e}")
        results.append(("通知ファイルテスト", False))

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
