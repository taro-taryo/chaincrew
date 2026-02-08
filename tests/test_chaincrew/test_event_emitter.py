"""
EventEmitter テスト

QA-014: 監視系テストコード作成
対象: scripts/chaincrew/event_emitter.py
"""

import pytest
import json
from unittest.mock import MagicMock, AsyncMock, patch
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from chaincrew.event_emitter import EventEmitter, ProgressEvent, get_emitter, reset_emitter


class TestProgressEvent:
    """ProgressEventのテスト"""

    def test_progress_event_creation(self):
        """ProgressEvent作成"""
        event = ProgressEvent(
            event="task_started",
            payload={"task_id": "123"}
        )

        assert event.event == "task_started"
        assert event.payload["task_id"] == "123"

    def test_progress_event_default_payload(self):
        """デフォルトペイロード"""
        event = ProgressEvent(event="test")
        assert event.payload == {}

    def test_to_json(self):
        """JSON変換"""
        event = ProgressEvent(
            event="task_started",
            payload={"task_id": "123", "name": "テスト"}
        )

        json_str = event.to_json()
        parsed = json.loads(json_str)

        assert parsed["event"] == "task_started"
        assert parsed["payload"]["task_id"] == "123"
        assert parsed["payload"]["name"] == "テスト"

    def test_to_json_unicode(self):
        """日本語を含むJSON変換"""
        event = ProgressEvent(
            event="test",
            payload={"message": "日本語テスト"}
        )

        json_str = event.to_json()
        assert "日本語テスト" in json_str


class TestEventEmitterBasic:
    """EventEmitter基本機能のテスト"""

    @pytest.fixture
    def emitter(self):
        return EventEmitter()

    # === リスナー登録テスト ===

    def test_on_registers_listener(self, emitter):
        """on()でリスナー登録"""
        listener = MagicMock()
        emitter.on("event_type", listener)

        assert "event_type" in emitter._listeners
        assert listener in emitter._listeners["event_type"]

    def test_on_registers_multiple_listeners(self, emitter):
        """同一イベントに複数リスナー登録"""
        listener1 = MagicMock()
        listener2 = MagicMock()

        emitter.on("event_type", listener1)
        emitter.on("event_type", listener2)

        assert len(emitter._listeners["event_type"]) == 2

    # === リスナー解除テスト ===

    def test_off_removes_specific_listener(self, emitter):
        """off()で特定リスナー削除"""
        listener1 = MagicMock()
        listener2 = MagicMock()

        emitter.on("event_type", listener1)
        emitter.on("event_type", listener2)
        emitter.off("event_type", listener1)

        assert listener1 not in emitter._listeners["event_type"]
        assert listener2 in emitter._listeners["event_type"]

    def test_off_removes_all_listeners(self, emitter):
        """off()でリスナーなし指定で全削除"""
        listener1 = MagicMock()
        listener2 = MagicMock()

        emitter.on("event_type", listener1)
        emitter.on("event_type", listener2)
        emitter.off("event_type")

        assert emitter._listeners.get("event_type") == []

    def test_off_nonexistent_event(self, emitter):
        """存在しないイベントのoff()"""
        # 例外が発生しないことを確認
        emitter.off("nonexistent")


class TestEventEmitterEmit:
    """EventEmitter.emit()のテスト"""

    @pytest.fixture
    def emitter(self):
        return EventEmitter()

    @pytest.mark.asyncio
    async def test_emit_notifies_sync_listener(self, emitter):
        """emit()で同期リスナーに通知"""
        listener = MagicMock()
        emitter.on("test_event", listener)

        await emitter.emit("test_event", key="value")

        listener.assert_called_once()
        event = listener.call_args[0][0]
        assert event.event == "test_event"
        assert event.payload["key"] == "value"

    @pytest.mark.asyncio
    async def test_emit_notifies_async_listener(self, emitter):
        """emit()で非同期リスナーに通知"""
        async_listener = AsyncMock()
        emitter.on("test_event", async_listener)

        await emitter.emit("test_event", data="test")

        async_listener.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_emit_notifies_multiple_listeners(self, emitter):
        """emit()で複数リスナーに通知"""
        listener1 = MagicMock()
        listener2 = MagicMock()

        emitter.on("test_event", listener1)
        emitter.on("test_event", listener2)

        await emitter.emit("test_event")

        listener1.assert_called_once()
        listener2.assert_called_once()

    @pytest.mark.asyncio
    async def test_emit_no_listeners(self, emitter):
        """リスナーなしでもemit()が成功"""
        # 例外が発生しないことを確認
        await emitter.emit("no_listener_event")

    @pytest.mark.asyncio
    async def test_emit_listener_error_continues(self, emitter):
        """リスナーエラーでも他リスナーに通知"""
        error_listener = MagicMock(side_effect=Exception("Error"))
        success_listener = MagicMock()

        emitter.on("test_event", error_listener)
        emitter.on("test_event", success_listener)

        await emitter.emit("test_event")

        success_listener.assert_called_once()


class TestEventEmitterBroadcast:
    """EventEmitterブロードキャストのテスト"""

    @pytest.fixture
    def emitter(self):
        return EventEmitter()

    @pytest.mark.asyncio
    async def test_broadcast_callback_called(self, emitter):
        """ブロードキャストコールバック呼び出し"""
        callback = AsyncMock()
        emitter.set_broadcast_callback(callback)

        await emitter.emit("test_event", data="test")

        callback.assert_awaited_once()
        json_str = callback.call_args[0][0]
        assert "test_event" in json_str

    @pytest.mark.asyncio
    async def test_no_broadcast_without_callback(self, emitter):
        """コールバックなしでブロードキャストスキップ"""
        # コールバック未設定でも例外なし
        await emitter.emit("test_event")

    @pytest.mark.asyncio
    async def test_broadcast_error_continues(self, emitter):
        """ブロードキャストエラーでもリスナー通知"""
        callback = AsyncMock(side_effect=Exception("Broadcast error"))
        emitter.set_broadcast_callback(callback)

        listener = MagicMock()
        emitter.on("test_event", listener)

        await emitter.emit("test_event")

        listener.assert_called_once()


class TestEventEmitterConvenienceMethods:
    """EventEmitter便利メソッドのテスト"""

    @pytest.fixture
    def emitter(self):
        return EventEmitter()

    @pytest.mark.asyncio
    async def test_task_started(self, emitter):
        """task_started()ペイロード"""
        listener = MagicMock()
        emitter.on("task_started", listener)

        await emitter.task_started(
            task_id="123",
            task="テストタスク",
            flow_name="content",
            agents=["copywriter", "editor"]
        )

        event = listener.call_args[0][0]
        assert event.payload["task_name"] == "テストタスク"
        assert event.payload["flow_name"] == "content"
        assert event.payload["agents"] == ["copywriter", "editor"]

    @pytest.mark.asyncio
    async def test_agent_started(self, emitter):
        """agent_started()ペイロード"""
        listener = MagicMock()
        emitter.on("agent_started", listener)

        await emitter.agent_started(
            task_id="123",
            agent_name="copywriter",
            index=0,
            total=3
        )

        event = listener.call_args[0][0]
        assert event.payload["agent_name"] == "copywriter"
        assert event.payload["agent_index"] == 0
        assert event.payload["agents_total"] == 3

    @pytest.mark.asyncio
    async def test_agent_completed(self, emitter):
        """agent_completed()ペイロード"""
        listener = MagicMock()
        emitter.on("agent_completed", listener)

        await emitter.agent_completed(
            task_id="123",
            agent_name="copywriter",
            duration=10.5,
            output_preview="テスト出力"
        )

        event = listener.call_args[0][0]
        assert event.payload["agent_name"] == "copywriter"
        assert event.payload["duration_seconds"] == 10.5

    @pytest.mark.asyncio
    async def test_task_completed(self, emitter):
        """task_completed()ペイロード"""
        listener = MagicMock()
        emitter.on("task_completed", listener)

        await emitter.task_completed(
            task_id="123",
            success=True,
            duration=60.0,
            output="完了出力"
        )

        event = listener.call_args[0][0]
        assert event.payload["success"] is True
        assert event.payload["duration_seconds"] == 60.0

    @pytest.mark.asyncio
    async def test_task_failed(self, emitter):
        """task_failed()ペイロード"""
        listener = MagicMock()
        emitter.on("task_failed", listener)

        await emitter.task_failed(
            task_id="123",
            error="エラーメッセージ",
            retry_count=2
        )

        event = listener.call_args[0][0]
        assert event.payload["error"] == "エラーメッセージ"
        assert event.payload["retry_count"] == 2

    @pytest.mark.asyncio
    async def test_qa_result(self, emitter):
        """qa_result()ペイロード"""
        listener = MagicMock()
        emitter.on("qa_result", listener)

        await emitter.qa_result(
            task_id="123",
            agent_name="qa-lead",
            passed=True,
            feedback="問題なし"
        )

        event = listener.call_args[0][0]
        assert event.payload["passed"] is True
        assert event.payload["feedback"] == "問題なし"


class TestEventEmitterDualInstanceMethods:
    """EventEmitter掛け合いメソッドのテスト"""

    @pytest.fixture
    def emitter(self):
        return EventEmitter()

    @pytest.mark.asyncio
    async def test_dual_instance_started(self, emitter):
        """dual_instance_started()ペイロード"""
        listener = MagicMock()
        emitter.on("dual_instance_started", listener)

        await emitter.dual_instance_started(
            task_id="123",
            producer_agent="copywriter",
            reviewer_agent="qa-lead",
            max_rounds=5
        )

        event = listener.call_args[0][0]
        assert event.payload["producer_agent"] == "copywriter"
        assert event.payload["reviewer_agent"] == "qa-lead"
        assert event.payload["max_rounds"] == 5

    @pytest.mark.asyncio
    async def test_producer_started(self, emitter):
        """producer_started()ペイロード"""
        listener = MagicMock()
        emitter.on("producer_started", listener)

        await emitter.producer_started(
            task_id="123",
            round=1,
            agent="copywriter"
        )

        event = listener.call_args[0][0]
        assert event.payload["round"] == 1
        assert event.payload["agent"] == "copywriter"
        assert "Producer" in event.payload["role"]

    @pytest.mark.asyncio
    async def test_reviewer_started(self, emitter):
        """reviewer_started()ペイロード"""
        listener = MagicMock()
        emitter.on("reviewer_started", listener)

        await emitter.reviewer_started(
            task_id="123",
            round=1,
            agent="qa-lead"
        )

        event = listener.call_args[0][0]
        assert "Reviewer" in event.payload["role"]

    @pytest.mark.asyncio
    async def test_dual_instance_converged(self, emitter):
        """dual_instance_converged()ペイロード"""
        listener = MagicMock()
        emitter.on("dual_instance_converged", listener)

        await emitter.dual_instance_converged(
            task_id="123",
            total_rounds=3,
            convergence_reason="LGTM",
            duration_seconds=120.0,
            final_output_preview="最終出力"
        )

        event = listener.call_args[0][0]
        assert event.payload["total_rounds"] == 3
        assert event.payload["convergence_reason"] == "LGTM"


class TestEventEmitterTripleInstanceMethods:
    """EventEmitter 3インスタンスメソッドのテスト"""

    @pytest.fixture
    def emitter(self):
        return EventEmitter()

    @pytest.mark.asyncio
    async def test_triple_instance_started(self, emitter):
        """triple_instance_started()ペイロード"""
        listener = MagicMock()
        emitter.on("triple_instance_started", listener)

        await emitter.triple_instance_started(
            task_id="123",
            producer_agent="copywriter",
            reviewer_agent="human-voice-checker",
            meta_reviewer_agent="editor",
            max_rounds=3,
            flow="content"
        )

        event = listener.call_args[0][0]
        assert event.payload["producer_agent"] == "copywriter"
        assert event.payload["meta_reviewer_agent"] == "editor"
        assert event.payload["flow"] == "content"

    @pytest.mark.asyncio
    async def test_meta_reviewer_started(self, emitter):
        """meta_reviewer_started()ペイロード"""
        listener = MagicMock()
        emitter.on("meta_reviewer_started", listener)

        await emitter.meta_reviewer_started(
            task_id="123",
            round=1,
            agent="editor"
        )

        event = listener.call_args[0][0]
        assert "Meta-Reviewer" in event.payload["role"]

    @pytest.mark.asyncio
    async def test_meta_reviewer_completed(self, emitter):
        """meta_reviewer_completed()ペイロード"""
        listener = MagicMock()
        emitter.on("meta_reviewer_completed", listener)

        await emitter.meta_reviewer_completed(
            task_id="123",
            round=1,
            agent="editor",
            reviewer_evaluation="適切",
            convergence_decision="収束",
            output_preview="評価結果"
        )

        event = listener.call_args[0][0]
        assert event.payload["reviewer_evaluation"] == "適切"
        assert event.payload["convergence_decision"] == "収束"


class TestEventEmitterSingleton:
    """EventEmitterシングルトンのテスト"""

    def test_get_emitter_returns_same_instance(self):
        """get_emitter()は同一インスタンス返却"""
        reset_emitter()

        emitter1 = get_emitter()
        emitter2 = get_emitter()

        assert emitter1 is emitter2

    def test_reset_emitter_creates_new_instance(self):
        """reset_emitter()で新インスタンス"""
        emitter1 = get_emitter()
        reset_emitter()
        emitter2 = get_emitter()

        assert emitter1 is not emitter2

    def test_get_emitter_type(self):
        """get_emitter()の型"""
        reset_emitter()
        emitter = get_emitter()

        assert isinstance(emitter, EventEmitter)
