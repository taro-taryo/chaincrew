#!/usr/bin/env python3
"""
task_decomp.py のユニットテスト
"""

import json
import pytest
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

# プロジェクトルートをパスに追加
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from task_decomp import (
    build_horizontal_prompt,
    build_vertical_prompt,
    parse_json_from_output,
    extract_tasks_from_horizontal,
    extract_tasks_from_vertical,
    load_agent_definition,
)


class TestBuildPrompts:
    """プロンプト生成のテスト"""

    def test_build_horizontal_prompt_contains_task(self):
        """水平展開プロンプトにタスクが含まれる"""
        prompt = build_horizontal_prompt("テストタスク", "テストコンテキスト")
        assert "テストタスク" in prompt
        assert "テストコンテキスト" in prompt
        assert "水平展開" in prompt

    def test_build_horizontal_prompt_contains_json_format(self):
        """水平展開プロンプトにJSON形式の指示が含まれる"""
        prompt = build_horizontal_prompt("タスク", "コンテキスト")
        assert "JSON形式" in prompt
        assert "expansion_type" in prompt
        assert "horizontal" in prompt

    def test_build_horizontal_prompt_depth_options(self):
        """展開の深さオプションが反映される"""
        prompt_shallow = build_horizontal_prompt("タスク", "", depth="shallow")
        prompt_deep = build_horizontal_prompt("タスク", "", depth="deep")
        assert "shallow" in prompt_shallow
        assert "deep" in prompt_deep

    def test_build_vertical_prompt_contains_goal(self):
        """垂直展開プロンプトに上位目標が含まれる"""
        prompt = build_vertical_prompt("テストタスク", "コンテキスト", "目標達成")
        assert "テストタスク" in prompt
        assert "目標達成" in prompt
        assert "垂直展開" in prompt or "俯瞰分析" in prompt

    def test_build_vertical_prompt_contains_json_format(self):
        """垂直展開プロンプトにJSON形式の指示が含まれる"""
        prompt = build_vertical_prompt("タスク", "", "目標")
        assert "JSON形式" in prompt
        assert "expansion_type" in prompt
        assert "vertical" in prompt


class TestParseJson:
    """JSON抽出のテスト"""

    def test_parse_json_from_code_block(self):
        """コードブロック内のJSONを抽出"""
        output = '''
        結果は以下の通りです:
        ```json
        {"key": "value", "number": 42}
        ```
        以上です。
        '''
        result = parse_json_from_output(output)
        assert result is not None
        assert result["key"] == "value"
        assert result["number"] == 42

    def test_parse_json_direct(self):
        """直接のJSONを抽出"""
        output = '前置き {"expansion_type": "horizontal", "axes": []} 後置き'
        result = parse_json_from_output(output)
        assert result is not None
        assert result["expansion_type"] == "horizontal"

    def test_parse_json_invalid_returns_none(self):
        """不正なJSONはNoneを返す"""
        output = "これはJSONではありません"
        result = parse_json_from_output(output)
        assert result is None

    def test_parse_json_nested(self):
        """ネストしたJSONを抽出"""
        output = '''
        ```json
        {
            "axes": [
                {"axis_name": "代替手段", "discoveries": [{"id": "H-001", "task": "タスク1"}]}
            ]
        }
        ```
        '''
        result = parse_json_from_output(output)
        assert result is not None
        assert len(result["axes"]) == 1
        assert result["axes"][0]["discoveries"][0]["id"] == "H-001"


class TestExtractTasks:
    """タスク抽出のテスト"""

    def test_extract_tasks_from_horizontal(self):
        """水平展開結果からタスクを抽出"""
        result = {
            "axes": [
                {
                    "axis_name": "代替手段",
                    "discoveries": [
                        {"id": "H-001", "task": "タスク1", "priority": "P0", "rationale": "理由1"},
                        {"id": "H-002", "task": "タスク2", "priority": "P1", "rationale": "理由2"},
                    ]
                },
                {
                    "axis_name": "関連領域",
                    "discoveries": [
                        {"id": "H-003", "task": "タスク3", "priority": "P2", "rationale": "理由3"},
                    ]
                }
            ]
        }
        tasks = extract_tasks_from_horizontal(result)
        assert len(tasks) == 3
        assert tasks[0]["id"] == "H-001"
        assert tasks[0]["priority"] == "P0"
        assert tasks[1]["priority"] == "P1"
        assert tasks[2]["priority"] == "P2"

    def test_extract_tasks_from_horizontal_empty(self):
        """空の水平展開結果"""
        result = {"axes": []}
        tasks = extract_tasks_from_horizontal(result)
        assert len(tasks) == 0

    def test_extract_tasks_from_vertical(self):
        """垂直展開結果からタスクを抽出"""
        result = {
            "levels": [
                {
                    "level": 1,
                    "gaps": [
                        {"id": "V-001", "gap": "漏れ1", "impact": "致命的", "rationale": "理由1"},
                        {"id": "V-002", "gap": "漏れ2", "impact": "重大", "rationale": "理由2"},
                        {"id": "V-003", "gap": "漏れ3", "impact": "軽微", "rationale": "理由3"},
                    ]
                }
            ]
        }
        tasks = extract_tasks_from_vertical(result)
        assert len(tasks) == 3
        assert tasks[0]["priority"] == "P0"  # 致命的 → P0
        assert tasks[1]["priority"] == "P1"  # 重大 → P1
        assert tasks[2]["priority"] == "P2"  # 軽微 → P2
        assert "[漏れ対応]" in tasks[0]["task"]

    def test_extract_tasks_from_vertical_empty(self):
        """空の垂直展開結果"""
        result = {"levels": []}
        tasks = extract_tasks_from_vertical(result)
        assert len(tasks) == 0


class TestLoadAgentDefinition:
    """エージェント定義読み込みのテスト"""

    def test_load_existing_agent(self):
        """存在するエージェント定義を読み込む"""
        definition = load_agent_definition("horizontal-expander")
        if definition is None:
            pytest.skip("agents/ directory not tracked on clean-main")
        assert "水平展開" in definition or "Horizontal" in definition

    def test_load_nonexistent_agent(self):
        """存在しないエージェント定義はNone"""
        definition = load_agent_definition("nonexistent-agent-xyz")
        assert definition is None


class TestCLI:
    """CLI引数のテスト"""

    def test_cli_help(self):
        """ヘルプが表示される"""
        import subprocess
        result = subprocess.run(
            ["python3", str(PROJECT_ROOT / "scripts" / "task_decomp.py"), "--help"],
            capture_output=True,
            text=True
        )
        assert result.returncode == 0
        assert "タスク分解" in result.stdout or "task" in result.stdout.lower()

    def test_cli_basic_execution(self):
        """基本的な実行"""
        import subprocess
        result = subprocess.run(
            ["python3", str(PROJECT_ROOT / "scripts" / "task_decomp.py"), "テストタスク"],
            capture_output=True,
            text=True
        )
        # SDKありなら0、なしなら1を返す
        assert result.returncode in [0, 1], f"Unexpected return code: {result.returncode}"
        # 水平展開が実行されるか、SDKなしメッセージが出る
        assert "水平展開" in result.stdout or "claude-agent-sdk" in result.stdout


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
