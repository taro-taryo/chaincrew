"""
RetryHandler テスト

QA-011: ハンドラ系テストコード作成
対象: scripts/chaincrew/retry_handler.py
"""

import pytest
from unittest.mock import MagicMock, patch

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from chaincrew.retry_handler import RetryHandler
from chaincrew.models import QAValidationResult, RetryDecision


class TestRetryHandlerInit:
    """RetryHandler初期化テスト"""

    def test_init_creates_handler(self):
        """初期化が正常に完了する"""
        handler = RetryHandler()
        assert handler is not None
        assert handler.previous_feedback is None


class TestRetryHandlerDecide:
    """RetryHandler.decide()のテスト"""

    @pytest.fixture
    def handler(self):
        return RetryHandler()

    @pytest.fixture
    def qa_passed(self):
        return QAValidationResult(
            passed=True,
            feedback="問題なし",
            violations=[],
            suggestions=[]
        )

    @pytest.fixture
    def qa_failed(self):
        return QAValidationResult(
            passed=False,
            feedback="品質基準未達",
            violations=[],
            suggestions=[]
        )

    @pytest.fixture
    def qa_failed_with_violations(self):
        return QAValidationResult(
            passed=False,
            feedback="品質基準未達",
            violations=["文字数不足", "構成不備"],
            suggestions=["見出しを追加"]
        )

    # === 分解度数テスト ===

    @pytest.mark.asyncio
    async def test_high_decomposition_level_returns_decompose(self, handler, qa_passed):
        """分解度数4以上はdecomposeを返す"""
        decision = await handler.decide(
            qa_result=qa_passed,
            retry_count=0,
            max_retries=3,
            decomposition_level=4
        )

        assert decision.action == "decompose"
        assert "分解度数" in decision.reason

    @pytest.mark.asyncio
    async def test_decomposition_level_5_returns_decompose(self, handler, qa_passed):
        """分解度数5でもdecomposeを返す"""
        decision = await handler.decide(
            qa_result=qa_passed,
            retry_count=0,
            max_retries=3,
            decomposition_level=5
        )

        assert decision.action == "decompose"

    @pytest.mark.asyncio
    async def test_decomposition_level_3_does_not_trigger_decompose(self, handler, qa_passed):
        """分解度数3ではdecomposeをトリガーしない（他の条件次第）"""
        decision = await handler.decide(
            qa_result=qa_passed,
            retry_count=0,
            max_retries=3,
            decomposition_level=3
        )

        # 分解度数3かつQA PASSの場合、retryを返す（予期しない状態）
        assert decision.action == "retry"

    # === 致命的エラーテスト ===

    @pytest.mark.asyncio
    async def test_critical_error_returns_decompose(self, handler):
        """致命的エラー検出でdecomposeを返す"""
        qa_result = QAValidationResult(
            passed=False,
            feedback="致命的エラーが発生しました",
            violations=[],
            suggestions=[]
        )

        decision = await handler.decide(
            qa_result=qa_result,
            retry_count=0,
            max_retries=3,
            decomposition_level=2
        )

        assert decision.action == "decompose"
        assert "致命的" in decision.reason or "タスク分解" in decision.reason

    # === QA NG テスト ===

    @pytest.mark.asyncio
    async def test_qa_ng_returns_decompose(self, handler, qa_failed):
        """QA NG発生時はdecomposeを返す"""
        decision = await handler.decide(
            qa_result=qa_failed,
            retry_count=0,
            max_retries=3,
            decomposition_level=2
        )

        assert decision.action == "decompose"
        assert "タスク分解" in decision.reason

    @pytest.mark.asyncio
    async def test_qa_ng_with_violations_returns_decompose(self, handler, qa_failed_with_violations):
        """違反がある場合はdecomposeを返す"""
        decision = await handler.decide(
            qa_result=qa_failed_with_violations,
            retry_count=0,
            max_retries=3,
            decomposition_level=2
        )

        assert decision.action == "decompose"
        assert "違反" in decision.reason or "タスク分解" in decision.reason

    # === max_retries テスト ===

    @pytest.mark.asyncio
    async def test_max_retries_exceeded_returns_fail(self, handler, qa_passed):
        """max_retries超過でfailを返す"""
        decision = await handler.decide(
            qa_result=qa_passed,
            retry_count=3,
            max_retries=3,
            decomposition_level=2
        )

        assert decision.action == "fail"
        assert "最大リトライ" in decision.reason

    @pytest.mark.asyncio
    async def test_retry_count_below_max_does_not_fail(self, handler, qa_passed):
        """retry_count < max_retriesではfailしない"""
        decision = await handler.decide(
            qa_result=qa_passed,
            retry_count=2,
            max_retries=3,
            decomposition_level=2
        )

        assert decision.action != "fail"

    # === Decision Tree 優先順位テスト ===

    @pytest.mark.asyncio
    async def test_decomposition_level_takes_priority(self, handler, qa_failed):
        """分解度数4+が最優先"""
        decision = await handler.decide(
            qa_result=qa_failed,
            retry_count=5,  # max_retries超過
            max_retries=3,
            decomposition_level=4  # 分解度数4
        )

        # 分解度数4が優先されてdecompose
        assert decision.action == "decompose"
        assert "分解度数" in decision.reason


class TestRetryHandlerBuildRetryPrompt:
    """RetryHandler.build_retry_prompt()のテスト"""

    @pytest.fixture
    def handler(self):
        return RetryHandler()

    def test_build_retry_prompt_includes_original_task(self, handler):
        """元のタスクが含まれる"""
        qa_result = QAValidationResult(
            passed=False,
            feedback="テストフィードバック",
            violations=[],
            suggestions=[]
        )

        prompt = handler.build_retry_prompt(
            original_task="記事を書いてください",
            qa_result=qa_result
        )

        assert "記事を書いてください" in prompt

    def test_build_retry_prompt_includes_feedback(self, handler):
        """フィードバックが含まれる"""
        qa_result = QAValidationResult(
            passed=False,
            feedback="品質が低いです",
            violations=[],
            suggestions=[]
        )

        prompt = handler.build_retry_prompt(
            original_task="タスク",
            qa_result=qa_result
        )

        assert "品質が低いです" in prompt

    def test_build_retry_prompt_includes_violations(self, handler):
        """違反が含まれる"""
        qa_result = QAValidationResult(
            passed=False,
            feedback="",
            violations=["文字数不足", "構成不備"],
            suggestions=[]
        )

        prompt = handler.build_retry_prompt(
            original_task="タスク",
            qa_result=qa_result
        )

        assert "文字数不足" in prompt
        assert "構成不備" in prompt

    def test_build_retry_prompt_includes_suggestions(self, handler):
        """提案が含まれる"""
        qa_result = QAValidationResult(
            passed=False,
            feedback="",
            violations=[],
            suggestions=["見出しを追加", "本文を充実"]
        )

        prompt = handler.build_retry_prompt(
            original_task="タスク",
            qa_result=qa_result
        )

        assert "見出しを追加" in prompt
        assert "本文を充実" in prompt

    def test_build_retry_prompt_empty_violations(self, handler):
        """違反なしの場合も正常動作"""
        qa_result = QAValidationResult(
            passed=False,
            feedback="フィードバック",
            violations=[],
            suggestions=[]
        )

        prompt = handler.build_retry_prompt(
            original_task="タスク",
            qa_result=qa_result
        )

        assert "タスク" in prompt
        assert "なし" in prompt  # 違反なしの表示


class TestRetryDecisionModel:
    """RetryDecisionモデルのテスト"""

    def test_retry_decision_creation(self):
        """RetryDecision作成"""
        decision = RetryDecision(
            action="decompose",
            reason="テスト理由"
        )

        assert decision.action == "decompose"
        assert decision.reason == "テスト理由"

    def test_retry_decision_actions(self):
        """RetryDecisionのアクション種別"""
        actions = ["retry", "decompose", "fail"]

        for action in actions:
            decision = RetryDecision(action=action, reason="テスト")
            assert decision.action == action
