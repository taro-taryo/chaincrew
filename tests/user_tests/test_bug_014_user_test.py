#!/usr/bin/env python3
"""
BUG-014: キュー管理整合性チェック - ユーザーテスト

このスクリプトはUserTestFrameworkを使用してテスト依頼を生成します。
"""

import sys
from pathlib import Path

# パス設定
BASE_PATH = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_PATH / "src"))

from chaincrew.validation.user_test_framework import UserTestFramework


def create_bug_014_test_request():
    """BUG-014のユーザーテスト依頼を作成"""

    framework = UserTestFramework()

    # テスト項目の定義
    test_items = [
        # === US-001: セッション開始時の整合性チェック ===
        "【US-001】新しいセッション開始時に[QUEUE_CONSISTENCY]または[QUEUE_WARN]タグが出力されるか",
        "【US-001】セッション開始をブロックせずにチェックが完了するか（フェールセーフ動作）",
        "【US-001】チェック結果に修復件数・警告件数・所要時間が含まれるか",
    ]

    record = framework.create_test_request(
        task_id="BUG-014",
        phase="test",
        feature="キュー管理整合性チェック（session_start統合）",
        files_changed=[
            "src/chaincrew/hooks/queue_consistency.py",
            "src/chaincrew/hooks/session_start.py"
        ],
        test_items=test_items,
        forced=False,
        test_type="normal"
    )

    return record, framework


def main():
    """メイン実行"""
    record, framework = create_bug_014_test_request()

    # テスト依頼メッセージを出力
    message = framework.format_test_request_message(record)
    print(message)

    # テスト項目の詳細サマリー
    print("\n" + "=" * 60)
    print("テスト項目サマリー")
    print("=" * 60)

    print(f"\n## US-001: セッション開始時の整合性チェック ({len(record.context.test_items)}項目)")
    for i, item in enumerate(record.context.test_items, 1):
        # カテゴリタグを除去して表示
        display_item = item
        if "【US-001】" in item:
            display_item = item.replace("【US-001】", "").strip()
        print(f"  {i}. {display_item}")

    print("\n" + "=" * 60)
    print(f"テストID: {record.id}")
    print(f"総テスト項目数: {len(record.context.test_items)}")
    print("=" * 60)

    return record


if __name__ == "__main__":
    main()
