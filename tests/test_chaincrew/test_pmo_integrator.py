"""
PMOTaskIntegrator テスト

QA-013: PMO連携系テストコード作成
対象: scripts/chaincrew/pmo_integrator.py
"""

import pytest
import json
from unittest.mock import patch, MagicMock, AsyncMock
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from chaincrew.pmo_integrator import PMOTaskIntegrator, DOMAIN_KEYWORDS, DOMAIN_DECOMPOSERS
from chaincrew.models import SubTask


class TestPMOTaskIntegratorInit:
    """PMOTaskIntegrator初期化テスト"""

    def test_init_creates_integrator(self, tmp_path):
        """初期化が正常に完了する"""
        integrator = PMOTaskIntegrator(tmp_path)
        assert integrator is not None
        assert integrator.base_path == tmp_path

    def test_init_with_default_path(self):
        """デフォルトパスで初期化"""
        integrator = PMOTaskIntegrator()
        assert integrator.base_path is not None


class TestPMOTaskIntegratorDetectDomain:
    """PMOTaskIntegrator._detect_domain()のテスト"""

    @pytest.fixture
    def integrator(self, tmp_path):
        return PMOTaskIntegrator(tmp_path)

    # === 各ドメイン検出テスト ===

    def test_content_domain_detected(self, integrator):
        """contentドメイン検出"""
        assert integrator._detect_domain("記事を書いてください") == "content"
        assert integrator._detect_domain("ブログ投稿を作成") == "content"
        assert integrator._detect_domain("コンテンツを制作") == "content"

    def test_exec_domain_detected(self, integrator):
        """execドメイン検出"""
        assert integrator._detect_domain("経営戦略を策定") == "exec"
        assert integrator._detect_domain("CEO判断が必要") == "exec"
        assert integrator._detect_domain("投資判断をお願いします") == "exec"

    def test_market_intel_domain_detected(self, integrator):
        """market-intelドメイン検出"""
        assert integrator._detect_domain("市場調査を実施") == "market-intel"
        assert integrator._detect_domain("競合分析をお願い") == "market-intel"
        assert integrator._detect_domain("トレンドを調査") == "market-intel"

    def test_product_domain_detected(self, integrator):
        """productドメイン検出"""
        assert integrator._detect_domain("プロダクト企画を立案") == "product"
        assert integrator._detect_domain("プロダクト設計") == "product"
        assert integrator._detect_domain("価格設定の検討") == "product"

    def test_qa_domain_detected(self, integrator):
        """qaドメイン検出"""
        assert integrator._detect_domain("品質チェックをお願い") == "qa"
        assert integrator._detect_domain("テストを実行") == "qa"
        assert integrator._detect_domain("レビューを依頼") == "qa"

    def test_operations_domain_detected(self, integrator):
        """operationsドメイン検出"""
        assert integrator._detect_domain("自動化を構築") == "operations"
        assert integrator._detect_domain("ツールを導入") == "operations"
        assert integrator._detect_domain("プロセス改善") == "operations"

    def test_analytics_domain_detected(self, integrator):
        """analyticsドメイン検出"""
        assert integrator._detect_domain("データ分析をお願い") == "analytics"
        assert integrator._detect_domain("ダッシュボードを作成") == "analytics"
        assert integrator._detect_domain("KPI計測") == "analytics"

    # === 境界値テスト ===

    def test_no_match_returns_pmo(self, integrator):
        """マッチなしでpmo返却"""
        assert integrator._detect_domain("不明なタスク") == "pmo"
        assert integrator._detect_domain("何かをお願いします") == "pmo"

    def test_empty_task_returns_pmo(self, integrator):
        """空タスクでpmo返却"""
        assert integrator._detect_domain("") == "pmo"

    def test_highest_score_wins(self, integrator):
        """最多マッチドメイン選択"""
        # "記事"(content), "コンテンツ"(content), "品質"(qa) → contentが勝つ
        task = "記事コンテンツの品質"
        result = integrator._detect_domain(task)
        # content: 2, qa: 1 → content
        assert result == "content"


class TestPMOTaskIntegratorGetDecomposer:
    """PMOTaskIntegrator._get_decomposer()のテスト"""

    @pytest.fixture
    def integrator(self, tmp_path):
        return PMOTaskIntegrator(tmp_path)

    def test_get_known_domain_decomposer(self, integrator):
        """既知ドメインの専門家取得"""
        assert integrator._get_decomposer("content") == "content-task-decomposer"
        assert integrator._get_decomposer("exec") == "exec-task-decomposer"
        assert integrator._get_decomposer("qa") == "qa-task-decomposer"

    def test_get_unknown_domain_returns_pmo(self, integrator):
        """不明ドメインでpmo-task返却"""
        assert integrator._get_decomposer("unknown") == "pmo-task"
        assert integrator._get_decomposer("") == "pmo-task"


class TestPMOTaskIntegratorDecompose:
    """PMOTaskIntegrator.decompose()のテスト"""

    @pytest.fixture
    def integrator(self, tmp_path):
        return PMOTaskIntegrator(tmp_path)

    @pytest.mark.asyncio
    async def test_decompose_returns_subtasks(self, integrator):
        """正常分解でサブタスクリスト返却"""
        valid_output = json.dumps({
            "subtasks": [
                {
                    "task": "サブタスク1",
                    "agent": "copywriter",
                    "completion_conditions": ["条件1"],
                    "dependencies": [],
                    "estimated_minutes": 15
                },
                {
                    "task": "サブタスク2",
                    "agent": "editor",
                    "completion_conditions": ["条件2"],
                    "dependencies": ["サブタスク1"],
                    "estimated_minutes": 20
                }
            ],
            "decomposition_level": 2,
            "domain": "content"
        })

        with patch.object(integrator.agent_runner, 'run', new=AsyncMock(return_value=valid_output)):
            subtasks = await integrator.decompose("記事を書いて")

            assert len(subtasks) == 2
            assert subtasks[0].task == "サブタスク1"
            assert subtasks[0].agent == "copywriter"
            assert subtasks[1].task == "サブタスク2"

    @pytest.mark.asyncio
    async def test_decompose_empty_output_returns_empty(self, integrator):
        """空出力で空リスト返却"""
        with patch.object(integrator.agent_runner, 'run', new=AsyncMock(return_value="")):
            subtasks = await integrator.decompose("タスク")
            assert subtasks == []

    @pytest.mark.asyncio
    async def test_decompose_invalid_json_returns_empty(self, integrator):
        """不正JSONで空リスト返却"""
        with patch.object(integrator.agent_runner, 'run', new=AsyncMock(return_value="{invalid json}")):
            subtasks = await integrator.decompose("タスク")
            assert subtasks == []

    @pytest.mark.asyncio
    async def test_decompose_no_subtasks_key_returns_empty(self, integrator):
        """subtasksキーなしで空リスト返却"""
        with patch.object(integrator.agent_runner, 'run', new=AsyncMock(return_value='{"other": "data"}')):
            subtasks = await integrator.decompose("タスク")
            assert subtasks == []

    @pytest.mark.asyncio
    async def test_decompose_with_explicit_domain(self, integrator):
        """明示的ドメイン指定"""
        valid_output = json.dumps({
            "subtasks": [{"task": "サブタスク", "agent": "test", "completion_conditions": [], "dependencies": [], "estimated_minutes": 10}],
            "decomposition_level": 2,
            "domain": "qa"
        })

        with patch.object(integrator.agent_runner, 'run', new=AsyncMock(return_value=valid_output)) as mock_run:
            await integrator.decompose("タスク", domain="qa")
            # qa-task-decomposerが呼ばれることを確認
            call_args = mock_run.call_args
            assert call_args[1]['agent_name'] == "qa-task-decomposer"


class TestPMOTaskIntegratorEstimateDecompositionLevel:
    """PMOTaskIntegrator.estimate_decomposition_level()のテスト"""

    @pytest.fixture
    def integrator(self, tmp_path):
        return PMOTaskIntegrator(tmp_path)

    @pytest.mark.asyncio
    async def test_estimate_returns_level_1(self, integrator):
        """レベル1返却"""
        with patch.object(integrator.agent_runner, 'run', new=AsyncMock(return_value="1")):
            level = await integrator.estimate_decomposition_level("簡単なタスク")
            assert level == 1

    @pytest.mark.asyncio
    async def test_estimate_returns_level_5(self, integrator):
        """レベル5返却"""
        with patch.object(integrator.agent_runner, 'run', new=AsyncMock(return_value="5")):
            level = await integrator.estimate_decomposition_level("複雑なタスク")
            assert level == 5

    @pytest.mark.asyncio
    async def test_estimate_extracts_number_from_text(self, integrator):
        """テキストから数字抽出"""
        with patch.object(integrator.agent_runner, 'run', new=AsyncMock(return_value="分解度数は3です")):
            level = await integrator.estimate_decomposition_level("タスク")
            assert level == 3

    @pytest.mark.asyncio
    async def test_estimate_no_number_returns_default(self, integrator):
        """数字なしでデフォルト3返却"""
        with patch.object(integrator.agent_runner, 'run', new=AsyncMock(return_value="判定不能")):
            level = await integrator.estimate_decomposition_level("タスク")
            assert level == 3


class TestPMOTaskIntegratorSubtasksToConfigs:
    """PMOTaskIntegrator.subtasks_to_configs()のテスト"""

    @pytest.fixture
    def integrator(self, tmp_path):
        return PMOTaskIntegrator(tmp_path)

    def test_basic_subtask_conversion(self, integrator):
        """基本的なサブタスク変換"""
        subtasks = [
            SubTask(
                task="タスク1を実行する",
                agent="copywriter",
                completion_conditions=["完了条件1"],
                dependencies=[],
                estimated_minutes=15
            )
        ]

        configs = integrator.subtasks_to_configs(subtasks, "parent-123")

        assert len(configs) == 1
        assert configs[0].task == "タスク1を実行する"
        assert configs[0].parent_task_id == "parent-123"
        assert configs[0].decomposition_level == 1

    def test_file_task_gets_file_exists_condition(self, integrator):
        """ファイル作成タスクにfile_exists条件追加"""
        subtasks = [
            SubTask(
                task="/output/article.md を作成する",
                agent="copywriter",
                completion_conditions=["ファイルが存在する"],
                dependencies=[],
                estimated_minutes=15
            )
        ]

        configs = integrator.subtasks_to_configs(subtasks, "parent-123")

        file_conditions = [c for c in configs[0].completion_conditions if c.check_type == "file_exists"]
        assert len(file_conditions) >= 1

    def test_copypaste_task_gets_required_files(self, integrator):
        """コピペタスクに必須5ファイル条件追加"""
        subtasks = [
            SubTask(
                task="product-a-copypaste ディレクトリにコピペファイル作成",
                agent="copywriter",
                completion_conditions=[],
                dependencies=[],
                estimated_minutes=30
            )
        ]

        configs = integrator.subtasks_to_configs(subtasks, "parent-123")

        file_conditions = [c for c in configs[0].completion_conditions if c.check_type == "file_exists"]
        # 必須5ファイル: 1_canva.txt, 2_title.txt, 3_free.txt, 4_paid.txt, 5_tags.txt
        assert len(file_conditions) >= 5

    def test_non_file_task_gets_content_contains(self, integrator):
        """非ファイルタスクにcontent_contains条件追加"""
        subtasks = [
            SubTask(
                task="見出し構成を作成する",
                agent="copywriter",
                completion_conditions=["見出しが5つ以上", "導入部がある"],
                dependencies=[],
                estimated_minutes=15
            )
        ]

        configs = integrator.subtasks_to_configs(subtasks, "parent-123")

        content_conditions = [c for c in configs[0].completion_conditions if c.check_type == "content_contains"]
        assert len(content_conditions) >= 1

    def test_multiple_subtasks_conversion(self, integrator):
        """複数サブタスク変換"""
        subtasks = [
            SubTask(task="タスク1", agent="agent1", completion_conditions=[], dependencies=[], estimated_minutes=10),
            SubTask(task="タスク2", agent="agent2", completion_conditions=[], dependencies=["タスク1"], estimated_minutes=20),
            SubTask(task="タスク3", agent="agent3", completion_conditions=[], dependencies=["タスク2"], estimated_minutes=30),
        ]

        configs = integrator.subtasks_to_configs(subtasks, "parent-123")

        assert len(configs) == 3
        assert all(c.parent_task_id == "parent-123" for c in configs)


class TestPMOTaskIntegratorListDecomposers:
    """PMOTaskIntegrator.list_decomposers()のテスト"""

    @pytest.fixture
    def integrator(self, tmp_path):
        return PMOTaskIntegrator(tmp_path)

    def test_list_decomposers_returns_all(self, integrator):
        """全分解専門家リスト返却"""
        decomposers = integrator.list_decomposers()

        assert "content" in decomposers
        assert "exec" in decomposers
        assert "qa" in decomposers
        assert "pmo" in decomposers

    def test_list_decomposers_returns_copy(self, integrator):
        """コピーを返す（元辞書を変更しない）"""
        decomposers = integrator.list_decomposers()
        decomposers["new_domain"] = "new-decomposer"

        # 元の辞書は変更されていないことを確認
        assert "new_domain" not in DOMAIN_DECOMPOSERS


class TestDomainKeywordsAndDecomposers:
    """DOMAIN_KEYWORDSとDOMAIN_DECOMPOSERS定数のテスト"""

    def test_all_domains_have_keywords(self):
        """全ドメインにキーワードが定義されている"""
        for domain in DOMAIN_DECOMPOSERS.keys():
            if domain != "pmo":  # pmoは汎用なのでキーワードなし
                assert domain in DOMAIN_KEYWORDS, f"{domain}にキーワードがない"

    def test_all_domains_have_decomposers(self):
        """全ドメインに分解専門家が定義されている"""
        expected_domains = [
            "exec", "market-intel", "product", "content",
            "marketing", "sales", "operations", "analytics",
            "qa", "knowledge", "pmo"
        ]

        for domain in expected_domains:
            assert domain in DOMAIN_DECOMPOSERS, f"{domain}に分解専門家がない"

    def test_keywords_are_non_empty(self):
        """キーワードリストが空でない"""
        for domain, keywords in DOMAIN_KEYWORDS.items():
            assert len(keywords) > 0, f"{domain}のキーワードが空"
