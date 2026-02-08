#!/usr/bin/env python3
"""
checkpoint.py ユニットテスト

CRITICAL-005: セッション状態保存の欠如 - 500エラー時リカバリー不能
CheckpointManager のユニットテストと統合テスト

テスト対象:
- save_checkpoint() - 正常保存、エラーケース
- load_latest_checkpoint() - 正常読み込み、ファイルなし
- mark_clean_exit() - 正常終了マーク
- detect_crash() - クラッシュ検出（running状態）、clean状態
- cleanup_old_checkpoints() - 古いファイル削除
- get_recovery_summary() - リカバリーサマリー生成
"""

import json
import os
import pytest
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch, MagicMock

# フックディレクトリをパスに追加
HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from checkpoint import (
    CheckpointManager,
    get_checkpoint_manager,
    _atomic_write,
    _log_debug,
    CHECKPOINT_DIR,
    CHECKPOINT_RETENTION_HOURS,
    CHECKPOINT_MAX_FILES,
)


# =============================================================================
# _atomic_write関数のテスト
# =============================================================================

class TestAtomicWrite:
    """_atomic_write関数のユニットテスト"""

    def test_atomic_write_success(self, temp_dir):
        """正常にファイルを書き込めること"""
        file_path = temp_dir / "test.json"
        data = {"key": "value", "number": 42}

        result = _atomic_write(data, file_path)

        assert result is True
        assert file_path.exists()
        written_data = json.loads(file_path.read_text(encoding='utf-8'))
        assert written_data == data

    def test_atomic_write_creates_valid_json(self, temp_dir):
        """有効なJSON形式で書き込まれること"""
        file_path = temp_dir / "test.json"
        data = {"日本語": "テスト", "nested": {"a": 1}}

        _atomic_write(data, file_path)

        content = file_path.read_text(encoding='utf-8')
        # インデント付きで書き込まれていること
        assert "\n" in content
        # 日本語がエスケープされていないこと
        assert "日本語" in content

    def test_atomic_write_overwrites_existing(self, temp_dir):
        """既存ファイルを上書きできること"""
        file_path = temp_dir / "test.json"
        file_path.write_text('{"old": "data"}')

        new_data = {"new": "data"}
        result = _atomic_write(new_data, file_path)

        assert result is True
        written_data = json.loads(file_path.read_text())
        assert written_data == new_data

    def test_atomic_write_no_temp_file_on_success(self, temp_dir):
        """成功時に.tmpファイルが残らないこと"""
        file_path = temp_dir / "test.json"
        _atomic_write({"key": "value"}, file_path)

        temp_file = file_path.with_suffix('.tmp')
        assert not temp_file.exists()

    def test_atomic_write_handles_permission_error(self, temp_dir):
        """書き込み権限がない場合Falseを返すこと"""
        # 読み取り専用ディレクトリをシミュレート
        readonly_dir = temp_dir / "readonly"
        readonly_dir.mkdir()
        file_path = readonly_dir / "test.json"

        # 書き込みエラーをモック
        with patch.object(Path, 'write_text', side_effect=PermissionError("No write permission")):
            result = _atomic_write({"key": "value"}, file_path)
            assert result is False


# =============================================================================
# CheckpointManager.save_checkpoint()のテスト
# =============================================================================

class TestSaveCheckpoint:
    """save_checkpoint()メソッドのテスト"""

    def test_save_checkpoint_returns_id(self, temp_dir):
        """正常保存時にチェックポイントIDを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-001")
            checkpoint_id = mgr.save_checkpoint(
                state={
                    "current_task": "task-123",
                    "modified_files": ["file1.py"],
                    "pending_operations": [],
                    "context_snapshot": {}
                },
                hook_source="post_edit",
                tool_name="Edit",
                file_path="/project/file1.py"
            )

            assert checkpoint_id is not None
            assert checkpoint_id.startswith("cp-")

    def test_save_checkpoint_creates_file(self, temp_dir):
        """チェックポイントファイルが作成されること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-002")
            mgr.save_checkpoint(
                state={"current_task": None, "modified_files": []},
                hook_source="test"
            )

            # セッション固有のファイルが作成されている
            checkpoint_files = list(temp_dir.glob("session_*.json"))
            assert len(checkpoint_files) == 1

    def test_save_checkpoint_content_structure(self, temp_dir):
        """保存されたチェックポイントの構造が正しいこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-003")
            checkpoint_id = mgr.save_checkpoint(
                state={
                    "current_task": "task-456",
                    "modified_files": ["a.py", "b.py"],
                    "pending_operations": [{"op": "test"}],
                    "context_snapshot": {"tool_name": "Edit"}
                },
                hook_source="post_edit",
                tool_name="Edit",
                file_path="/project/a.py"
            )

            checkpoint_file = mgr._get_session_checkpoint_file()
            data = json.loads(checkpoint_file.read_text(encoding='utf-8'))

            # 構造確認
            assert data["id"] == checkpoint_id
            assert data["version"] == "1.0"
            assert "timestamp" in data
            assert data["session_id"] == "test-session-003"
            assert data["state"]["current_task"] == "task-456"
            assert data["state"]["modified_files"] == ["a.py", "b.py"]
            assert data["metadata"]["hook_source"] == "post_edit"
            assert data["metadata"]["tool_name"] == "Edit"
            assert data["exit_status"] == "running"

    def test_save_checkpoint_overwrites_previous(self, temp_dir):
        """同じセッションでは前のチェックポイントを上書きすること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-004")

            # 1回目
            id1 = mgr.save_checkpoint(
                state={"current_task": "task-1", "modified_files": ["first.py"]},
                hook_source="test"
            )

            # 2回目
            id2 = mgr.save_checkpoint(
                state={"current_task": "task-2", "modified_files": ["second.py"]},
                hook_source="test"
            )

            # ファイルは1つだけ
            checkpoint_files = list(temp_dir.glob("session_*.json"))
            assert len(checkpoint_files) == 1

            # 最新のデータが保存されている
            data = json.loads(checkpoint_files[0].read_text(encoding='utf-8'))
            assert data["state"]["current_task"] == "task-2"
            assert data["id"] == id2

    def test_save_checkpoint_returns_none_on_error(self, temp_dir):
        """エラー時にNoneを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir), \
             patch('checkpoint._atomic_write', return_value=False):
            mgr = CheckpointManager(session_id="test-session-005")
            result = mgr.save_checkpoint(state={})
            assert result is None

    def test_save_checkpoint_with_minimal_state(self, temp_dir):
        """最小限の状態でも保存できること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-006")
            checkpoint_id = mgr.save_checkpoint(state={})

            assert checkpoint_id is not None


# =============================================================================
# CheckpointManager.load_latest_checkpoint()のテスト
# =============================================================================

class TestLoadLatestCheckpoint:
    """load_latest_checkpoint()メソッドのテスト"""

    def test_load_checkpoint_success(self, temp_dir):
        """正常にチェックポイントを読み込めること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-007")

            # 保存
            mgr.save_checkpoint(
                state={
                    "current_task": "task-789",
                    "modified_files": ["test.py"]
                }
            )

            # 読み込み
            data = mgr.load_latest_checkpoint()

            assert data is not None
            assert data["state"]["current_task"] == "task-789"
            assert data["state"]["modified_files"] == ["test.py"]

    def test_load_checkpoint_no_file(self, temp_dir):
        """ファイルがない場合Noneを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-008")
            data = mgr.load_latest_checkpoint()
            assert data is None

    def test_load_checkpoint_invalid_json(self, temp_dir):
        """無効なJSONファイルの場合Noneを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-009")
            checkpoint_file = mgr._get_session_checkpoint_file()
            checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
            checkpoint_file.write_text("not valid json {{{")

            data = mgr.load_latest_checkpoint()
            assert data is None


# =============================================================================
# CheckpointManager.mark_clean_exit()のテスト
# =============================================================================

class TestMarkCleanExit:
    """mark_clean_exit()メソッドのテスト"""

    def test_mark_clean_exit_with_existing_checkpoint(self, temp_dir):
        """既存チェックポイントにclean exitを記録できること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-010")

            # 保存（exit_status="running"）
            mgr.save_checkpoint(state={"current_task": "task-abc"})

            # Clean exit
            result = mgr.mark_clean_exit()

            assert result is True

            # 読み込んで確認
            data = mgr.load_latest_checkpoint()
            assert data["exit_status"] == "clean"
            assert "clean_exit_time" in data

    def test_mark_clean_exit_without_checkpoint(self, temp_dir):
        """チェックポイントがない場合もclean exit記録ができること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-011")

            result = mgr.mark_clean_exit()
            assert result is True

            # 読み込んで確認
            data = mgr.load_latest_checkpoint()
            assert data is not None
            assert data["exit_status"] == "clean"
            assert data["state"] is None

    def test_mark_clean_exit_returns_false_on_error(self, temp_dir):
        """エラー時にFalseを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-012")
            mgr.save_checkpoint(state={})

            # atomic_writeをモックしてエラーを発生させる
            with patch('checkpoint._atomic_write', return_value=False):
                result = mgr.mark_clean_exit()
                assert result is False


# =============================================================================
# CheckpointManager.detect_crash()のテスト
# =============================================================================

class TestDetectCrash:
    """detect_crash()メソッドのテスト"""

    def test_detect_crash_running_status(self, temp_dir):
        """exit_status="running"の場合Trueを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-013")

            # 保存（exit_status="running"がデフォルト）
            mgr.save_checkpoint(state={"current_task": "task-xyz"})

            result = mgr.detect_crash()
            assert result is True

    def test_detect_crash_clean_status(self, temp_dir):
        """exit_status="clean"の場合Falseを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-014")

            # 保存してclean exit
            mgr.save_checkpoint(state={})
            mgr.mark_clean_exit()

            result = mgr.detect_crash()
            assert result is False

    def test_detect_crash_no_checkpoint(self, temp_dir):
        """チェックポイントがない場合Falseを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-015")
            result = mgr.detect_crash()
            assert result is False

    def test_detect_crash_invalid_file(self, temp_dir):
        """無効なファイルの場合Falseを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-016")
            checkpoint_file = mgr._get_session_checkpoint_file()
            checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
            checkpoint_file.write_text("invalid json")

            result = mgr.detect_crash()
            assert result is False


# =============================================================================
# CheckpointManager.cleanup_old_checkpoints()のテスト
# =============================================================================

class TestCleanupOldCheckpoints:
    """cleanup_old_checkpoints()メソッドのテスト"""

    def test_cleanup_removes_old_files(self, temp_dir):
        """古いファイルが削除されること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            # 古いファイルを作成
            old_file = temp_dir / "session_old1234_latest.json"
            old_file.write_text('{"id": "old", "exit_status": "clean"}')
            # 修正時刻を25時間前に設定
            old_time = time.time() - (25 * 3600)
            os.utime(old_file, (old_time, old_time))

            # 現在のセッション用Manager
            mgr = CheckpointManager(session_id="test-session-017")
            mgr.save_checkpoint(state={})

            result = mgr.cleanup_old_checkpoints()

            assert result["cleaned"] >= 1
            assert not old_file.exists()

    def test_cleanup_keeps_current_session(self, temp_dir):
        """現在のセッションファイルは削除されないこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-018")
            mgr.save_checkpoint(state={})

            # ファイルの修正時刻を古くする
            checkpoint_file = mgr._get_session_checkpoint_file()
            old_time = time.time() - (48 * 3600)  # 48時間前
            os.utime(checkpoint_file, (old_time, old_time))

            result = mgr.cleanup_old_checkpoints()

            # 現在のセッションファイルは残っている
            assert checkpoint_file.exists()

    def test_cleanup_respects_max_files(self, temp_dir):
        """最大ファイル数を超えた場合古いものから削除されること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir), \
             patch('checkpoint.CHECKPOINT_MAX_FILES', 3):

            # 5つのファイルを作成
            for i in range(5):
                file_path = temp_dir / f"session_test{i:04d}_latest.json"
                file_path.write_text(f'{{"id": "test{i}"}}')
                # 異なる修正時刻を設定
                file_time = time.time() - (i * 100)
                os.utime(file_path, (file_time, file_time))

            mgr = CheckpointManager(session_id="test-session-019")
            mgr.save_checkpoint(state={})

            result = mgr.cleanup_old_checkpoints()

            # ファイル数が制限内になっていること
            remaining_files = list(temp_dir.glob("session_*.json"))
            assert len(remaining_files) <= 4  # MAX_FILES(3) + current(1)

    def test_cleanup_empty_directory(self, temp_dir):
        """空のディレクトリでエラーが発生しないこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-020")
            result = mgr.cleanup_old_checkpoints()

            assert result["cleaned"] == 0
            assert result["remaining"] == 0
            assert result["errors"] == []

    def test_cleanup_nonexistent_directory(self, temp_dir):
        """存在しないディレクトリでエラーが発生しないこと"""
        nonexistent = temp_dir / "nonexistent"
        with patch('checkpoint.CHECKPOINT_DIR', nonexistent):
            mgr = CheckpointManager(session_id="test-session-021")
            result = mgr.cleanup_old_checkpoints()

            assert result["cleaned"] == 0
            assert result["remaining"] == 0


# =============================================================================
# CheckpointManager.get_recovery_summary()のテスト
# =============================================================================

class TestGetRecoverySummary:
    """get_recovery_summary()メソッドのテスト"""

    def test_recovery_summary_with_crash(self, temp_dir):
        """クラッシュ時にリカバリーサマリーを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-022")
            mgr.save_checkpoint(
                state={
                    "current_task": "task-recovery",
                    "modified_files": ["file1.py", "file2.py", "file3.py"],
                    "context_snapshot": {"key": "value"}
                },
                hook_source="post_edit",
                tool_name="Edit",
                file_path="/project/file1.py"
            )

            summary = mgr.get_recovery_summary()

            assert summary is not None
            assert summary["current_task"] == "task-recovery"
            assert summary["modified_files_count"] == 3
            assert summary["last_tool"] == "Edit"
            assert summary["last_file"] == "/project/file1.py"
            assert "timestamp" in summary

    def test_recovery_summary_no_crash(self, temp_dir):
        """クラッシュがない場合Noneを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-023")
            mgr.save_checkpoint(state={})
            mgr.mark_clean_exit()

            summary = mgr.get_recovery_summary()
            assert summary is None

    def test_recovery_summary_no_checkpoint(self, temp_dir):
        """チェックポイントがない場合Noneを返すこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-024")
            summary = mgr.get_recovery_summary()
            assert summary is None

    def test_recovery_summary_truncates_files(self, temp_dir):
        """modified_filesは最大5件に切り詰められること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session-025")
            files = [f"file{i}.py" for i in range(10)]
            mgr.save_checkpoint(
                state={
                    "current_task": "task-many-files",
                    "modified_files": files
                }
            )

            summary = mgr.get_recovery_summary()

            assert summary["modified_files_count"] == 10
            assert len(summary["modified_files"]) == 5


# =============================================================================
# get_checkpoint_manager()のテスト
# =============================================================================

class TestGetCheckpointManager:
    """get_checkpoint_manager()シングルトン関数のテスト"""

    def test_returns_manager_instance(self):
        """CheckpointManagerインスタンスを返すこと"""
        import checkpoint
        checkpoint._manager_instance = None  # リセット

        with patch('checkpoint.CHECKPOINT_DIR', Path('/tmp/test')):
            mgr = get_checkpoint_manager()
            assert isinstance(mgr, CheckpointManager)

    def test_returns_same_instance(self):
        """同じインスタンスを返すこと（シングルトン）"""
        import checkpoint
        checkpoint._manager_instance = None  # リセット

        with patch('checkpoint.CHECKPOINT_DIR', Path('/tmp/test')):
            mgr1 = get_checkpoint_manager()
            mgr2 = get_checkpoint_manager()
            assert mgr1 is mgr2


# =============================================================================
# CheckpointManager初期化のテスト
# =============================================================================

class TestCheckpointManagerInit:
    """CheckpointManager初期化のテスト"""

    def test_init_with_session_id(self, temp_dir):
        """セッションIDを指定して初期化できること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="custom-session-id")
            assert mgr.session_id == "custom-session-id"

    def test_init_without_session_id(self, temp_dir):
        """セッションIDなしでも初期化できること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir), \
             patch.dict(os.environ, {"SESSION_ID": "env-session-id"}):
            mgr = CheckpointManager()
            assert mgr.session_id == "env-session-id"

    def test_init_creates_directory(self, temp_dir):
        """チェックポイントディレクトリが作成されること"""
        checkpoint_dir = temp_dir / "checkpoints"
        with patch('checkpoint.CHECKPOINT_DIR', checkpoint_dir):
            mgr = CheckpointManager(session_id="test")
            assert checkpoint_dir.exists()

    def test_session_hash_generated(self, temp_dir):
        """セッションハッシュが生成されること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="test-session")
            assert len(mgr._session_hash) == 8  # SHA256の先頭8文字


# =============================================================================
# 統合テスト: session_start.py + checkpoint.py
# =============================================================================

class TestSessionStartIntegration:
    """session_start.py との統合テスト"""

    def test_crash_recovery_flow(self, temp_dir):
        """クラッシュリカバリーフローが正しく動作すること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            # セッション1: 作業中にクラッシュ
            mgr1 = CheckpointManager(session_id="crash-session")
            mgr1.save_checkpoint(
                state={
                    "current_task": "important-task",
                    "modified_files": ["critical.py"]
                },
                hook_source="post_edit",
                tool_name="Edit"
            )
            # mark_clean_exit()を呼ばずに終了（クラッシュシミュレート）

            # セッション2: 再開
            mgr2 = CheckpointManager(session_id="crash-session")

            # クラッシュ検出
            assert mgr2.detect_crash() is True

            # リカバリーサマリー取得
            summary = mgr2.get_recovery_summary()
            assert summary["current_task"] == "important-task"
            assert "critical.py" in summary["modified_files"]

    def test_clean_session_flow(self, temp_dir):
        """正常セッションフローが正しく動作すること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            # セッション1: 正常終了
            mgr1 = CheckpointManager(session_id="clean-session")
            mgr1.save_checkpoint(state={"current_task": "task1"})
            mgr1.save_checkpoint(state={"current_task": "task2"})
            mgr1.mark_clean_exit()
            mgr1.cleanup_old_checkpoints()

            # セッション2: 再開
            mgr2 = CheckpointManager(session_id="clean-session")

            # クラッシュなし
            assert mgr2.detect_crash() is False

            # リカバリーサマリーなし
            summary = mgr2.get_recovery_summary()
            assert summary is None


# =============================================================================
# 統合テスト: session_end.py + checkpoint.py
# =============================================================================

class TestSessionEndIntegration:
    """session_end.py との統合テスト"""

    def test_clean_exit_recorded(self, temp_dir):
        """セッション終了時にclean exitが記録されること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="end-session")

            # 作業中の状態を保存
            mgr.save_checkpoint(
                state={"current_task": "final-task"},
                hook_source="post_edit"
            )

            # session_end.py相当の処理
            result = mgr.mark_clean_exit()
            assert result is True

            # 確認
            data = mgr.load_latest_checkpoint()
            assert data["exit_status"] == "clean"


# =============================================================================
# 統合テスト: post_edit.py + checkpoint.py
# =============================================================================

class TestPostEditIntegration:
    """post_edit.py との統合テスト"""

    def test_checkpoint_after_edit(self, temp_dir):
        """Edit後にチェックポイントが保存されること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="edit-session")

            # post_edit.py相当の処理
            checkpoint_id = mgr.save_checkpoint(
                state={
                    "current_task": None,
                    "modified_files": ["/project/main.py"],
                    "pending_operations": [],
                    "context_snapshot": {
                        "tool_name": "Edit",
                        "lines_changed": 10,
                        "change_type": "modification"
                    }
                },
                hook_source="post_edit",
                tool_name="Edit",
                file_path="/project/main.py"
            )

            assert checkpoint_id is not None

            # 保存内容確認
            data = mgr.load_latest_checkpoint()
            assert data["metadata"]["hook_source"] == "post_edit"
            assert data["metadata"]["tool_name"] == "Edit"
            assert data["metadata"]["file_path"] == "/project/main.py"
            assert data["state"]["context_snapshot"]["lines_changed"] == 10


# =============================================================================
# エッジケーステスト
# =============================================================================

class TestEdgeCases:
    """エッジケースのテスト"""

    def test_concurrent_saves(self, temp_dir):
        """複数の保存が連続しても問題ないこと"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="concurrent-session")

            # 連続保存
            for i in range(10):
                mgr.save_checkpoint(
                    state={"current_task": f"task-{i}"},
                    hook_source="test"
                )

            # 最後の状態が保存されている
            data = mgr.load_latest_checkpoint()
            assert data["state"]["current_task"] == "task-9"

    def test_unicode_in_state(self, temp_dir):
        """Unicode文字を含む状態が保存できること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="unicode-session")

            mgr.save_checkpoint(
                state={
                    "current_task": "日本語タスク",
                    "modified_files": ["ファイル.py", "テスト.md"],
                    "context_snapshot": {"emoji": "🔥"}
                }
            )

            data = mgr.load_latest_checkpoint()
            assert data["state"]["current_task"] == "日本語タスク"
            assert "ファイル.py" in data["state"]["modified_files"]

    def test_large_state(self, temp_dir):
        """大きな状態データが保存できること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            mgr = CheckpointManager(session_id="large-session")

            # 大きなデータを作成
            large_files = [f"/project/file{i:04d}.py" for i in range(1000)]

            mgr.save_checkpoint(
                state={
                    "current_task": "large-task",
                    "modified_files": large_files
                }
            )

            data = mgr.load_latest_checkpoint()
            assert len(data["state"]["modified_files"]) == 1000

    def test_special_characters_in_session_id(self, temp_dir):
        """特殊文字を含むセッションIDでも動作すること"""
        with patch('checkpoint.CHECKPOINT_DIR', temp_dir):
            # セッションIDがハッシュ化されるため、特殊文字があっても問題ない
            mgr = CheckpointManager(session_id="session/with:special@chars!")
            mgr.save_checkpoint(state={"test": True})

            data = mgr.load_latest_checkpoint()
            assert data is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
