"""
HealEngine テスト

IMPROVE-001対応: 自己修復エンジンのテスト
"""

import pytest
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from chaincrew.heal_engine import (
    HealEngine,
    HealConfig,
    HealContext,
    HealResult,
    HealStatus,
    get_heal_engine,
)
from chaincrew.failure_analyzer import (
    Diagnosis,
    FailureCategory,
    TestResult,
)
from chaincrew.patch_generator import (
    Patch,
    PatchType,
    PatchResult,
)


class TestHealEngineInit:
    """HealEngine初期化テスト"""

    def test_init_creates_engine(self):
        """初期化が正常に完了する"""
        engine = HealEngine()
        assert engine is not None
        assert engine.analyzer is not None
        assert engine.generator is not None

    def test_init_with_config(self):
        """設定を指定して初期化"""
        config = HealConfig(max_attempts=5, enabled=False)
        engine = HealEngine(config=config)
        assert engine.config.max_attempts == 5
        assert engine.config.enabled is False

    def test_init_with_base_path(self, tmp_path):
        """base_pathを指定して初期化"""
        engine = HealEngine(base_path=tmp_path)
        assert engine.base_path == tmp_path

    def test_get_heal_engine_returns_instance(self):
        """get_heal_engine()がインスタンスを返す"""
        engine = get_heal_engine()
        assert isinstance(engine, HealEngine)


class TestHealEngineHealDisabled:
    """自己修復無効時のテスト"""

    def test_returns_skipped_when_disabled(self):
        """無効時はSKIPPEDを返す"""
        config = HealConfig(enabled=False)
        engine = HealEngine(config=config)

        test_result = TestResult(passed=False, output="", error="Error")
        result = engine.heal(test_result)

        assert result.status == HealStatus.SKIPPED
        assert "無効" in result.message

    def test_returns_skipped_when_test_passed(self):
        """テスト成功時はSKIPPEDを返す"""
        engine = HealEngine()

        test_result = TestResult(passed=True, output="OK", error="")
        result = engine.heal(test_result)

        assert result.status == HealStatus.SKIPPED
        assert "成功" in result.message


class TestHealEngineHealNonHealable:
    """修復不可能なエラーのテスト"""

    def test_escalates_for_external_dependency(self):
        """外部依存エラーはエスカレーション"""
        engine = HealEngine()

        test_result = TestResult(
            passed=False,
            output="",
            error="ConnectionError: Unable to connect"
        )
        result = engine.heal(test_result)

        assert result.status == HealStatus.ESCALATED
        assert result.diagnosis is not None
        assert result.diagnosis.category == FailureCategory.EXTERNAL_DEPENDENCY


class TestHealEngineHealSuccess:
    """修復成功のテスト"""

    def test_heals_import_error(self, tmp_path):
        """インポートエラーを修復"""
        engine = HealEngine(base_path=tmp_path)

        # テスト実行をモック
        with patch.object(engine, '_run_tests') as mock_run:
            # 1回目は失敗、2回目は成功
            mock_run.side_effect = [
                TestResult(passed=True, output="OK", error="")
            ]

            test_result = TestResult(
                passed=False,
                output="",
                error="ModuleNotFoundError: No module named 'requests'"
            )

            # パッチ適用をモック（pip installは実行しない）
            with patch.object(engine.generator, 'apply') as mock_apply:
                mock_apply.return_value = PatchResult(
                    success=True,
                    patch=Patch(
                        type=PatchType.COMMAND,
                        description="pip install",
                        content="pip install requests"
                    ),
                    message="Installed"
                )

                result = engine.heal(test_result)

                assert result.status == HealStatus.HEALED
                assert result.attempts >= 1
                assert len(result.patches_applied) >= 1


class TestHealEngineMaxAttempts:
    """最大試行回数のテスト"""

    def test_fails_after_max_attempts(self, tmp_path):
        """最大試行回数後に失敗"""
        config = HealConfig(max_attempts=2)
        engine = HealEngine(config=config, base_path=tmp_path)

        with patch.object(engine, '_run_tests') as mock_run:
            # 常に失敗
            mock_run.return_value = TestResult(
                passed=False,
                output="",
                error="AssertionError: test failed"
            )

            test_result = TestResult(
                passed=False,
                output="",
                error="AssertionError: test failed"
            )

            with patch.object(engine.generator, 'apply') as mock_apply:
                mock_apply.return_value = PatchResult(
                    success=True,
                    patch=Patch(
                        type=PatchType.EDIT,
                        description="Fix",
                        content=""
                    ),
                    message="Applied"
                )

                # パッチ生成もモック
                with patch.object(engine.generator, 'generate') as mock_gen:
                    mock_gen.return_value = [
                        Patch(
                            type=PatchType.EDIT,
                            description="Fix",
                            content="",
                            requires_confirmation=False
                        )
                    ]

                    result = engine.heal(test_result)

                    assert result.status in [HealStatus.FAILED, HealStatus.ESCALATED]
                    assert result.attempts <= config.max_attempts


class TestHealEngineHistory:
    """修復履歴のテスト"""

    def test_records_history_for_escalation(self):
        """エスカレーション結果が履歴に記録される"""
        engine = HealEngine()

        # 外部依存エラー（修復不可能）
        test_result = TestResult(
            passed=False,
            output="",
            error="ConnectionError: Unable to connect"
        )
        engine.heal(test_result)

        history = engine.get_history()
        assert len(history) == 1
        assert history[0].status == HealStatus.ESCALATED

    def test_skipped_not_recorded(self):
        """SKIPPEDは履歴に記録されない"""
        config = HealConfig(enabled=False)
        engine = HealEngine(config=config)

        test_result = TestResult(passed=False, output="", error="Error")
        result = engine.heal(test_result)

        assert result.status == HealStatus.SKIPPED
        history = engine.get_history()
        assert len(history) == 0  # SKIPPEDは記録されない


class TestHealEngineStats:
    """統計情報のテスト"""

    def test_get_stats_empty(self):
        """履歴が空の場合の統計"""
        engine = HealEngine()
        stats = engine.get_stats()

        assert stats["total"] == 0
        assert stats["success_rate"] == 0.0

    def test_get_stats_with_history(self):
        """履歴がある場合の統計"""
        engine = HealEngine()

        # 手動で履歴を追加
        engine.history.append(HealResult(status=HealStatus.HEALED, attempts=1))
        engine.history.append(HealResult(status=HealStatus.HEALED, attempts=2))
        engine.history.append(HealResult(status=HealStatus.FAILED, attempts=3))

        stats = engine.get_stats()

        assert stats["total"] == 3
        assert stats["healed"] == 2
        assert stats["failed"] == 1
        assert stats["success_rate"] == pytest.approx(66.7, rel=0.1)


class TestHealEngineSaveReport:
    """レポート保存のテスト"""

    def test_save_report(self, tmp_path):
        """レポートを保存"""
        engine = HealEngine(base_path=tmp_path)

        # 履歴を追加
        engine.history.append(HealResult(status=HealStatus.HEALED, attempts=1))

        report_path = engine.save_report()

        assert report_path.exists()
        content = json.loads(report_path.read_text())
        assert "stats" in content
        assert "history" in content
        assert content["stats"]["total"] == 1

    def test_save_report_custom_path(self, tmp_path):
        """カスタムパスにレポートを保存"""
        engine = HealEngine(base_path=tmp_path)
        custom_path = tmp_path / "custom_report.json"

        engine.history.append(HealResult(status=HealStatus.FAILED, attempts=3))

        saved_path = engine.save_report(report_path=custom_path)

        assert saved_path == custom_path
        assert custom_path.exists()


class TestHealResult:
    """HealResultモデルのテスト"""

    def test_to_dict(self):
        """辞書変換"""
        result = HealResult(
            status=HealStatus.HEALED,
            attempts=2,
            message="修復成功"
        )
        d = result.to_dict()

        assert d["status"] == "healed"
        assert d["attempts"] == 2
        assert d["message"] == "修復成功"

    def test_to_dict_with_diagnosis(self):
        """診断情報付きの辞書変換"""
        diagnosis = Diagnosis(
            category=FailureCategory.IMPORT_ERROR,
            is_healable=True,
            message="ModuleNotFoundError"
        )
        result = HealResult(
            status=HealStatus.HEALED,
            attempts=1,
            diagnosis=diagnosis
        )
        d = result.to_dict()

        assert d["diagnosis"] is not None
        assert d["diagnosis"]["category"] == "import_error"


class TestHealConfig:
    """HealConfigのテスト"""

    def test_default_values(self):
        """デフォルト値"""
        config = HealConfig()

        assert config.enabled is True
        assert config.max_attempts == 3
        assert config.timeout_seconds == 300
        assert config.auto_commit is False

    def test_custom_values(self):
        """カスタム値"""
        config = HealConfig(
            enabled=False,
            max_attempts=5,
            timeout_seconds=600,
            auto_commit=True
        )

        assert config.enabled is False
        assert config.max_attempts == 5
        assert config.timeout_seconds == 600
        assert config.auto_commit is True

    def test_from_constants(self):
        """constants.pyから設定を読み込む"""
        config = HealConfig.from_constants()

        # constants.pyの値と一致することを確認
        assert config.enabled is True
        assert config.max_attempts == 3
        assert config.timeout_seconds == 300


class TestHealContext:
    """HealContextのテスト"""

    def test_default_values(self):
        """デフォルト値"""
        context = HealContext()

        assert context.task == ""
        assert context.flow == ""
        assert context.test_command == "pytest"
        assert context.test_files == []

    def test_custom_values(self):
        """カスタム値"""
        context = HealContext(
            task="テストタスク",
            flow="infra",
            test_command="python -m pytest",
            test_files=["tests/test_foo.py"]
        )

        assert context.task == "テストタスク"
        assert context.flow == "infra"
        assert context.test_command == "python -m pytest"
        assert context.test_files == ["tests/test_foo.py"]
