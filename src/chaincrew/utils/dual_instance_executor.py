"""
ChainCrew v3.17.0 - 2インスタンス掛け合いシステム

目的: 自己バイアス排除のためのProducer/Reviewer相互チェック

v3.17.0新規（2026-01-17）:
- Instance A（Producer）: 成果物生成
- Instance B（Reviewer）: レビュー・批判・改善提案
- ファイルベース通信（WebSocket禁止）
- ChainCrewモニターで掛け合い可視化

アーキテクチャ:
    既存フロー
        ↓
    [DualInstanceExecutor]
        ├── Round 1: Producer生成 → Reviewer批評
        ├── Round 2: Producer改善 → Reviewer批評
        ├── ... (収束まで)
        └── 最終出力
"""

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field, asdict

from .constants import BASE_PATH
from chaincrew.agents.agent_runner import AgentRunner
from .event_emitter import get_emitter

logger = logging.getLogger(__name__)


@dataclass
class RoundResult:
    """1ラウンドの結果"""
    round_number: int
    producer_output: str
    reviewer_feedback: str
    is_converged: bool = False
    convergence_reason: str = ""
    duration_seconds: float = 0.0


@dataclass
class DualInstanceResult:
    """掛け合い全体の結果"""
    success: bool
    final_output: str
    rounds: List[RoundResult] = field(default_factory=list)
    total_rounds: int = 0
    convergence_reason: str = ""
    duration_seconds: float = 0.0
    task_id: str = ""


class DualInstanceExecutor:
    """
    2インスタンス掛け合いシステム

    Producer（生成者）とReviewer（批評者）が交互に出力をチェックし、
    自己バイアスを排除した高品質な成果物を生成する。

    通信方式: ファイルベース（WebSocket禁止）
    可視化: ChainCrewモニターへイベント発行
    """

    # 最大ラウンド数（無限ループ防止）
    MAX_ROUNDS = 5

    # 収束判定キーワード
    CONVERGENCE_KEYWORDS = [
        "LGTM",
        "承認",
        "問題なし",
        "修正不要",
        "完成",
        "OK",
    ]

    # 重大な問題キーワード（収束しない）
    CRITICAL_ISSUE_KEYWORDS = [
        "致命的",
        "構造的問題",
        "全面的に書き直し",
        "根本的に間違い",
        "要件を満たしていない",
    ]

    def __init__(self, base_path: Path = None):
        self.base_path = base_path or BASE_PATH
        self.agent_runner = AgentRunner(self.base_path)
        self.emitter = get_emitter()
        self.outputs_path = self.base_path / "outputs" / "tasks"

    def _get_dual_instance_dir(self, task_id: str) -> Path:
        """掛け合い用ディレクトリを取得"""
        dual_dir = self.outputs_path / task_id / "dual_instance"
        dual_dir.mkdir(parents=True, exist_ok=True)
        return dual_dir

    def _get_round_dir(self, task_id: str, round_number: int) -> Path:
        """ラウンド用ディレクトリを取得"""
        round_dir = self._get_dual_instance_dir(task_id) / f"round_{round_number:03d}"
        round_dir.mkdir(parents=True, exist_ok=True)
        return round_dir

    def _save_producer_output(
        self,
        task_id: str,
        round_number: int,
        output: str
    ) -> Path:
        """Producer出力をファイルに保存"""
        round_dir = self._get_round_dir(task_id, round_number)
        output_path = round_dir / "producer_output.md"

        content = f"""# Producer Output - Round {round_number}

**Task ID:** {task_id}
**Generated:** {datetime.now().isoformat()}
**Role:** Producer (Instance A)

---

{output}
"""
        output_path.write_text(content, encoding='utf-8')
        logger.info(f"[DualInstance] Producer output saved: {output_path}")
        return output_path

    def _save_reviewer_feedback(
        self,
        task_id: str,
        round_number: int,
        feedback: str
    ) -> Path:
        """Reviewerフィードバックをファイルに保存"""
        round_dir = self._get_round_dir(task_id, round_number)
        feedback_path = round_dir / "reviewer_feedback.md"

        content = f"""# Reviewer Feedback - Round {round_number}

**Task ID:** {task_id}
**Generated:** {datetime.now().isoformat()}
**Role:** Reviewer (Instance B)

---

{feedback}
"""
        feedback_path.write_text(content, encoding='utf-8')
        logger.info(f"[DualInstance] Reviewer feedback saved: {feedback_path}")
        return feedback_path

    def _save_round_meta(
        self,
        task_id: str,
        round_number: int,
        result: RoundResult
    ) -> Path:
        """ラウンドメタ情報を保存"""
        round_dir = self._get_round_dir(task_id, round_number)
        meta_path = round_dir / "meta.json"

        meta = {
            "round_number": round_number,
            "task_id": task_id,
            "timestamp": datetime.now().isoformat(),
            "is_converged": result.is_converged,
            "convergence_reason": result.convergence_reason,
            "duration_seconds": result.duration_seconds,
            "producer_output_length": len(result.producer_output),
            "reviewer_feedback_length": len(result.reviewer_feedback),
        }

        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
        return meta_path

    def _save_final_output(
        self,
        task_id: str,
        result: DualInstanceResult
    ) -> Path:
        """最終結果を保存"""
        final_dir = self._get_dual_instance_dir(task_id) / "final"
        final_dir.mkdir(parents=True, exist_ok=True)

        # 収束した出力を保存
        output_path = final_dir / "converged_output.md"
        output_path.write_text(result.final_output, encoding='utf-8')

        # サマリを保存
        summary = {
            "task_id": task_id,
            "success": result.success,
            "total_rounds": result.total_rounds,
            "convergence_reason": result.convergence_reason,
            "duration_seconds": result.duration_seconds,
            "timestamp": datetime.now().isoformat(),
            "rounds": [
                {
                    "round": r.round_number,
                    "converged": r.is_converged,
                    "producer_length": len(r.producer_output),
                    "reviewer_length": len(r.reviewer_feedback),
                    "duration": r.duration_seconds,
                }
                for r in result.rounds
            ]
        }

        summary_path = final_dir / "summary.json"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')

        logger.info(f"[DualInstance] Final output saved: {output_path}")
        return output_path

    def _read_previous_feedback(self, task_id: str, round_number: int) -> str:
        """前回のReviewerフィードバックを読み込む"""
        if round_number <= 1:
            return ""

        prev_round_dir = self._get_round_dir(task_id, round_number - 1)
        feedback_path = prev_round_dir / "reviewer_feedback.md"

        if feedback_path.exists():
            return feedback_path.read_text(encoding='utf-8')
        return ""

    def _check_convergence(self, reviewer_feedback: str) -> tuple[bool, str]:
        """
        収束判定

        Args:
            reviewer_feedback: Reviewerのフィードバック

        Returns:
            tuple[bool, str]: (収束したか, 理由)
        """
        feedback_lower = reviewer_feedback.lower()

        # 重大な問題があれば収束しない
        for keyword in self.CRITICAL_ISSUE_KEYWORDS:
            if keyword in reviewer_feedback:
                return False, f"重大な問題検出: {keyword}"

        # 収束キーワードがあれば収束
        for keyword in self.CONVERGENCE_KEYWORDS:
            if keyword.lower() in feedback_lower or keyword in reviewer_feedback:
                return True, f"Reviewer承認: {keyword}"

        # フィードバックが短い場合も収束とみなす（改善点がない）
        if len(reviewer_feedback.strip()) < 100:
            return True, "フィードバックが短い（改善点なし）"

        return False, "改善点あり"

    def _build_producer_prompt(
        self,
        task: str,
        context: str,
        round_number: int,
        previous_feedback: str
    ) -> str:
        """Producer用プロンプトを構築"""
        if round_number == 1:
            return f"""【タスク】
{task}

【コンテキスト】
{context}

【指示】
あなたはProducer（生成者）として、上記タスクの成果物を生成する。
この成果物は別のインスタンス（Reviewer）によって批評される。
自己バイアスを排除するため、客観的かつ高品質な成果物を生成すること。

【出力形式】
成果物をそのまま出力する。メタコメントは不要。
"""
        else:
            return f"""【タスク】
{task}

【コンテキスト】
{context}

【前回のReviewerフィードバック】
{previous_feedback}

【指示】
あなたはProducer（生成者）として、Reviewerのフィードバックを反映した改善版を生成する。
フィードバックの指摘事項を全て解決すること。
改善したポイントを明確にすること。

【出力形式】
改善した成果物をそのまま出力する。
先頭に【改善点】セクションを追加し、何を修正したかを簡潔に記載する。
"""

    def _build_reviewer_prompt(
        self,
        task: str,
        producer_output: str,
        round_number: int
    ) -> str:
        """Reviewer用プロンプトを構築"""
        return f"""【タスク（参考）】
{task}

【Producer出力（Round {round_number}）】
{producer_output}

【指示】
あなたはReviewer（批評者）として、上記のProducer出力を批評する。
自己バイアスを排除するため、客観的かつ厳しい視点でレビューすること。

【レビュー観点】
1. タスク要件の充足度
2. 論理的整合性
3. 品質・完成度
4. 改善余地

【出力形式】
以下のいずれかを出力する:

■ 問題がある場合:
【指摘事項】
- 問題点1: 説明
- 問題点2: 説明

【改善提案】
- 提案1
- 提案2

■ 問題がない場合:
LGTM

成果物が要件を満たし、品質に問題がなければ「LGTM」と出力する。
些細な改善点があっても、本質的に問題なければ「LGTM」で良い。
"""

    async def execute(
        self,
        task: str,
        context: str,
        task_id: str,
        producer_agent: str = "copywriter",
        reviewer_agent: str = "qa-lead",
        max_rounds: int = None
    ) -> DualInstanceResult:
        """
        2インスタンス掛け合いを実行

        Args:
            task: タスク内容
            context: コンテキスト
            task_id: タスクID
            producer_agent: Producer役のエージェント名
            reviewer_agent: Reviewer役のエージェント名
            max_rounds: 最大ラウンド数（デフォルトはMAX_ROUNDS）

        Returns:
            DualInstanceResult: 掛け合い結果
        """
        start_time = datetime.now()
        max_rounds = max_rounds or self.MAX_ROUNDS
        rounds: List[RoundResult] = []
        final_output = ""

        logger.info(f"[DualInstance] 開始: task_id={task_id}, producer={producer_agent}, reviewer={reviewer_agent}")

        # 掛け合い開始イベント
        await self.emitter.emit(
            "dual_instance_started",
            task_id=task_id,
            producer_agent=producer_agent,
            reviewer_agent=reviewer_agent,
            max_rounds=max_rounds
        )

        try:
            for round_num in range(1, max_rounds + 1):
                round_start = datetime.now()

                logger.info(f"[DualInstance] Round {round_num} 開始")

                # 前回のフィードバックを読み込み
                previous_feedback = self._read_previous_feedback(task_id, round_num)

                # === Producer実行 ===
                await self.emitter.emit(
                    "producer_started",
                    task_id=task_id,
                    round=round_num,
                    agent=producer_agent
                )

                producer_prompt = self._build_producer_prompt(
                    task, context, round_num, previous_feedback
                )

                producer_output = await self.agent_runner.run(
                    agent_name=producer_agent,
                    task=task,
                    context=producer_prompt,
                    task_id=task_id
                )

                # Producer出力をファイル保存
                self._save_producer_output(task_id, round_num, producer_output)

                await self.emitter.emit(
                    "producer_completed",
                    task_id=task_id,
                    round=round_num,
                    agent=producer_agent,
                    output_preview=producer_output[:200] if producer_output else ""
                )

                # === Reviewer実行 ===
                await self.emitter.emit(
                    "reviewer_started",
                    task_id=task_id,
                    round=round_num,
                    agent=reviewer_agent
                )

                reviewer_prompt = self._build_reviewer_prompt(
                    task, producer_output, round_num
                )

                reviewer_feedback = await self.agent_runner.run(
                    agent_name=reviewer_agent,
                    task=f"レビュー: {task}",
                    context=reviewer_prompt,
                    task_id=task_id
                )

                # Reviewerフィードバックをファイル保存
                self._save_reviewer_feedback(task_id, round_num, reviewer_feedback)

                await self.emitter.emit(
                    "reviewer_completed",
                    task_id=task_id,
                    round=round_num,
                    agent=reviewer_agent,
                    output_preview=reviewer_feedback[:200] if reviewer_feedback else ""
                )

                # 収束判定
                is_converged, convergence_reason = self._check_convergence(reviewer_feedback)

                round_duration = (datetime.now() - round_start).total_seconds()

                round_result = RoundResult(
                    round_number=round_num,
                    producer_output=producer_output,
                    reviewer_feedback=reviewer_feedback,
                    is_converged=is_converged,
                    convergence_reason=convergence_reason,
                    duration_seconds=round_duration
                )
                rounds.append(round_result)

                # ラウンドメタ情報を保存
                self._save_round_meta(task_id, round_num, round_result)

                # ラウンド完了イベント
                await self.emitter.emit(
                    "dual_instance_round",
                    task_id=task_id,
                    round=round_num,
                    is_converged=is_converged,
                    convergence_reason=convergence_reason,
                    duration_seconds=round_duration
                )

                if is_converged:
                    final_output = producer_output
                    logger.info(f"[DualInstance] 収束: {convergence_reason}")
                    break

                # コンテキストを更新（次のラウンドで使用）
                context = producer_output

            # 最終結果
            total_duration = (datetime.now() - start_time).total_seconds()

            if not final_output and rounds:
                # 収束しなかった場合は最後のProducer出力を使用
                final_output = rounds[-1].producer_output
                convergence_reason = f"最大ラウンド数({max_rounds})到達"
            elif not rounds:
                final_output = ""
                convergence_reason = "実行なし"
            else:
                convergence_reason = rounds[-1].convergence_reason

            result = DualInstanceResult(
                success=True,
                final_output=final_output,
                rounds=rounds,
                total_rounds=len(rounds),
                convergence_reason=convergence_reason,
                duration_seconds=total_duration,
                task_id=task_id
            )

            # 最終結果を保存
            self._save_final_output(task_id, result)

            # 収束完了イベント
            await self.emitter.emit(
                "dual_instance_converged",
                task_id=task_id,
                total_rounds=len(rounds),
                convergence_reason=convergence_reason,
                duration_seconds=total_duration,
                final_output_preview=final_output[:200] if final_output else ""
            )

            logger.info(f"[DualInstance] 完了: rounds={len(rounds)}, duration={total_duration:.1f}s")

            return result

        except Exception as e:
            logger.error(f"[DualInstance] エラー: {e}")

            total_duration = (datetime.now() - start_time).total_seconds()

            # 失敗イベント
            await self.emitter.emit(
                "dual_instance_failed",
                task_id=task_id,
                error=str(e),
                rounds_completed=len(rounds),
                duration_seconds=total_duration
            )

            return DualInstanceResult(
                success=False,
                final_output=final_output if final_output else (rounds[-1].producer_output if rounds else ""),
                rounds=rounds,
                total_rounds=len(rounds),
                convergence_reason=f"エラー: {str(e)}",
                duration_seconds=total_duration,
                task_id=task_id
            )

    def get_execution_summary(self, task_id: str) -> Optional[Dict[str, Any]]:
        """実行サマリを取得"""
        summary_path = self._get_dual_instance_dir(task_id) / "final" / "summary.json"
        if summary_path.exists():
            return json.loads(summary_path.read_text(encoding='utf-8'))
        return None


# シングルトンインスタンス
_global_executor: Optional[DualInstanceExecutor] = None


def get_dual_instance_executor() -> DualInstanceExecutor:
    """グローバルDualInstanceExecutorを取得"""
    global _global_executor
    if _global_executor is None:
        _global_executor = DualInstanceExecutor()
    return _global_executor
