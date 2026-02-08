#!/usr/bin/env python3
"""
infraフロー専門エージェント設定のテスト

v3.20: infraフロー設計見直しに伴い作成

テスト対象:
1. infraフローに必要な専門エージェントが含まれている
2. 各エージェント定義ファイルが存在する
3. エージェントの連携が正しく設定されている
"""

import sys
from pathlib import Path

# パス追加
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from chaincrew.constants import FLOWS


def test_infra_flow_agents():
    """infraフローのエージェント構成テスト"""
    print("=" * 60)
    print("infraフローエージェント構成テスト")
    print("=" * 60)

    infra_flow = FLOWS.get("infra")
    assert infra_flow is not None, "infraフローが存在しない"
    print("✅ PASS: infraフロー存在確認")

    agents = infra_flow.get("agents", [])

    # 必須エージェントの確認
    required_agents = [
        "chaincrew-lead",       # 統括・方針決定
        "software-architect",   # アーキテクチャレビュー
        "flow-engineer",        # フロー設計・修正
        "component-developer",  # コンポーネント開発
        "test-engineer",        # テスト設計・実行
        "code-reviewer",        # コードレビュー
    ]

    for agent in required_agents:
        assert agent in agents, f"{agent}がinfraフローに含まれていない"
        print(f"✅ PASS: {agent}含む")

    print()
    print(f"結果: {len(required_agents)}/{len(required_agents)} テスト合格")
    return True


def test_agent_files_exist():
    """エージェント定義ファイルの存在確認テスト"""
    print("=" * 60)
    print("エージェント定義ファイル存在テスト")
    print("=" * 60)

    agents_path = Path(__file__).parent.parent / "agents"

    infra_agents = FLOWS.get("infra", {}).get("agents", [])

    passed = 0
    for agent in infra_agents:
        agent_file = agents_path / f"{agent}.md"
        if agent_file.exists():
            print(f"✅ PASS: {agent}.md 存在")
            passed += 1
        else:
            print(f"❌ FAIL: {agent}.md が存在しない")

    print()
    print(f"結果: {passed}/{len(infra_agents)} テスト合格")
    return passed == len(infra_agents)


def test_infra_flow_settings():
    """infraフローの設定値テスト"""
    print("=" * 60)
    print("infraフロー設定値テスト")
    print("=" * 60)

    infra_flow = FLOWS.get("infra")

    # max_turnsの確認（専門家追加に伴い50以上）
    max_turns = infra_flow.get("max_turns", 0)
    assert max_turns >= 50, f"max_turnsが50未満: {max_turns}"
    print(f"✅ PASS: max_turns = {max_turns} (>= 50)")

    # test_requiredの確認
    test_required = infra_flow.get("test_required", False)
    assert test_required == True, "test_requiredがTrueでない"
    print("✅ PASS: test_required = True")

    # test_gateの確認
    test_gate = infra_flow.get("test_gate", {})
    assert test_gate.get("must_execute") == True, "must_executeがTrueでない"
    assert test_gate.get("must_pass") == True, "must_passがTrueでない"
    assert test_gate.get("block_on_skip") == True, "block_on_skipがTrueでない"
    print("✅ PASS: test_gate設定確認")

    print()
    print("結果: 3/3 テスト合格")
    return True


def test_agent_roles():
    """エージェントの役割分担テスト"""
    print("=" * 60)
    print("エージェント役割分担テスト")
    print("=" * 60)

    infra_agents = FLOWS.get("infra", {}).get("agents", [])

    # 役割の確認（順序も重要）
    expected_order = [
        ("chaincrew-lead", "統括"),
        ("software-architect", "設計"),
        ("flow-engineer", "フロー"),
        ("component-developer", "開発"),
        ("test-engineer", "テスト"),
        ("code-reviewer", "レビュー"),
    ]

    for i, (agent, role) in enumerate(expected_order):
        if i < len(infra_agents) and infra_agents[i] == agent:
            print(f"✅ PASS: 位置{i+1}: {agent} ({role})")
        else:
            actual = infra_agents[i] if i < len(infra_agents) else "なし"
            print(f"❌ FAIL: 位置{i+1}: 期待={agent}, 実際={actual}")
            return False

    print()
    print(f"結果: {len(expected_order)}/{len(expected_order)} テスト合格")
    return True


def run_all_tests():
    """全テスト実行"""
    print()
    print("=" * 60)
    print("infraフロー設定 単体テスト")
    print("=" * 60)
    print()

    results = []

    try:
        results.append(("エージェント構成", test_infra_flow_agents()))
    except Exception as e:
        print(f"❌ エージェント構成テスト例外: {e}")
        results.append(("エージェント構成", False))

    try:
        results.append(("定義ファイル存在", test_agent_files_exist()))
    except Exception as e:
        print(f"❌ 定義ファイル存在テスト例外: {e}")
        results.append(("定義ファイル存在", False))

    try:
        results.append(("設定値確認", test_infra_flow_settings()))
    except Exception as e:
        print(f"❌ 設定値確認テスト例外: {e}")
        results.append(("設定値確認", False))

    try:
        results.append(("役割分担確認", test_agent_roles()))
    except Exception as e:
        print(f"❌ 役割分担確認テスト例外: {e}")
        results.append(("役割分担確認", False))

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
