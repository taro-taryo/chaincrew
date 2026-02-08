"""
FeedbackManager 単体テスト

TASK-035: フィードバックループ構造化実装
"""

import json
import pytest
import tempfile
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from chaincrew.feedback_manager import (
    FeedbackManager,
    ReviewFeedback,
    Issue,
    get_feedback_manager,
    reset_feedback_manager,
)


class TestFeedbackManager:
    """FeedbackManagerのテスト"""

    @pytest.fixture
    def temp_dir(self):
        """テスト用一時ディレクトリ"""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield Path(tmpdir)

    @pytest.fixture
    def manager(self, temp_dir):
        """テスト用FeedbackManager"""
        return FeedbackManager(base_path=temp_dir)

    # =========================================================================
    # ID生成テスト
    # =========================================================================

    def test_generate_feedback_id(self, manager):
        """feedback_id生成テスト"""
        fb_id = manager.generate_feedback_id()

        assert fb_id.startswith("fb-")
        assert len(fb_id) == 11  # "fb-" + 8文字のhex

    def test_generate_unique_feedback_ids(self, manager):
        """複数のfeedback_idが一意であることをテスト"""
        ids = [manager.generate_feedback_id() for _ in range(10)]
        assert len(set(ids)) == 10  # 全て異なるID

    # =========================================================================
    # 判定検出テスト
    # =========================================================================

    def test_detect_verdict_lgtm(self, manager):
        """LGTM判定の検出"""
        output = "問題ありません。LGTM"
        verdict = manager._detect_verdict(output)
        assert verdict == "lgtm"

    def test_detect_verdict_revision_required(self, manager):
        """差戻し判定の検出"""
        output = "以下の指摘事項があります。差戻しが必要です。"
        verdict = manager._detect_verdict(output)
        assert verdict == "revision_required"

    def test_detect_verdict_conditional_lgtm(self, manager):
        """条件付きLGTM判定の検出"""
        output = "軽微な修正で条件付きLGTMとします。"
        verdict = manager._detect_verdict(output)
        assert verdict == "conditional_lgtm"

    def test_detect_verdict_with_issues(self, manager):
        """指摘がある場合の判定検出"""
        output = """
【指摘事項】
- 問題点1: 説明が不足
- 問題点2: 論理の飛躍
"""
        verdict = manager._detect_verdict(output)
        assert verdict == "revision_required"

    # =========================================================================
    # 重大度・カテゴリ検出テスト
    # =========================================================================

    def test_detect_severity_critical(self, manager):
        """重大度criticalの検出"""
        text = "これは重大な問題で、差戻し必須です"
        severity = manager._detect_severity(text)
        assert severity == "critical"

    def test_detect_severity_major(self, manager):
        """重大度majorの検出"""
        text = "中程度の問題で、対応推奨です"
        severity = manager._detect_severity(text)
        assert severity == "major"

    def test_detect_severity_minor(self, manager):
        """重大度minorの検出"""
        text = "軽微な問題です"
        severity = manager._detect_severity(text)
        assert severity == "minor"

    def test_detect_category_requirement_gap(self, manager):
        """カテゴリ「要件未充足」の検出"""
        text = "要件が漏れています"
        category = manager._detect_category(text)
        assert category == "requirement_gap"

    def test_detect_category_logic_error(self, manager):
        """カテゴリ「論理エラー」の検出"""
        text = "論理的な矛盾があります"
        category = manager._detect_category(text)
        assert category == "logic_error"

    # =========================================================================
    # パース処理テスト
    # =========================================================================

    def test_parse_reviewer_output_lgtm(self, manager):
        """LGTM出力のパース"""
        output = "LGTM\n\n成果物は要件を満たしています。"
        feedback = manager.parse_reviewer_output(
            output=output,
            task_id="test-task-001",
            round_number=1
        )

        assert feedback.verdict == "lgtm"
        assert feedback.task_id == "test-task-001"
        assert feedback.round_number == 1
        assert len(feedback.issues) == 0

    def test_parse_reviewer_output_with_issues(self, manager):
        """指摘事項付き出力のパース"""
        output = """
【レビュー結果】
判定: 差戻し

【要約】
いくつかの問題点があります。

【指摘事項】

■ 重大（差戻し必須）
1. 要件Aが未実装
   - 影響範囲: セクション3
   - 根拠: 要件定義書

■ 中程度（対応推奨）
2. 説明が不足
   - 影響範囲: セクション4
   - 根拠: 可読性向上のため

【改善提案】
- セクション3に要件Aを追加してください

【次ラウンドへの期待】
要件Aの実装を優先してください
"""
        feedback = manager.parse_reviewer_output(
            output=output,
            task_id="test-task-002",
            round_number=2
        )

        assert feedback.verdict == "revision_required"
        assert len(feedback.issues) >= 1
        assert len(feedback.suggestions) >= 1
        assert "要件A" in feedback.next_round_focus

    def test_parse_reviewer_output_bullet_points(self, manager):
        """箇条書き形式の出力パース"""
        output = """
以下の問題点があります。

- 問題点1: 説明が不十分で、ユーザーが理解しにくい
- 問題点2: 論理的な飛躍があり、結論が唐突

改善をお願いします。
"""
        feedback = manager.parse_reviewer_output(
            output=output,
            task_id="test-task-003",
            round_number=1
        )

        assert feedback.verdict == "revision_required"
        assert len(feedback.issues) >= 1

    # =========================================================================
    # フォーマット変換テスト
    # =========================================================================

    def test_format_for_producer(self, manager):
        """Producer向けフォーマット変換"""
        feedback = ReviewFeedback(
            feedback_id="fb-12345678",
            task_id="test-task-001",
            round_number=1,
            verdict="revision_required",
            summary="いくつかの問題点があります",
            issues=[
                Issue(
                    issue_id="issue-001",
                    severity="critical",
                    description="要件Aが未実装",
                    affected_area="セクション3",
                    rationale="要件定義書",
                    category="requirement_gap",
                ),
                Issue(
                    issue_id="issue-002",
                    severity="minor",
                    description="表現が分かりにくい",
                    affected_area="セクション4",
                    rationale="",
                    category="style",
                ),
            ],
            suggestions=["セクション3に要件Aを追加"],
            next_round_focus="要件Aの実装を優先",
        )

        formatted = manager.format_for_producer(feedback)

        assert "【レビュー結果】" in formatted
        assert "差戻し" in formatted
        assert "■ 重大" in formatted
        assert "■ 軽微" in formatted
        assert "issue-001" in formatted
        assert "【改善提案】" in formatted
        assert "【次ラウンドへの期待】" in formatted

    def test_format_for_producer_lgtm(self, manager):
        """LGTM時のフォーマット変換"""
        feedback = ReviewFeedback(
            feedback_id="fb-12345678",
            task_id="test-task-001",
            round_number=1,
            verdict="lgtm",
            summary="問題ありません。",
            issues=[],
            suggestions=[],
            next_round_focus="",
        )

        formatted = manager.format_for_producer(feedback)

        assert "【レビュー結果】" in formatted
        assert "LGTM" in formatted
        assert "■ 重大" not in formatted

    # =========================================================================
    # ファイル操作テスト
    # =========================================================================

    def test_save_and_load_feedback(self, manager, temp_dir):
        """フィードバックの保存・読み込み"""
        feedback = ReviewFeedback(
            feedback_id="fb-12345678",
            task_id="test-task-001",
            round_number=1,
            verdict="revision_required",
            summary="テスト用フィードバック",
            issues=[
                Issue(
                    issue_id="issue-001",
                    severity="critical",
                    description="テスト指摘",
                    affected_area="test",
                    rationale="テスト理由",
                    category="other",
                ),
            ],
            suggestions=["テスト提案"],
            next_round_focus="テスト焦点",
        )

        # 保存
        manager.save_feedback(feedback)

        # 読み込み
        loaded = manager.load_feedback("test-task-001", 1)

        assert loaded is not None
        assert loaded.feedback_id == "fb-12345678"
        assert loaded.verdict == "revision_required"
        assert len(loaded.issues) == 1
        assert loaded.issues[0].issue_id == "issue-001"

    def test_get_feedback_history(self, manager, temp_dir):
        """フィードバック履歴の取得"""
        # 複数ラウンドのフィードバックを保存
        for round_num in range(1, 4):
            feedback = ReviewFeedback(
                feedback_id=f"fb-round{round_num:03d}",
                task_id="test-task-history",
                round_number=round_num,
                verdict="revision_required" if round_num < 3 else "lgtm",
                summary=f"Round {round_num}のフィードバック",
                issues=[],
                suggestions=[],
                next_round_focus="",
            )
            manager.save_feedback(feedback)

        # 履歴取得
        history = manager.get_feedback_history("test-task-history")

        assert len(history) == 3
        assert history[0].round_number == 1
        assert history[2].round_number == 3
        assert history[2].verdict == "lgtm"

    def test_save_feedback_history(self, manager, temp_dir):
        """フィードバック履歴の保存"""
        entries = [
            {
                "round_number": 1,
                "timestamp": "2026-01-17T10:00:00",
                "producer_output_length": 1500,
                "addressed_issues": [],
                "feedback": {"verdict": "revision_required"},
                "meta_review_decision": "継続",
            },
            {
                "round_number": 2,
                "timestamp": "2026-01-17T10:10:00",
                "producer_output_length": 2000,
                "addressed_issues": ["issue-001"],
                "feedback": {"verdict": "lgtm"},
                "meta_review_decision": "収束",
            },
        ]

        path = manager.save_feedback_history(
            task_id="test-task-history",
            convergence_type="explicit_approval",
            entries=entries
        )

        assert path.exists()

        # 読み込み
        loaded = manager.load_feedback_history_file("test-task-history")
        assert loaded is not None
        assert loaded["total_rounds"] == 2
        assert loaded["convergence_type"] == "explicit_approval"

    # =========================================================================
    # 統計テスト
    # =========================================================================

    def test_get_issue_statistics(self, manager, temp_dir):
        """指摘統計の取得"""
        # フィードバックを保存
        feedback = ReviewFeedback(
            feedback_id="fb-stats-001",
            task_id="test-task-stats",
            round_number=1,
            verdict="revision_required",
            summary="統計テスト用",
            issues=[
                Issue(
                    issue_id="issue-001",
                    severity="critical",
                    description="Critical issue",
                    affected_area="",
                    rationale="",
                    category="requirement_gap",
                ),
                Issue(
                    issue_id="issue-002",
                    severity="major",
                    description="Major issue",
                    affected_area="",
                    rationale="",
                    category="logic_error",
                ),
                Issue(
                    issue_id="issue-003",
                    severity="minor",
                    description="Minor issue",
                    affected_area="",
                    rationale="",
                    category="style",
                ),
            ],
            suggestions=[],
            next_round_focus="",
        )
        manager.save_feedback(feedback)

        # 統計取得
        stats = manager.get_issue_statistics("test-task-stats")

        assert stats["total_issues"] == 3
        assert stats["by_severity"]["critical"] == 1
        assert stats["by_severity"]["major"] == 1
        assert stats["by_severity"]["minor"] == 1
        assert stats["by_category"]["requirement_gap"] == 1
        assert stats["by_category"]["logic_error"] == 1
        assert stats["by_category"]["style"] == 1


class TestSingleton:
    """シングルトンのテスト"""

    def test_get_feedback_manager_returns_same_instance(self):
        """get_feedback_managerが同じインスタンスを返す"""
        reset_feedback_manager()
        manager1 = get_feedback_manager()
        manager2 = get_feedback_manager()
        assert manager1 is manager2

    def test_reset_feedback_manager(self):
        """reset_feedback_managerが新しいインスタンスを作成"""
        manager1 = get_feedback_manager()
        reset_feedback_manager()
        manager2 = get_feedback_manager()
        assert manager1 is not manager2


class TestDataClasses:
    """データクラスのテスト"""

    def test_issue_to_dict(self):
        """Issue.to_dictのテスト"""
        issue = Issue(
            issue_id="issue-001",
            severity="critical",
            description="Test issue",
            affected_area="section1",
            rationale="reason",
            suggestion="fix it",
            category="requirement_gap",
        )

        d = issue.to_dict()

        assert d["issue_id"] == "issue-001"
        assert d["severity"] == "critical"
        assert d["description"] == "Test issue"

    def test_review_feedback_to_dict(self):
        """ReviewFeedback.to_dictのテスト"""
        feedback = ReviewFeedback(
            feedback_id="fb-12345678",
            task_id="test-task",
            round_number=1,
            verdict="lgtm",
            summary="OK",
            issues=[],
            suggestions=[],
            next_round_focus="",
        )

        d = feedback.to_dict()

        assert d["feedback_id"] == "fb-12345678"
        assert d["verdict"] == "lgtm"
        assert isinstance(d["issues"], list)

    def test_review_feedback_from_dict(self):
        """ReviewFeedback.from_dictのテスト"""
        data = {
            "feedback_id": "fb-12345678",
            "task_id": "test-task",
            "round_number": 1,
            "verdict": "revision_required",
            "summary": "Test summary",
            "issues": [
                {
                    "issue_id": "issue-001",
                    "severity": "critical",
                    "description": "Test",
                    "affected_area": "",
                    "rationale": "",
                    "suggestion": "",
                    "category": "other",
                }
            ],
            "suggestions": ["suggestion1"],
            "next_round_focus": "focus",
            "timestamp": "2026-01-17T10:00:00",
        }

        feedback = ReviewFeedback.from_dict(data)

        assert feedback.feedback_id == "fb-12345678"
        assert feedback.verdict == "revision_required"
        assert len(feedback.issues) == 1
        assert feedback.issues[0].issue_id == "issue-001"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
