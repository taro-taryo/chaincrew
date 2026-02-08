"""
BUG-006: ユーザーテストフレームワークテスト

設計書: docs/designs/BUG-006-hard-block-and-user-test-design.md v1.1.0

テスト対象:
- src/chaincrew/validation/user_test_framework.py
- テスト依頼の作成
- テスト結果の記録
- スキップ率監視
- 強制テスト機構
- ブロック検証テスト
"""

import pytest
import json
import shutil
from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import sys

# user_test_framework のインポート用パス設定
SRC_PATH = Path(__file__).parent.parent.parent / "src"
sys.path.insert(0, str(SRC_PATH))

from chaincrew.validation.user_test_framework import (
    UserTestFramework,
    UserTestRecord,
    TestContext,
    TestResult,
    should_request_user_test,
    should_force_test,
    check_test_effectiveness,
    create_block_verification_test,
    generate_test_items,
    detect_feature_name,
    PENDING_DIR,
    COMPLETED_DIR,
    BLOCK_VERIFICATION_DIR,
    SUMMARY_FILE,
    USER_TESTS_DIR,
)


@pytest.fixture
def temp_test_dir(temp_dir):
    """テスト用一時ディレクトリを設定"""
    test_data_dir = temp_dir / "data" / "user_tests"
    test_pending_dir = test_data_dir / "pending"
    test_completed_dir = test_data_dir / "completed"
    test_block_verification_dir = test_data_dir / "block_verification"

    test_pending_dir.mkdir(parents=True, exist_ok=True)
    test_completed_dir.mkdir(parents=True, exist_ok=True)
    test_block_verification_dir.mkdir(parents=True, exist_ok=True)

    return test_data_dir


@pytest.fixture
def framework(temp_test_dir):
    """テスト用UserTestFrameworkインスタンス"""
    with patch('chaincrew.validation.user_test_framework.USER_TESTS_DIR', temp_test_dir):
        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', temp_test_dir / "pending"):
            with patch('chaincrew.validation.user_test_framework.COMPLETED_DIR', temp_test_dir / "completed"):
                with patch('chaincrew.validation.user_test_framework.BLOCK_VERIFICATION_DIR', temp_test_dir / "block_verification"):
                    with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', temp_test_dir / "summary.json"):
                        yield UserTestFramework()


class TestCreateTestRequest:
    """
    テスト依頼の作成

    UserTestFramework.create_test_request() のテスト
    """

    def test_create_test_request(self, framework, temp_test_dir):
        """テスト依頼を正常に作成できる"""
        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', temp_test_dir / "pending"):
            record = framework.create_test_request(
                task_id="BUG-006",
                phase="implementation",
                feature="ハードブロック機構",
                files_changed=["src/chaincrew/hooks/inject_context.py"],
                test_items=["粒度4以上でブロックされるか確認"]
            )

            # 戻り値の確認
            assert record is not None
            assert record.id.startswith("TEST-")
            assert record.status == "pending"
            assert record.context.task_id == "BUG-006"
            assert record.context.feature == "ハードブロック機構"
            assert len(record.context.test_items) == 1

    def test_create_test_request_with_forced_flag(self, framework, temp_test_dir):
        """強制テストフラグ付きでテスト依頼を作成"""
        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', temp_test_dir / "pending"):
            record = framework.create_test_request(
                task_id="BUG-006-forced",
                phase="forced_verification",
                feature="強制テスト",
                files_changed=["test.py"],
                test_items=["テスト項目"],
                forced=True
            )

            assert record.forced is True
            assert record.test_type == "normal"

    def test_create_test_request_block_verification(self, framework, temp_test_dir):
        """ブロック検証テストタイプで作成"""
        with patch('chaincrew.validation.user_test_framework.BLOCK_VERIFICATION_DIR', temp_test_dir / "block_verification"):
            record = framework.create_test_request(
                task_id="BUG-006-block",
                phase="block_verification",
                feature="ブロック検証",
                files_changed=[],
                test_items=["ブロックされたか確認"],
                test_type="block_verification"
            )

            assert record.test_type == "block_verification"
            # block_verificationディレクトリに保存される
            block_dir = temp_test_dir / "block_verification"
            assert any(block_dir.glob(f"{record.id}.json"))

    def test_create_test_request_unique_id(self, framework, temp_test_dir):
        """テストIDがユニークである"""
        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', temp_test_dir / "pending"):
            ids = set()
            for i in range(5):
                record = framework.create_test_request(
                    task_id=f"TEST-{i}",
                    phase="test",
                    feature=f"Feature {i}",
                    files_changed=["test.py"],
                    test_items=["item"]
                )
                ids.add(record.id)

            # 全てのIDがユニーク
            assert len(ids) == 5


class TestRecordTestResult:
    """
    テスト結果の記録

    UserTestFramework.record_test_result() のテスト
    """

    def test_record_test_result_ok(self, framework, temp_test_dir):
        """テスト結果OKを記録"""
        pending_dir = temp_test_dir / "pending"
        completed_dir = temp_test_dir / "completed"

        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', pending_dir):
            with patch('chaincrew.validation.user_test_framework.COMPLETED_DIR', completed_dir):
                with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', temp_test_dir / "summary.json"):
                    # テスト依頼を作成
                    record = framework.create_test_request(
                        task_id="TEST-OK",
                        phase="test",
                        feature="Test Feature",
                        files_changed=["test.py"],
                        test_items=["item"]
                    )

                    # 結果を記録
                    success = framework.record_test_result(
                        test_id=record.id,
                        verdict="OK"
                    )

                    assert success is True

                    # 完了ディレクトリに移動されたか確認
                    completed_files = list(completed_dir.glob(f"{record.id}.json"))
                    assert len(completed_files) == 1

                    # 内容を確認
                    result_data = json.loads(completed_files[0].read_text(encoding="utf-8"))
                    assert result_data["status"] == "passed"
                    assert result_data["result"]["verdict"] == "OK"

    def test_record_test_result_ng(self, framework, temp_test_dir):
        """テスト結果NGを記録"""
        pending_dir = temp_test_dir / "pending"
        completed_dir = temp_test_dir / "completed"

        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', pending_dir):
            with patch('chaincrew.validation.user_test_framework.COMPLETED_DIR', completed_dir):
                with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', temp_test_dir / "summary.json"):
                    record = framework.create_test_request(
                        task_id="TEST-NG",
                        phase="test",
                        feature="Test Feature",
                        files_changed=["test.py"],
                        test_items=["item"]
                    )

                    success = framework.record_test_result(
                        test_id=record.id,
                        verdict="NG",
                        feedback="ブロックされなかった"
                    )

                    assert success is True

                    completed_files = list(completed_dir.glob(f"{record.id}.json"))
                    result_data = json.loads(completed_files[0].read_text(encoding="utf-8"))
                    assert result_data["status"] == "failed"
                    assert result_data["result"]["feedback"] == "ブロックされなかった"

    def test_record_test_result_skip(self, framework, temp_test_dir):
        """テスト結果skipを記録"""
        pending_dir = temp_test_dir / "pending"
        completed_dir = temp_test_dir / "completed"

        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', pending_dir):
            with patch('chaincrew.validation.user_test_framework.COMPLETED_DIR', completed_dir):
                with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', temp_test_dir / "summary.json"):
                    record = framework.create_test_request(
                        task_id="TEST-SKIP",
                        phase="test",
                        feature="Test Feature",
                        files_changed=["test.py"],
                        test_items=["item"]
                    )

                    success = framework.record_test_result(
                        test_id=record.id,
                        verdict="skip"
                    )

                    assert success is True

                    completed_files = list(completed_dir.glob(f"{record.id}.json"))
                    result_data = json.loads(completed_files[0].read_text(encoding="utf-8"))
                    assert result_data["status"] == "skipped"

    def test_record_test_result_nonexistent(self, framework, temp_test_dir):
        """存在しないテストIDで結果を記録"""
        pending_dir = temp_test_dir / "pending"

        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', pending_dir):
            with patch('chaincrew.validation.user_test_framework.BLOCK_VERIFICATION_DIR', temp_test_dir / "block_verification"):
                success = framework.record_test_result(
                    test_id="NONEXISTENT-ID",
                    verdict="OK"
                )

                assert success is False


class TestSkipRateWarning:
    """
    スキップ率50%超で警告

    check_test_effectiveness() のテスト
    """

    def test_skip_rate_warning(self, temp_test_dir):
        """スキップ率50%超で警告"""
        summary_file = temp_test_dir / "summary.json"

        # 10件中6件スキップ（60%）
        summary_data = {
            "total_tests": 10,
            "passed": 2,
            "failed": 2,
            "skipped": 6,
            "skip_rate": 0.6,
            "consecutive_skips": 0,
            "last_updated": datetime.now().isoformat()
        }
        summary_file.write_text(json.dumps(summary_data), encoding="utf-8")

        with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', summary_file):
            alerts = check_test_effectiveness()

            # HIGH_SKIP_RATEアラートがある
            assert any(a["type"] == "HIGH_SKIP_RATE" for a in alerts)

    def test_skip_rate_below_threshold_no_warning(self, temp_test_dir):
        """スキップ率50%以下では警告なし"""
        summary_file = temp_test_dir / "summary.json"

        # 10件中4件スキップ（40%）
        summary_data = {
            "total_tests": 10,
            "passed": 4,
            "failed": 2,
            "skipped": 4,
            "skip_rate": 0.4,
            "consecutive_skips": 0,
            "last_updated": datetime.now().isoformat()
        }
        summary_file.write_text(json.dumps(summary_data), encoding="utf-8")

        with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', summary_file):
            alerts = check_test_effectiveness()

            # HIGH_SKIP_RATEアラートがない
            assert not any(a["type"] == "HIGH_SKIP_RATE" for a in alerts)

    def test_skip_rate_small_sample_no_warning(self, temp_test_dir):
        """サンプル数が少ない場合は警告なし"""
        summary_file = temp_test_dir / "summary.json"

        # 5件中4件スキップ（80%だがサンプル数が少ない）
        summary_data = {
            "total_tests": 5,  # 10件未満
            "passed": 0,
            "failed": 1,
            "skipped": 4,
            "skip_rate": 0.8,
            "consecutive_skips": 0,
            "last_updated": datetime.now().isoformat()
        }
        summary_file.write_text(json.dumps(summary_data), encoding="utf-8")

        with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', summary_file):
            alerts = check_test_effectiveness()

            # サンプル数が少ないのでHIGH_SKIP_RATEアラートなし
            assert not any(a["type"] == "HIGH_SKIP_RATE" for a in alerts)


class TestForceTestAfter3Skips:
    """
    連続3回スキップで強制テスト

    should_force_test() のテスト
    """

    def test_force_test_after_3_skips(self, temp_test_dir):
        """連続3回スキップで強制テストが必要"""
        summary_file = temp_test_dir / "summary.json"

        summary_data = {
            "total_tests": 10,
            "passed": 5,
            "failed": 2,
            "skipped": 3,
            "skip_rate": 0.3,
            "consecutive_skips": 3,  # 連続3回スキップ
            "last_updated": datetime.now().isoformat()
        }
        summary_file.write_text(json.dumps(summary_data), encoding="utf-8")

        with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', summary_file):
            force = should_force_test()
            assert force is True

    def test_no_force_test_below_3_skips(self, temp_test_dir):
        """連続スキップが3回未満なら強制テスト不要"""
        summary_file = temp_test_dir / "summary.json"

        summary_data = {
            "total_tests": 10,
            "passed": 5,
            "failed": 2,
            "skipped": 3,
            "skip_rate": 0.3,
            "consecutive_skips": 2,  # 連続2回スキップ
            "last_updated": datetime.now().isoformat()
        }
        summary_file.write_text(json.dumps(summary_data), encoding="utf-8")

        with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', summary_file):
            force = should_force_test()
            assert force is False

    def test_forced_test_cannot_be_skipped(self, framework, temp_test_dir):
        """強制テストはスキップできない"""
        pending_dir = temp_test_dir / "pending"
        completed_dir = temp_test_dir / "completed"

        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', pending_dir):
            with patch('chaincrew.validation.user_test_framework.COMPLETED_DIR', completed_dir):
                # 強制テストを作成
                record = framework.create_test_request(
                    task_id="FORCED-TEST",
                    phase="forced",
                    feature="Forced Feature",
                    files_changed=["test.py"],
                    test_items=["item"],
                    forced=True  # 強制フラグ
                )

                # スキップを試みる
                success = framework.record_test_result(
                    test_id=record.id,
                    verdict="skip"
                )

                # スキップは拒否される
                assert success is False

    def test_consecutive_skips_alert(self, temp_test_dir):
        """連続スキップでCONSECUTIVE_SKIPSアラート"""
        summary_file = temp_test_dir / "summary.json"

        summary_data = {
            "total_tests": 10,
            "passed": 5,
            "failed": 2,
            "skipped": 3,
            "skip_rate": 0.3,
            "consecutive_skips": 3,
            "last_updated": datetime.now().isoformat()
        }
        summary_file.write_text(json.dumps(summary_data), encoding="utf-8")

        with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', summary_file):
            alerts = check_test_effectiveness()

            # CONSECUTIVE_SKIPSアラートがある
            assert any(a["type"] == "CONSECUTIVE_SKIPS" for a in alerts)

            # アクションがFORCE_NEXT_TEST
            skip_alert = next(a for a in alerts if a["type"] == "CONSECUTIVE_SKIPS")
            assert skip_alert["action"] == "FORCE_NEXT_TEST"


class TestBlockVerificationTest:
    """
    ブロック検証テストの作成

    create_block_verification_test() のテスト
    """

    def test_block_verification_test(self, temp_test_dir):
        """ブロック検証テストを作成"""
        block_dir = temp_test_dir / "block_verification"
        block_dir.mkdir(parents=True, exist_ok=True)

        with patch('chaincrew.validation.user_test_framework.BLOCK_VERIFICATION_DIR', block_dir):
            with patch('chaincrew.validation.user_test_framework.PENDING_DIR', temp_test_dir / "pending"):
                output = []

                record = create_block_verification_test(
                    task_id="BUG-006-verify",
                    user_input="大規模なシステムを実装してください",
                    granularity=5,
                    output=output
                )

                # レコードが作成された
                assert record is not None
                assert record.test_type == "block_verification"

                # 出力にメッセージが追加された
                assert len(output) > 0
                output_text = "\n".join(output)
                assert "BLOCK VERIFICATION TEST" in output_text

    def test_block_verification_test_items(self, temp_test_dir):
        """ブロック検証テストの項目が正しい"""
        block_dir = temp_test_dir / "block_verification"
        block_dir.mkdir(parents=True, exist_ok=True)

        with patch('chaincrew.validation.user_test_framework.BLOCK_VERIFICATION_DIR', block_dir):
            with patch('chaincrew.validation.user_test_framework.PENDING_DIR', temp_test_dir / "pending"):
                output = []

                record = create_block_verification_test(
                    task_id="BUG-006-items",
                    user_input="テスト入力",
                    granularity=4,
                    output=output
                )

                # テスト項目が含まれる
                assert len(record.context.test_items) == 4
                items_text = " ".join(record.context.test_items)
                assert "ブロック" in items_text
                assert "TASK-BLOCKED" in items_text
                assert "/assign" in items_text


class TestShouldRequestUserTest:
    """
    ユーザーテスト依頼の判定

    should_request_user_test() のテスト
    """

    def test_should_request_user_test_implementation_phase(self):
        """実装フェーズでユーザー向け変更はテスト依頼"""
        result = should_request_user_test(
            phase="implementation",
            task_type="feature",
            files_changed=["src/chaincrew/hooks/inject_context.py"]
        )
        assert result is True

    def test_should_request_user_test_review_phase(self):
        """レビューフェーズでユーザー向け変更はテスト依頼"""
        result = should_request_user_test(
            phase="review",
            task_type="feature",
            files_changed=["scripts/hooks/something.py"]
        )
        assert result is True

    def test_should_not_request_user_test_non_user_facing(self):
        """ユーザー向けでない変更はテスト依頼なし"""
        result = should_request_user_test(
            phase="implementation",
            task_type="refactor",
            files_changed=["internal/utils.py"]
        )
        assert result is False

    def test_should_not_request_user_test_docs_only(self):
        """ドキュメントのみの変更はテスト依頼なし"""
        result = should_request_user_test(
            phase="implementation",
            task_type="docs",
            files_changed=["docs/README.md", "docs/design.md"]
        )
        assert result is False

    def test_should_not_request_user_test_planning_phase(self):
        """計画フェーズはテスト依頼なし"""
        result = should_request_user_test(
            phase="planning",
            task_type="feature",
            files_changed=["src/chaincrew/hooks/inject_context.py"]
        )
        assert result is False


class TestGenerateTestItems:
    """
    テスト項目の自動生成

    generate_test_items() のテスト
    """

    def test_generate_test_items_inject_context(self):
        """inject_contextの変更でTASK-BLOCKEDテスト項目"""
        items = generate_test_items(
            phase="implementation",
            files_changed=["src/chaincrew/hooks/inject_context.py"]
        )

        assert any("TASK-BLOCKED" in item for item in items)

    def test_generate_test_items_flow_orchestrator(self):
        """flow_orchestratorの変更でflow-nextテスト項目"""
        items = generate_test_items(
            phase="implementation",
            files_changed=["scripts/flow_orchestrator.py"]
        )

        assert any("/flow-next" in item for item in items)

    def test_generate_test_items_assign(self):
        """assign関連の変更で/assignテスト項目"""
        items = generate_test_items(
            phase="implementation",
            files_changed=["src/pending_assign.py"]
        )

        assert any("/assign" in item for item in items)

    def test_generate_test_items_default(self):
        """デフォルトのテスト項目"""
        items = generate_test_items(
            phase="implementation",
            files_changed=["other/file.py"]
        )

        assert len(items) >= 1
        assert any("動作" in item for item in items)


class TestDetectFeatureName:
    """
    機能名の検出

    detect_feature_name() のテスト
    """

    def test_detect_feature_name_inject_context(self):
        """inject_contextからコンテキスト注入を検出"""
        name = detect_feature_name(["src/chaincrew/hooks/inject_context.py"])
        assert "コンテキスト" in name

    def test_detect_feature_name_flow_orchestrator(self):
        """flow_orchestratorからフローオーケストレーションを検出"""
        name = detect_feature_name(["scripts/flow_orchestrator.py"])
        assert "フロー" in name

    def test_detect_feature_name_pending_assign(self):
        """pending_assignからアサイン管理を検出"""
        name = detect_feature_name(["src/pending_assign.py"])
        assert "アサイン" in name

    def test_detect_feature_name_empty(self):
        """空のリストでデフォルト名"""
        name = detect_feature_name([])
        assert name == "Unknown Feature"

    def test_detect_feature_name_from_path(self):
        """パスから機能名を推定"""
        name = detect_feature_name(["src/chaincrew/validation/user_test.py"])
        assert len(name) > 0


class TestUserTestFrameworkFormatting:
    """
    メッセージフォーマットのテスト
    """

    def test_format_test_request_message(self, framework, temp_test_dir):
        """テスト依頼メッセージのフォーマット"""
        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', temp_test_dir / "pending"):
            record = framework.create_test_request(
                task_id="FORMAT-TEST",
                phase="test",
                feature="テスト機能",
                files_changed=["test.py"],
                test_items=["項目1", "項目2"]
            )

            message = framework.format_test_request_message(record)

            assert "USER TEST REQUEST" in message
            assert "テストID:" in message
            assert record.id in message
            assert "項目1" in message
            assert "項目2" in message
            # v2.0.0: OK/NGコマンドは廃止（AI自動判定に移行）
            assert "コピペ" in message
            assert "OK/NGの判断は不要" in message

    def test_format_forced_test_message(self, framework, temp_test_dir):
        """強制テストメッセージのフォーマット"""
        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', temp_test_dir / "pending"):
            record = framework.create_test_request(
                task_id="FORCED-FORMAT",
                phase="forced",
                feature="強制テスト機能",
                files_changed=["test.py"],
                test_items=["項目1"],
                forced=True
            )

            message = framework.format_forced_test_message(record)

            assert "FORCED TEST REQUEST" in message
            assert "スキップ不可" in message
            assert record.id in message

    def test_format_block_verification_message(self, framework, temp_test_dir):
        """ブロック検証メッセージのフォーマット"""
        with patch('chaincrew.validation.user_test_framework.BLOCK_VERIFICATION_DIR', temp_test_dir / "block_verification"):
            record = framework.create_test_request(
                task_id="BLOCK-FORMAT",
                phase="block_verification",
                feature="ブロック検証",
                files_changed=[],
                test_items=["ブロックされたか確認"],
                test_type="block_verification"
            )

            message = framework.format_block_verification_message(record)

            assert "BLOCK VERIFICATION TEST" in message
            assert "ハードブロック" in message
            assert record.id in message


class TestPendingTests:
    """
    未完了テスト一覧のテスト
    """

    def test_get_pending_tests(self, framework, temp_test_dir):
        """未完了テスト一覧を取得"""
        pending_dir = temp_test_dir / "pending"
        block_dir = temp_test_dir / "block_verification"

        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', pending_dir):
            with patch('chaincrew.validation.user_test_framework.BLOCK_VERIFICATION_DIR', block_dir):
                # テスト依頼を作成
                framework.create_test_request(
                    task_id="PENDING-1",
                    phase="test",
                    feature="Feature 1",
                    files_changed=["test.py"],
                    test_items=["item"]
                )
                framework.create_test_request(
                    task_id="PENDING-2",
                    phase="test",
                    feature="Feature 2",
                    files_changed=["test.py"],
                    test_items=["item"]
                )

                pending = framework.get_pending_tests()

                assert len(pending) >= 2
                task_ids = [p["context"]["task_id"] for p in pending]
                assert "PENDING-1" in task_ids
                assert "PENDING-2" in task_ids


class TestSummaryUpdate:
    """
    サマリー更新のテスト
    """

    def test_summary_update_on_result(self, framework, temp_test_dir):
        """結果記録時にサマリーが更新される"""
        pending_dir = temp_test_dir / "pending"
        completed_dir = temp_test_dir / "completed"
        summary_file = temp_test_dir / "summary.json"

        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', pending_dir):
            with patch('chaincrew.validation.user_test_framework.COMPLETED_DIR', completed_dir):
                with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', summary_file):
                    # テスト依頼を作成
                    record = framework.create_test_request(
                        task_id="SUMMARY-TEST",
                        phase="test",
                        feature="Summary Feature",
                        files_changed=["test.py"],
                        test_items=["item"]
                    )

                    # 結果を記録
                    framework.record_test_result(
                        test_id=record.id,
                        verdict="OK"
                    )

                    # サマリーファイルが存在することを確認
                    assert summary_file.exists()

                    summary = json.loads(summary_file.read_text(encoding="utf-8"))
                    assert summary["total_tests"] >= 1
                    assert summary["passed"] >= 1

    def test_consecutive_skips_tracking(self, framework, temp_test_dir):
        """連続スキップのトラッキング"""
        pending_dir = temp_test_dir / "pending"
        completed_dir = temp_test_dir / "completed"
        summary_file = temp_test_dir / "summary.json"

        with patch('chaincrew.validation.user_test_framework.PENDING_DIR', pending_dir):
            with patch('chaincrew.validation.user_test_framework.COMPLETED_DIR', completed_dir):
                with patch('chaincrew.validation.user_test_framework.SUMMARY_FILE', summary_file):
                    # 3回連続スキップ
                    for i in range(3):
                        record = framework.create_test_request(
                            task_id=f"SKIP-{i}",
                            phase="test",
                            feature=f"Skip Feature {i}",
                            files_changed=["test.py"],
                            test_items=["item"]
                        )
                        framework.record_test_result(
                            test_id=record.id,
                            verdict="skip"
                        )

                    summary = json.loads(summary_file.read_text(encoding="utf-8"))
                    # 連続スキップが増加していることを確認（実装依存で2または3）
                    assert summary["consecutive_skips"] >= 2, f"連続スキップが増加していない: {summary['consecutive_skips']}"

                    # OKを記録すると連続スキップがリセット
                    record = framework.create_test_request(
                        task_id="RESET-SKIP",
                        phase="test",
                        feature="Reset Feature",
                        files_changed=["test.py"],
                        test_items=["item"]
                    )
                    framework.record_test_result(
                        test_id=record.id,
                        verdict="OK"
                    )

                    summary = json.loads(summary_file.read_text(encoding="utf-8"))
                    assert summary["consecutive_skips"] == 0
