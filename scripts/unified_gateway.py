#!/usr/bin/env python3
"""
Unified Gateway v1.0 - 統一窓口システム

全タスクが通過する唯一の窓口。
タスク分類・優先度判定・専門家選定をPythonロジックで自動化。

使い方:
  # タスク投入（自動分類・優先度判定・ルーティング）
  python3 unified_gateway.py "記事を作成せよ"

  # 優先度指定（オーバーライド）
  python3 unified_gateway.py "緊急バグ修正" --priority P0-Critical

  # フロー指定（オーバーライド）
  python3 unified_gateway.py "判断せよ" --flow quick

  # 分析のみ（実行しない）
  python3 unified_gateway.py "タスク内容" --dry-run

  # バージョン表示
  python3 unified_gateway.py --version
"""

import asyncio
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional

# Priority Manager
from priority_manager import (
    Classifier,
    ClassificationResult,
    PriorityAssigner,
    PriorityResult,
    Router,
    RoutingResult,
)

# ChainCrew（既存）
from chaincrew import (
    TaskOrchestrator,
    BASE_PATH,
)

__version__ = "1.0.0"


@dataclass
class GatewayResult:
    """統一窓口の処理結果"""
    task: str
    classification: ClassificationResult
    priority: PriorityResult
    routing: RoutingResult
    executed: bool = False
    execution_result: Optional[dict] = None
    timestamp: str = ""


class UnifiedGateway:
    """
    統一窓口

    全タスクを受け付け、分類→優先度判定→ルーティング→実行を行う
    """

    def __init__(self, base_path: Optional[Path] = None):
        self.base_path = base_path or BASE_PATH
        self.classifier = Classifier()
        self.priority_assigner = PriorityAssigner()
        self.router = Router()
        self.orchestrator = TaskOrchestrator(self.base_path)

    async def submit(
        self,
        task: str,
        priority_override: Optional[str] = None,
        flow_override: Optional[str] = None,
        dry_run: bool = False
    ) -> GatewayResult:
        """
        タスクを投入

        Args:
            task: タスク文字列
            priority_override: 優先度の手動オーバーライド
            flow_override: フローの手動オーバーライド
            dry_run: Trueなら分析のみ（実行しない）

        Returns:
            GatewayResult: 処理結果
        """
        timestamp = datetime.now().isoformat()

        # 1. 分類
        classification = self.classifier.classify(task)

        # 2. 優先度判定
        priority = self.priority_assigner.assign(task, classification)

        # 優先度オーバーライド
        if priority_override and not priority.is_rejected:
            priority = PriorityResult(
                priority=priority_override,
                reason=f"手動オーバーライド（元: {priority.priority}）",
                matched_rule="manual_override",
            )

        # 3. ルーティング
        routing = self.router.route(task, classification, priority)

        # フローオーバーライド
        if flow_override and not priority.is_rejected:
            routing = RoutingResult(
                flow=flow_override,
                agents=routing.agents,
                execution_params=routing.execution_params,
                routing_reason=f"手動オーバーライド（元: {routing.flow}）",
            )

        result = GatewayResult(
            task=task,
            classification=classification,
            priority=priority,
            routing=routing,
            timestamp=timestamp,
        )

        # 4. 実行判定
        if dry_run or priority.is_rejected:
            return result

        # P3/P4はキュー追加のみ（Phase 2で実装）
        if not self.router.should_execute(priority.priority):
            result.executed = False
            result.execution_result = {"queued": True, "message": f"{priority.priority}は実行保留"}
            return result

        # 5. 実行
        try:
            exec_result = await self.orchestrator.execute(
                task=task,
                flow_name=routing.flow
            )
            result.executed = True
            result.execution_result = {
                "success": exec_result.success,
                "task_id": exec_result.task_id,
                "output": exec_result.output[:500] if exec_result.output else "",
                "retry_count": exec_result.retry_count,
                "duration_seconds": exec_result.duration_seconds,
            }
        except Exception as e:
            result.executed = False
            result.execution_result = {"error": str(e)}

        return result

    def analyze(self, task: str) -> GatewayResult:
        """
        タスクを分析のみ（同期版、実行しない）

        Args:
            task: タスク文字列

        Returns:
            GatewayResult: 分析結果
        """
        classification = self.classifier.classify(task)
        priority = self.priority_assigner.assign(task, classification)
        routing = self.router.route(task, classification, priority)

        return GatewayResult(
            task=task,
            classification=classification,
            priority=priority,
            routing=routing,
            timestamp=datetime.now().isoformat(),
        )


def format_result(result: GatewayResult) -> str:
    """結果をフォーマット"""
    output = []
    output.append("=" * 60)
    output.append(f"Unified Gateway v{__version__} 処理結果")
    output.append("=" * 60)
    output.append("")

    output.append("■ タスク:")
    output.append(f"  {result.task}")
    output.append("")

    output.append("■ 分類結果:")
    output.append(f"  - カテゴリ: {result.classification.category}")
    output.append(f"  - キーワード: {', '.join(result.classification.keywords) or 'なし'}")
    output.append(f"  - 緊急: {'Yes' if result.classification.is_urgent else 'No'}")
    output.append(f"  - ブロッキング: {'Yes' if result.classification.is_blocking else 'No'}")
    output.append("")

    output.append("■ 優先度判定:")
    if result.priority.is_rejected:
        output.append(f"  - ステータス: REJECTED")
        output.append(f"  - 理由: {result.priority.rejection_reason}")
    else:
        output.append(f"  - 優先度: {result.priority.priority}")
        output.append(f"  - 理由: {result.priority.reason}")
        output.append(f"  - ルール: {result.priority.matched_rule}")
    output.append("")

    output.append("■ ルーティング:")
    output.append(f"  - フロー: {result.routing.flow}")
    output.append(f"  - エージェント: {' → '.join(result.routing.agents) or 'なし'}")
    output.append(f"  - 理由: {result.routing.routing_reason}")
    if result.routing.execution_params:
        output.append(f"  - 実行パラメータ: {json.dumps(result.routing.execution_params, ensure_ascii=False)}")
    output.append("")

    if result.executed:
        output.append("■ 実行結果:")
        if result.execution_result:
            for k, v in result.execution_result.items():
                output.append(f"  - {k}: {v}")
    elif result.execution_result:
        output.append("■ 実行ステータス:")
        for k, v in result.execution_result.items():
            output.append(f"  - {k}: {v}")

    output.append("")
    output.append("=" * 60)

    return "\n".join(output)


async def main():
    parser = argparse.ArgumentParser(
        description=f"Unified Gateway v{__version__} - 統一窓口システム"
    )
    parser.add_argument("task", nargs="?", help="実行するタスク")
    parser.add_argument("--priority", "-p", help="優先度オーバーライド（P0-Critical/P0/P1/P2/P3/P4）")
    parser.add_argument("--flow", "-f", help="フローオーバーライド")
    parser.add_argument("--dry-run", "-d", action="store_true", help="分析のみ（実行しない）")
    parser.add_argument("--json", "-j", action="store_true", help="JSON出力")
    parser.add_argument("--version", action="store_true", help="バージョン表示")

    args = parser.parse_args()

    if args.version:
        print(f"Unified Gateway v{__version__}")
        return

    if not args.task:
        parser.print_help()
        sys.exit(1)

    gateway = UnifiedGateway()
    result = await gateway.submit(
        task=args.task,
        priority_override=args.priority,
        flow_override=args.flow,
        dry_run=args.dry_run,
    )

    if args.json:
        # JSON出力
        output = {
            "version": __version__,
            "task": result.task,
            "timestamp": result.timestamp,
            "classification": {
                "category": result.classification.category,
                "keywords": result.classification.keywords,
                "is_urgent": result.classification.is_urgent,
                "is_blocking": result.classification.is_blocking,
            },
            "priority": {
                "priority": result.priority.priority,
                "reason": result.priority.reason,
                "matched_rule": result.priority.matched_rule,
                "is_rejected": result.priority.is_rejected,
            },
            "routing": {
                "flow": result.routing.flow,
                "agents": result.routing.agents,
                "execution_params": result.routing.execution_params,
            },
            "executed": result.executed,
            "execution_result": result.execution_result,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(format_result(result))

    # 拒否された場合はエラー終了
    if result.priority.is_rejected:
        sys.exit(1)

    # 実行失敗時はエラー終了
    if result.executed and result.execution_result:
        if not result.execution_result.get("success", True):
            sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
