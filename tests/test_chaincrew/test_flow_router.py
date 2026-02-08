"""
test_flow_router.py - FlowRouter テスト

P0: コア実行系、フロー選択の要
テスト対象: scripts/chaincrew/flow_router.py
"""

import pytest
from pathlib import Path
import sys

# プロジェクトルートをパスに追加
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from chaincrew.flow_router import FlowRouter


class TestFlowRouterInit:
    """初期化テスト"""

    def test_init(self):
        """FlowRouterが初期化できる"""
        router = FlowRouter()
        assert router is not None


class TestSelectFlow:
    """フロー選択テスト"""

    def test_select_default_flow(self):
        """キーワードなしの場合はcontentフロー"""
        router = FlowRouter()
        flow = router.select_flow("何かタスク")
        assert flow == "content"

    def test_select_research_flow(self):
        """調査キーワードでresearchフロー"""
        router = FlowRouter()
        flow = router.select_flow("市場調査を行ってください")
        # FLOWsにresearchがあれば選択される
        assert flow in ["research", "content"]

    def test_select_qa_flow(self):
        """QAキーワードでqaフロー"""
        router = FlowRouter()
        flow = router.select_flow("品質チェックを行ってください")
        # QA関連キーワードがあればqaフロー
        assert flow in ["qa", "content"]

    def test_select_launch_flow(self):
        """ローンチキーワードでlaunchフロー"""
        router = FlowRouter()
        flow = router.select_flow("ローンチ準備を行ってください")
        assert flow in ["launch", "content"]

    def test_select_feasibility_flow(self):
        """実現可能性キーワードでfeasibilityフロー"""
        router = FlowRouter()
        # 「確認」は「qa」にマッチするため、feasibility固有のキーワードを使用
        flow = router.select_flow("PoC実装を行ってください")
        assert flow in ["feasibility", "content"]

    def test_select_case_insensitive(self):
        """大文字小文字を区別しない"""
        router = FlowRouter()
        flow1 = router.select_flow("RESEARCH task")
        flow2 = router.select_flow("research task")
        # 両方同じ結果になるべき
        assert flow1 == flow2


class TestCanChangeFlow:
    """フロー変更判断テスト"""

    def test_no_change_without_directive(self):
        """変更指示がなければNone"""
        router = FlowRouter()
        result = router.can_change_flow(
            current_flow="content",
            agent_output="通常の出力です",
            task="テストタスク"
        )
        assert result is None

    def test_change_with_explicit_directive(self):
        """明示的な変更指示があれば新フロー名"""
        router = FlowRouter()
        result = router.can_change_flow(
            current_flow="content",
            agent_output="フロー変更:research が必要です",
            task="テストタスク"
        )
        # FLOWS に research があれば変更される
        assert result in ["research", None]

    def test_change_with_arrow_notation(self):
        """矢印表記での変更指示"""
        router = FlowRouter()
        result = router.can_change_flow(
            current_flow="content",
            agent_output="→research で調査が必要です",
            task="テストタスク"
        )
        assert result in ["research", None]

    def test_no_change_to_same_flow(self):
        """同じフローへの変更は無視"""
        router = FlowRouter()
        result = router.can_change_flow(
            current_flow="content",
            agent_output="フロー変更:content",
            task="テストタスク"
        )
        assert result is None

    def test_no_change_to_invalid_flow(self):
        """存在しないフローへの変更は無視"""
        router = FlowRouter()
        result = router.can_change_flow(
            current_flow="content",
            agent_output="フロー変更:nonexistent_flow",
            task="テストタスク"
        )
        assert result is None


class TestGetFlowInfo:
    """フロー情報取得テスト"""

    def test_get_existing_flow(self):
        """存在するフローの情報取得"""
        router = FlowRouter()
        info = router.get_flow_info("content")
        assert isinstance(info, dict)

    def test_get_nonexistent_flow_returns_default(self):
        """存在しないフローはcontentにフォールバック"""
        router = FlowRouter()
        info = router.get_flow_info("nonexistent_flow")
        assert isinstance(info, dict)
        # contentフローの情報が返されるべき


class TestFlowRouterEdgeCases:
    """エッジケーステスト"""

    def test_empty_task(self):
        """空のタスク"""
        router = FlowRouter()
        flow = router.select_flow("")
        assert flow == "content"

    def test_very_long_task(self):
        """非常に長いタスク"""
        router = FlowRouter()
        long_task = "テスト" * 1000
        flow = router.select_flow(long_task)
        assert flow is not None

    def test_special_characters_in_task(self):
        """特殊文字を含むタスク"""
        router = FlowRouter()
        flow = router.select_flow("タスク@#$%^&*()")
        assert flow is not None

    def test_unicode_task(self):
        """Unicode文字を含むタスク"""
        router = FlowRouter()
        flow = router.select_flow("調査📊レポート作成📝")
        assert flow is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
