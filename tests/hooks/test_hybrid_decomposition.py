#!/usr/bin/env python3
"""
ハイブリッド方式タスク分解のテスト (IMPROVE-009)

テスト対象:
1. queue_with_context() - 文脈付きキュー登録
2. get_current_state_summary() - current.md要約
3. detect_upper_goal() - 上位目標検出
"""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# テスト対象モジュールのパスを追加
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts" / "hooks"))


class TestDetectUpperGoal:
    """上位目標検出のテスト"""

    def test_detect_goal_with_tame_pattern(self):
        """「ため」パターンの検出"""
        from inject_context import detect_upper_goal

        input_text = "ユーザー体験を改善するためにUIを再設計してください"
        result = detect_upper_goal(input_text)
        assert "ため" in result

    def test_detect_goal_with_mokuteki_pattern(self):
        """「目的」パターンの検出"""
        from inject_context import detect_upper_goal

        input_text = "目的はセキュリティ強化です。認証機能を追加してください"
        result = detect_upper_goal(input_text)
        assert "目的" in result or len(result) > 0

    def test_detect_goal_fallback_to_input(self):
        """パターンなしの場合は入力の先頭を使用"""
        from inject_context import detect_upper_goal

        input_text = "単純なタスクです"
        result = detect_upper_goal(input_text)
        assert result == input_text or input_text in result

    def test_detect_goal_truncates_long_input(self):
        """長い入力は切り詰められる"""
        from inject_context import detect_upper_goal

        input_text = "あ" * 200
        result = detect_upper_goal(input_text)
        assert len(result) <= 103  # 100 + "..."


class TestGetCurrentStateSummary:
    """current.md要約のテスト"""

    def test_returns_summary_when_file_exists(self, tmp_path):
        """ファイルが存在する場合は要約を返す"""
        from inject_context import get_current_state_summary, STATUS_PATH

        # 一時的にSTATUS_PATHを上書き
        with patch('inject_context.STATUS_PATH', tmp_path):
            current_md = tmp_path / "current.md"
            current_md.write_text("# 現在の状態\n\n進行中タスク: テスト実装")

            result = get_current_state_summary()
            assert "進行中タスク" in result or "現在の状態" in result

    def test_returns_no_file_message_when_missing(self, tmp_path):
        """ファイルがない場合はメッセージを返す"""
        from inject_context import get_current_state_summary

        with patch('inject_context.STATUS_PATH', tmp_path):
            result = get_current_state_summary()
            assert "なし" in result or "ファイル" in result


class TestQueueWithContext:
    """文脈付きキュー登録のテスト"""

    def test_creates_context_file(self, tmp_path):
        """文脈ファイルが作成される"""
        from inject_context import queue_with_context

        with patch('inject_context.TASK_CONTEXTS_DIR', tmp_path / "contexts"), \
             patch('inject_context.QUEUE_DIR', tmp_path / "queue"), \
             patch('inject_context.STATUS_PATH', tmp_path):

            task_analysis = {
                "type": "new_task",
                "confidence": 0.8,
            }

            task_id, context_path = queue_with_context(
                user_input="テストタスクを実装してください",
                task_analysis=task_analysis,
                granularity=4,
                priority="P1"
            )

            assert task_id is not None
            assert task_id.startswith("TASK-")
            assert context_path is not None
            assert Path(context_path).exists()

    def test_context_file_has_correct_structure(self, tmp_path):
        """文脈ファイルの構造が正しい"""
        from inject_context import queue_with_context

        with patch('inject_context.TASK_CONTEXTS_DIR', tmp_path / "contexts"), \
             patch('inject_context.QUEUE_DIR', tmp_path / "queue"), \
             patch('inject_context.STATUS_PATH', tmp_path):

            task_analysis = {
                "type": "new_task",
                "confidence": 0.8,
            }

            task_id, context_path = queue_with_context(
                user_input="認証システムを実装してください",
                task_analysis=task_analysis,
                granularity=5,
                priority="P1"
            )

            # 文脈ファイルを読み込んで検証
            context_data = json.loads(Path(context_path).read_text())

            assert context_data["id"] == task_id
            assert context_data["user_input"] == "認証システムを実装してください"
            assert context_data["analysis"]["type"] == "new_task"
            assert context_data["analysis"]["granularity"] == 5
            assert context_data["decomposition_status"] == "pending"
            assert "context" in context_data
            assert "why" in context_data["context"]
            assert "current_state" in context_data["context"]
            assert "registered_at" in context_data["context"]

    def test_queue_file_is_updated(self, tmp_path):
        """キューファイルが更新される"""
        from inject_context import queue_with_context

        queue_dir = tmp_path / "queue"
        queue_dir.mkdir(parents=True)

        # 既存のキューファイルを作成
        p1_file = queue_dir / "p1.md"
        p1_file.write_text("""# P1 - タスク

## アクティブタスク

（現在P1タスクなし）

---

## 完了済み

（なし）
""")

        with patch('inject_context.TASK_CONTEXTS_DIR', tmp_path / "contexts"), \
             patch('inject_context.QUEUE_DIR', queue_dir), \
             patch('inject_context.STATUS_PATH', tmp_path):

            task_analysis = {"type": "new_task", "confidence": 0.8}

            task_id, _ = queue_with_context(
                user_input="APIを設計してください",
                task_analysis=task_analysis,
                granularity=4,
                priority="P1"
            )

            # キューファイルの内容を確認
            queue_content = p1_file.read_text()

            assert task_id in queue_content
            assert "pending" in queue_content
            assert "APIを設計" in queue_content

    def test_returns_none_on_error(self, tmp_path):
        """エラー時はNoneを返す"""
        from inject_context import queue_with_context

        # 書き込み不可能なパスを指定
        with patch('inject_context.TASK_CONTEXTS_DIR', Path("/nonexistent/path")), \
             patch('inject_context.QUEUE_DIR', Path("/nonexistent/path")):

            task_id, context_path = queue_with_context(
                user_input="テスト",
                task_analysis={"type": "new_task"},
                granularity=4
            )

            assert task_id is None
            assert context_path is None


class TestHybridDecompositionIntegration:
    """統合テスト"""

    def test_full_flow_input_to_queue(self, tmp_path):
        """入力からキュー登録までのフルフロー"""
        from inject_context import (
            queue_with_context,
            detect_upper_goal,
            get_current_state_summary
        )

        # セットアップ
        contexts_dir = tmp_path / "contexts"
        queue_dir = tmp_path / "queue"
        contexts_dir.mkdir(parents=True)
        queue_dir.mkdir(parents=True)

        # current.mdを作成
        current_md = tmp_path / "current.md"
        current_md.write_text("進行中: ユーザー認証の実装")

        # P1キューファイルを作成
        p1_file = queue_dir / "p1.md"
        p1_file.write_text("""# P1 - タスク

## アクティブタスク

（現在P1タスクなし）

---
""")

        with patch('inject_context.TASK_CONTEXTS_DIR', contexts_dir), \
             patch('inject_context.QUEUE_DIR', queue_dir), \
             patch('inject_context.STATUS_PATH', tmp_path):

            # ユーザー入力
            user_input = "セキュリティを強化するために二要素認証を実装してください"
            task_analysis = {
                "type": "new_task",
                "confidence": 0.85
            }
            granularity = 4

            # 上位目標検出
            why = detect_upper_goal(user_input)
            assert "セキュリティ" in why or "ため" in why

            # 現在状態取得
            state = get_current_state_summary()
            assert "認証" in state

            # キュー登録
            task_id, context_path = queue_with_context(
                user_input=user_input,
                task_analysis=task_analysis,
                granularity=granularity,
                priority="P1"
            )

            # 検証
            assert task_id is not None

            # 文脈ファイルの検証
            context_data = json.loads(Path(context_path).read_text())
            assert context_data["decomposition_status"] == "pending"
            assert context_data["context"]["why"] is not None

            # キューファイルの検証
            queue_content = p1_file.read_text()
            assert task_id in queue_content
            assert "pending" in queue_content


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
