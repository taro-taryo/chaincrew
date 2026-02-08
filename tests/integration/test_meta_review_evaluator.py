"""
MetaReviewEvaluator 統合テスト

TASK-047: 統合テスト環境構築
作成日: 2026-01-17

テスト対象:
- MetaReviewEvaluator
- 8軸評価システム
- 収束判断ロジック
"""

import pytest
from pathlib import Path
import sys

# プロジェクトルートをパスに追加
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from chaincrew.meta_review_evaluator import (
    MetaReviewEvaluator,
    MetaEvaluationResult,
    QualityScore,
    ConvergenceDecision,
    ExcessiveDetection,
    InsufficientDetection,
)


class TestMetaReviewEvaluator:
    """MetaReviewEvaluatorのテスト"""

    @pytest.fixture
    def evaluator(self):
        return MetaReviewEvaluator()

    def test_evaluator_initialization(self, evaluator):
        """初期化テスト"""
        assert evaluator is not None

    def test_evaluate_returns_result(self, evaluator):
        """evaluateがMetaEvaluationResultを返す"""
        feedback = """
        1. 【重要】3行目の「することができます」はAI臭いので「できます」に修正してください。
           根拠: CLAUDE.mdの禁止フレーズリストに該当
        2. 【軽微】5行目のタイポ「テスと」→「テスト」
        """

        result = evaluator.evaluate(
            feedback=feedback,
            round_number=1,
            previous_feedbacks=[],
            issue_history=[],
            flow="content",
        )

        assert isinstance(result, MetaEvaluationResult)
        assert result.quality_score is not None
        assert result.quality_score.total >= 0

    def test_evaluate_has_all_fields(self, evaluator):
        """評価結果に全フィールドがある"""
        result = evaluator.evaluate(
            feedback="テストフィードバック",
            round_number=1,
            previous_feedbacks=[],
            issue_history=[],
            flow="content",
        )

        assert hasattr(result, "quality_score")
        assert hasattr(result, "excessive_detection")
        assert hasattr(result, "insufficient_detection")
        assert hasattr(result, "convergence_decision")
        assert hasattr(result, "reviewer_evaluation")

    def test_calculate_quality_score(self, evaluator):
        """品質スコア計算"""
        feedback = """
        具体的な指摘:
        - 3行目: 「することができます」→「できます」に修正（AI臭フレーズ除去）
        """

        score = evaluator.calculate_quality_score(
            feedback=feedback,
            task_requirements=[],
            previous_feedbacks=[],
            current_issues=set(),
        )

        assert isinstance(score, QualityScore)
        assert hasattr(score, "total")
        assert hasattr(score, "breakdown")
        assert score.total >= 0

    def test_detect_excessive_issues(self, evaluator):
        """過剰指摘検出"""
        result = evaluator.detect_excessive_issues(
            feedback="通常のフィードバックです。",
            issues=None,
            previous_feedbacks=[],
            round_number=1,
        )

        assert isinstance(result, ExcessiveDetection)
        assert hasattr(result, "detected")
        assert hasattr(result, "pattern")

    def test_run_convergence_decision_tree(self, evaluator):
        """収束判断決定木"""
        decision = evaluator.run_convergence_decision_tree(
            feedback="PASS: 品質基準を満たしています。",
            issues=None,
            round_number=1,
            previous_feedbacks=[],
        )

        assert isinstance(decision, ConvergenceDecision)
        assert decision.decision in ["converged", "continue", "force_converged"]


class TestQualityScoreDataclass:
    """QualityScoreデータクラスのテスト"""

    def test_quality_score_creation(self):
        """QualityScore作成"""
        score = QualityScore(
            total=12,
            max=16,
            breakdown={"specificity": 2, "evidence_based": 2},
            weighted_score=0.75,
        )

        assert score.total == 12
        assert score.max == 16
        assert score.weighted_score == 0.75


class TestConvergenceDecisionDataclass:
    """ConvergenceDecisionデータクラスのテスト"""

    def test_convergence_decision_creation(self):
        """ConvergenceDecision作成"""
        decision = ConvergenceDecision(
            decision="converged",
            convergence_type="quality_threshold",
            reason="品質基準達成",
        )

        assert decision.decision == "converged"
        assert decision.convergence_type == "quality_threshold"


class TestExcessiveDetectionDataclass:
    """ExcessiveDetectionデータクラスのテスト"""

    def test_excessive_detection_creation(self):
        """ExcessiveDetection作成"""
        detection = ExcessiveDetection(
            detected=True,
            pattern="repetitive",
            affected_issues=[{"id": "1"}],
        )

        assert detection.detected is True
        assert detection.pattern == "repetitive"


class TestFlowSpecificThreshold:
    """フロー別閾値のテスト"""

    def test_flow_thresholds_exist(self):
        """フロー別閾値が定義されている"""
        from chaincrew.constants import META_EVALUATION_CONFIG

        thresholds = META_EVALUATION_CONFIG.get("flow_thresholds", {})

        assert "content" in thresholds
        assert "launch" in thresholds
        assert "default" in thresholds

    def test_launch_has_highest_threshold(self):
        """launchフローの閾値が最高"""
        from chaincrew.constants import META_EVALUATION_CONFIG

        thresholds = META_EVALUATION_CONFIG.get("flow_thresholds", {})

        assert thresholds.get("launch", 0) >= thresholds.get("content", 0)
        assert thresholds.get("launch", 0) >= thresholds.get("infra", 0)


class TestMetaEvaluationResultDataclass:
    """MetaEvaluationResultデータクラスのテスト"""

    def test_result_creation(self):
        """MetaEvaluationResult作成"""
        result = MetaEvaluationResult(
            quality_score=QualityScore(total=12),
            excessive_detection=ExcessiveDetection(detected=False),
            insufficient_detection=InsufficientDetection(detected=False),
            convergence_decision=ConvergenceDecision(decision="continue"),
            reviewer_evaluation="adequate",
            timestamp="2026-01-17T00:00:00",
        )

        assert result.reviewer_evaluation == "adequate"
        assert result.quality_score.total == 12


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
