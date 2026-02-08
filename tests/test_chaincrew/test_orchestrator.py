"""
test_orchestrator.py - TaskOrchestrator テスト

P0: コア実行系、全フローの統括
テスト対象: scripts/chaincrew/orchestrator.py
"""

import pytest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import sys

# プロジェクトルートをパスに追加
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from chaincrew.orchestrator import TaskOrchestrator
from chaincrew.models import TaskResult, CompletionCondition


class TestTaskOrchestratorInit:
    """初期化テスト"""

    def test_init_default_path(self):
        """デフォルトパスで初期化"""
        orchestrator = TaskOrchestrator()
        assert orchestrator.base_path is not None
        assert orchestrator.execution_loop is not None
        assert orchestrator.flow_router is not None

    def test_init_custom_path(self, tmp_path):
        """カスタムパスで初期化"""
        orchestrator = TaskOrchestrator(base_path=tmp_path)
        assert orchestrator.base_path == tmp_path


class TestExtractConditions:
    """完了条件抽出テスト"""

    def test_extract_default_condition(self):
        """デフォルト条件（Markdownテーブルなし）が抽出される"""
        orchestrator = TaskOrchestrator()
        conditions = orchestrator._extract_conditions("テストタスク")

        assert len(conditions) >= 1
        assert any(c.check_type == "no_table" for c in conditions)

    def test_extract_file_condition(self):
        """ファイルパス指定時にfile_exists条件が抽出される"""
        orchestrator = TaskOrchestrator()
        conditions = orchestrator._extract_conditions(
            "/data/test.md を作成してください"
        )

        file_conditions = [c for c in conditions if c.check_type == "file_exists"]
        assert len(file_conditions) >= 1

    def test_extract_create_condition(self):
        """「作成」パターンでword_count条件が抽出される"""
        orchestrator = TaskOrchestrator()
        conditions = orchestrator._extract_conditions(
            "レポートを作成してください"
        )

        word_conditions = [c for c in conditions if c.check_type == "word_count"]
        assert len(word_conditions) >= 1


class TestListFlows:
    """フロー一覧テスト"""

    def test_list_flows_returns_dict(self):
        """フロー一覧が辞書で返される"""
        orchestrator = TaskOrchestrator()
        flows = orchestrator.list_flows()

        assert isinstance(flows, dict)
        assert len(flows) > 0

    def test_list_flows_contains_content(self):
        """デフォルトのcontentフローが存在"""
        orchestrator = TaskOrchestrator()
        flows = orchestrator.list_flows()

        assert "content" in flows


class TestCheckDependencies:
    """依存関係チェックテスト"""

    def test_check_dependencies_returns_dict(self):
        """依存関係チェックが辞書で返される"""
        orchestrator = TaskOrchestrator()
        result = orchestrator.check_dependencies()

        assert isinstance(result, dict)


class TestExecuteAsync:
    """非同期実行テスト"""

    @pytest.mark.asyncio
    async def test_execute_with_explicit_flow(self):
        """明示的フロー指定時のテスト"""
        orchestrator = TaskOrchestrator()

        # ExecutionLoopをモック化
        mock_result = TaskResult(
            success=True,
            output="テスト出力",
            task_id="test123",
            retry_count=0,
            duration_seconds=1.0
        )
        orchestrator.execution_loop.run = AsyncMock(return_value=mock_result)
        # CharacterInjectorをモック化（inject時に元タスクを返す）
        orchestrator.character_injector.inject = MagicMock(return_value="テストタスク")

        result = await orchestrator.execute(
            task="テストタスク",
            flow_name="content"
        )

        assert result.success is True
        assert result.output == "テスト出力"

    @pytest.mark.asyncio
    async def test_execute_auto_flow_selection(self):
        """自動フロー選択テスト"""
        orchestrator = TaskOrchestrator()

        mock_result = TaskResult(
            success=True,
            output="調査結果",
            task_id="test456",
            retry_count=0,
            duration_seconds=2.0
        )
        orchestrator.execution_loop.run = AsyncMock(return_value=mock_result)
        orchestrator.pmo_integrator.estimate_decomposition_level = AsyncMock(return_value=1)
        # CharacterInjectorをモック化（inject時に元タスクを返す）
        orchestrator.character_injector.inject = MagicMock(return_value="市場調査を行ってください")

        result = await orchestrator.execute(
            task="市場調査を行ってください",
            flow_name="auto"
        )

        assert result is not None

    @pytest.mark.asyncio
    async def test_execute_with_completion_conditions(self):
        """カスタム完了条件付き実行テスト"""
        orchestrator = TaskOrchestrator()

        mock_result = TaskResult(
            success=True,
            output="条件クリア",
            task_id="test789",
            retry_count=0,
            duration_seconds=1.5
        )
        orchestrator.execution_loop.run = AsyncMock(return_value=mock_result)
        # CharacterInjectorをモック化（inject時に元タスクを返す）
        orchestrator.character_injector.inject = MagicMock(return_value="テストタスク")

        conditions = [
            CompletionCondition(
                description="テスト条件",
                check_type="word_count",
                params={"min": 5}
            )
        ]

        result = await orchestrator.execute(
            task="テストタスク",
            flow_name="content",
            completion_conditions=conditions
        )

        assert result is not None


class TestVerifyDeliverables:
    """成果物検証テスト"""

    def test_verify_no_missing_files(self, tmp_path):
        """ファイルが全て存在する場合"""
        orchestrator = TaskOrchestrator(base_path=tmp_path)

        # テストファイル作成
        test_file = tmp_path / "test.md"
        test_file.write_text("test content")

        # モックconfig作成
        mock_config = MagicMock()
        mock_config.completion_conditions = [
            CompletionCondition(
                description="ファイル存在",
                check_type="file_exists",
                params={"path": str(test_file)}
            )
        ]

        missing = orchestrator._verify_deliverables("テスト", [mock_config])
        assert len(missing) == 0

    def test_verify_missing_files(self, tmp_path):
        """ファイルが存在しない場合"""
        orchestrator = TaskOrchestrator(base_path=tmp_path)

        mock_config = MagicMock()
        mock_config.completion_conditions = [
            CompletionCondition(
                description="存在しないファイル",
                check_type="file_exists",
                params={"path": str(tmp_path / "nonexistent.md")}
            )
        ]

        missing = orchestrator._verify_deliverables("テスト", [mock_config])
        assert len(missing) == 1
        assert "nonexistent.md" in missing


class TestAnalyzeTask:
    """タスク分析テスト"""

    @pytest.mark.asyncio
    async def test_analyze_simple_task(self):
        """シンプルなタスクの分解度数"""
        orchestrator = TaskOrchestrator()
        orchestrator.pmo_integrator.estimate_decomposition_level = AsyncMock(return_value=1)

        level = await orchestrator._analyze_task("簡単なタスク")
        assert level == 1

    @pytest.mark.asyncio
    async def test_analyze_complex_task(self):
        """複雑なタスクの分解度数"""
        orchestrator = TaskOrchestrator()
        orchestrator.pmo_integrator.estimate_decomposition_level = AsyncMock(return_value=4)

        level = await orchestrator._analyze_task("複雑で多段階のタスク")
        assert level == 4


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
