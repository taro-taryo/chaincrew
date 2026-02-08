"""
AgentRunner v3.24 統合テスト

TASK-047: 統合テスト環境構築
作成日: 2026-01-17

テスト対象:
- AgentRunner
- InstanceRole
- InstanceContext
- RunResult
- インスタンス分離機能
"""

import pytest
from pathlib import Path
import sys
from datetime import datetime

# プロジェクトルートをパスに追加
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

# 循環インポートを避けるため、直接モジュールからインポート
from chaincrew.agents.agent_runner import (
    AgentRunner,
    InstanceRole,
    InstanceContext,
    RunResult,
)


class TestInstanceRole:
    """InstanceRoleのテスト"""

    def test_role_constants(self):
        """ロール定数が正しく定義されている"""
        assert InstanceRole.PRODUCER == "producer"
        assert InstanceRole.REVIEWER == "reviewer"
        assert InstanceRole.META_REVIEWER == "meta_reviewer"
        assert InstanceRole.SINGLE == "single"


class TestInstanceContext:
    """InstanceContextのテスト"""

    def test_create_context(self):
        """コンテキスト作成"""
        context = InstanceContext(
            instance_id="test123",
            role=InstanceRole.PRODUCER,
            round_number=1,
        )

        assert context.instance_id == "test123"
        assert context.role == InstanceRole.PRODUCER
        assert context.round_number == 1
        assert context.previous_outputs == []
        assert context.shared_data == {}

    def test_add_output(self):
        """出力追加"""
        context = InstanceContext(
            instance_id="test123",
            role=InstanceRole.PRODUCER,
        )

        context.add_output("copywriter", InstanceRole.PRODUCER, "Sample output")

        assert len(context.previous_outputs) == 1
        assert context.previous_outputs[0]["agent_id"] == "copywriter"
        assert context.previous_outputs[0]["role"] == InstanceRole.PRODUCER
        assert context.previous_outputs[0]["output"] == "Sample output"
        assert "timestamp" in context.previous_outputs[0]

    def test_get_outputs_by_role(self):
        """ロール別出力取得"""
        context = InstanceContext(
            instance_id="test123",
            role=InstanceRole.META_REVIEWER,
        )

        context.add_output("copywriter", InstanceRole.PRODUCER, "Producer output")
        context.add_output("qa-lead", InstanceRole.REVIEWER, "Reviewer output")
        context.add_output("copywriter", InstanceRole.PRODUCER, "Producer output 2")

        producer_outputs = context.get_outputs_by_role(InstanceRole.PRODUCER)
        reviewer_outputs = context.get_outputs_by_role(InstanceRole.REVIEWER)

        assert len(producer_outputs) == 2
        assert len(reviewer_outputs) == 1

    def test_format_previous_outputs_empty(self):
        """空の出力フォーマット"""
        context = InstanceContext(
            instance_id="test123",
            role=InstanceRole.PRODUCER,
        )

        formatted = context.format_previous_outputs()
        assert formatted == ""

    def test_format_previous_outputs_with_data(self):
        """出力ありのフォーマット"""
        context = InstanceContext(
            instance_id="test123",
            role=InstanceRole.REVIEWER,
        )

        context.add_output("copywriter", InstanceRole.PRODUCER, "Test content")

        formatted = context.format_previous_outputs()

        assert "前インスタンスの出力" in formatted
        assert "Producer" in formatted
        assert "copywriter" in formatted
        assert "Test content" in formatted


class TestAgentRunner:
    """AgentRunnerのテスト"""

    @pytest.fixture
    def runner(self):
        # エージェントファイルを見つけるためにプロジェクトルートを指定
        return AgentRunner(base_path=PROJECT_ROOT)

    def test_create_instance_context(self, runner):
        """インスタンスコンテキスト作成"""
        context = runner.create_instance_context(
            role=InstanceRole.PRODUCER,
            round_number=1,
        )

        assert context.role == InstanceRole.PRODUCER
        assert context.round_number == 1
        assert len(context.instance_id) == 8  # UUID短縮形

    def test_get_instance_context(self, runner):
        """インスタンスコンテキスト取得"""
        context = runner.create_instance_context()
        retrieved = runner.get_instance_context(context.instance_id)

        assert retrieved is context

    def test_get_nonexistent_context(self, runner):
        """存在しないコンテキスト取得"""
        result = runner.get_instance_context("nonexistent")
        assert result is None

    def test_load_agent(self, runner):
        """エージェント定義読み込み"""
        agent_def = runner.load_agent("copywriter")

        # agents/ directory may not exist on clean-main
        if "見つかりません" in agent_def:
            pytest.skip("agents/ directory not tracked on clean-main")

        assert "copywriter" in agent_def.lower() or "Copywriter" in agent_def
        assert len(agent_def) > 100  # 定義があることを確認

    def test_load_nonexistent_agent(self, runner):
        """存在しないエージェント読み込み"""
        result = runner.load_agent("nonexistent-agent-xyz")

        assert "見つかりません" in result

    def test_build_system_prompt_single(self, runner):
        """単一インスタンス用システムプロンプト構築"""
        prompt = runner.build_system_prompt(
            agent_name="copywriter",
            role=InstanceRole.SINGLE,
        )

        assert "copywriter" in prompt.lower() or "Copywriter" in prompt
        assert "必須ルール" in prompt

    def test_build_system_prompt_producer(self, runner):
        """Producerロール用システムプロンプト構築"""
        prompt = runner.build_system_prompt(
            agent_name="copywriter",
            role=InstanceRole.PRODUCER,
            flow="content",
        )

        assert "Producer" in prompt
        assert "制作" in prompt or "成果物" in prompt

    def test_build_system_prompt_reviewer(self, runner):
        """Reviewerロール用システムプロンプト構築"""
        prompt = runner.build_system_prompt(
            agent_name="qa-lead",
            role=InstanceRole.REVIEWER,
            flow="content",
        )

        assert "Reviewer" in prompt
        assert "レビュー" in prompt or "フィードバック" in prompt

    def test_build_system_prompt_meta_reviewer(self, runner):
        """Meta-Reviewerロール用システムプロンプト構築"""
        prompt = runner.build_system_prompt(
            agent_name="editor",
            role=InstanceRole.META_REVIEWER,
            flow="content",
        )

        assert "Meta-Reviewer" in prompt
        assert "俯瞰" in prompt or "評価" in prompt

    def test_validate_output_clean(self, runner):
        """違反なしの出力検証"""
        output = "これは普通の文章です。問題ありません。"
        violations = runner.validate_output(output)

        # テーブルもAI臭フレーズもない
        assert len([v for v in violations if "テーブル" in v]) == 0

    def test_validate_output_with_table(self, runner):
        """テーブルありの出力検証"""
        output = """
| 項目 | 値 |
|------|-----|
| A | 1 |
"""
        violations = runner.validate_output(output)

        # テーブル検出
        assert any("テーブル" in v for v in violations)

    def test_validate_output_with_ai_smell(self, runner):
        """AI臭フレーズありの出力検証"""
        output = "これはとても便利なことをすることができます。"
        violations = runner.validate_output(output)

        # AI臭フレーズ検出
        assert any("AI臭" in v for v in violations)

    def test_get_flow_agents(self, runner):
        """フロー用エージェント設定取得"""
        agents = runner.get_flow_agents("content")

        assert "producer" in agents
        assert "reviewer" in agents
        assert "meta_reviewer" in agents
        assert agents["producer"] == "copywriter"

    def test_get_flow_agents_default(self, runner):
        """デフォルトフロー用エージェント設定取得"""
        agents = runner.get_flow_agents("unknown-flow")

        # defaultの設定が返される
        assert "producer" in agents
        assert "reviewer" in agents
        assert "meta_reviewer" in agents


class TestRoleTaskSupplement:
    """ロール別タスク補足のテスト"""

    @pytest.fixture
    def runner(self):
        return AgentRunner()

    def test_producer_round_1(self, runner):
        """Producer Round 1のタスク補足"""
        context = InstanceContext(
            instance_id="test",
            role=InstanceRole.PRODUCER,
            round_number=1,
        )

        supplement = runner._build_role_task_supplement(
            InstanceRole.PRODUCER,
            context,
        )

        assert "初回" in supplement
        assert "制作" in supplement

    def test_producer_round_n(self, runner):
        """Producer Round N (N>1)のタスク補足"""
        context = InstanceContext(
            instance_id="test",
            role=InstanceRole.PRODUCER,
            round_number=2,
        )

        supplement = runner._build_role_task_supplement(
            InstanceRole.PRODUCER,
            context,
        )

        assert "Round 2" in supplement
        assert "修正" in supplement

    def test_reviewer_supplement(self, runner):
        """Reviewerのタスク補足"""
        context = InstanceContext(
            instance_id="test",
            role=InstanceRole.REVIEWER,
        )

        supplement = runner._build_role_task_supplement(
            InstanceRole.REVIEWER,
            context,
        )

        assert "レビュー" in supplement
        assert "フィードバック" in supplement

    def test_meta_reviewer_supplement(self, runner):
        """Meta-Reviewerのタスク補足"""
        context = InstanceContext(
            instance_id="test",
            role=InstanceRole.META_REVIEWER,
        )

        supplement = runner._build_role_task_supplement(
            InstanceRole.META_REVIEWER,
            context,
        )

        assert "CONTINUE" in supplement
        assert "FINALIZE" in supplement
        assert "品質スコア" in supplement


class TestRunResult:
    """RunResultのテスト"""

    def test_success_result(self):
        """成功結果"""
        result = RunResult(
            success=True,
            output="Test output",
            agent_id="copywriter",
            instance_id="test123",
            role=InstanceRole.PRODUCER,
            violations=[],
            hooks_executed={"pre_check": True},
        )

        assert result.success is True
        assert result.output == "Test output"
        assert result.error is None

    def test_failure_result(self):
        """失敗結果"""
        result = RunResult(
            success=False,
            output="",
            agent_id="copywriter",
            instance_id="test123",
            role=InstanceRole.PRODUCER,
            error="Connection failed",
        )

        assert result.success is False
        assert result.error == "Connection failed"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
