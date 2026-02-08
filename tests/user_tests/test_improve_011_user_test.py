#!/usr/bin/env python3
"""
IMPROVE-011: /assign機構およびフロー設計全体の改善 - ユーザーテスト

このスクリプトはUserTestFrameworkを使用してテスト依頼を生成します。
"""

import sys
from pathlib import Path

# パス設定
BASE_PATH = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_PATH / "src"))

from chaincrew.validation.user_test_framework import UserTestFramework


def create_improve_011_test_request():
    """IMPROVE-011のユーザーテスト依頼を作成"""

    framework = UserTestFramework()

    # テスト項目の定義
    test_items = [
        # === フロー開始テスト ===
        "【フロー開始】粒度4以上のタスクを入力した際に[FLOW STARTED]メッセージが表示されるか",
        "【フロー開始】--start-flow オプションでフローが正しく開始されるか",
        "【フロー開始】pending_flow.jsonが正しく作成されるか確認",

        # === フェーズ進行テスト ===
        "【フェーズ進行】/flow-next {phase} コマンドで次フェーズに進めるか",
        "【フェーズ進行】依存フェーズが完了していない場合にブロックされるか",
        "【フェーズ進行】フェーズ完了時に[PHASE COMPLETE]メッセージが表示されるか",

        # === 強制誘導テスト ===
        "【強制誘導】next_phase_ready時に「/flow-next を実行せよ」のコンテキスト注入が行われるか",
        "【強制誘導】/flow-next以外のツール使用時に警告メッセージが表示されるか（BUG-009対応後）",
        "【強制誘導】Flow Manager判断待ち時に判断プロンプトが注入されるか",

        # === 失敗処理テスト ===
        "【失敗処理】on_failure=retry時にフェーズが再実行されるか",
        "【失敗処理】on_failure=rollback時に指定フェーズまで差し戻されるか",
        "【失敗処理】on_failure=escalate時にエスカレーションメッセージが表示されるか",
        "【失敗処理】max_retries超過時に適切なアクションが実行されるか",

        # === Flow Manager判断テスト ===
        "【Flow Manager】フェーズ完了時にflow_manager_request.jsonが作成されるか",
        "【Flow Manager】AIの判断結果（JSON）が正しく解析されるか",
        "【Flow Manager】continue判断時に次フェーズがready状態になるか",
        "【Flow Manager】rollback判断時に指定フェーズまで戻るか",

        # === Gate連携テスト ===
        "【Gate連携】Gateが設定されたフェーズでgate_checker.check_gateが呼ばれるか",
        "【Gate連携】Gate要件未達成時に[GATE-CHECK-FAILED]メッセージが表示されるか",
        "【Gate連携】Gate要件達成後にフェーズが進行するか",

        # === 状態管理テスト ===
        "【状態管理】状態ファイル（pending_flow.json）が正しく更新されるか",
        "【状態管理】ファイルロックが競合状態を防止しているか",
        "【状態管理】履歴（history）にイベントが正しく記録されるか",

        # === ユーザーテストフェーズ（IMPROVE-013）===
        "【user_test】task_type=featureで粒度4以上の場合にuser_testフェーズが含まれるか",
        "【user_test】テスト入力ファイルが自動生成されるか",
        "【user_test】自動継続カウンターがループ防止として機能するか",

        # === エラー処理テスト ===
        "【エラー処理】状態ファイル読み込みエラー時にフェールオープンで継続するか",
        "【エラー処理】Allocation YAML読み込み失敗時にデフォルトallocationが使用されるか",
        "【エラー処理】ロックタイムアウト時に適切なエラーログが出力されるか",
    ]

    record = framework.create_test_request(
        task_id="IMPROVE-011",
        phase="test",
        feature="/assign機構とフロー強制",
        files_changed=["src/chaincrew/hooks/flow_orchestrator.py"],
        test_items=test_items,
        forced=False,
        test_type="normal"
    )

    return record, framework


def main():
    """メイン実行"""
    record, framework = create_improve_011_test_request()

    # テスト依頼メッセージを出力
    message = framework.format_test_request_message(record)
    print(message)

    # テスト項目の詳細サマリー
    print("\n" + "=" * 60)
    print("テスト項目サマリー")
    print("=" * 60)

    categories = {
        "フロー開始": [],
        "フェーズ進行": [],
        "強制誘導": [],
        "失敗処理": [],
        "Flow Manager": [],
        "Gate連携": [],
        "状態管理": [],
        "user_test": [],
        "エラー処理": [],
    }

    for item in record.context.test_items:
        for cat in categories:
            if f"【{cat}】" in item:
                categories[cat].append(item.replace(f"【{cat}】", "").strip())
                break

    for cat, items in categories.items():
        if items:
            print(f"\n## {cat} ({len(items)}項目)")
            for i, item in enumerate(items, 1):
                print(f"  {i}. {item}")

    print("\n" + "=" * 60)
    print(f"テストID: {record.id}")
    print(f"総テスト項目数: {len(record.context.test_items)}")
    print("=" * 60)

    return record


if __name__ == "__main__":
    main()
