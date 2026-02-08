#!/usr/bin/env python3
"""
BUG-002 + BUG-035: pending_assign機能のテスト

テスト対象:
1. create_pending_assign() - pending_assign.json作成
2. check_pending_assign() - 状態確認
3. mark_assign_executed() - /assign実行マーク
4. clear_pending_assign() - クリア（ファイル + セッションログ）
5. verify_pending_assign_integrity() - 整合性検証（BUG-035修正含む）
"""

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

# テスト対象モジュールのパスを追加
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts" / "hooks"))


class TestCreatePendingAssign:
    """pending_assign作成のテスト"""

    def test_creates_file(self, tmp_path):
        """ファイルが作成される"""
        from inject_context import create_pending_assign

        state_dir = tmp_path / "state"

        with patch('inject_context.STATE_DIR', state_dir), \
             patch('inject_context.PENDING_ASSIGN_FILE', state_dir / "pending_assign.json"):

            result = create_pending_assign(
                task_id="TASK-001",
                user_input="テストタスク",
                granularity=4,
                confidence=0.85,
                context_file="/path/to/context.json"
            )

            assert result is True
            assert (state_dir / "pending_assign.json").exists()

    def test_file_has_correct_structure(self, tmp_path):
        """ファイル構造が正しい"""
        from inject_context import create_pending_assign

        state_dir = tmp_path / "state"
        pending_file = state_dir / "pending_assign.json"

        with patch('inject_context.STATE_DIR', state_dir), \
             patch('inject_context.PENDING_ASSIGN_FILE', pending_file):

            create_pending_assign(
                task_id="TASK-002",
                user_input="認証システム実装",
                granularity=5,
                confidence=0.9,
                context_file="/path/to/ctx.json"
            )

            data = json.loads(pending_file.read_text())

            assert data["id"] == "TASK-002"
            assert data["granularity"] == 5
            assert data["confidence"] == 0.9
            assert data["requires_assign"] is True
            assert data["assign_executed"] is False
            assert "expires_at" in data


class TestCheckPendingAssign:
    """pending_assign確認のテスト"""

    def test_returns_none_when_no_file(self, tmp_path):
        """ファイルがない場合はNoneを返す"""
        from inject_context import check_pending_assign

        state_dir = tmp_path / "state"
        pending_file = state_dir / "pending_assign.json"

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file):
            result = check_pending_assign()
            assert result is None

    def test_returns_data_when_file_exists(self, tmp_path):
        """ファイルがある場合はデータを返す"""
        from inject_context import check_pending_assign

        state_dir = tmp_path / "state"
        state_dir.mkdir(parents=True)
        pending_file = state_dir / "pending_assign.json"

        # 有効期限が未来のファイルを作成
        expires = (datetime.now() + timedelta(hours=1)).isoformat()
        data = {
            "id": "TASK-003",
            "granularity": 4,
            "assign_executed": False,
            "expires_at": expires
        }
        pending_file.write_text(json.dumps(data))

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file):
            result = check_pending_assign()
            assert result is not None
            assert result["id"] == "TASK-003"

    def test_removes_expired_file(self, tmp_path):
        """期限切れファイルは削除される"""
        from inject_context import check_pending_assign

        state_dir = tmp_path / "state"
        state_dir.mkdir(parents=True)
        pending_file = state_dir / "pending_assign.json"

        # セッションログファイル（BUG-035: 期限切れ時にもクリア）
        session_dir = tmp_path / "session"
        session_dir.mkdir(parents=True)
        session_log = session_dir / "current_session.json"
        session_log.write_text(json.dumps({
            "pending_assign": {"id": "TASK-004", "assign_executed": False}
        }))

        # 有効期限が過去のファイルを作成
        expires = (datetime.now() - timedelta(hours=1)).isoformat()
        data = {
            "id": "TASK-004",
            "granularity": 4,
            "assign_executed": False,
            "expires_at": expires
        }
        pending_file.write_text(json.dumps(data))

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file), \
             patch('inject_context.SESSION_LOG_FILE', session_log):
            result = check_pending_assign()
            assert result is None
            assert not pending_file.exists()
            # BUG-035: セッションログからもクリアされている
            session_data = json.loads(session_log.read_text())
            assert "pending_assign" not in session_data


class TestMarkAssignExecuted:
    """assign実行マークのテスト"""

    def test_marks_as_executed(self, tmp_path):
        """/assign実行済みとしてマークされる"""
        from inject_context import mark_assign_executed, check_pending_assign

        state_dir = tmp_path / "state"
        state_dir.mkdir(parents=True)
        pending_file = state_dir / "pending_assign.json"

        # セッションログファイル（BUG-035: 同期テスト）
        session_dir = tmp_path / "session"
        session_dir.mkdir(parents=True)
        session_log = session_dir / "current_session.json"
        session_log.write_text(json.dumps({
            "pending_assign": {
                "id": "TASK-005",
                "assign_executed": False
            }
        }))

        # ファイルを作成
        expires = (datetime.now() + timedelta(hours=1)).isoformat()
        data = {
            "id": "TASK-005",
            "granularity": 4,
            "assign_executed": False,
            "expires_at": expires
        }
        pending_file.write_text(json.dumps(data))

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file), \
             patch('inject_context.SESSION_LOG_FILE', session_log):
            result = mark_assign_executed()
            assert result is True

            # ファイルの確認
            updated = json.loads(pending_file.read_text())
            assert updated["assign_executed"] is True
            assert "assign_executed_at" in updated

            # BUG-035: セッションログも同期されている
            session_data = json.loads(session_log.read_text())
            assert session_data["pending_assign"]["assign_executed"] is True

    def test_returns_false_when_no_pending(self, tmp_path):
        """pending_assignがない場合はFalse"""
        from inject_context import mark_assign_executed

        pending_file = tmp_path / "nonexistent.json"

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file):
            result = mark_assign_executed()
            assert result is False


class TestClearPendingAssign:
    """pending_assignクリアのテスト"""

    def test_removes_file_and_session_log(self, tmp_path):
        """ファイルとセッションログの両方が削除される"""
        from inject_context import clear_pending_assign

        state_dir = tmp_path / "state"
        state_dir.mkdir(parents=True)
        pending_file = state_dir / "pending_assign.json"
        pending_file.write_text("{}")

        # セッションログ
        session_dir = tmp_path / "session"
        session_dir.mkdir(parents=True)
        session_log = session_dir / "current_session.json"
        session_log.write_text(json.dumps({
            "pending_assign": {"id": "TASK-006", "assign_executed": True}
        }))

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file), \
             patch('inject_context.SESSION_LOG_FILE', session_log):
            result = clear_pending_assign()
            assert result is True
            assert not pending_file.exists()
            # セッションログからもクリア
            session_data = json.loads(session_log.read_text())
            assert "pending_assign" not in session_data

    def test_succeeds_when_no_file(self, tmp_path):
        """ファイルがなくても成功"""
        from inject_context import clear_pending_assign

        pending_file = tmp_path / "nonexistent.json"
        session_log = tmp_path / "nonexistent_session.json"

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file), \
             patch('inject_context.SESSION_LOG_FILE', session_log):
            result = clear_pending_assign()
            assert result is True


class TestVerifyPendingAssignIntegrity:
    """BUG-035: 整合性検証のテスト"""

    def test_no_restore_when_assign_executed(self, tmp_path):
        """assign_executed=trueの場合は復元せず、セッションログをクリアする"""
        from inject_context import verify_pending_assign_integrity

        state_dir = tmp_path / "state"
        state_dir.mkdir(parents=True)
        pending_file = state_dir / "pending_assign.json"
        # pending_assign.json は存在しない（削除済み）

        session_dir = tmp_path / "session"
        session_dir.mkdir(parents=True)
        session_log = session_dir / "current_session.json"
        session_log.write_text(json.dumps({
            "pending_assign": {
                "id": "TASK-007",
                "assign_executed": True,
                "assign_executed_at": datetime.now().isoformat()
            }
        }))

        output = []
        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file), \
             patch('inject_context.SESSION_LOG_FILE', session_log):
            result = verify_pending_assign_integrity(output)

            # 復元されない
            assert result is False
            assert not pending_file.exists()
            # INTEGRITY-VIOLATION メッセージなし
            assert not any("INTEGRITY-VIOLATION" in line for line in output)
            # セッションログからクリアされている
            session_data = json.loads(session_log.read_text())
            assert "pending_assign" not in session_data

    def test_restores_when_assign_not_executed(self, tmp_path):
        """assign_executed=falseの場合は復元する（従来動作）"""
        from inject_context import verify_pending_assign_integrity

        state_dir = tmp_path / "state"
        state_dir.mkdir(parents=True)
        pending_file = state_dir / "pending_assign.json"
        # pending_assign.json は存在しない（不正削除）

        session_dir = tmp_path / "session"
        session_dir.mkdir(parents=True)
        session_log = session_dir / "current_session.json"
        session_log.write_text(json.dumps({
            "pending_assign": {
                "id": "TASK-008",
                "assign_executed": False,
                "granularity": 4
            }
        }))

        output = []
        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file), \
             patch('inject_context.SESSION_LOG_FILE', session_log):
            result = verify_pending_assign_integrity(output)

            # 復元される
            assert result is True
            assert pending_file.exists()
            restored = json.loads(pending_file.read_text())
            assert restored["id"] == "TASK-008"
            # INTEGRITY-VIOLATION メッセージあり
            assert any("INTEGRITY-VIOLATION" in line for line in output)

    def test_no_action_when_no_session_log(self, tmp_path):
        """セッションログにpending_assignがない場合は何もしない"""
        from inject_context import verify_pending_assign_integrity

        pending_file = tmp_path / "nonexistent.json"
        session_dir = tmp_path / "session"
        session_dir.mkdir(parents=True)
        session_log = session_dir / "current_session.json"
        session_log.write_text(json.dumps({}))

        output = []
        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file), \
             patch('inject_context.SESSION_LOG_FILE', session_log):
            result = verify_pending_assign_integrity(output)
            assert result is False
            assert len(output) == 0


class TestPendingAssignIntegration:
    """統合テスト"""

    def test_full_lifecycle(self, tmp_path):
        """作成→確認→マーク→クリアのフルサイクル"""
        from inject_context import (
            create_pending_assign,
            check_pending_assign,
            mark_assign_executed,
            clear_pending_assign
        )

        state_dir = tmp_path / "state"
        pending_file = state_dir / "pending_assign.json"
        session_dir = tmp_path / "session"
        session_dir.mkdir(parents=True)
        session_log = session_dir / "current_session.json"
        session_log.write_text(json.dumps({}))

        with patch('inject_context.STATE_DIR', state_dir), \
             patch('inject_context.PENDING_ASSIGN_FILE', pending_file), \
             patch('inject_context.SESSION_LOG_FILE', session_log):

            # 1. 作成
            create_pending_assign(
                task_id="TASK-LIFECYCLE",
                user_input="ライフサイクルテスト",
                granularity=4,
                confidence=0.8,
                context_file="/path/to/ctx.json"
            )

            # 2. 確認（未実行）
            pending = check_pending_assign()
            assert pending is not None
            assert pending["assign_executed"] is False

            # 3. /assign実行マーク
            mark_assign_executed()

            # 4. 確認（実行済み）
            pending = check_pending_assign()
            assert pending is not None
            assert pending["assign_executed"] is True

            # 5. クリア
            clear_pending_assign()

            # 6. 確認（なし）
            pending = check_pending_assign()
            assert pending is None

    def test_no_restore_after_assign_and_delete(self, tmp_path):
        """BUG-035: /assign実行後にファイル削除しても復元されない"""
        from inject_context import (
            create_pending_assign,
            check_pending_assign,
            mark_assign_executed,
            save_pending_assign_to_session_log,
            verify_pending_assign_integrity
        )

        state_dir = tmp_path / "state"
        pending_file = state_dir / "pending_assign.json"
        session_dir = tmp_path / "session"
        session_dir.mkdir(parents=True)
        session_log = session_dir / "current_session.json"
        session_log.write_text(json.dumps({}))

        with patch('inject_context.STATE_DIR', state_dir), \
             patch('inject_context.PENDING_ASSIGN_FILE', pending_file), \
             patch('inject_context.SESSION_LOG_FILE', session_log):

            # 1. 作成 + セッションログ保存
            create_pending_assign(
                task_id="TASK-BUG035",
                user_input="バグ再現テスト",
                granularity=4,
                confidence=0.8,
                context_file="/path/to/ctx.json"
            )
            pending = check_pending_assign()
            save_pending_assign_to_session_log(pending)

            # 2. /assign実行
            mark_assign_executed()

            # 3. ファイルを手動削除（ユーザー操作を模倣）
            pending_file.unlink()
            assert not pending_file.exists()

            # 4. 整合性チェック → 復元されない（BUG-035修正）
            output = []
            result = verify_pending_assign_integrity(output)
            assert result is False  # 復元しない
            assert not pending_file.exists()  # ファイルは復活しない
            assert not any("INTEGRITY-VIOLATION" in line for line in output)


class TestBug037QueueCompletionCheck:
    """BUG-037: キューでCOMPLETE済みタスクの復元防止テスト"""

    def test_no_restore_when_task_completed_in_queue(self, tmp_path):
        """キューでCOMPLETEのタスクは復元しない"""
        from inject_context import verify_pending_assign_integrity

        state_dir = tmp_path / "state"
        state_dir.mkdir(parents=True)
        pending_file = state_dir / "pending_assign.json"
        # pending_assign.json は存在しない（削除済み）

        # キューディレクトリにCOMPLETEタスクを作成
        queue_dir = tmp_path / "queue"
        queue_dir.mkdir(parents=True)
        p0_file = queue_dir / "p0.md"
        p0_file.write_text("""# P0 - 緊急タスク

## アクティブタスク

### BUG-037-TEST: テストタスク
- **登録日**: 2026-02-07
- **状態**: 🟢 COMPLETE
- **重大度**: HIGH
- **完了日**: 2026-02-07
""")

        # セッションログにpending_assign (assign_executed=false)
        session_dir = tmp_path / "session"
        session_dir.mkdir(parents=True)
        session_log = session_dir / "current_session.json"
        session_log.write_text(json.dumps({
            "pending_assign": {
                "id": "BUG-037-TEST",
                "assign_executed": False,
                "granularity": 4
            }
        }))

        output = []
        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file), \
             patch('inject_context.SESSION_LOG_FILE', session_log), \
             patch('inject_context.QUEUE_DIR', queue_dir):
            result = verify_pending_assign_integrity(output)

            # 復元されない（BUG-037修正）
            assert result is False
            assert not pending_file.exists()
            # セッションログからクリアされている
            session_data = json.loads(session_log.read_text())
            assert "pending_assign" not in session_data
            # INTEGRITY-VIOLATION メッセージなし
            assert not any("INTEGRITY-VIOLATION" in line for line in output)

    def test_restore_when_task_not_completed_in_queue(self, tmp_path):
        """キューで未完了のタスクは従来通り復元する"""
        from inject_context import verify_pending_assign_integrity

        state_dir = tmp_path / "state"
        state_dir.mkdir(parents=True)
        pending_file = state_dir / "pending_assign.json"

        # キューディレクトリにOPENタスクを作成
        queue_dir = tmp_path / "queue"
        queue_dir.mkdir(parents=True)
        p1_file = queue_dir / "p1.md"
        p1_file.write_text("""# P1 - 高優先度タスク

## アクティブタスク（OPEN）

### TASK-OPEN-001: 未完了タスク
- **登録日**: 2026-02-07
- **状態**: OPEN
- **重大度**: MEDIUM
""")

        # セッションログにpending_assign (assign_executed=false)
        session_dir = tmp_path / "session"
        session_dir.mkdir(parents=True)
        session_log = session_dir / "current_session.json"
        session_log.write_text(json.dumps({
            "pending_assign": {
                "id": "TASK-OPEN-001",
                "assign_executed": False,
                "granularity": 4
            }
        }))

        output = []
        with patch('inject_context.PENDING_ASSIGN_FILE', pending_file), \
             patch('inject_context.SESSION_LOG_FILE', session_log), \
             patch('inject_context.QUEUE_DIR', queue_dir):
            result = verify_pending_assign_integrity(output)

            # 従来通り復元される
            assert result is True
            assert pending_file.exists()
            restored = json.loads(pending_file.read_text())
            assert restored["id"] == "TASK-OPEN-001"
            # INTEGRITY-VIOLATION メッセージあり
            assert any("INTEGRITY-VIOLATION" in line for line in output)

    def test_is_task_completed_with_complete_marker(self, tmp_path):
        """COMPLETE マーカーを正しく検出する"""
        from inject_context import _is_task_completed_in_queue

        queue_dir = tmp_path / "queue"
        queue_dir.mkdir(parents=True)
        p0_file = queue_dir / "p0.md"
        p0_file.write_text("""# P0 - 緊急タスク

### BUG-999: COMPLETEテスト
- **状態**: 🟢 COMPLETE
- **完了日**: 2026-02-07
""")

        with patch('inject_context.QUEUE_DIR', queue_dir):
            result = _is_task_completed_in_queue("BUG-999")
            assert result is True

    def test_is_task_completed_with_done_marker(self, tmp_path):
        """DONE マーカーを正しく検出する"""
        from inject_context import _is_task_completed_in_queue

        queue_dir = tmp_path / "queue"
        queue_dir.mkdir(parents=True)
        p2_file = queue_dir / "p2.md"
        p2_file.write_text("""# P2 - 通常タスク

### IMPROVE-888: DONEテスト
- **状態**: DONE
- **完了日**: 2026-02-07
""")

        with patch('inject_context.QUEUE_DIR', queue_dir):
            result = _is_task_completed_in_queue("IMPROVE-888")
            assert result is True

    def test_is_task_completed_with_resolved_marker(self, tmp_path):
        """RESOLVED マーカーを正しく検出する"""
        from inject_context import _is_task_completed_in_queue

        queue_dir = tmp_path / "queue"
        queue_dir.mkdir(parents=True)
        p1_file = queue_dir / "p1.md"
        p1_file.write_text("""# P1 - 高優先度タスク

### TASK-777: RESOLVEDテスト
- **状態**: RESOLVED
- **完了日**: 2026-02-07
""")

        with patch('inject_context.QUEUE_DIR', queue_dir):
            result = _is_task_completed_in_queue("TASK-777")
            assert result is True

    def test_is_task_completed_returns_false_for_open_task(self, tmp_path):
        """OPEN状態のタスクはFalseを返す"""
        from inject_context import _is_task_completed_in_queue

        queue_dir = tmp_path / "queue"
        queue_dir.mkdir(parents=True)
        p0_file = queue_dir / "p0.md"
        p0_file.write_text("""# P0 - 緊急タスク

### BUG-666: OPENテスト
- **状態**: OPEN
- **重大度**: HIGH
""")

        with patch('inject_context.QUEUE_DIR', queue_dir):
            result = _is_task_completed_in_queue("BUG-666")
            assert result is False

    def test_is_task_completed_with_no_queue_files(self, tmp_path):
        """キューファイルが存在しない場合はFalseを返す"""
        from inject_context import _is_task_completed_in_queue

        queue_dir = tmp_path / "nonexistent_queue"

        with patch('inject_context.QUEUE_DIR', queue_dir):
            result = _is_task_completed_in_queue("TASK-NOQUEUE")
            assert result is False

    def test_is_task_completed_task_not_in_queue(self, tmp_path):
        """タスクがキューに存在しない場合はFalseを返す"""
        from inject_context import _is_task_completed_in_queue

        queue_dir = tmp_path / "queue"
        queue_dir.mkdir(parents=True)
        p0_file = queue_dir / "p0.md"
        p0_file.write_text("""# P0 - 緊急タスク

### BUG-555: 別のタスク
- **状態**: 🟢 COMPLETE
""")

        with patch('inject_context.QUEUE_DIR', queue_dir):
            result = _is_task_completed_in_queue("BUG-NOTFOUND")
            assert result is False

    def test_is_task_completed_searches_all_priorities(self, tmp_path):
        """p0, p1, p2 全てを検索する"""
        from inject_context import _is_task_completed_in_queue

        queue_dir = tmp_path / "queue"
        queue_dir.mkdir(parents=True)

        # p0にはない
        p0_file = queue_dir / "p0.md"
        p0_file.write_text("# P0\n\n### BUG-001: 別タスク\n")

        # p1にもない
        p1_file = queue_dir / "p1.md"
        p1_file.write_text("# P1\n\n### BUG-002: 別タスク\n")

        # p2にCOMPLETEで存在
        p2_file = queue_dir / "p2.md"
        p2_file.write_text("""# P2 - 通常タスク

### TASK-P2-TEST: p2のタスク
- **状態**: 🟢 COMPLETE
""")

        with patch('inject_context.QUEUE_DIR', queue_dir):
            result = _is_task_completed_in_queue("TASK-P2-TEST")
            assert result is True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
