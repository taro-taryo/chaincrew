#!/usr/bin/env python3
"""
session_end.py のユニットテスト
"""

import json
import pytest
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock
from datetime import datetime

# プロジェクトルートをパスに追加
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts" / "hooks"))

from session_end import (
    check_uncommitted_changes,
    check_unpushed_commits,
    auto_commit_changes,
    detect_completed_tasks,
    check_status_file_sizes,
    check_session_reminders,
    check_untested_files,
    clear_untested_tracker,
    cleanup_test_mode_sandbox,
    UNTESTED_FILES_TRACKER,
)


class TestCheckUncommittedChanges:
    """未コミット変更チェックのテスト"""

    @patch('session_end.subprocess.run')
    def test_no_changes(self, mock_run):
        """変更なしの場合は[OK]メッセージを返す"""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=""
        )
        result = check_uncommitted_changes()
        assert len(result) == 1
        assert "[OK]" in result[0]

    @patch('session_end.subprocess.run')
    def test_with_changes(self, mock_run):
        """変更ありの場合はリストに含む"""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="M  file1.py\nA  file2.py\n"
        )
        result = check_uncommitted_changes()
        assert len(result) > 0
        assert "[UNCOMMITTED]" in result[0]
        assert "2ファイル" in result[0]

    @patch('session_end.subprocess.run')
    def test_many_changes_truncated(self, mock_run):
        """多数の変更は省略表示"""
        files = "\n".join([f"M  file{i}.py" for i in range(10)])
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=files
        )
        result = check_uncommitted_changes()
        assert any("他" in line for line in result)


class TestAutoCommitChanges:
    """自動コミットのテスト"""

    @patch('session_end.subprocess.run')
    def test_no_changes_no_commit(self, mock_run):
        """変更なしの場合はコミットしない"""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=""
        )
        result = auto_commit_changes()
        assert result == []
        # git statusのみ呼ばれる
        assert mock_run.call_count == 1

    @patch('session_end.subprocess.run')
    def test_with_changes_commits(self, mock_run):
        """変更ありの場合はコミットする"""
        # 順番: git status, git add, git commit
        mock_run.side_effect = [
            MagicMock(returncode=0, stdout="M  file1.py\n"),  # status
            MagicMock(returncode=0, stdout="", stderr=""),    # add
            MagicMock(returncode=0, stdout="", stderr=""),    # commit
        ]
        result = auto_commit_changes()
        assert len(result) > 0
        assert "[AUTO-COMMIT]" in result[0]
        assert mock_run.call_count >= 3  # status, add, commit, (rev-parse)

    @patch('session_end.subprocess.run')
    def test_git_add_failure(self, mock_run):
        """git add失敗時はエラーログ"""
        mock_run.side_effect = [
            MagicMock(returncode=0, stdout="M  file1.py\n"),  # status
            MagicMock(returncode=1, stdout="", stderr="error"),  # add failure
        ]
        result = auto_commit_changes()
        assert any("失敗" in line for line in result)

    @patch('session_end.subprocess.run')
    def test_commit_message_format(self, mock_run):
        """コミットメッセージのフォーマット確認"""
        mock_run.side_effect = [
            MagicMock(returncode=0, stdout="M  file1.py\nM  file2.py\n"),
            MagicMock(returncode=0, stdout="", stderr=""),
            MagicMock(returncode=0, stdout="", stderr=""),
        ]
        result = auto_commit_changes()
        assert "[AUTO-COMMIT]" in result[0]
        assert "files=2" in result[0]


class TestCheckUnpushedCommits:
    """未プッシュコミットチェックのテスト"""

    @patch('session_end.subprocess.run')
    def test_no_unpushed(self, mock_run):
        """未プッシュなしの場合は空リスト"""
        mock_run.side_effect = [
            MagicMock(returncode=0, stdout="main\n"),  # branch
            MagicMock(returncode=0, stdout=""),        # log
        ]
        result = check_unpushed_commits()
        assert result == []

    @patch('session_end.subprocess.run')
    def test_with_unpushed(self, mock_run):
        """未プッシュありの場合はリストに含む"""
        mock_run.side_effect = [
            MagicMock(returncode=0, stdout="main\n"),
            MagicMock(returncode=0, stdout="abc123 commit message\ndef456 another\n"),
        ]
        result = check_unpushed_commits()
        assert len(result) > 0
        assert "[UNPUSHED]" in result[0]
        assert "2コミット" in result[0]


class TestDetectCompletedTasks:
    """完了タスク検出のテスト"""

    @patch('session_end.TASK_STACK_FILE')
    def test_no_task_stack(self, mock_file):
        """task_stack.jsonがない場合は空リスト"""
        mock_file.exists.return_value = False
        result = detect_completed_tasks()
        assert result == []


class TestCheckSessionReminders:
    """セッションリマインダーのテスト"""

    @patch('session_end.STATUS_PATH')
    @patch('session_end.QUEUE_DIR')
    def test_no_reminders(self, mock_queue, mock_status):
        """リマインダーなしの場合は空リスト"""
        mock_status.__truediv__ = MagicMock(return_value=MagicMock(exists=MagicMock(return_value=False)))
        mock_queue.__truediv__ = MagicMock(return_value=MagicMock(exists=MagicMock(return_value=False)))
        result = check_session_reminders()
        assert result == []


class TestCheckUntestedFiles:
    """未テストファイルチェックのテスト（ISSUE-010対応）"""

    def test_no_tracker_file(self, tmp_path):
        """トラッカーファイルがない場合は空リスト"""
        tracker_file = tmp_path / "untested_files.json"

        with patch('session_end.UNTESTED_FILES_TRACKER', tracker_file):
            result = check_untested_files()
            assert result == []

    def test_with_untested_files(self, tmp_path):
        """未テストファイルがある場合は警告を返す"""
        tracker_file = tmp_path / "untested_files.json"
        tracker_data = {
            "sessions": {
                "session-001": {
                    "started_at": "2026-01-30T10:00:00",
                    "untested_files": ["/project/module1.py", "/project/module2.py"]
                }
            }
        }
        tracker_file.write_text(json.dumps(tracker_data))

        with patch('session_end.UNTESTED_FILES_TRACKER', tracker_file):
            result = check_untested_files()
            assert len(result) > 0
            assert "[NO-TEST-WARNING]" in result[0]
            assert "2ファイル" in result[0]

    def test_with_many_untested_files(self, tmp_path):
        """多数の未テストファイルは省略表示"""
        tracker_file = tmp_path / "untested_files.json"
        untested = [f"/project/module{i}.py" for i in range(10)]
        tracker_data = {
            "sessions": {
                "session-001": {
                    "started_at": "2026-01-30T10:00:00",
                    "untested_files": untested
                }
            }
        }
        tracker_file.write_text(json.dumps(tracker_data))

        with patch('session_end.UNTESTED_FILES_TRACKER', tracker_file):
            result = check_untested_files()
            # 10ファイルだが5件まで表示
            assert any("他" in line for line in result)

    def test_corrupted_tracker_file(self, tmp_path):
        """破損したトラッカーファイルでもエラーにならない"""
        tracker_file = tmp_path / "untested_files.json"
        tracker_file.write_text("not valid json {{{")

        with patch('session_end.UNTESTED_FILES_TRACKER', tracker_file):
            result = check_untested_files()
            assert any("エラー" in line for line in result)


class TestClearUntestedTracker:
    """未テストトラッカークリアのテスト"""

    def test_clear_existing_file(self, tmp_path):
        """既存ファイルをクリア"""
        tracker_file = tmp_path / "untested_files.json"
        tracker_file.write_text('{"sessions": {}}')

        with patch('session_end.UNTESTED_FILES_TRACKER', tracker_file):
            result = clear_untested_tracker()
            assert result is True
            assert not tracker_file.exists()

    def test_clear_nonexistent_file(self, tmp_path):
        """存在しないファイルでも成功"""
        tracker_file = tmp_path / "nonexistent.json"

        with patch('session_end.UNTESTED_FILES_TRACKER', tracker_file):
            result = clear_untested_tracker()
            assert result is True


class TestCleanupTestModeSandbox:
    """テストモードサンドボックスクリーンアップのテスト（T2.2対応）"""

    def test_test_mode_disabled(self):
        """テストモード無効の場合は空リスト"""
        with patch('session_end.TestMode') as mock_testmode:
            mock_testmode.is_enabled.return_value = False
            result = cleanup_test_mode_sandbox()
            assert result == []

    def test_test_mode_enabled_cleanup_success(self):
        """テストモード有効で、クリーンアップ成功"""
        with patch('session_end.TestMode') as mock_testmode:
            mock_testmode.is_enabled.return_value = True
            mock_testmode.get_report.return_value = {
                "test_id": "test_20260204_123456",
                "operations_count": 5,
                "sandbox_root": "/tmp/chaincrew-test-test_20260204_123456",
                "operations": [
                    {"operation": "write_file", "path": "file1.md"},
                    {"operation": "write_file", "path": "file2.md"},
                    {"operation": "read_file", "path": "file3.md"},
                    {"operation": "task_queued", "task_id": "task1"},
                ]
            }
            mock_testmode.cleanup.return_value = True

            result = cleanup_test_mode_sandbox()

            # 結果の検証
            assert len(result) > 0
            assert "[TEST_MODE_CLEANUP]" in result[0]
            assert any("Test ID: test_20260204_123456" in line for line in result)
            assert any("操作数: 5件" in line for line in result)
            assert any("ファイル書き込み: 2件" in line for line in result)
            assert any("ファイル読み込み: 1件" in line for line in result)
            assert any("タスクキュー: 1件" in line for line in result)

            # cleanup()が呼ばれたことを確認
            mock_testmode.cleanup.assert_called_once_with(keep_sandbox=False)

    def test_test_mode_enabled_cleanup_failure(self):
        """テストモード有効だが、クリーンアップ失敗"""
        with patch('session_end.TestMode') as mock_testmode:
            mock_testmode.is_enabled.return_value = True
            mock_testmode.get_report.return_value = {
                "test_id": "test_20260204_123456",
                "operations_count": 2,
                "sandbox_root": "/tmp/chaincrew-test-test_20260204_123456",
                "operations": []
            }
            mock_testmode.cleanup.return_value = False

            result = cleanup_test_mode_sandbox()

            assert len(result) > 0
            assert "[TEST_MODE_CLEANUP_ERROR]" in result[0]
            assert "クリーンアップに失敗" in result[0]

    def test_test_mode_exception_handling(self):
        """テストモード処理中の例外をハンドル"""
        with patch('session_end.TestMode') as mock_testmode:
            mock_testmode.is_enabled.return_value = True
            mock_testmode.get_report.side_effect = Exception("Report error")

            result = cleanup_test_mode_sandbox()

            assert len(result) > 0
            assert "[TEST_MODE_CLEANUP_ERROR]" in result[0]
            assert "エラー" in result[0]


class TestIntegration:
    """統合テスト"""

    def test_module_imports(self):
        """モジュールがインポートできる"""
        from session_end import main
        assert callable(main)

    def test_auto_commit_function_exists(self):
        """auto_commit_changes関数が存在する"""
        from session_end import auto_commit_changes
        assert callable(auto_commit_changes)

    def test_check_untested_files_function_exists(self):
        """check_untested_files関数が存在する"""
        from session_end import check_untested_files
        assert callable(check_untested_files)

    def test_cleanup_test_mode_sandbox_function_exists(self):
        """cleanup_test_mode_sandbox関数が存在する"""
        from session_end import cleanup_test_mode_sandbox
        assert callable(cleanup_test_mode_sandbox)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
