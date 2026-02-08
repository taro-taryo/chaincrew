"""
ChainCrew Event Emitter - 進捗イベント発行

リアルタイム進捗可視化のためのイベント発行機能。
WebSocketサーバーにイベントを送信し、ブラウザで表示する。
"""

import asyncio
import json
from datetime import datetime
from typing import Callable, Dict, List, Any, Optional
from dataclasses import dataclass, field, asdict


@dataclass
class ProgressEvent:
    """進捗イベントデータ（UIフォーマット準拠）"""
    event: str
    payload: Dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps({"event": self.event, "payload": self.payload}, ensure_ascii=False)


class EventEmitter:
    """
    イベント発行クラス

    使い方:
        emitter = EventEmitter()
        emitter.on("task_started", callback)
        emitter.emit("task_started", task_id="abc", data={...})
    """

    def __init__(self):
        self._listeners: Dict[str, List[Callable]] = {}
        self._queue: asyncio.Queue = None
        self._broadcast_callback: Optional[Callable] = None

    def set_broadcast_callback(self, callback: Callable):
        """WebSocketブロードキャスト用コールバック設定"""
        self._broadcast_callback = callback

    def on(self, event_type: str, callback: Callable):
        """イベントリスナー登録"""
        if event_type not in self._listeners:
            self._listeners[event_type] = []
        self._listeners[event_type].append(callback)

    def off(self, event_type: str, callback: Callable = None):
        """イベントリスナー解除"""
        if event_type in self._listeners:
            if callback:
                self._listeners[event_type].remove(callback)
            else:
                self._listeners[event_type] = []

    async def emit(self, event_type: str, **payload):
        """
        イベント発行

        Args:
            event_type: イベント種別
            **payload: イベントペイロード
        """
        event = ProgressEvent(
            event=event_type,
            payload=payload
        )

        # ローカルリスナーに通知
        if event_type in self._listeners:
            for callback in self._listeners[event_type]:
                try:
                    if asyncio.iscoroutinefunction(callback):
                        await callback(event)
                    else:
                        callback(event)
                except Exception as e:
                    print(f"[EventEmitter] Listener error: {e}")

        # WebSocketブロードキャスト
        if self._broadcast_callback:
            try:
                await self._broadcast_callback(event.to_json())
            except Exception as e:
                print(f"[EventEmitter] Broadcast error: {e}")

    # 便利メソッド（よく使うイベント - UIフォーマット準拠）

    async def task_started(self, task_id: str, task: str, flow_name: str, agents: List[str]):
        """タスク開始イベント"""
        await self.emit(
            "task_started",
            task_name=task,
            flow_name=flow_name,
            agents=agents,
            task_id=task_id
        )

    async def agent_started(self, task_id: str, agent_name: str, index: int, total: int):
        """エージェント開始イベント"""
        await self.emit(
            "agent_started",
            agent_id=agent_name,
            agent_name=agent_name,
            agent_index=index,
            agents_total=total
        )

    async def agent_completed(self, task_id: str, agent_name: str, duration: float, output_preview: str = ""):
        """エージェント完了イベント"""
        await self.emit(
            "agent_completed",
            agent_id=agent_name,
            agent_name=agent_name,
            duration_seconds=duration,
            output_preview=output_preview[:100] if output_preview else ""
        )

    async def qa_result(self, task_id: str, agent_name: str, passed: bool, feedback: str):
        """QA検証結果イベント"""
        await self.emit(
            "qa_result",
            agent_id=agent_name,
            agent_name=agent_name,
            passed=passed,
            feedback=feedback
        )

    async def retry(self, task_id: str, agent_name: str, retry_count: int, reason: str):
        """リトライイベント"""
        await self.emit(
            "retry",
            agent_id=agent_name,
            agent_name=agent_name,
            attempt=retry_count,
            reason=reason
        )

    async def task_completed(self, task_id: str, success: bool, duration: float, output: str = ""):
        """タスク完了イベント"""
        await self.emit(
            "task_completed",
            success=success,
            duration_seconds=duration,
            output=output[:500] if output else ""
        )

    async def task_failed(self, task_id: str, error: str, retry_count: int):
        """タスク失敗イベント"""
        await self.emit(
            "task_failed",
            error=error,
            retry_count=retry_count
        )

    async def log(self, task_id: str, level: str, message: str):
        """ログイベント"""
        await self.emit(
            "log",
            level=level,
            message=message
        )

    # === v3.17: 2インスタンス掛け合いイベント ===

    async def dual_instance_started(
        self,
        task_id: str,
        producer_agent: str,
        reviewer_agent: str,
        max_rounds: int
    ):
        """掛け合い開始イベント"""
        await self.emit(
            "dual_instance_started",
            task_id=task_id,
            producer_agent=producer_agent,
            reviewer_agent=reviewer_agent,
            max_rounds=max_rounds
        )

    async def producer_started(self, task_id: str, round: int, agent: str):
        """Producer開始イベント"""
        await self.emit(
            "producer_started",
            task_id=task_id,
            round=round,
            agent=agent,
            role="Producer (Instance A)"
        )

    async def producer_completed(
        self,
        task_id: str,
        round: int,
        agent: str,
        output_preview: str = ""
    ):
        """Producer完了イベント"""
        await self.emit(
            "producer_completed",
            task_id=task_id,
            round=round,
            agent=agent,
            role="Producer (Instance A)",
            output_preview=output_preview[:200] if output_preview else ""
        )

    async def reviewer_started(self, task_id: str, round: int, agent: str):
        """Reviewer開始イベント"""
        await self.emit(
            "reviewer_started",
            task_id=task_id,
            round=round,
            agent=agent,
            role="Reviewer (Instance B)"
        )

    async def reviewer_completed(
        self,
        task_id: str,
        round: int,
        agent: str,
        output_preview: str = ""
    ):
        """Reviewer完了イベント"""
        await self.emit(
            "reviewer_completed",
            task_id=task_id,
            round=round,
            agent=agent,
            role="Reviewer (Instance B)",
            output_preview=output_preview[:200] if output_preview else ""
        )

    async def dual_instance_round(
        self,
        task_id: str,
        round: int,
        is_converged: bool,
        convergence_reason: str,
        duration_seconds: float
    ):
        """ラウンド完了イベント"""
        await self.emit(
            "dual_instance_round",
            task_id=task_id,
            round=round,
            is_converged=is_converged,
            convergence_reason=convergence_reason,
            duration_seconds=duration_seconds
        )

    async def dual_instance_converged(
        self,
        task_id: str,
        total_rounds: int,
        convergence_reason: str,
        duration_seconds: float,
        final_output_preview: str = ""
    ):
        """掛け合い収束イベント"""
        await self.emit(
            "dual_instance_converged",
            task_id=task_id,
            total_rounds=total_rounds,
            convergence_reason=convergence_reason,
            duration_seconds=duration_seconds,
            final_output_preview=final_output_preview[:200] if final_output_preview else ""
        )

    async def dual_instance_failed(
        self,
        task_id: str,
        error: str,
        rounds_completed: int,
        duration_seconds: float
    ):
        """掛け合い失敗イベント"""
        await self.emit(
            "dual_instance_failed",
            task_id=task_id,
            error=error,
            rounds_completed=rounds_completed,
            duration_seconds=duration_seconds
        )

    # === v3.21: 3インスタンスレビューイベント ===

    async def triple_instance_started(
        self,
        task_id: str,
        producer_agent: str,
        reviewer_agent: str,
        meta_reviewer_agent: str,
        max_rounds: int,
        flow: str = "default"
    ):
        """3インスタンスレビュー開始イベント"""
        await self.emit(
            "triple_instance_started",
            task_id=task_id,
            producer_agent=producer_agent,
            reviewer_agent=reviewer_agent,
            meta_reviewer_agent=meta_reviewer_agent,
            max_rounds=max_rounds,
            flow=flow
        )

    async def meta_reviewer_started(self, task_id: str, round: int, agent: str):
        """Meta-Reviewer開始イベント"""
        await self.emit(
            "meta_reviewer_started",
            task_id=task_id,
            round=round,
            agent=agent,
            role="Meta-Reviewer (Instance C)"
        )

    async def meta_reviewer_completed(
        self,
        task_id: str,
        round: int,
        agent: str,
        reviewer_evaluation: str,
        convergence_decision: str,
        output_preview: str = ""
    ):
        """Meta-Reviewer完了イベント"""
        await self.emit(
            "meta_reviewer_completed",
            task_id=task_id,
            round=round,
            agent=agent,
            role="Meta-Reviewer (Instance C)",
            reviewer_evaluation=reviewer_evaluation,
            convergence_decision=convergence_decision,
            output_preview=output_preview[:200] if output_preview else ""
        )

    async def triple_instance_round(
        self,
        task_id: str,
        round: int,
        is_converged: bool,
        convergence_reason: str,
        convergence_confidence: float,
        convergence_judgment_type: str,
        meta_review_decision: str,
        duration_seconds: float
    ):
        """3インスタンスラウンド完了イベント"""
        await self.emit(
            "triple_instance_round",
            task_id=task_id,
            round=round,
            is_converged=is_converged,
            convergence_reason=convergence_reason,
            convergence_confidence=convergence_confidence,
            convergence_judgment_type=convergence_judgment_type,
            meta_review_decision=meta_review_decision,
            duration_seconds=duration_seconds
        )

    async def triple_instance_converged(
        self,
        task_id: str,
        total_rounds: int,
        convergence_reason: str,
        duration_seconds: float,
        final_output_preview: str = ""
    ):
        """3インスタンスレビュー収束イベント"""
        await self.emit(
            "triple_instance_converged",
            task_id=task_id,
            total_rounds=total_rounds,
            convergence_reason=convergence_reason,
            duration_seconds=duration_seconds,
            final_output_preview=final_output_preview[:200] if final_output_preview else ""
        )

    async def triple_instance_failed(
        self,
        task_id: str,
        error: str,
        rounds_completed: int,
        duration_seconds: float
    ):
        """3インスタンスレビュー失敗イベント"""
        await self.emit(
            "triple_instance_failed",
            task_id=task_id,
            error=error,
            rounds_completed=rounds_completed,
            duration_seconds=duration_seconds
        )


# グローバルインスタンス（シングルトン）
_global_emitter: Optional[EventEmitter] = None


def get_emitter() -> EventEmitter:
    """グローバルEventEmitterを取得"""
    global _global_emitter
    if _global_emitter is None:
        _global_emitter = EventEmitter()
    return _global_emitter


def reset_emitter():
    """グローバルEventEmitterをリセット（テスト用）"""
    global _global_emitter
    _global_emitter = None
