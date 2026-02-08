#!/usr/bin/env python3
"""
トポロジカルソートの単体テスト

DESIGN-002: タスク分解時の実行順序自動決定
"""

import pytest
import sys
from pathlib import Path

# テスト対象モジュールをインポート
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))
from task_decomp import topological_sort, assign_execution_order, priority_order


class TestPriorityOrder:
    """priority_order関数のテスト"""

    def test_p0_is_highest(self):
        """P0が最高優先度（最小値）"""
        assert priority_order("P0") == 0

    def test_p1_is_middle(self):
        """P1が中優先度"""
        assert priority_order("P1") == 1

    def test_p2_is_lowest(self):
        """P2が低優先度"""
        assert priority_order("P2") == 2

    def test_unknown_priority(self):
        """不明な優先度は最低値"""
        assert priority_order("P3") == 3
        assert priority_order("unknown") == 3


class TestTopologicalSort:
    """topological_sort関数のテスト"""

    def test_empty_list(self):
        """空リストの処理"""
        result = topological_sort([])
        assert result == []

    def test_single_task(self):
        """単一タスク"""
        tasks = [{"id": "A", "priority": "P1", "dependencies": []}]
        result = topological_sort(tasks)
        assert len(result) == 1
        assert result[0]["id"] == "A"

    def test_no_dependencies(self):
        """依存関係なし - 優先度順"""
        tasks = [
            {"id": "A", "priority": "P2", "dependencies": []},
            {"id": "B", "priority": "P0", "dependencies": []},
            {"id": "C", "priority": "P1", "dependencies": []},
        ]
        result = topological_sort(tasks)
        # P0 > P1 > P2 の順
        assert result[0]["id"] == "B"  # P0
        assert result[1]["id"] == "C"  # P1
        assert result[2]["id"] == "A"  # P2

    def test_same_priority_id_order(self):
        """同一優先度 - ID順"""
        tasks = [
            {"id": "C", "priority": "P1", "dependencies": []},
            {"id": "A", "priority": "P1", "dependencies": []},
            {"id": "B", "priority": "P1", "dependencies": []},
        ]
        result = topological_sort(tasks)
        assert result[0]["id"] == "A"
        assert result[1]["id"] == "B"
        assert result[2]["id"] == "C"

    def test_simple_dependency(self):
        """単純な依存関係: A → B"""
        tasks = [
            {"id": "B", "priority": "P1", "dependencies": ["A"]},
            {"id": "A", "priority": "P1", "dependencies": []},
        ]
        result = topological_sort(tasks)
        # Aが先、Bが後
        assert result[0]["id"] == "A"
        assert result[1]["id"] == "B"

    def test_chain_dependency(self):
        """チェーン依存関係: A → B → C"""
        tasks = [
            {"id": "C", "priority": "P1", "dependencies": ["B"]},
            {"id": "A", "priority": "P1", "dependencies": []},
            {"id": "B", "priority": "P1", "dependencies": ["A"]},
        ]
        result = topological_sort(tasks)
        assert result[0]["id"] == "A"
        assert result[1]["id"] == "B"
        assert result[2]["id"] == "C"

    def test_priority_overrides_order(self):
        """優先度が依存関係より優先（依存がない場合）"""
        tasks = [
            {"id": "A", "priority": "P2", "dependencies": []},
            {"id": "B", "priority": "P0", "dependencies": []},
        ]
        result = topological_sort(tasks)
        # Bは依存がないのでP0として先に実行
        assert result[0]["id"] == "B"
        assert result[1]["id"] == "A"

    def test_dependency_blocks_priority(self):
        """依存関係がある場合は優先度より依存が優先"""
        tasks = [
            {"id": "A", "priority": "P2", "dependencies": []},
            {"id": "B", "priority": "P0", "dependencies": ["A"]},
        ]
        result = topological_sort(tasks)
        # BはP0だがAに依存するのでAが先
        assert result[0]["id"] == "A"
        assert result[1]["id"] == "B"

    def test_multiple_independent_graphs(self):
        """複数の独立したグラフ"""
        tasks = [
            {"id": "A", "priority": "P0", "dependencies": []},
            {"id": "B", "priority": "P0", "dependencies": []},
            {"id": "C", "priority": "P1", "dependencies": ["A"]},
        ]
        result = topological_sort(tasks)
        # A, B は同時実行可能、Cは A の後
        # A, B は同優先度なのでID順
        assert result[0]["id"] == "A"
        assert result[1]["id"] == "B"
        assert result[2]["id"] == "C"

    def test_circular_dependency_fallback(self, capsys):
        """循環依存のフォールバック処理"""
        tasks = [
            {"id": "A", "priority": "P1", "dependencies": ["B"]},
            {"id": "B", "priority": "P1", "dependencies": ["A"]},
        ]
        result = topological_sort(tasks)

        # フォールバックで全タスクが返される
        assert len(result) == 2

        # 警告が出力される
        captured = capsys.readouterr()
        assert "循環依存を検出" in captured.err

    def test_partial_circular_dependency(self, capsys):
        """部分的な循環依存"""
        tasks = [
            {"id": "A", "priority": "P1", "dependencies": []},
            {"id": "B", "priority": "P1", "dependencies": ["C"]},
            {"id": "C", "priority": "P1", "dependencies": ["B"]},
        ]
        result = topological_sort(tasks)

        # Aは正常、B-Cは循環
        assert len(result) == 3
        assert result[0]["id"] == "A"

        captured = capsys.readouterr()
        assert "循環依存を検出" in captured.err

    def test_external_dependency_ignored(self):
        """存在しないタスクへの依存は無視"""
        tasks = [
            {"id": "A", "priority": "P1", "dependencies": ["EXTERNAL"]},
            {"id": "B", "priority": "P1", "dependencies": []},
        ]
        result = topological_sort(tasks)
        # EXTERNALは存在しないので無視、AもBも依存なし扱い
        assert len(result) == 2


class TestAssignExecutionOrder:
    """assign_execution_order関数のテスト"""

    def test_assigns_order(self):
        """実行順序が付与される"""
        tasks = [
            {"id": "A", "priority": "P1", "dependencies": []},
            {"id": "B", "priority": "P1", "dependencies": ["A"]},
        ]
        result = assign_execution_order(tasks)

        assert result[0]["execution_order"] == 1
        assert result[1]["execution_order"] == 2

    def test_order_starts_at_1(self):
        """順序は1から開始"""
        tasks = [{"id": "A", "priority": "P1", "dependencies": []}]
        result = assign_execution_order(tasks)
        assert result[0]["execution_order"] == 1

    def test_empty_list(self):
        """空リスト"""
        result = assign_execution_order([])
        assert result == []


class TestIntegration:
    """統合テスト"""

    def test_complex_graph(self):
        """複雑な依存グラフ

        構造:
        H-001 (P0) ─┬─> H-003 (P1)
                    │
        H-002 (P0) ─┘
                    │
        V-001 (P2) ─┴─> V-002 (P2)

        期待順序: H-001, H-002, H-003, V-001, V-002
        """
        tasks = [
            {"id": "H-001", "priority": "P0", "dependencies": []},
            {"id": "H-002", "priority": "P0", "dependencies": []},
            {"id": "H-003", "priority": "P1", "dependencies": ["H-001", "H-002"]},
            {"id": "V-001", "priority": "P2", "dependencies": []},
            {"id": "V-002", "priority": "P2", "dependencies": ["V-001"]},
        ]
        result = assign_execution_order(tasks)

        # H-001, H-002 が先（P0）
        assert result[0]["id"] in ["H-001", "H-002"]
        assert result[1]["id"] in ["H-001", "H-002"]

        # H-003 は H-001, H-002 の後
        h003_idx = next(i for i, t in enumerate(result) if t["id"] == "H-003")
        h001_idx = next(i for i, t in enumerate(result) if t["id"] == "H-001")
        h002_idx = next(i for i, t in enumerate(result) if t["id"] == "H-002")
        assert h003_idx > h001_idx
        assert h003_idx > h002_idx

        # V-002 は V-001 の後
        v001_idx = next(i for i, t in enumerate(result) if t["id"] == "V-001")
        v002_idx = next(i for i, t in enumerate(result) if t["id"] == "V-002")
        assert v002_idx > v001_idx

        # 全タスクに execution_order が付与
        for i, task in enumerate(result, start=1):
            assert task["execution_order"] == i


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
