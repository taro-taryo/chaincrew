#!/usr/bin/env python3
"""
test_task_necessity_filter.py - タスク必要性フィルターのテスト
"""

import json
import sys
from pathlib import Path

import pytest

# モジュールパスを追加
HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from task_necessity_filter import (
    PROJECT_SCALE_THRESHOLDS,
    check_eliminate_criteria,
    check_project_scale_fit,
    evaluate_task_necessity,
    generate_eliminate_questions,
)


class TestProjectScaleThresholds:
    """プロジェクト規模閾値テスト"""

    def test_thresholds_defined(self):
        """閾値が定義されている"""
        assert "personal" in PROJECT_SCALE_THRESHOLDS
        assert "small_team" in PROJECT_SCALE_THRESHOLDS
        assert "enterprise" in PROJECT_SCALE_THRESHOLDS

    def test_personal_has_lowest_thresholds(self):
        """personalが最小閾値"""
        personal = PROJECT_SCALE_THRESHOLDS["personal"]
        small = PROJECT_SCALE_THRESHOLDS["small_team"]

        assert personal["max_subtasks"] <= small["max_subtasks"]


class TestCheckEliminateCriteria:
    """Eliminate基準チェックテスト"""

    def test_can_eliminate_documentation_for_personal(self):
        """personalプロジェクトではドキュメントを省略可能"""
        task = "Create comprehensive API documentation"
        context = {"scale": "personal", "users": 1}

        result = check_eliminate_criteria(task, context)

        assert result["can_eliminate"] is True
        assert "documentation" in result["reason"].lower() or len(result["alternatives"]) > 0

    def test_cannot_eliminate_core_feature(self):
        """コア機能は省略不可"""
        task = "Implement user authentication"
        context = {"scale": "personal", "users": 1}

        result = check_eliminate_criteria(task, context)

        # 認証は通常省略不可
        assert "authentication" not in result.get("reason", "").lower() or result["can_eliminate"] is False

    def test_can_eliminate_monitoring_for_personal(self):
        """personalプロジェクトではモニタリングを省略可能"""
        task = "Set up comprehensive monitoring and alerting"
        context = {"scale": "personal", "users": 1}

        result = check_eliminate_criteria(task, context)

        assert result["can_eliminate"] is True

    def test_returns_alternatives(self):
        """代替案が返される"""
        task = "Deploy to multiple cloud regions"
        context = {"scale": "personal", "users": 1}

        result = check_eliminate_criteria(task, context)

        assert "alternatives" in result
        assert isinstance(result["alternatives"], list)


class TestCheckProjectScaleFit:
    """プロジェクト規模適合性テスト"""

    def test_personal_rejects_enterprise_features(self):
        """personalプロジェクトはエンタープライズ機能を拒否"""
        task = "Implement SSO with SAML integration"
        context = {"scale": "personal"}

        result = check_project_scale_fit(task, context)

        assert result["fits_scale"] is False
        assert "enterprise" in result["reason"].lower() or "overkill" in result["reason"].lower()

    def test_enterprise_accepts_compliance(self):
        """enterpriseプロジェクトはコンプライアンス機能を受け入れ"""
        task = "Implement audit logging for compliance"
        context = {"scale": "enterprise"}

        result = check_project_scale_fit(task, context)

        assert result["fits_scale"] is True

    def test_personal_accepts_simple_features(self):
        """personalプロジェクトは単純な機能を受け入れ"""
        task = "Add a button to save settings"
        context = {"scale": "personal"}

        result = check_project_scale_fit(task, context)

        assert result["fits_scale"] is True

    def test_returns_recommended_scale(self):
        """推奨規模が返される"""
        task = "Implement multi-tenant architecture"
        context = {"scale": "personal"}

        result = check_project_scale_fit(task, context)

        assert "recommended_scale" in result


class TestGenerateEliminateQuestions:
    """Eliminate質問生成テスト"""

    def test_generates_questions(self):
        """質問が生成される"""
        task = "Create detailed design document"

        questions = generate_eliminate_questions(task)

        assert len(questions) > 0
        assert all(isinstance(q, str) for q in questions)

    def test_questions_include_necessity(self):
        """必要性に関する質問が含まれる"""
        task = "任意のタスク"

        questions = generate_eliminate_questions(task)

        necessity_keywords = ["必要", "なくても", "省略", "代替", "eliminate", "need", "without"]
        has_necessity_question = any(
            any(kw in q.lower() for kw in necessity_keywords)
            for q in questions
        )
        assert has_necessity_question

    def test_questions_are_actionable(self):
        """質問は実行可能"""
        task = "Set up CI/CD pipeline"

        questions = generate_eliminate_questions(task)

        # 少なくとも3つの質問
        assert len(questions) >= 3


class TestEvaluateTaskNecessity:
    """タスク必要性評価テスト"""

    def test_evaluate_returns_score(self):
        """スコアが返される"""
        task = "Add feature X"
        context = {"scale": "personal"}

        result = evaluate_task_necessity(task, context)

        assert "necessity_score" in result
        assert 0 <= result["necessity_score"] <= 100

    def test_evaluate_returns_recommendation(self):
        """推奨が返される"""
        task = "Add feature X"
        context = {"scale": "personal"}

        result = evaluate_task_necessity(task, context)

        assert "recommendation" in result
        assert result["recommendation"] in ["proceed", "reconsider", "eliminate", "simplify"]

    def test_evaluate_includes_eliminate_check(self):
        """Eliminateチェックが含まれる"""
        task = "Create user manual"
        context = {"scale": "personal"}

        result = evaluate_task_necessity(task, context)

        assert "eliminate_check" in result

    def test_evaluate_includes_scale_check(self):
        """規模チェックが含まれる"""
        task = "Implement feature"
        context = {"scale": "personal"}

        result = evaluate_task_necessity(task, context)

        assert "scale_check" in result

    def test_high_score_for_essential_task(self):
        """必須タスクは高スコア"""
        task = "Fix critical security vulnerability"
        context = {"scale": "personal"}

        result = evaluate_task_necessity(task, context)

        assert result["necessity_score"] >= 70

    def test_low_score_for_overkill_task(self):
        """過剰タスクは低スコア"""
        task = "Implement enterprise SSO for personal project"
        context = {"scale": "personal", "users": 1}

        result = evaluate_task_necessity(task, context)

        assert result["necessity_score"] < 50


class TestIntegration:
    """統合テスト"""

    def test_full_evaluation_workflow(self):
        """完全な評価ワークフロー"""
        task = "Create comprehensive documentation with diagrams"
        context = {
            "scale": "personal",
            "users": 1,
            "project_type": "side_project",
        }

        # 1. 必要性評価
        result = evaluate_task_necessity(task, context)

        assert "necessity_score" in result
        assert "recommendation" in result
        assert "eliminate_check" in result
        assert "scale_check" in result
        assert "questions" in result

        # 2. personalプロジェクトでは省略推奨
        if result["eliminate_check"]["can_eliminate"]:
            assert result["recommendation"] in ["eliminate", "simplify", "reconsider"]

    def test_enterprise_project_accepts_more(self):
        """エンタープライズプロジェクトはより多くを受け入れ"""
        task = "Implement comprehensive audit logging"

        personal_result = evaluate_task_necessity(task, {"scale": "personal"})
        enterprise_result = evaluate_task_necessity(task, {"scale": "enterprise"})

        # エンタープライズの方がスコアが高いはず
        assert enterprise_result["necessity_score"] >= personal_result["necessity_score"]
