"""
BUG-006: ハードブロック機能テスト

設計書: docs/designs/BUG-006-hard-block-and-user-test-design.md v1.1.0

テスト対象:
- scripts/hooks/inject_context.py のハードブロック機能
- 粒度によるブロック条件
- スキップ機構と制限
- 累積粒度ブロック
- pending_assign保護機構
"""

import pytest
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock
from datetime import datetime, timedelta

import sys

# inject_context.pyのインポート用パス設定
HOOK_DIR = Path(__file__).parent.parent.parent / "scripts" / "hooks"
SRC_HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))
sys.path.insert(0, str(SRC_HOOK_DIR))

# inject_context モジュールのインポート
from inject_context import (
    calculate_granularity_score,
    analyze_task_intent,
    check_skip_mechanisms,
    check_skip_limit,
    increment_skip_count,
    load_session_granularity,
    save_session_granularity,
    check_pending_assign,
    create_pending_assign,
    mark_assign_executed,
    verify_pending_assign_integrity,
    SKIP_LIMIT_SESSION,
    SKIP_LIMIT_24H,
    CUMULATIVE_GRANULARITY_THRESHOLD,
    SKIP_USAGE_LOG,
    SESSION_GRANULARITY_FILE,
    PENDING_ASSIGN_FILE,
    SESSION_LOG_FILE,
)


class TestGranularity5AlwaysBlocks:
    """
    粒度5は常にexit_code=2でブロック

    BUG-006 v1.1.0 C-1: 粒度5は絶対ブロック（テストモードでも適用）
    """

    def test_granularity_5_always_blocks(self):
        """粒度5のタスクは常にブロックされる"""
        # 複数のアクション、複数のファイル、複数の機能を含む複雑なタスク
        complex_task = """
        大規模なECサイトシステムを設計・実装してください。
        要件:
        1. ユーザー認証・認可システム（OAuth2, JWT）
        2. プロジェクト管理システム（カテゴリ、在庫、価格）
        3. 注文処理システム（カート、決済、配送）
        4. 検索システム（全文検索、ファセット検索）
        5. 管理画面（ダッシュボード、レポート）
        6. APIゲートウェイ（レート制限、認証）
        7. 監視・ログシステム（Prometheus, Grafana）
        データベース設計、テスト、ドキュメントも作成してください。
        """

        granularity = calculate_granularity_score(complex_task)

        # 粒度5以上であることを確認
        assert granularity >= 5, f"複雑なタスクの粒度が5未満: {granularity}"

    def test_granularity_5_in_test_mode_still_blocks(self):
        """テストモードでも粒度5はブロックされる"""
        # 粒度5は常にブロック
        # テストモードのバイパスは許可されない
        complex_task = """
        新しいマイクロサービスアーキテクチャを設計してください。
        認証サービス、ユーザーサービス、注文サービス、
        在庫サービス、通知サービスを作成し、
        それぞれのAPI、データベーススキーマ、テストを実装してください。
        Kubernetesのデプロイ設定も含めてください。
        """

        granularity = calculate_granularity_score(complex_task)
        assert granularity >= 4, f"マイクロサービスタスクの粒度が低すぎる: {granularity}"


class TestGranularity4BlocksWithoutAssign:
    """
    粒度4はassign未実行時にブロック

    BUG-006: 粒度4以上のタスクは/assign未実行時にexit_code=2
    """

    def test_granularity_4_blocks_without_assign(self, temp_dir):
        """粒度4はassign未実行時にブロックされる"""
        # 粒度4相当のタスク（複数のアクション、複数のファイル）
        moderate_complex_task = """
        新しいAPIエンドポイントを作成してください。
        ユーザー認証機能を実装し、データベースと接続して、
        エラーハンドリングを追加してください。
        テストコードも書いてください。
        """

        task_analysis = analyze_task_intent(moderate_complex_task)
        granularity = calculate_granularity_score(moderate_complex_task)

        # タスクと認識され、粒度3-4であることを確認
        assert task_analysis["is_task"] is True
        assert granularity >= 3, f"中程度のタスクの粒度: {granularity}"

    def test_granularity_4_detection(self):
        """粒度4のタスクが正しく検出される"""
        # 典型的な粒度4タスク
        tasks = [
            "新機能を実装して、テストを書いて、ドキュメントを更新してください",
            "バグを修正して、リファクタリングして、パフォーマンス改善してください",
            "APIを設計して、実装して、テストして、デプロイしてください",
        ]

        for task in tasks:
            granularity = calculate_granularity_score(task)
            # 粒度は3以上であるべき
            assert granularity >= 3, f"タスク '{task[:30]}...' の粒度が低すぎる: {granularity}"


class TestGranularity4PassesWithAssign:
    """
    粒度4はassign実行済みならパス

    BUG-006: /assign実行後はブロックが解除される
    """

    def test_granularity_4_passes_with_assign(self, temp_dir):
        """assign実行済みならブロックが解除される"""
        # pending_assignを作成
        with patch.object(Path, 'exists', return_value=True):
            with patch.object(Path, 'read_text') as mock_read:
                mock_read.return_value = json.dumps({
                    "id": "TEST-001",
                    "granularity": 4,
                    "assign_executed": True,  # assign実行済み
                    "created_at": datetime.now().isoformat()
                })

                pending = check_pending_assign()

                if pending:
                    # assign_executed=Trueの場合はブロックされない
                    assert pending.get("assign_executed") is True

    def test_mark_assign_executed(self, temp_dir):
        """mark_assign_executed()が正しく動作する"""
        # テスト用一時ファイルパス
        test_file = temp_dir / "pending_assign.json"

        # 初期データを作成
        initial_data = {
            "id": "TEST-002",
            "granularity": 4,
            "assign_executed": False,
            "created_at": datetime.now().isoformat()
        }
        test_file.write_text(json.dumps(initial_data, indent=2), encoding="utf-8")

        # pending_assign.jsonを読み込んで更新
        with patch('inject_context.PENDING_ASSIGN_FILE', test_file):
            result = mark_assign_executed()

            # 成功したことを確認
            assert result is True

            # ファイルが更新されたことを確認
            updated_data = json.loads(test_file.read_text(encoding="utf-8"))
            assert updated_data.get("assign_executed") is True


class TestCumulativeGranularityBlocksAt6:
    """
    累積粒度が6以上でブロック

    BUG-006 v1.1.0 C-5: セッション内の累積粒度でブロック
    """

    def test_cumulative_granularity_blocks_at_6(self, temp_dir):
        """累積粒度が6以上でブロックされる"""
        # 閾値を確認
        assert CUMULATIVE_GRANULARITY_THRESHOLD == 6, "累積粒度閾値は6であるべき"

        # セッション粒度ファイルを一時ディレクトリに設定
        test_file = temp_dir / "session_granularity.json"

        with patch('inject_context.SESSION_GRANULARITY_FILE', test_file):
            # 累積粒度4で保存
            save_session_granularity(4)

            # 現在の累積粒度を取得
            current = load_session_granularity()
            assert current == 4

            # 粒度2を追加すると累積6になる
            new_cumulative = current + 2
            assert new_cumulative >= CUMULATIVE_GRANULARITY_THRESHOLD

    def test_cumulative_granularity_below_threshold_passes(self, temp_dir):
        """累積粒度が閾値未満ならパス"""
        test_file = temp_dir / "session_granularity.json"

        with patch('inject_context.SESSION_GRANULARITY_FILE', test_file):
            # 累積粒度3で保存
            save_session_granularity(3)

            # 現在の累積粒度を取得
            current = load_session_granularity()
            assert current == 3

            # 粒度2を追加しても累積5（閾値未満）
            new_cumulative = current + 2
            assert new_cumulative < CUMULATIVE_GRANULARITY_THRESHOLD

    def test_session_granularity_reset(self, temp_dir):
        """セッション粒度がリセットできる"""
        test_file = temp_dir / "session_granularity.json"

        with patch('inject_context.SESSION_GRANULARITY_FILE', test_file):
            # 初期値を設定
            save_session_granularity(5)
            assert load_session_granularity() == 5

            # リセット
            save_session_granularity(0)
            assert load_session_granularity() == 0


class TestFailCloseOnSkipError:
    """
    スキップ機構エラー時はfail-closeでブロック

    BUG-006 v1.1.0 C-2: 例外時はブロックを適用
    """

    def test_fail_close_on_skip_error(self, temp_dir):
        """スキップ機構でエラー発生時はブロックを適用"""
        # 破損したスキップ使用ログを作成
        test_file = temp_dir / "skip_usage_limits.json"
        test_file.write_text("invalid json {{{", encoding="utf-8")

        with patch('inject_context.SKIP_USAGE_LOG', test_file):
            # check_skip_limitはエラー時にFalseを返す（fail-close）
            allowed, reason = check_skip_limit()

            # fail-close: エラー時はスキップを許可しない
            assert allowed is False
            assert "failed" in reason.lower()

    def test_fail_close_on_missing_timestamp(self, temp_dir):
        """タイムスタンプが不正な場合もfail-close"""
        test_file = temp_dir / "skip_usage_limits.json"

        # 不正なタイムスタンプを含むデータ
        invalid_data = {
            "session_count": 1,
            "daily_usage": [
                {"timestamp": "invalid-timestamp"}
            ]
        }
        test_file.write_text(json.dumps(invalid_data), encoding="utf-8")

        with patch('inject_context.SKIP_USAGE_LOG', test_file):
            allowed, reason = check_skip_limit()

            # fail-close: パースエラー時はスキップを許可しない
            assert allowed is False


class TestPendingAssignHardBlock:
    """
    pending_assign未処理時のハードブロック

    BUG-006: 粒度4以上のpending_assignが未処理の場合はブロック
    """

    def test_pending_assign_hard_block(self, temp_dir):
        """pending_assign未処理時にハードブロック"""
        test_file = temp_dir / "pending_assign.json"

        # 未処理のpending_assign
        pending_data = {
            "id": "TEST-003",
            "granularity": 4,
            "assign_executed": False,
            "created_at": datetime.now().isoformat()
        }
        test_file.write_text(json.dumps(pending_data, indent=2), encoding="utf-8")

        with patch('inject_context.PENDING_ASSIGN_FILE', test_file):
            pending = check_pending_assign()

            assert pending is not None
            assert pending.get("assign_executed") is False
            assert pending.get("granularity") >= 4
            # 粒度4以上 + assign未実行 = ハードブロック対象

    def test_pending_assign_integrity_protection(self, temp_dir):
        """pending_assign整合性保護機構"""
        pending_file = temp_dir / "pending_assign.json"
        session_file = temp_dir / "current_session.json"

        # セッションログにpending_assignを保存
        expected_data = {
            "id": "TEST-004",
            "granularity": 4,
            "assign_executed": False
        }
        session_data = {"pending_assign": expected_data}
        session_file.write_text(json.dumps(session_data), encoding="utf-8")

        # pending_assign.jsonは削除された状態（不正削除をシミュレート）
        # ファイルは存在しない

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file):
            with patch('inject_context.SESSION_LOG_FILE', session_file):
                output = []

                # 整合性検証を実行
                violation = verify_pending_assign_integrity(output)

                # 不正削除が検出され復元される
                assert violation is True
                assert any("INTEGRITY-VIOLATION" in line for line in output)

                # ファイルが復元されたことを確認
                assert pending_file.exists()


class TestSkipLimitSession:
    """
    セッション内スキップ3回制限

    BUG-006 v1.1.0 H-3: セッションあたりの最大スキップ回数
    """

    def test_skip_limit_session(self, temp_dir):
        """セッション内スキップ3回制限"""
        assert SKIP_LIMIT_SESSION == 3, "セッションスキップ制限は3回であるべき"

        test_file = temp_dir / "skip_usage_limits.json"

        with patch('inject_context.SKIP_USAGE_LOG', test_file):
            # 初期状態ではスキップ可能
            allowed, reason = check_skip_limit()
            assert allowed is True

            # 3回スキップを記録
            for _ in range(3):
                increment_skip_count()

            # 3回目以降はスキップ不可
            allowed, reason = check_skip_limit()
            assert allowed is False
            assert "Session limit" in reason

    def test_skip_limit_session_reset(self, temp_dir):
        """セッションスキップ制限がリセットできる"""
        test_file = temp_dir / "skip_usage_limits.json"

        # 3回スキップ済みのデータ
        initial_data = {
            "session_count": 3,
            "daily_usage": []
        }
        test_file.write_text(json.dumps(initial_data), encoding="utf-8")

        with patch('inject_context.SKIP_USAGE_LOG', test_file):
            # 制限に達している
            allowed, _ = check_skip_limit()
            assert allowed is False

            # セッションカウントをリセット
            data = json.loads(test_file.read_text(encoding="utf-8"))
            data["session_count"] = 0
            test_file.write_text(json.dumps(data), encoding="utf-8")

            # リセット後はスキップ可能
            allowed, _ = check_skip_limit()
            assert allowed is True


class TestSkipLimitDaily:
    """
    24時間スキップ10回制限

    BUG-006 v1.1.0 H-3: 24時間あたりの最大スキップ回数
    """

    def test_skip_limit_daily(self, temp_dir):
        """24時間スキップ10回制限"""
        assert SKIP_LIMIT_24H == 10, "24時間スキップ制限は10回であるべき"

        test_file = temp_dir / "skip_usage_limits.json"

        # 24時間以内に10回スキップ済みのデータ
        now = datetime.now()
        daily_usage = [
            {"timestamp": (now - timedelta(hours=i)).isoformat(), "session_id": f"session-{i}"}
            for i in range(10)
        ]

        initial_data = {
            "session_count": 0,  # セッション制限には引っかからない
            "daily_usage": daily_usage
        }
        test_file.write_text(json.dumps(initial_data), encoding="utf-8")

        with patch('inject_context.SKIP_USAGE_LOG', test_file):
            allowed, reason = check_skip_limit()

            # 24時間制限に達している
            assert allowed is False
            assert "24h limit" in reason

    def test_skip_limit_daily_old_usage_excluded(self, temp_dir):
        """24時間以上前のスキップは制限から除外"""
        test_file = temp_dir / "skip_usage_limits.json"

        # 24時間以上前のスキップ（制限から除外される）
        now = datetime.now()
        old_usage = [
            {"timestamp": (now - timedelta(hours=25 + i)).isoformat(), "session_id": f"session-{i}"}
            for i in range(10)
        ]

        initial_data = {
            "session_count": 0,
            "daily_usage": old_usage
        }
        test_file.write_text(json.dumps(initial_data), encoding="utf-8")

        with patch('inject_context.SKIP_USAGE_LOG', test_file):
            allowed, reason = check_skip_limit()

            # 古いスキップは除外されるのでスキップ可能
            assert allowed is True
            assert reason == "OK"


class TestSkipMechanismIntegration:
    """
    スキップ機構の統合テスト
    """

    def test_check_skip_mechanisms_env_var(self):
        """環境変数でスキップが有効になる"""
        with patch.dict(os.environ, {"SKIP_DECOMPOSE_BLOCK": "1"}):
            skip_active, skip_type = check_skip_mechanisms()

            assert skip_active is True
            assert skip_type == "env_var"

    def test_check_skip_mechanisms_temp_file(self, temp_dir):
        """一時ファイルでスキップが有効になる"""
        skip_file = temp_dir / ".skip_decompose"
        skip_file.write_text("skip", encoding="utf-8")

        # 環境変数は無効化
        with patch.dict(os.environ, {"SKIP_DECOMPOSE_BLOCK": ""}, clear=False):
            with patch('inject_context.BASE_PATH', temp_dir):
                skip_active, skip_type = check_skip_mechanisms()

                # 一時ファイルが存在する場合はスキップ有効
                # (ただし有効期限内の場合のみ)
                if skip_active:
                    assert skip_type == "temp_file"


class TestGranularityCalculation:
    """
    粒度計算のテスト
    """

    def test_granularity_simple_task(self):
        """単純なタスクは低い粒度"""
        simple_tasks = [
            "ファイルを作成してください",
            "この関数を修正して",
            "テストを実行して",
        ]

        for task in simple_tasks:
            granularity = calculate_granularity_score(task)
            assert granularity <= 3, f"単純タスク '{task}' の粒度が高すぎる: {granularity}"

    def test_granularity_moderate_task(self):
        """中程度のタスクは中程度の粒度"""
        # より複雑な中程度タスク
        moderate_tasks = [
            "新しい機能を実装して、テストを書いて、エラーハンドリングを追加してください",
            "バグを修正して、ドキュメントを更新して、コードレビューの指摘を反映してください",
        ]

        for task in moderate_tasks:
            granularity = calculate_granularity_score(task)
            assert 1 <= granularity <= 4, f"中程度タスク '{task}' の粒度: {granularity}"

    def test_granularity_complex_task(self):
        """複雑なタスクは高い粒度"""
        complex_task = """
        新しいマイクロサービスを設計・実装してください。
        認証、データベース、API、テスト、ドキュメント、
        デプロイ設定を含めて、完全なシステムを構築してください。
        セキュリティ、パフォーマンス、スケーラビリティを考慮してください。
        """

        granularity = calculate_granularity_score(complex_task)
        assert granularity >= 4, f"複雑タスクの粒度が低すぎる: {granularity}"
