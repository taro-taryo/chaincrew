#!/usr/bin/env python3
"""
DualInstanceExecutor 単体テスト

v3.18: テストゲート必須化に伴い作成
"""

import asyncio
import sys
from pathlib import Path

# パス追加
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from chaincrew.dual_instance_executor import (
    DualInstanceExecutor,
    RoundResult,
    DualInstanceResult
)


def test_convergence_detection():
    """収束判定のテスト"""
    executor = DualInstanceExecutor()

    # 収束するケース
    test_cases_converge = [
        ("LGTM", True, "Reviewer承認"),
        ("この成果物は問題なし。素晴らしい。", True, "Reviewer承認"),
        ("OK", True, "Reviewer承認"),
        ("承認します", True, "Reviewer承認"),
        ("修正不要です", True, "Reviewer承認"),
        ("完成しています", True, "Reviewer承認"),
        ("OK", True, "Reviewer承認"),  # 短いフィードバック
    ]

    # 収束しないケース
    test_cases_not_converge = [
        ("致命的な問題があります。全て書き直してください。", False, "重大な問題検出"),
        ("構造的問題があり、根本的な見直しが必要です。", False, "重大な問題検出"),
        ("全面的に書き直しが必要です。", False, "重大な問題検出"),
    ]

    print("=" * 60)
    print("収束判定テスト")
    print("=" * 60)

    passed = 0
    failed = 0

    for feedback, expected_converge, expected_reason_contains in test_cases_converge + test_cases_not_converge:
        converged, reason = executor._check_convergence(feedback)

        if converged == expected_converge and expected_reason_contains in reason:
            print(f"✅ PASS: '{feedback[:30]}...' → converged={converged}")
            passed += 1
        else:
            print(f"❌ FAIL: '{feedback[:30]}...'")
            print(f"   期待: converged={expected_converge}, reason含む '{expected_reason_contains}'")
            print(f"   実際: converged={converged}, reason='{reason}'")
            failed += 1

    print()
    print(f"結果: {passed}/{passed + failed} テスト合格")
    return failed == 0


def test_prompt_building():
    """プロンプト構築のテスト"""
    executor = DualInstanceExecutor()

    print("=" * 60)
    print("プロンプト構築テスト")
    print("=" * 60)

    # Producer Round 1
    prompt1 = executor._build_producer_prompt(
        task="記事を書け",
        context="AIに関する記事",
        round_number=1,
        previous_feedback=""
    )
    assert "Producer" in prompt1
    assert "記事を書け" in prompt1
    print("✅ PASS: Producer Round 1 プロンプト構築")

    # Producer Round 2+
    prompt2 = executor._build_producer_prompt(
        task="記事を書け",
        context="AIに関する記事",
        round_number=2,
        previous_feedback="もっと具体的に"
    )
    assert "もっと具体的に" in prompt2
    assert "改善版" in prompt2
    print("✅ PASS: Producer Round 2+ プロンプト構築")

    # Reviewer
    prompt3 = executor._build_reviewer_prompt(
        task="記事を書け",
        producer_output="AIは素晴らしい技術です。",
        round_number=1
    )
    assert "Reviewer" in prompt3
    assert "批評" in prompt3
    assert "LGTM" in prompt3
    print("✅ PASS: Reviewer プロンプト構築")

    print()
    print("結果: 3/3 テスト合格")
    return True


def test_directory_creation():
    """ディレクトリ作成のテスト"""
    executor = DualInstanceExecutor()

    print("=" * 60)
    print("ディレクトリ作成テスト")
    print("=" * 60)

    test_task_id = "test_dual_instance_001"

    # 掛け合いディレクトリ
    dual_dir = executor._get_dual_instance_dir(test_task_id)
    assert dual_dir.exists()
    print(f"✅ PASS: 掛け合いディレクトリ作成 {dual_dir}")

    # ラウンドディレクトリ
    round_dir = executor._get_round_dir(test_task_id, 1)
    assert round_dir.exists()
    assert "round_001" in str(round_dir)
    print(f"✅ PASS: ラウンドディレクトリ作成 {round_dir}")

    print()
    print("結果: 2/2 テスト合格")
    return True


def test_file_save():
    """ファイル保存のテスト"""
    executor = DualInstanceExecutor()

    print("=" * 60)
    print("ファイル保存テスト")
    print("=" * 60)

    test_task_id = "test_dual_instance_002"

    # Producer出力保存
    producer_path = executor._save_producer_output(
        task_id=test_task_id,
        round_number=1,
        output="テストProducer出力"
    )
    assert producer_path.exists()
    assert "テストProducer出力" in producer_path.read_text()
    print(f"✅ PASS: Producer出力保存 {producer_path}")

    # Reviewerフィードバック保存
    reviewer_path = executor._save_reviewer_feedback(
        task_id=test_task_id,
        round_number=1,
        feedback="テストReviewerフィードバック"
    )
    assert reviewer_path.exists()
    assert "テストReviewerフィードバック" in reviewer_path.read_text()
    print(f"✅ PASS: Reviewerフィードバック保存 {reviewer_path}")

    # メタ情報保存
    round_result = RoundResult(
        round_number=1,
        producer_output="テストProducer出力",
        reviewer_feedback="テストReviewerフィードバック",
        is_converged=False,
        convergence_reason="テスト",
        duration_seconds=1.5
    )
    meta_path = executor._save_round_meta(
        task_id=test_task_id,
        round_number=1,
        result=round_result
    )
    assert meta_path.exists()
    print(f"✅ PASS: メタ情報保存 {meta_path}")

    print()
    print("結果: 3/3 テスト合格")
    return True


def run_all_tests():
    """全テスト実行"""
    print()
    print("=" * 60)
    print("DualInstanceExecutor 単体テスト")
    print("=" * 60)
    print()

    results = []

    try:
        results.append(("収束判定", test_convergence_detection()))
    except Exception as e:
        print(f"❌ 収束判定テスト例外: {e}")
        results.append(("収束判定", False))

    try:
        results.append(("プロンプト構築", test_prompt_building()))
    except Exception as e:
        print(f"❌ プロンプト構築テスト例外: {e}")
        results.append(("プロンプト構築", False))

    try:
        results.append(("ディレクトリ作成", test_directory_creation()))
    except Exception as e:
        print(f"❌ ディレクトリ作成テスト例外: {e}")
        results.append(("ディレクトリ作成", False))

    try:
        results.append(("ファイル保存", test_file_save()))
    except Exception as e:
        print(f"❌ ファイル保存テスト例外: {e}")
        results.append(("ファイル保存", False))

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
