#!/usr/bin/env python3
"""
TEST_POLICY（グローバルテスト必須ポリシー）の単体テスト

v3.19: テスト必須ポリシー追加に伴い作成

テスト対象:
1. TEST_POLICY設定の正当性
2. テスト検出パターンの動作
3. コード変更フローの判定
"""

import sys
from pathlib import Path

# パス追加
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from chaincrew.constants import TEST_POLICY, FLOWS


def test_policy_structure():
    """TEST_POLICYの構造テスト"""
    print("=" * 60)
    print("TEST_POLICY構造テスト")
    print("=" * 60)

    # 必須キーの存在確認
    assert "enabled" in TEST_POLICY, "enabledキーが存在しない"
    assert "rules" in TEST_POLICY, "rulesキーが存在しない"
    assert "code_change_flows" in TEST_POLICY, "code_change_flowsキーが存在しない"
    assert "test_patterns" in TEST_POLICY, "test_patternsキーが存在しない"
    assert "error_messages" in TEST_POLICY, "error_messagesキーが存在しない"
    print("✅ PASS: 必須キー存在確認")

    # rulesの内容確認
    rules = TEST_POLICY["rules"]
    assert rules.get("test_for_changes") == True, "test_for_changesがTrueでない"
    assert rules.get("all_tests_must_pass") == True, "all_tests_must_passがTrueでない"
    assert rules.get("block_completion_on_failure") == True, "block_completion_on_failureがTrueでない"
    print("✅ PASS: ルール設定確認")

    # test_patternsの内容確認
    patterns = TEST_POLICY["test_patterns"]
    assert "pass_keywords" in patterns, "pass_keywordsが存在しない"
    assert "fail_keywords" in patterns, "fail_keywordsが存在しない"
    assert len(patterns["pass_keywords"]) > 0, "pass_keywordsが空"
    assert len(patterns["fail_keywords"]) > 0, "fail_keywordsが空"
    print("✅ PASS: テストパターン設定確認")

    print()
    print("結果: 3/3 テスト合格")
    return True


def test_code_change_flows():
    """コード変更フローの判定テスト"""
    print("=" * 60)
    print("コード変更フロー判定テスト")
    print("=" * 60)

    code_change_flows = TEST_POLICY.get("code_change_flows", [])

    # infraフローが含まれている
    assert "infra" in code_change_flows, "infraがcode_change_flowsに含まれていない"
    print("✅ PASS: infraフロー含む")

    # feasibilityフローが含まれている
    assert "feasibility" in code_change_flows, "feasibilityがcode_change_flowsに含まれていない"
    print("✅ PASS: feasibilityフロー含む")

    # contentフローは含まれていない（コード変更ではない）
    assert "content" not in code_change_flows, "contentがcode_change_flowsに含まれている（不正）"
    print("✅ PASS: contentフロー含まない（正常）")

    # researchフローは含まれていない
    assert "research" not in code_change_flows, "researchがcode_change_flowsに含まれている（不正）"
    print("✅ PASS: researchフロー含まない（正常）")

    # 全てのcode_change_flowsがFLOWSに存在する
    for flow in code_change_flows:
        assert flow in FLOWS, f"{flow}がFLOWSに存在しない"
    print("✅ PASS: 全code_change_flowsがFLOWSに存在")

    print()
    print("結果: 5/5 テスト合格")
    return True


def test_pass_keyword_detection():
    """テスト合格キーワード検出テスト"""
    print("=" * 60)
    print("テスト合格キーワード検出テスト")
    print("=" * 60)

    pass_keywords = TEST_POLICY.get("test_patterns", {}).get("pass_keywords", [])

    # テストケース
    test_cases = [
        ("全テスト合格しました", True),
        ("テスト合格: 10/10", True),
        ("PASS: All tests passed", True),
        ("成功: テスト完了", True),
        ("結果: OK", True),
        ("テストを実行中...", False),
        ("何も実行しませんでした", False),
    ]

    passed = 0
    for text, expected in test_cases:
        has_pass = any(kw in text for kw in pass_keywords)
        if has_pass == expected:
            print(f"✅ PASS: '{text[:30]}...' → {has_pass}")
            passed += 1
        else:
            print(f"❌ FAIL: '{text[:30]}...' 期待={expected}, 実際={has_pass}")

    print()
    print(f"結果: {passed}/{len(test_cases)} テスト合格")
    return passed == len(test_cases)


def test_fail_keyword_detection():
    """テスト失敗キーワード検出テスト"""
    print("=" * 60)
    print("テスト失敗キーワード検出テスト")
    print("=" * 60)

    fail_keywords = TEST_POLICY.get("test_patterns", {}).get("fail_keywords", [])

    # テストケース
    test_cases = [
        ("テスト失敗: 3件のエラー", True),
        ("FAIL: Test case failed", True),
        ("エラー: 予期しない例外", True),
        ("失敗しました", True),
        ("結果: NG", True),
        ("テスト合格しました", False),
        ("成功: 全て完了", False),
    ]

    passed = 0
    for text, expected in test_cases:
        has_fail = any(kw in text for kw in fail_keywords)
        if has_fail == expected:
            print(f"✅ PASS: '{text[:30]}...' → {has_fail}")
            passed += 1
        else:
            print(f"❌ FAIL: '{text[:30]}...' 期待={expected}, 実際={has_fail}")

    print()
    print(f"結果: {passed}/{len(test_cases)} テスト合格")
    return passed == len(test_cases)


def test_error_messages():
    """エラーメッセージ設定テスト"""
    print("=" * 60)
    print("エラーメッセージ設定テスト")
    print("=" * 60)

    error_messages = TEST_POLICY.get("error_messages", {})

    # no_testメッセージ
    assert "no_test" in error_messages, "no_testメッセージが存在しない"
    assert "test" in error_messages["no_test"].lower(), "no_testメッセージに「test」が含まれていない"
    print(f"✅ PASS: no_testメッセージ設定")

    # test_failedメッセージ
    assert "test_failed" in error_messages, "test_failedメッセージが存在しない"
    assert "pass" in error_messages["test_failed"].lower(), "test_failedメッセージに「pass」が含まれていない"
    print(f"✅ PASS: test_failedメッセージ設定")

    print()
    print("結果: 2/2 テスト合格")
    return True


def run_all_tests():
    """全テスト実行"""
    print()
    print("=" * 60)
    print("TEST_POLICY 単体テスト")
    print("=" * 60)
    print()

    results = []

    try:
        results.append(("構造テスト", test_policy_structure()))
    except Exception as e:
        print(f"❌ 構造テスト例外: {e}")
        results.append(("構造テスト", False))

    try:
        results.append(("コード変更フロー判定", test_code_change_flows()))
    except Exception as e:
        print(f"❌ コード変更フロー判定テスト例外: {e}")
        results.append(("コード変更フロー判定", False))

    try:
        results.append(("合格キーワード検出", test_pass_keyword_detection()))
    except Exception as e:
        print(f"❌ 合格キーワード検出テスト例外: {e}")
        results.append(("合格キーワード検出", False))

    try:
        results.append(("失敗キーワード検出", test_fail_keyword_detection()))
    except Exception as e:
        print(f"❌ 失敗キーワード検出テスト例外: {e}")
        results.append(("失敗キーワード検出", False))

    try:
        results.append(("エラーメッセージ設定", test_error_messages()))
    except Exception as e:
        print(f"❌ エラーメッセージ設定テスト例外: {e}")
        results.append(("エラーメッセージ設定", False))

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
