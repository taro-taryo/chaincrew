"""
ChainCrew v3.3 - 動的フロー決定
"""

import re
from typing import Optional

from chaincrew.utils.constants import FLOW_KEYWORDS, FLOWS


class FlowRouter:
    """
    動的フロー決定

    オーナー指示:
    「タスクした時点でデータフローは決まるものではない」
    「思考を行った結果、新しいデータフローが発生する」
    """

    def select_flow(self, task: str) -> str:
        """
        Select flow based on task content

        Args:
            task: Task description

        Returns:
            str: Flow name
        """
        task_lower = task.lower()

        # Priority order for flow matching (more specific flows first)
        priority_order = [
            "feasibility",  # Technical keywords should match before research
            "infra",        # ChainCrew-specific tasks
            "ui-review",    # UI/UX specific
            "launch",       # Launch/publish
            "qa",           # Quality check
            "research",     # Analysis/research
            "content",      # Content creation
            "quick",        # Quick decisions
            "dual-instance", # Collaboration
        ]

        for flow_name in priority_order:
            if flow_name not in FLOW_KEYWORDS:
                continue
            keywords = FLOW_KEYWORDS[flow_name]
            for keyword in keywords:
                if keyword.lower() in task_lower:
                    return flow_name

        # Default is content
        return "content"

    def can_change_flow(
        self,
        current_flow: str,
        agent_output: str,
        task: str
    ) -> Optional[str]:
        """
        実行中のフロー変更判断

        エージェントが「別のフローが適切」と判断した場合に
        フローを変更する

        Args:
            current_flow: 現在のフロー名
            agent_output: エージェントの出力
            task: 元のタスク

        Returns:
            Optional[str]: 変更先フロー名（変更不要ならNone）
        """
        # エージェント出力から変更指示を検出
        change_patterns = [
            (r"フロー変更:(\w+)", lambda m: m.group(1)),
            (r"→(research|content|qa|launch|feasibility|quick)", lambda m: m.group(1)),
        ]

        for pattern, extractor in change_patterns:
            match = re.search(pattern, agent_output)
            if match:
                new_flow = extractor(match)
                if new_flow in FLOWS and new_flow != current_flow:
                    return new_flow

        return None

    def get_flow_info(self, flow_name: str) -> dict:
        """
        フロー情報を取得

        Args:
            flow_name: フロー名

        Returns:
            dict: フロー設定
        """
        return FLOWS.get(flow_name, FLOWS["content"])
