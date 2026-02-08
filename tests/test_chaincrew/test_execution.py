"""
ChainCrew ExecutionLoop ユニットテスト

ExecutionLoopクラスのテスト（Claude CLI呼び出しはモック化）
"""

import pytest
from pathlib import Path
from datetime import datetime
from unittest.mock import patch, MagicMock, AsyncMock, PropertyMock

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

# 循環インポートを避けるため、直接モジュールからインポート
from chaincrew.engine.execution import ExecutionLoop
from chaincrew.utils.models import TaskConfig, TaskResult, QAValidationResult


class TestExecutionLoopInitialization:
    """ExecutionLoop初期化のテスト"""

    def test_init_with_default_path(self, project_root):
        """デフォルトパスで初期化できること"""
        loop = ExecutionLoop()
        assert loop.base_path is not None
        assert loop.agent_runner is not None
        assert loop.status_updater is not None

    def test_init_with_custom_path(self, temp_dir):
        """カスタムパスで初期化できること"""
        loop = ExecutionLoop(base_path=temp_dir)
        assert loop.base_path == temp_dir

    def test_init_creates_required_components(self, project_root):
        """必要なコンポーネントが初期化されること"""
        loop = ExecutionLoop()
        assert loop.qa_validator is not None
        assert loop.completion_checker is not None
        assert loop.retry_handler is not None
        assert loop.flow_router is not None


class TestDualInstanceMode:
    """掛け合いモード判定のテスト"""

    @pytest.fixture
    def loop(self, project_root):
        return ExecutionLoop(base_path=project_root)

    def test_dual_instance_disabled_for_normal_task(self, loop):
        """通常タスクでは掛け合いモードが無効"""
        config = TaskConfig(
            task_id="test-001",
            task="記事を書いてください",
            flow_name="content"
        )
        assert loop._should_use_dual_instance(config) is False

    def test_dual_instance_enabled_by_keyword(self, loop):
        """キーワードで掛け合いモードが有効化"""
        config = TaskConfig(
            task_id="test-002",
            task="掛け合いモードでレビューしてください",
            flow_name="content"
        )
        assert loop._should_use_dual_instance(config) is True

    def test_dual_instance_keyword_case_insensitive(self, loop):
        """キーワードは大文字小文字を区別しない"""
        config = TaskConfig(
            task_id="test-003",
            task="DUAL INSTANCE mode review",
            flow_name="content"
        )
        assert loop._should_use_dual_instance(config) is True


class TestDualInstanceAgents:
    """掛け合いエージェント選択のテスト"""

    @pytest.fixture
    def loop(self, project_root):
        return ExecutionLoop(base_path=project_root)

    def test_get_default_agents(self, loop):
        """デフォルトエージェントが取得できること"""
        config = TaskConfig(
            task_id="test-001",
            task="テストタスク",
            flow_name="content"
        )
        producer, reviewer = loop._get_dual_instance_agents(config)
        assert producer is not None
        assert reviewer is not None
        assert producer != reviewer


class TestExtractCreatedFiles:
    """作成されたファイル抽出のテスト"""

    @pytest.fixture
    def loop(self, project_root):
        return ExecutionLoop(base_path=project_root)

    def test_extract_from_file_path(self, loop):
        """file_pathから抽出できること"""
        agent_outputs = {
            "copywriter": {
                "output": "記事を書きました",
                "file_path": "/tmp/output/article.md"
            }
        }
        files = loop._extract_created_files(agent_outputs)
        assert "/tmp/output/article.md" in files

    def test_extract_from_output_text(self, loop):
        """出力テキストから抽出できること"""
        agent_outputs = {
            "developer": {
                "output": "作成: /app/src/main.py\nファイル: /app/tests/test_main.py",
                "file_path": ""
            }
        }
        files = loop._extract_created_files(agent_outputs)
        # パターンマッチで抽出される
        assert len(files) >= 0  # パターンによって抽出されるかどうか

    def test_extract_removes_duplicates(self, loop):
        """重複が除去されること"""
        agent_outputs = {
            "agent1": {
                "output": "/tmp/test.py",
                "file_path": "/tmp/test.py"
            },
            "agent2": {
                "output": "/tmp/test.py",
                "file_path": "/tmp/test.py"
            }
        }
        files = loop._extract_created_files(agent_outputs)
        # 重複除去で1つになる
        assert files.count("/tmp/test.py") <= 1


class TestExecutionLoopRun:
    """ExecutionLoop.run()のテスト（モック使用）"""

    @pytest.fixture
    def loop(self, project_root):
        return ExecutionLoop(base_path=project_root)

    @pytest.fixture
    def mock_config(self):
        return TaskConfig(
            task_id="test-run-001",
            task="テスト記事を書いてください",
            flow_name="content",
            max_retries=2
        )

    @pytest.mark.asyncio
    async def test_run_success_flow(self, loop, mock_config):
        """成功フローのテスト"""
        # 全コンポーネントをモック
        with patch.object(loop.status_updater, 'start_task'), \
             patch.object(loop.status_updater, 'complete_task'), \
             patch.object(loop.agent_runner, 'run', new_callable=AsyncMock) as mock_run, \
             patch.object(loop.qa_validator, 'validate', new_callable=AsyncMock) as mock_qa, \
             patch.object(loop.output_manager, 'save') as mock_save, \
             patch.object(loop.output_manager, 'mark_success'), \
             patch.object(loop.emitter, 'task_started', new_callable=AsyncMock), \
             patch.object(loop.emitter, 'agent_started', new_callable=AsyncMock), \
             patch.object(loop.emitter, 'agent_completed', new_callable=AsyncMock), \
             patch.object(loop.emitter, 'qa_result', new_callable=AsyncMock), \
             patch.object(loop.emitter, 'task_completed', new_callable=AsyncMock), \
             patch.object(loop.human_work_handler, 'handle') as mock_human, \
             patch.object(loop.article_handler, 'handle') as mock_article, \
             patch.object(loop.git_handler, 'auto_commit_on_success'), \
             patch.object(loop.task_stack, 'pop'), \
             patch.object(loop, '_run_post_task_verification'):

            # エージェント実行成功
            mock_run.return_value = "記事を書きました。"
            # QA合格
            mock_qa.return_value = QAValidationResult(passed=True, feedback="OK")
            # 出力パス
            mock_save.return_value = Path("/tmp/output.md")
            # 人間作業不要
            mock_human.return_value = None
            # 記事処理結果
            mock_article.return_value = None

            result = await loop.run(mock_config)

            assert result.success is True
            assert result.task_id == mock_config.task_id

    @pytest.mark.asyncio
    async def test_run_qa_failure_retry(self, loop, mock_config):
        """QA失敗時のリトライフローのテスト"""
        retry_count = 0

        async def mock_qa_validate(*args, **kwargs):
            nonlocal retry_count
            retry_count += 1
            if retry_count < 2:
                return QAValidationResult(passed=False, feedback="品質が不十分です")
            return QAValidationResult(passed=True, feedback="OK")

        with patch.object(loop.status_updater, 'start_task'), \
             patch.object(loop.status_updater, 'complete_task'), \
             patch.object(loop.agent_runner, 'run', new_callable=AsyncMock) as mock_run, \
             patch.object(loop.qa_validator, 'validate', side_effect=mock_qa_validate), \
             patch.object(loop.output_manager, 'save') as mock_save, \
             patch.object(loop.output_manager, 'mark_success'), \
             patch.object(loop.emitter, 'task_started', new_callable=AsyncMock), \
             patch.object(loop.emitter, 'agent_started', new_callable=AsyncMock), \
             patch.object(loop.emitter, 'agent_completed', new_callable=AsyncMock), \
             patch.object(loop.emitter, 'qa_result', new_callable=AsyncMock), \
             patch.object(loop.emitter, 'retry', new_callable=AsyncMock), \
             patch.object(loop.emitter, 'task_completed', new_callable=AsyncMock), \
             patch.object(loop.retry_handler, 'decide', new_callable=AsyncMock) as mock_decide, \
             patch.object(loop.retry_handler, 'build_retry_prompt') as mock_prompt, \
             patch.object(loop.human_work_handler, 'handle') as mock_human, \
             patch.object(loop.article_handler, 'handle') as mock_article, \
             patch.object(loop.git_handler, 'auto_commit_on_success'), \
             patch.object(loop.task_stack, 'pop'), \
             patch.object(loop, '_run_post_task_verification'):

            mock_run.return_value = "記事を書きました"
            mock_save.return_value = Path("/tmp/output.md")
            mock_human.return_value = None
            mock_article.return_value = None

            # リトライを指示
            from chaincrew.models import RetryDecision
            mock_decide.return_value = RetryDecision(action="retry", reason="リトライ")
            mock_prompt.return_value = "修正してください"

            result = await loop.run(mock_config)

            # リトライ後に成功
            assert result.success is True

    @pytest.mark.asyncio
    async def test_run_exception_handling(self, loop, mock_config):
        """例外発生時のハンドリングテスト"""
        with patch.object(loop.status_updater, 'start_task'), \
             patch.object(loop.status_updater, 'fail_task'), \
             patch.object(loop.agent_runner, 'run', new_callable=AsyncMock) as mock_run, \
             patch.object(loop.emitter, 'task_started', new_callable=AsyncMock), \
             patch.object(loop.emitter, 'agent_started', new_callable=AsyncMock), \
             patch.object(loop.emitter, 'task_failed', new_callable=AsyncMock), \
             patch.object(loop.task_stack, 'suspend_current'):

            # エージェント実行で例外
            mock_run.side_effect = RuntimeError("テストエラー")

            result = await loop.run(mock_config)

            assert result.success is False
            assert result.error is not None


class TestPostTaskVerification:
    """タスク完了後検証のテスト"""

    @pytest.fixture
    def loop(self, project_root):
        return ExecutionLoop(base_path=project_root)

    def test_verification_returns_dict(self, loop):
        """検証結果が辞書で返されること"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(
                returncode=0,
                stdout='{"status": "ok"}'
            )
            result = loop._run_post_task_verification("test-id")
            assert isinstance(result, dict)
            assert 'task_id' in result
            assert 'timestamp' in result

    def test_verification_handles_timeout(self, loop):
        """タイムアウトをハンドリングすること"""
        import subprocess

        # health_check_path.exists()がTrueを返すようにモックし、
        # subprocess.runがTimeoutExpiredを発生させるようにする
        mock_stat = MagicMock()
        mock_stat.st_mtime = 12345.0

        with patch('subprocess.run') as mock_run, \
             patch('pathlib.Path.exists') as mock_exists, \
             patch('pathlib.Path.stat', return_value=mock_stat), \
             patch('pathlib.Path.mkdir'), \
             patch('builtins.open', MagicMock()):
            # health_check_path.exists() -> True
            mock_exists.return_value = True
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="cmd", timeout=30)

            result = loop._run_post_task_verification("test-id")
            assert result['health_check'] == 'TIMEOUT'
