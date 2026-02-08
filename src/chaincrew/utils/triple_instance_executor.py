"""
ChainCrew v3.23.0 - 3インスタンスレビューシステム

目的: 自己バイアスを排除し、高品質な成果物を生成するための3人構成レビュー体制

v3.23.0更新（2026-01-17）:
- 8軸評価システム統合（TASK-041）
- MetaReviewEvaluatorによる定量的レビュー品質評価
- 過剰指摘/不十分指摘の自動検出
- 収束判定決定木の適用

v3.22.0更新（2026-01-17）:
- FeedbackManager統合（TASK-035）
- フィードバック構造化・履歴記録
- reviewer_feedback.json出力
- feedback_history.json出力

v3.21.0新規（2026-01-17）:
- Instance A（Producer）: 成果物を生成
- Instance B（Reviewer）: 成果物を批評
- Instance C（Meta-Reviewer）: レビューの適切性を評価、最終収束判定
- ファイルベース通信（WebSocket禁止）
- ConvergenceCheckerとの連携

アーキテクチャ:
    ┌─────────────────────────────────────────────────────────────┐
    │                    TripleInstanceExecutor                    │
    ├─────────────────────────────────────────────────────────────┤
    │                                                              │
    │  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐   │
    │  │   Instance A │    │   Instance B │    │   Instance C │   │
    │  │   (Producer) │    │  (Reviewer)  │    │(Meta-Reviewer)│  │
    │  └──────────────┘    └──────────────┘    └──────────────┘   │
    │         │                   │                   │            │
    │         ▼                   ▼                   ▼            │
    │  ┌──────────────────────────────────────────────────────┐   │
    │  │              ファイルベース通信                        │   │
    │  │  /outputs/tasks/{task_id}/triple_instance/           │   │
    │  └──────────────────────────────────────────────────────┘   │
    └─────────────────────────────────────────────────────────────┘

タスクID: TASK-032~034, TASK-041
"""

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field, asdict

from .constants import BASE_PATH, TRIPLE_INSTANCE_CONFIG
from chaincrew.agents.agent_runner import AgentRunner
from .event_emitter import get_emitter
from .convergence_checker import ConvergenceChecker, ConvergenceResult
from .feedback_manager import FeedbackManager, ReviewFeedback, get_feedback_manager
from .meta_review_evaluator import (
    MetaReviewEvaluator,
    MetaEvaluationResult,
    QualityScore,
    get_meta_review_evaluator,
)

logger = logging.getLogger(__name__)


# =============================================================================
# データクラス定義
# =============================================================================

@dataclass
class MetaReviewResult:
    """Meta-Reviewerの評価結果"""
    reviewer_evaluation: str  # "適切" | "過剰" | "過少"
    convergence_decision: str  # "収束" | "継続" | "強制収束"
    reason: str
    action: str
    raw_output: str = ""
    # v3.23: 8軸評価結果
    quality_score: Optional[QualityScore] = None
    meta_evaluation: Optional[MetaEvaluationResult] = None


@dataclass
class TripleRoundResult:
    """1ラウンドの結果"""
    round_number: int
    producer_output: str
    reviewer_feedback: str
    meta_review: str
    convergence_result: ConvergenceResult
    meta_review_result: Optional[MetaReviewResult] = None
    structured_feedback: Optional[ReviewFeedback] = None  # v3.22: 構造化フィードバック
    is_converged: bool = False
    convergence_reason: str = ""
    duration_seconds: float = 0.0


@dataclass
class TripleInstanceResult:
    """掛け合い全体の結果"""
    success: bool
    final_output: str
    rounds: List[TripleRoundResult] = field(default_factory=list)
    total_rounds: int = 0
    convergence_reason: str = ""
    duration_seconds: float = 0.0
    task_id: str = ""


# =============================================================================
# メインクラス
# =============================================================================

class TripleInstanceExecutor:
    """
    3インスタンスレビューシステム

    Producer（生成者）、Reviewer（批評者）、Meta-Reviewer（評価者）が
    独立して成果物をチェックし、自己バイアスを排除した高品質な成果物を生成する。

    通信方式: ファイルベース（WebSocket禁止）
    可視化: ChainCrewモニターへイベント発行
    """

    # デフォルト最大ラウンド数
    DEFAULT_MAX_ROUNDS = 3

    def __init__(self, base_path: Path = None, config_path: Path = None):
        """
        初期化

        Args:
            base_path: ベースパス
            config_path: ConvergenceChecker設定ファイルパス
        """
        self.base_path = base_path or BASE_PATH
        self.agent_runner = AgentRunner(self.base_path)
        self.emitter = get_emitter()
        self.outputs_path = self.base_path / "outputs" / "tasks"
        self.convergence_checker = ConvergenceChecker(config_path)
        # v3.22: FeedbackManager統合
        self.feedback_manager = get_feedback_manager()
        self._feedback_history_entries: List[Dict[str, Any]] = []
        # v3.23: 8軸評価システム統合
        self.meta_evaluator = get_meta_review_evaluator()
        self._previous_feedbacks: List[str] = []
        self._issue_history: List[set] = []

    # =========================================================================
    # ディレクトリ・ファイル操作
    # =========================================================================

    def _get_triple_instance_dir(self, task_id: str) -> Path:
        """3インスタンス掛け合い用ディレクトリを取得"""
        triple_dir = self.outputs_path / task_id / "triple_instance"
        triple_dir.mkdir(parents=True, exist_ok=True)
        return triple_dir

    def _get_round_dir(self, task_id: str, round_number: int) -> Path:
        """ラウンド用ディレクトリを取得"""
        round_dir = self._get_triple_instance_dir(task_id) / f"round_{round_number:03d}"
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
        logger.info(f"[TripleInstance] Producer output saved: {output_path}")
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
        logger.info(f"[TripleInstance] Reviewer feedback saved: {feedback_path}")
        return feedback_path

    def _save_meta_review(
        self,
        task_id: str,
        round_number: int,
        meta_review: str
    ) -> Path:
        """Meta-Reviewをファイルに保存"""
        round_dir = self._get_round_dir(task_id, round_number)
        meta_path = round_dir / "meta_review.md"

        content = f"""# Meta-Review - Round {round_number}

**Task ID:** {task_id}
**Generated:** {datetime.now().isoformat()}
**Role:** Meta-Reviewer (Instance C)

---

{meta_review}
"""
        meta_path.write_text(content, encoding='utf-8')
        logger.info(f"[TripleInstance] Meta-review saved: {meta_path}")
        return meta_path

    def _save_round_meta(
        self,
        task_id: str,
        round_number: int,
        result: TripleRoundResult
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
            "meta_review_length": len(result.meta_review),
            "convergence_result": {
                "converged": result.convergence_result.converged,
                "reason": result.convergence_result.reason,
                "confidence": result.convergence_result.confidence,
                "judgment_type": result.convergence_result.judgment_type,
            } if result.convergence_result else None,
            "meta_review_result": {
                "reviewer_evaluation": result.meta_review_result.reviewer_evaluation,
                "convergence_decision": result.meta_review_result.convergence_decision,
                "reason": result.meta_review_result.reason,
                "action": result.meta_review_result.action,
            } if result.meta_review_result else None,
        }

        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
        return meta_path

    def _save_final_output(
        self,
        task_id: str,
        result: TripleInstanceResult
    ) -> Path:
        """最終結果を保存"""
        final_dir = self._get_triple_instance_dir(task_id) / "final"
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
                    "meta_review_length": len(r.meta_review),
                    "duration": r.duration_seconds,
                    "convergence_judgment_type": r.convergence_result.judgment_type if r.convergence_result else None,
                    "meta_review_decision": r.meta_review_result.convergence_decision if r.meta_review_result else None,
                }
                for r in result.rounds
            ]
        }

        summary_path = final_dir / "summary.json"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')

        # トレース保存
        trace = {
            "task_id": task_id,
            "total_rounds": result.total_rounds,
            "rounds_detail": [
                {
                    "round": r.round_number,
                    "producer_output_preview": r.producer_output[:500] if r.producer_output else "",
                    "reviewer_feedback_preview": r.reviewer_feedback[:500] if r.reviewer_feedback else "",
                    "meta_review_preview": r.meta_review[:500] if r.meta_review else "",
                }
                for r in result.rounds
            ]
        }

        trace_path = final_dir / "trace.json"
        trace_path.write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding='utf-8')

        logger.info(f"[TripleInstance] Final output saved: {output_path}")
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

    def _read_round_history(self, task_id: str, current_round: int) -> List[Dict[str, Any]]:
        """過去のラウンド履歴を読み込む"""
        history = []
        for i in range(1, current_round):
            round_dir = self._get_round_dir(task_id, i)
            meta_path = round_dir / "meta.json"
            if meta_path.exists():
                meta = json.loads(meta_path.read_text(encoding='utf-8'))
                history.append(meta)
        return history

    # =========================================================================
    # プロンプト構築
    # =========================================================================

    def _build_producer_prompt(
        self,
        task: str,
        context: str,
        round_number: int,
        previous_feedback: str,
        review_focus: List[str] = None
    ) -> str:
        """Producer用プロンプトを構築"""
        review_focus_text = ""
        if review_focus:
            review_focus_text = "\n【レビュー重点項目】\n" + "\n".join(f"- {f}" for f in review_focus)

        if round_number == 1:
            return f"""【タスク】
{task}

【コンテキスト】
{context}
{review_focus_text}

【指示】
あなたはProducer（生成者）として、上記タスクの成果物を生成する。
この成果物は別の2つのインスタンス（Reviewer、Meta-Reviewer）によって批評・評価される。
自己バイアスを排除するため、客観的かつ高品質な成果物を生成すること。

【出力形式】
成果物をそのまま出力する。メタコメントは不要。
"""
        else:
            return f"""【タスク】
{task}

【コンテキスト】
{context}
{review_focus_text}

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
        round_number: int,
        review_focus: List[str] = None
    ) -> str:
        """Reviewer用プロンプトを構築"""
        review_focus_text = ""
        if review_focus:
            review_focus_text = "\n【レビュー重点項目】\n" + "\n".join(f"- {f}" for f in review_focus)

        return f"""【タスク（参考）】
{task}

【Producer出力（Round {round_number}）】
{producer_output}
{review_focus_text}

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

    def _build_meta_reviewer_prompt(
        self,
        task: str,
        producer_output: str,
        reviewer_feedback: str,
        round_history: List[Dict[str, Any]],
        round_number: int
    ) -> str:
        """Meta-Reviewer用プロンプトを構築"""
        history_text = ""
        if round_history:
            history_items = []
            for h in round_history:
                history_items.append(
                    f"- Round {h['round_number']}: "
                    f"収束={h['is_converged']}, 理由={h.get('convergence_reason', 'N/A')}"
                )
            history_text = "\n".join(history_items)
        else:
            history_text = "（なし - 初回ラウンド）"

        return f"""【Meta-Review指示】

あなたはMeta-Reviewer（評価者）として、Reviewerのレビュー品質を評価する。

【タスク（参考）】
{task}

【Producer出力（Round {round_number}）】
{producer_output[:2000]}...
（※長い場合は省略）

【Reviewerフィードバック（Round {round_number}）】
{reviewer_feedback}

【ラウンド履歴】
{history_text}

【評価観点】
1. Reviewerの指摘は妥当か
2. 指摘が過剰（些細な問題への執着）でないか
3. 指摘が過少（重大な問題の見落とし）でないか
4. ラウンド数が適切か（過剰設計防止）

【強制収束条件】
- ラウンド数が閾値を超過している場合
- Reviewerの指摘が同じ問題の堂々巡りの場合
- 指摘内容が「好み」レベルに低下している場合

【出力形式】
以下の形式で必ず出力する（形式厳守）:

【Meta-Review判定】
- Reviewer評価: [適切 / 過剰 / 過少]
- 収束判定: [収束 / 継続 / 強制収束]
- 理由: [具体的な根拠を1-2文で]

【アクション】
[次のアクションを記載: 「最終出力確定」「次ラウンドへ」「強制収束で確定」のいずれか]
"""

    # =========================================================================
    # Meta-Review解析
    # =========================================================================

    def _parse_meta_review(
        self,
        meta_review_output: str,
        reviewer_feedback: str = "",
        round_number: int = 1,
        flow: str = "default"
    ) -> MetaReviewResult:
        """Meta-Reviewerの出力を解析（v3.23: 8軸評価統合）"""
        # デフォルト値
        reviewer_evaluation = "適切"
        convergence_decision = "継続"
        reason = ""
        action = ""

        lines = meta_review_output.split('\n')

        for line in lines:
            line_stripped = line.strip()

            # Reviewer評価を抽出
            if "Reviewer評価:" in line_stripped or "Reviewer評価：" in line_stripped:
                if "過剰" in line_stripped:
                    reviewer_evaluation = "過剰"
                elif "過少" in line_stripped:
                    reviewer_evaluation = "過少"
                else:
                    reviewer_evaluation = "適切"

            # 収束判定を抽出
            if "収束判定:" in line_stripped or "収束判定：" in line_stripped:
                if "強制収束" in line_stripped:
                    convergence_decision = "強制収束"
                elif "継続" in line_stripped:
                    convergence_decision = "継続"
                elif "収束" in line_stripped:
                    convergence_decision = "収束"

            # 理由を抽出
            if "理由:" in line_stripped or "理由：" in line_stripped:
                reason = line_stripped.split(":", 1)[-1].strip() if ":" in line_stripped else line_stripped.split("：", 1)[-1].strip()

        # アクションを抽出
        if "【アクション】" in meta_review_output:
            action_section = meta_review_output.split("【アクション】")[-1].strip()
            action = action_section.split('\n')[0].strip()
        else:
            # アクション未指定の場合はconvergence_decisionから推定
            if convergence_decision == "収束":
                action = "最終出力確定"
            elif convergence_decision == "強制収束":
                action = "強制収束で確定"
            else:
                action = "次ラウンドへ"

        # v3.23: 8軸評価システムによる定量評価
        meta_evaluation = None
        quality_score = None

        if reviewer_feedback:
            try:
                meta_evaluation = self.meta_evaluator.evaluate(
                    feedback=reviewer_feedback,
                    round_number=round_number,
                    previous_feedbacks=self._previous_feedbacks,
                    issue_history=self._issue_history,
                    flow=flow,
                )
                quality_score = meta_evaluation.quality_score

                # 8軸評価の結果でreviewer_evaluationを補正
                if meta_evaluation.reviewer_evaluation == 'excessive':
                    reviewer_evaluation = "過剰"
                elif meta_evaluation.reviewer_evaluation == 'insufficient':
                    reviewer_evaluation = "過少"

                # 収束判定の補正
                conv_decision = meta_evaluation.convergence_decision
                if conv_decision.decision == 'converged':
                    convergence_decision = "収束"
                    if not reason:
                        reason = conv_decision.reason
                elif conv_decision.decision == 'force_converged':
                    convergence_decision = "強制収束"
                    if not reason:
                        reason = conv_decision.reason

                logger.info(
                    f"[TripleInstance] 8軸評価: "
                    f"score={quality_score.total}/{quality_score.max}, "
                    f"weighted={quality_score.weighted_score:.2f}, "
                    f"evaluation={meta_evaluation.reviewer_evaluation}"
                )

            except Exception as e:
                logger.warning(f"[TripleInstance] 8軸評価エラー: {e}")

        return MetaReviewResult(
            reviewer_evaluation=reviewer_evaluation,
            convergence_decision=convergence_decision,
            reason=reason,
            action=action,
            raw_output=meta_review_output,
            quality_score=quality_score,
            meta_evaluation=meta_evaluation,
        )

    # =========================================================================
    # 設定取得
    # =========================================================================

    def _get_flow_config(self, flow: str) -> Dict[str, Any]:
        """フロー別設定を取得"""
        if flow in TRIPLE_INSTANCE_CONFIG:
            return TRIPLE_INSTANCE_CONFIG[flow]
        return TRIPLE_INSTANCE_CONFIG.get("default", {
            "producer": "copywriter",
            "reviewer": "qa-lead",
            "meta_reviewer": "ceo",
            "max_rounds": 3,
            "review_focus": [],
        })

    # =========================================================================
    # メイン実行
    # =========================================================================

    async def execute(
        self,
        task: str,
        context: str,
        task_id: str,
        flow: str = "default",
        producer_agent: str = None,
        reviewer_agent: str = None,
        meta_reviewer_agent: str = None,
        max_rounds: int = None
    ) -> TripleInstanceResult:
        """
        3インスタンス掛け合いを実行

        Args:
            task: タスク内容
            context: コンテキスト
            task_id: タスクID
            flow: フロー名（設定取得用）
            producer_agent: Producer役のエージェント名（省略時はフロー設定から）
            reviewer_agent: Reviewer役のエージェント名（省略時はフロー設定から）
            meta_reviewer_agent: Meta-Reviewer役のエージェント名（省略時はフロー設定から）
            max_rounds: 最大ラウンド数（省略時はフロー設定から）

        Returns:
            TripleInstanceResult: 掛け合い結果
        """
        start_time = datetime.now()

        # フロー設定を取得
        flow_config = self._get_flow_config(flow)

        # エージェント名とmax_roundsを決定
        producer_agent = producer_agent or flow_config.get("producer", "copywriter")
        reviewer_agent = reviewer_agent or flow_config.get("reviewer", "qa-lead")
        meta_reviewer_agent = meta_reviewer_agent or flow_config.get("meta_reviewer", "ceo")
        max_rounds = max_rounds or flow_config.get("max_rounds", self.DEFAULT_MAX_ROUNDS)
        review_focus = flow_config.get("review_focus", [])

        rounds: List[TripleRoundResult] = []
        final_output = ""

        logger.info(
            f"[TripleInstance] 開始: task_id={task_id}, "
            f"producer={producer_agent}, reviewer={reviewer_agent}, "
            f"meta_reviewer={meta_reviewer_agent}, flow={flow}"
        )

        # 収束チェッカーの履歴をリセット
        self.convergence_checker.reset_history()

        # v3.22: フィードバック履歴をリセット
        self._feedback_history_entries = []

        # v3.23: 8軸評価用の履歴をリセット
        self._previous_feedbacks = []
        self._issue_history = []

        # 掛け合い開始イベント
        await self.emitter.emit(
            "triple_instance_started",
            task_id=task_id,
            producer_agent=producer_agent,
            reviewer_agent=reviewer_agent,
            meta_reviewer_agent=meta_reviewer_agent,
            max_rounds=max_rounds,
            flow=flow
        )

        try:
            for round_num in range(1, max_rounds + 1):
                round_start = datetime.now()

                logger.info(f"[TripleInstance] Round {round_num} 開始")

                # 前回のフィードバックを読み込み
                previous_feedback = self._read_previous_feedback(task_id, round_num)

                # === Phase 1: Producer実行 ===
                await self.emitter.emit(
                    "producer_started",
                    task_id=task_id,
                    round=round_num,
                    agent=producer_agent
                )

                producer_prompt = self._build_producer_prompt(
                    task, context, round_num, previous_feedback, review_focus
                )

                producer_output = await self.agent_runner.run(
                    agent_name=producer_agent,
                    task=task,
                    context=producer_prompt,
                    task_id=task_id
                )

                self._save_producer_output(task_id, round_num, producer_output)

                await self.emitter.emit(
                    "producer_completed",
                    task_id=task_id,
                    round=round_num,
                    agent=producer_agent,
                    output_preview=producer_output[:200] if producer_output else ""
                )

                # === Phase 2: Reviewer実行 ===
                await self.emitter.emit(
                    "reviewer_started",
                    task_id=task_id,
                    round=round_num,
                    agent=reviewer_agent
                )

                reviewer_prompt = self._build_reviewer_prompt(
                    task, producer_output, round_num, review_focus
                )

                reviewer_feedback = await self.agent_runner.run(
                    agent_name=reviewer_agent,
                    task=f"レビュー: {task}",
                    context=reviewer_prompt,
                    task_id=task_id
                )

                self._save_reviewer_feedback(task_id, round_num, reviewer_feedback)

                # v3.22: フィードバック構造化
                structured_feedback = self.feedback_manager.parse_reviewer_output(
                    output=reviewer_feedback,
                    task_id=task_id,
                    round_number=round_num
                )
                self.feedback_manager.save_feedback(structured_feedback)
                logger.info(
                    f"[TripleInstance] Structured feedback: "
                    f"verdict={structured_feedback.verdict}, "
                    f"issues={len(structured_feedback.issues)}"
                )

                await self.emitter.emit(
                    "reviewer_completed",
                    task_id=task_id,
                    round=round_num,
                    agent=reviewer_agent,
                    output_preview=reviewer_feedback[:200] if reviewer_feedback else "",
                    structured_verdict=structured_feedback.verdict,
                    issues_count=len(structured_feedback.issues)
                )

                # === Phase 3: ConvergenceChecker判定 ===
                prev_fb = self._read_previous_feedback(task_id, round_num)
                convergence_result = self.convergence_checker.check(
                    feedback=reviewer_feedback,
                    round_num=round_num,
                    flow=flow,
                    prev_feedback=prev_fb if round_num > 1 else None
                )

                # === Phase 4: Meta-Reviewer実行 ===
                await self.emitter.emit(
                    "meta_reviewer_started",
                    task_id=task_id,
                    round=round_num,
                    agent=meta_reviewer_agent
                )

                round_history = self._read_round_history(task_id, round_num)

                meta_reviewer_prompt = self._build_meta_reviewer_prompt(
                    task, producer_output, reviewer_feedback, round_history, round_num
                )

                meta_review_output = await self.agent_runner.run(
                    agent_name=meta_reviewer_agent,
                    task=f"Meta-Review: {task}",
                    context=meta_reviewer_prompt,
                    task_id=task_id,
                    max_turns=10  # Meta-Reviewerは短めに
                )

                self._save_meta_review(task_id, round_num, meta_review_output)

                # v3.23: 8軸評価を含むMeta-Review解析
                meta_review_result = self._parse_meta_review(
                    meta_review_output,
                    reviewer_feedback=reviewer_feedback,
                    round_number=round_num,
                    flow=flow,
                )

                # v3.23: フィードバック履歴を更新
                self._previous_feedbacks.append(reviewer_feedback)
                if structured_feedback and structured_feedback.issues:
                    issue_ids = {i.issue_id for i in structured_feedback.issues}
                    self._issue_history.append(issue_ids)

                await self.emitter.emit(
                    "meta_reviewer_completed",
                    task_id=task_id,
                    round=round_num,
                    agent=meta_reviewer_agent,
                    reviewer_evaluation=meta_review_result.reviewer_evaluation,
                    convergence_decision=meta_review_result.convergence_decision,
                    output_preview=meta_review_output[:200] if meta_review_output else ""
                )

                # === 最終収束判定 ===
                # ConvergenceCheckerとMeta-Reviewerの判定を統合
                is_converged = False
                convergence_reason = ""

                if convergence_result.converged:
                    # ConvergenceCheckerが収束と判定
                    if meta_review_result.convergence_decision == "継続":
                        # Meta-Reviewerが継続と判定した場合は継続
                        is_converged = False
                        convergence_reason = f"Meta-Reviewerが継続判定: {meta_review_result.reason}"
                    else:
                        # Meta-Reviewerも収束/強制収束と判定
                        is_converged = True
                        convergence_reason = f"{convergence_result.reason} (Meta-Review: {meta_review_result.convergence_decision})"
                elif meta_review_result.convergence_decision in ["収束", "強制収束"]:
                    # ConvergenceCheckerは非収束だがMeta-Reviewerが収束と判定
                    is_converged = True
                    convergence_reason = f"Meta-Reviewer判定: {meta_review_result.convergence_decision} - {meta_review_result.reason}"
                else:
                    # 両方とも継続
                    is_converged = False
                    convergence_reason = "改善点あり（継続）"

                round_duration = (datetime.now() - round_start).total_seconds()

                round_result = TripleRoundResult(
                    round_number=round_num,
                    producer_output=producer_output,
                    reviewer_feedback=reviewer_feedback,
                    meta_review=meta_review_output,
                    convergence_result=convergence_result,
                    meta_review_result=meta_review_result,
                    structured_feedback=structured_feedback,  # v3.22: 構造化フィードバック
                    is_converged=is_converged,
                    convergence_reason=convergence_reason,
                    duration_seconds=round_duration
                )
                rounds.append(round_result)

                # v3.22: フィードバック履歴エントリを記録
                self._feedback_history_entries.append({
                    "round_number": round_num,
                    "timestamp": datetime.now().isoformat(),
                    "producer_output_length": len(producer_output),
                    "addressed_issues": [],  # NOTE: issue対応追跡は将来実装予定
                    "feedback": structured_feedback.to_dict(),
                    "meta_review_decision": meta_review_result.convergence_decision,
                })

                # ラウンドメタ情報を保存
                self._save_round_meta(task_id, round_num, round_result)

                # ラウンド完了イベント
                await self.emitter.emit(
                    "triple_instance_round",
                    task_id=task_id,
                    round=round_num,
                    is_converged=is_converged,
                    convergence_reason=convergence_reason,
                    convergence_confidence=convergence_result.confidence,
                    convergence_judgment_type=convergence_result.judgment_type,
                    meta_review_decision=meta_review_result.convergence_decision,
                    duration_seconds=round_duration
                )

                if is_converged:
                    final_output = producer_output
                    logger.info(f"[TripleInstance] 収束: {convergence_reason}")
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

            result = TripleInstanceResult(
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

            # v3.22: フィードバック履歴を保存
            if self._feedback_history_entries:
                convergence_type = "explicit_approval"
                if "強制収束" in convergence_reason:
                    convergence_type = "force_converged"
                elif "最大ラウンド数" in convergence_reason:
                    convergence_type = "max_rounds"

                self.feedback_manager.save_feedback_history(
                    task_id=task_id,
                    convergence_type=convergence_type,
                    entries=self._feedback_history_entries
                )
                # 次回実行に備えてリセット
                self._feedback_history_entries = []

            # 収束完了イベント
            await self.emitter.emit(
                "triple_instance_converged",
                task_id=task_id,
                total_rounds=len(rounds),
                convergence_reason=convergence_reason,
                duration_seconds=total_duration,
                final_output_preview=final_output[:200] if final_output else ""
            )

            logger.info(f"[TripleInstance] 完了: rounds={len(rounds)}, duration={total_duration:.1f}s")

            return result

        except Exception as e:
            logger.error(f"[TripleInstance] エラー: {e}")

            total_duration = (datetime.now() - start_time).total_seconds()

            # 失敗イベント
            await self.emitter.emit(
                "triple_instance_failed",
                task_id=task_id,
                error=str(e),
                rounds_completed=len(rounds),
                duration_seconds=total_duration
            )

            return TripleInstanceResult(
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
        summary_path = self._get_triple_instance_dir(task_id) / "final" / "summary.json"
        if summary_path.exists():
            return json.loads(summary_path.read_text(encoding='utf-8'))
        return None


# =============================================================================
# シングルトンインスタンス
# =============================================================================

_global_executor: Optional[TripleInstanceExecutor] = None


def get_triple_instance_executor() -> TripleInstanceExecutor:
    """グローバルTripleInstanceExecutorを取得"""
    global _global_executor
    if _global_executor is None:
        _global_executor = TripleInstanceExecutor()
    return _global_executor


def reset_triple_instance_executor():
    """グローバルTripleInstanceExecutorをリセット（テスト用）"""
    global _global_executor
    _global_executor = None
