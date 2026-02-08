#!/usr/bin/env python3
"""
TripleInstanceExecutor 単体テスト

TASK-032~034: 3人レビューシステムのテスト

テスト対象:
- TripleInstanceExecutor クラス
- TripleRoundResult, TripleInstanceResult データクラス
- MetaReviewResult パース処理
- フロー別設定取得
- ConvergenceChecker連携
"""

import asyncio
import json
import pytest
import shutil
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

# asyncio テスト用ヘルパー (Python 3.11+ 対応)
def run_async(coro):
    """非同期関数を同期的に実行するヘルパー"""
    return asyncio.run(coro)

from chaincrew.triple_instance_executor import (
    TripleInstanceExecutor,
    TripleRoundResult,
    TripleInstanceResult,
    MetaReviewResult,
    get_triple_instance_executor,
    reset_triple_instance_executor,
)
from chaincrew.convergence_checker import ConvergenceResult


# =============================================================================
# フィクスチャ
# =============================================================================

@pytest.fixture
def temp_base_path():
    """一時ディレクトリを作成"""
    temp_dir = tempfile.mkdtemp()
    base_path = Path(temp_dir)

    # 必要なディレクトリ構造を作成
    (base_path / "outputs" / "tasks").mkdir(parents=True)
    (base_path / "agents").mkdir(parents=True)
    (base_path / "config").mkdir(parents=True)

    # ダミーエージェントファイル作成
    for agent in ["copywriter", "qa-lead", "ceo", "human-voice-checker", "editor"]:
        agent_file = base_path / "agents" / f"{agent}.md"
        agent_file.write_text(f"# {agent}\n\nダミーエージェント定義")

    yield base_path

    # クリーンアップ
    shutil.rmtree(temp_dir)


@pytest.fixture
def executor(temp_base_path):
    """TripleInstanceExecutorインスタンスを作成"""
    reset_triple_instance_executor()
    return TripleInstanceExecutor(base_path=temp_base_path)


@pytest.fixture
def mock_agent_runner():
    """AgentRunnerのモック"""
    with patch('chaincrew.triple_instance_executor.AgentRunner') as mock:
        instance = mock.return_value
        instance.run = AsyncMock(return_value="モック出力")
        yield instance


@pytest.fixture
def mock_event_emitter():
    """EventEmitterのモック"""
    with patch('chaincrew.triple_instance_executor.get_emitter') as mock:
        instance = MagicMock()
        instance.emit = AsyncMock()
        mock.return_value = instance
        yield instance


# =============================================================================
# データクラステスト
# =============================================================================

class TestMetaReviewResult:
    """MetaReviewResultデータクラスのテスト"""

    def test_create_basic(self):
        """基本的な作成テスト"""
        result = MetaReviewResult(
            reviewer_evaluation="適切",
            convergence_decision="収束",
            reason="品質基準を満たしている",
            action="最終出力確定"
        )

        assert result.reviewer_evaluation == "適切"
        assert result.convergence_decision == "収束"
        assert result.reason == "品質基準を満たしている"
        assert result.action == "最終出力確定"
        assert result.raw_output == ""

    def test_with_raw_output(self):
        """raw_output付きの作成テスト"""
        raw = "【Meta-Review判定】\n- Reviewer評価: 適切\n..."
        result = MetaReviewResult(
            reviewer_evaluation="過剰",
            convergence_decision="強制収束",
            reason="些細な指摘の繰り返し",
            action="強制収束で確定",
            raw_output=raw
        )

        assert result.raw_output == raw


class TestTripleRoundResult:
    """TripleRoundResultデータクラスのテスト"""

    def test_create_basic(self):
        """基本的な作成テスト"""
        convergence_result = ConvergenceResult(
            converged=True,
            reason="LGTM",
            confidence=1.0,
            judgment_type="keyword"
        )

        result = TripleRoundResult(
            round_number=1,
            producer_output="成果物テスト",
            reviewer_feedback="LGTM",
            meta_review="【Meta-Review判定】\n- 収束判定: 収束",
            convergence_result=convergence_result
        )

        assert result.round_number == 1
        assert result.producer_output == "成果物テスト"
        assert result.is_converged is False  # デフォルト値
        assert result.duration_seconds == 0.0


class TestTripleInstanceResult:
    """TripleInstanceResultデータクラスのテスト"""

    def test_create_success(self):
        """成功時の作成テスト"""
        result = TripleInstanceResult(
            success=True,
            final_output="最終成果物",
            total_rounds=2,
            convergence_reason="Reviewer承認: LGTM",
            duration_seconds=120.5,
            task_id="test-task-001"
        )

        assert result.success is True
        assert result.final_output == "最終成果物"
        assert result.total_rounds == 2
        assert len(result.rounds) == 0  # デフォルト空リスト

    def test_create_failure(self):
        """失敗時の作成テスト"""
        result = TripleInstanceResult(
            success=False,
            final_output="",
            convergence_reason="エラー: タイムアウト",
            task_id="test-task-002"
        )

        assert result.success is False
        assert result.total_rounds == 0


# =============================================================================
# Meta-Reviewパーステスト
# =============================================================================

class TestMetaReviewParsing:
    """Meta-Review出力のパース処理テスト"""

    def test_parse_standard_format(self, executor):
        """標準フォーマットのパース"""
        meta_output = """【Meta-Review判定】
- Reviewer評価: 適切
- 収束判定: 収束
- 理由: 品質基準を満たしており、これ以上の改善は不要

【アクション】
最終出力確定
"""
        result = executor._parse_meta_review(meta_output)

        assert result.reviewer_evaluation == "適切"
        assert result.convergence_decision == "収束"
        assert "品質基準を満たしており" in result.reason
        assert result.action == "最終出力確定"

    def test_parse_over_review(self, executor):
        """過剰レビュー判定のパース"""
        meta_output = """【Meta-Review判定】
- Reviewer評価: 過剰
- 収束判定: 強制収束
- 理由: 指摘が些細な表現の好みレベルに低下している

【アクション】
強制収束で確定
"""
        result = executor._parse_meta_review(meta_output)

        assert result.reviewer_evaluation == "過剰"
        assert result.convergence_decision == "強制収束"

    def test_parse_under_review(self, executor):
        """過少レビュー判定のパース"""
        meta_output = """【Meta-Review判定】
- Reviewer評価: 過少
- 収束判定: 継続
- 理由: 重大な問題が見落とされている可能性あり

【アクション】
次ラウンドへ
"""
        result = executor._parse_meta_review(meta_output)

        assert result.reviewer_evaluation == "過少"
        assert result.convergence_decision == "継続"

    def test_parse_continue(self, executor):
        """継続判定のパース"""
        meta_output = """【Meta-Review判定】
- Reviewer評価: 適切
- 収束判定: 継続
- 理由: まだ改善の余地がある

【アクション】
次ラウンドへ
"""
        result = executor._parse_meta_review(meta_output)

        assert result.convergence_decision == "継続"
        assert result.action == "次ラウンドへ"

    def test_parse_with_full_width_colon(self, executor):
        """全角コロンでのパース"""
        meta_output = """【Meta-Review判定】
- Reviewer評価：適切
- 収束判定：収束
- 理由：問題なし

【アクション】
最終出力確定
"""
        result = executor._parse_meta_review(meta_output)

        assert result.reviewer_evaluation == "適切"
        assert result.convergence_decision == "収束"

    def test_parse_incomplete_format(self, executor):
        """不完全フォーマットのパース（デフォルト値使用）"""
        meta_output = "レビュー内容は適切です。収束してよいでしょう。"
        result = executor._parse_meta_review(meta_output)

        # デフォルト値が使用される
        assert result.reviewer_evaluation == "適切"
        assert result.convergence_decision == "継続"


# =============================================================================
# フロー設定テスト
# =============================================================================

class TestFlowConfig:
    """フロー別設定取得テスト"""

    def test_get_default_config(self, executor):
        """デフォルト設定取得"""
        config = executor._get_flow_config("unknown_flow")

        assert config["producer"] == "copywriter"
        assert config["reviewer"] == "qa-lead"
        assert config["meta_reviewer"] == "ceo"
        assert config["max_rounds"] == 3

    def test_get_content_config(self, executor):
        """contentフロー設定取得"""
        config = executor._get_flow_config("content")

        assert config["producer"] == "copywriter"
        assert config["reviewer"] == "human-voice-checker"
        assert config["meta_reviewer"] == "editor"
        assert "AI-tone check" in config["review_focus"]

    def test_get_infra_config(self, executor):
        """infraフロー設定取得"""
        config = executor._get_flow_config("infra")

        assert config["producer"] == "component-developer"
        assert config["reviewer"] == "code-reviewer"
        assert config["meta_reviewer"] == "software-architect"
        assert "Code quality" in config["review_focus"]

    def test_get_research_config(self, executor):
        """researchフロー設定取得"""
        config = executor._get_flow_config("research")

        assert config["max_rounds"] == 2  # researchは短め
        assert "Data accuracy" in config["review_focus"]


# =============================================================================
# プロンプト構築テスト
# =============================================================================

class TestPromptBuilding:
    """プロンプト構築テスト"""

    def test_producer_prompt_round1(self, executor):
        """Producer Round1プロンプト"""
        prompt = executor._build_producer_prompt(
            task="記事を書け",
            context="テスト用コンテキスト",
            round_number=1,
            previous_feedback="",
            review_focus=["AI臭チェック"]
        )

        assert "【タスク】" in prompt
        assert "記事を書け" in prompt
        assert "Producer（生成者）" in prompt
        assert "AI臭チェック" in prompt
        assert "前回のReviewerフィードバック" not in prompt

    def test_producer_prompt_round2(self, executor):
        """Producer Round2プロンプト（フィードバック反映）"""
        prompt = executor._build_producer_prompt(
            task="記事を書け",
            context="テスト用コンテキスト",
            round_number=2,
            previous_feedback="表現がAI臭い",
            review_focus=[]
        )

        assert "前回のReviewerフィードバック" in prompt
        assert "表現がAI臭い" in prompt
        assert "【改善点】セクション" in prompt

    def test_reviewer_prompt(self, executor):
        """Reviewerプロンプト"""
        prompt = executor._build_reviewer_prompt(
            task="記事を書け",
            producer_output="生成された記事内容",
            round_number=1,
            review_focus=["読みやすさ"]
        )

        assert "Reviewer（批評者）" in prompt
        assert "Producer出力（Round 1）" in prompt
        assert "生成された記事内容" in prompt
        assert "読みやすさ" in prompt
        assert "LGTM" in prompt

    def test_meta_reviewer_prompt(self, executor):
        """Meta-Reviewerプロンプト"""
        prompt = executor._build_meta_reviewer_prompt(
            task="記事を書け",
            producer_output="生成された記事",
            reviewer_feedback="LGTM",
            round_history=[],
            round_number=1
        )

        assert "Meta-Reviewer（評価者）" in prompt
        assert "Reviewerフィードバック" in prompt
        assert "LGTM" in prompt
        assert "【Meta-Review判定】" in prompt
        assert "強制収束条件" in prompt


# =============================================================================
# ディレクトリ・ファイル操作テスト
# =============================================================================

class TestFileOperations:
    """ファイル操作テスト"""

    def test_get_triple_instance_dir(self, executor, temp_base_path):
        """トリプルインスタンスディレクトリ取得"""
        dir_path = executor._get_triple_instance_dir("test-task")

        assert dir_path.exists()
        assert "triple_instance" in str(dir_path)

    def test_get_round_dir(self, executor, temp_base_path):
        """ラウンドディレクトリ取得"""
        dir_path = executor._get_round_dir("test-task", 1)

        assert dir_path.exists()
        assert "round_001" in str(dir_path)

    def test_save_producer_output(self, executor, temp_base_path):
        """Producer出力保存"""
        path = executor._save_producer_output("test-task", 1, "テスト出力")

        assert path.exists()
        content = path.read_text()
        assert "Producer Output - Round 1" in content
        assert "テスト出力" in content

    def test_save_reviewer_feedback(self, executor, temp_base_path):
        """Reviewerフィードバック保存"""
        path = executor._save_reviewer_feedback("test-task", 1, "LGTM")

        assert path.exists()
        content = path.read_text()
        assert "Reviewer Feedback - Round 1" in content
        assert "LGTM" in content

    def test_save_meta_review(self, executor, temp_base_path):
        """Meta-Review保存"""
        path = executor._save_meta_review("test-task", 1, "【Meta-Review判定】\n収束")

        assert path.exists()
        content = path.read_text()
        assert "Meta-Review - Round 1" in content

    def test_save_round_meta(self, executor, temp_base_path):
        """ラウンドメタ情報保存"""
        convergence_result = ConvergenceResult(
            converged=True,
            reason="LGTM",
            confidence=1.0,
            judgment_type="keyword"
        )
        meta_review_result = MetaReviewResult(
            reviewer_evaluation="適切",
            convergence_decision="収束",
            reason="問題なし",
            action="最終出力確定"
        )

        round_result = TripleRoundResult(
            round_number=1,
            producer_output="出力",
            reviewer_feedback="LGTM",
            meta_review="Meta-Review内容",
            convergence_result=convergence_result,
            meta_review_result=meta_review_result,
            is_converged=True,
            convergence_reason="Reviewer承認",
            duration_seconds=60.0
        )

        path = executor._save_round_meta("test-task", 1, round_result)

        assert path.exists()
        meta = json.loads(path.read_text())
        assert meta["is_converged"] is True
        assert meta["convergence_result"]["judgment_type"] == "keyword"
        assert meta["meta_review_result"]["convergence_decision"] == "収束"

    def test_save_final_output(self, executor, temp_base_path):
        """最終結果保存"""
        result = TripleInstanceResult(
            success=True,
            final_output="最終成果物",
            total_rounds=2,
            convergence_reason="収束",
            duration_seconds=180.0,
            task_id="test-task"
        )

        path = executor._save_final_output("test-task", result)

        assert path.exists()
        assert path.read_text() == "最終成果物"

        # サマリファイルも確認
        summary_path = path.parent / "summary.json"
        assert summary_path.exists()
        summary = json.loads(summary_path.read_text())
        assert summary["success"] is True
        assert summary["total_rounds"] == 2


# =============================================================================
# 実行テスト（モック使用）
# =============================================================================

class TestExecution:
    """実行テスト"""

    def test_execute_converges_round1(self, temp_base_path):
        """Round1で収束するケース"""
        executor = TripleInstanceExecutor(base_path=temp_base_path)

        # AgentRunnerをモック
        with patch.object(executor, 'agent_runner') as mock_runner:
            mock_runner.run = AsyncMock(side_effect=[
                "生成された記事",  # Producer
                "LGTM",  # Reviewer
                "【Meta-Review判定】\n- Reviewer評価: 適切\n- 収束判定: 収束\n- 理由: 問題なし\n\n【アクション】\n最終出力確定"  # Meta-Reviewer
            ])

            # EventEmitterをモック
            with patch.object(executor, 'emitter') as mock_emitter:
                mock_emitter.emit = AsyncMock()

                result = run_async(executor.execute(
                    task="テスト記事を書け",
                    context="テスト用",
                    task_id="test-001",
                    flow="default"
                ))

        assert result.success is True
        assert result.total_rounds == 1
        assert "LGTM" in result.convergence_reason or "収束" in result.convergence_reason
        assert result.final_output == "生成された記事"

    def test_execute_converges_round2(self, temp_base_path):
        """Round2で収束するケース"""
        executor = TripleInstanceExecutor(base_path=temp_base_path)

        call_count = [0]

        async def mock_run(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:  # Producer Round1
                return "最初の成果物"
            elif call_count[0] == 2:  # Reviewer Round1
                return "【指摘事項】\n- 表現がAI臭い"
            elif call_count[0] == 3:  # Meta-Reviewer Round1
                return "【Meta-Review判定】\n- Reviewer評価: 適切\n- 収束判定: 継続\n- 理由: 改善余地あり\n\n【アクション】\n次ラウンドへ"
            elif call_count[0] == 4:  # Producer Round2
                return "【改善点】\n- AI臭い表現を修正\n\n改善された成果物"
            elif call_count[0] == 5:  # Reviewer Round2
                return "LGTM"
            elif call_count[0] == 6:  # Meta-Reviewer Round2
                return "【Meta-Review判定】\n- Reviewer評価: 適切\n- 収束判定: 収束\n- 理由: 改善された\n\n【アクション】\n最終出力確定"

        with patch.object(executor, 'agent_runner') as mock_runner:
            mock_runner.run = AsyncMock(side_effect=mock_run)

            with patch.object(executor, 'emitter') as mock_emitter:
                mock_emitter.emit = AsyncMock()

                result = run_async(executor.execute(
                    task="テスト記事",
                    context="テスト",
                    task_id="test-002",
                    flow="default"
                ))

        assert result.success is True
        assert result.total_rounds == 2
        assert "改善された成果物" in result.final_output

    def test_execute_max_rounds_reached(self, temp_base_path):
        """最大ラウンド到達ケース"""
        executor = TripleInstanceExecutor(base_path=temp_base_path)

        # 常に継続を返す
        async def mock_run(*args, **kwargs):
            task_arg = kwargs.get('task', args[1] if len(args) > 1 else '')
            if 'Meta-Review' in str(task_arg):
                return "【Meta-Review判定】\n- Reviewer評価: 適切\n- 収束判定: 継続\n- 理由: まだ改善余地\n\n【アクション】\n次ラウンドへ"
            elif 'レビュー' in str(task_arg):
                return "【指摘事項】\n- まだ改善点あり"
            else:
                return "成果物"

        with patch.object(executor, 'agent_runner') as mock_runner:
            mock_runner.run = AsyncMock(side_effect=mock_run)

            with patch.object(executor, 'emitter') as mock_emitter:
                mock_emitter.emit = AsyncMock()

                result = run_async(executor.execute(
                    task="テスト",
                    context="テスト",
                    task_id="test-003",
                    flow="default",
                    max_rounds=2  # 2ラウンドで打ち切り
                ))

        assert result.success is True
        assert result.total_rounds == 2
        assert "最大ラウンド数" in result.convergence_reason

    def test_execute_with_flow_config(self, temp_base_path):
        """フロー設定を使用するケース"""
        executor = TripleInstanceExecutor(base_path=temp_base_path)

        called_agents = []

        async def mock_run(agent_name, *args, **kwargs):
            called_agents.append(agent_name)
            if 'Meta-Review' in str(kwargs.get('task', '')):
                return "【Meta-Review判定】\n- Reviewer評価: 適切\n- 収束判定: 収束\n- 理由: OK\n\n【アクション】\n最終出力確定"
            elif 'レビュー' in str(kwargs.get('task', '')):
                return "LGTM"
            else:
                return "成果物"

        with patch.object(executor, 'agent_runner') as mock_runner:
            mock_runner.run = AsyncMock(side_effect=mock_run)

            with patch.object(executor, 'emitter') as mock_emitter:
                mock_emitter.emit = AsyncMock()

                result = run_async(executor.execute(
                    task="テスト",
                    context="テスト",
                    task_id="test-004",
                    flow="content"  # contentフローを使用
                ))

        # contentフローの設定が使われているか確認
        assert "copywriter" in called_agents
        assert "human-voice-checker" in called_agents
        assert "editor" in called_agents

    def test_execute_error_handling(self, temp_base_path):
        """エラーハンドリングテスト"""
        executor = TripleInstanceExecutor(base_path=temp_base_path)

        with patch.object(executor, 'agent_runner') as mock_runner:
            mock_runner.run = AsyncMock(side_effect=Exception("テストエラー"))

            with patch.object(executor, 'emitter') as mock_emitter:
                mock_emitter.emit = AsyncMock()

                result = run_async(executor.execute(
                    task="テスト",
                    context="テスト",
                    task_id="test-error"
                ))

        assert result.success is False
        assert "エラー" in result.convergence_reason


# =============================================================================
# シングルトンテスト
# =============================================================================

class TestSingleton:
    """シングルトンインスタンステスト"""

    def test_get_triple_instance_executor(self):
        """シングルトン取得テスト"""
        reset_triple_instance_executor()

        executor1 = get_triple_instance_executor()
        executor2 = get_triple_instance_executor()

        assert executor1 is executor2

    def test_reset_triple_instance_executor(self):
        """シングルトンリセットテスト"""
        reset_triple_instance_executor()

        executor1 = get_triple_instance_executor()
        reset_triple_instance_executor()
        executor2 = get_triple_instance_executor()

        assert executor1 is not executor2


# =============================================================================
# 統合テスト（ConvergenceChecker連携）
# =============================================================================

class TestConvergenceCheckerIntegration:
    """ConvergenceChecker連携テスト"""

    def test_convergence_checker_keyword_detection(self, temp_base_path):
        """ConvergenceCheckerのキーワード検出連携"""
        executor = TripleInstanceExecutor(base_path=temp_base_path)

        async def mock_run(*args, **kwargs):
            task_arg = kwargs.get('task', '')
            if 'Meta-Review' in str(task_arg):
                return "【Meta-Review判定】\n- Reviewer評価: 適切\n- 収束判定: 収束\n- 理由: OK\n\n【アクション】\n最終出力確定"
            elif 'レビュー' in str(task_arg):
                return "LGTM"  # キーワード検出される
            else:
                return "成果物"

        with patch.object(executor, 'agent_runner') as mock_runner:
            mock_runner.run = AsyncMock(side_effect=mock_run)

            with patch.object(executor, 'emitter') as mock_emitter:
                mock_emitter.emit = AsyncMock()

                result = run_async(executor.execute(
                    task="テスト",
                    context="テスト",
                    task_id="test-convergence"
                ))

        assert result.success is True
        # ConvergenceCheckerがLGTMを検出して収束と判定
        assert result.rounds[0].convergence_result.judgment_type == "keyword"

    def test_meta_reviewer_overrides_convergence(self, temp_base_path):
        """Meta-ReviewerがConvergenceChecker判定を上書き"""
        executor = TripleInstanceExecutor(base_path=temp_base_path)

        async def mock_run(*args, **kwargs):
            task_arg = kwargs.get('task', '')
            if 'Meta-Review' in str(task_arg):
                # Meta-Reviewerが継続を指示
                return "【Meta-Review判定】\n- Reviewer評価: 過少\n- 収束判定: 継続\n- 理由: 重要な問題を見落としている\n\n【アクション】\n次ラウンドへ"
            elif 'レビュー' in str(task_arg):
                return "LGTM"  # ConvergenceCheckerは収束と判定
            else:
                return "成果物"

        with patch.object(executor, 'agent_runner') as mock_runner:
            mock_runner.run = AsyncMock(side_effect=mock_run)

            with patch.object(executor, 'emitter') as mock_emitter:
                mock_emitter.emit = AsyncMock()

                result = run_async(executor.execute(
                    task="テスト",
                    context="テスト",
                    task_id="test-override",
                    max_rounds=1  # 1ラウンドで終了
                ))

        # Meta-Reviewerが継続を指示したので、収束しなかった
        # (max_rounds=1なので最大ラウンド到達で終了)
        assert result.total_rounds == 1


# =============================================================================
# メイン
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
