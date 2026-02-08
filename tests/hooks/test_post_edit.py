"""
PostEditフック ユニットテスト

scripts/hooks/post_edit.py のテスト
"""

import pytest
import json
from pathlib import Path
from datetime import datetime
from unittest.mock import patch, MagicMock

import sys
HOOK_DIR = Path(__file__).parent.parent.parent / "scripts" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from post_edit import (
    should_track,
    get_last_commit_time,
    update_last_commit_time,
    git_add,
    git_status,
    git_commit,
    should_auto_commit,
    count_lines_changed,
    get_change_type,
    record_file_change,
    rotate_old_logs,
    get_latest_commit_id,
    register_session_task,
    find_test_file,
    check_test_exists,
    # テスト必須ポリシー関連（T-001〜T-005）
    should_require_test,
    run_pytest_for_file,
    check_test_bypass,
    enforce_test_policy,
    TEST_CHECK_EXCLUDE_PATTERNS,
    TEST_CHECK_BYPASS_ENV_VAR,
    EXCLUDE_PATTERNS,
    AUTO_COMMIT_INTERVAL,
    COMMIT_TRACKER,
    LOGS_PATH,
    SESSION_TASKS_FILE,
    UNTESTED_FILES_TRACKER,
)


class TestShouldTrack:
    """should_track関数のテスト"""

    def test_normal_file_tracked(self):
        """通常のファイルは追跡対象"""
        assert should_track("/home/user/project/main.py") is True

    def test_tmp_file_excluded(self):
        """/tmp/配下は除外"""
        assert should_track("/tmp/cache.json") is False

    def test_pyc_file_excluded(self):
        """*.pycファイルは除外"""
        assert should_track("/project/__pycache__/module.pyc") is False

    def test_git_file_excluded(self):
        """.git/配下は除外"""
        assert should_track("/project/.git/objects/abc") is False

    def test_node_modules_excluded(self):
        """node_modules/は除外"""
        assert should_track("/project/node_modules/package/index.js") is False

    def test_env_file_excluded(self):
        """.envファイルは除外"""
        assert should_track("/project/.env") is False

    def test_credentials_excluded(self):
        """credentialsを含むパスは除外"""
        assert should_track("/project/config/credentials.json") is False

    def test_secret_excluded(self):
        """secretを含むパスは除外"""
        assert should_track("/project/secret_key.txt") is False


class TestCommitTimeTracking:
    """コミット時刻追跡のテスト"""

    def test_get_last_commit_time_no_file(self, temp_dir):
        """ファイルがない場合datetime.minを返す"""
        with patch('post_edit.COMMIT_TRACKER', temp_dir / "nonexistent.txt"):
            result = get_last_commit_time()
            assert result == datetime.min

    def test_get_last_commit_time_with_file(self, temp_dir):
        """ファイルがある場合正しい時刻を返す"""
        tracker_file = temp_dir / "commit_tracker.txt"
        now = datetime.now()
        tracker_file.write_text(str(now.timestamp()))

        with patch('post_edit.COMMIT_TRACKER', tracker_file):
            result = get_last_commit_time()
            # 誤差1秒以内
            assert abs((result - now).total_seconds()) < 1

    def test_update_last_commit_time(self, temp_dir):
        """コミット時刻を更新できること"""
        tracker_file = temp_dir / "commit_tracker.txt"

        with patch('post_edit.COMMIT_TRACKER', tracker_file):
            update_last_commit_time()
            assert tracker_file.exists()
            timestamp = float(tracker_file.read_text().strip())
            # 現在時刻に近いこと
            assert abs(datetime.now().timestamp() - timestamp) < 5


class TestGitOperations:
    """Git操作のテスト"""

    def test_git_add_success(self):
        """git addが成功した場合Trueを返す"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            result = git_add("/path/to/file.py")
            assert result is True

    def test_git_add_failure(self):
        """git addが失敗した場合Falseを返す"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(returncode=1)
            result = git_add("/path/to/file.py")
            assert result is False

    def test_git_add_exception(self):
        """例外時Falseを返す"""
        with patch('subprocess.run') as mock_run:
            mock_run.side_effect = Exception("Error")
            result = git_add("/path/to/file.py")
            assert result is False

    def test_git_status_returns_output(self):
        """git statusが出力を返す"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(
                returncode=0,
                stdout="M  main.py\nA  new.py\n"
            )
            result = git_status()
            assert "M  main.py" in result

    def test_git_status_exception(self):
        """例外時空文字列を返す"""
        with patch('subprocess.run') as mock_run:
            mock_run.side_effect = Exception("Error")
            result = git_status()
            assert result == ""

    def test_git_commit_success(self):
        """コミット成功時Trueを返す"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            result = git_commit("test commit")
            assert result is True

    def test_git_commit_failure(self):
        """コミット失敗時Falseを返す"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(returncode=1)
            result = git_commit("test commit")
            assert result is False


class TestShouldAutoCommit:
    """should_auto_commit関数のテスト"""

    def test_should_commit_after_interval(self, temp_dir):
        """間隔経過後にTrueを返す"""
        tracker_file = temp_dir / "commit_tracker.txt"
        old_time = datetime.now().timestamp() - AUTO_COMMIT_INTERVAL - 100
        tracker_file.write_text(str(old_time))

        with patch('post_edit.COMMIT_TRACKER', tracker_file):
            result = should_auto_commit()
            assert result is True

    def test_should_not_commit_within_interval(self, temp_dir):
        """間隔内はFalseを返す"""
        tracker_file = temp_dir / "commit_tracker.txt"
        recent_time = datetime.now().timestamp() - 10  # 10秒前
        tracker_file.write_text(str(recent_time))

        with patch('post_edit.COMMIT_TRACKER', tracker_file):
            result = should_auto_commit()
            assert result is False


class TestCountLinesChanged:
    """count_lines_changed関数のテスト"""

    def test_edit_tool_input(self):
        """Editツールの入力から行数カウント"""
        tool_input = {
            "old_string": "line1\nline2",
            "new_string": "line1\nline2\nline3\nline4"
        }
        result = count_lines_changed(tool_input)
        # old: 2行, new: 4行 -> abs(4-2) + min(2,4) = 2 + 2 = 4
        assert result == 4

    def test_write_tool_input(self):
        """Writeツールの入力から行数カウント"""
        tool_input = {
            "content": "line1\nline2\nline3"
        }
        result = count_lines_changed(tool_input)
        assert result == 3

    def test_empty_input(self):
        """空の入力で0を返す"""
        result = count_lines_changed({})
        assert result == 0


class TestGetChangeType:
    """get_change_type関数のテスト"""

    def test_write_new_file(self, temp_dir):
        """Write で新規ファイル → creation"""
        result = get_change_type("Write", str(temp_dir / "nonexistent.py"))
        assert result == "creation"

    def test_write_existing_file(self, temp_dir):
        """Write で既存ファイル → modification"""
        existing = temp_dir / "existing.py"
        existing.write_text("content")
        result = get_change_type("Write", str(existing))
        assert result == "modification"

    def test_edit_always_modification(self, temp_dir):
        """Edit は常に modification"""
        result = get_change_type("Edit", str(temp_dir / "file.py"))
        assert result == "modification"


class TestRecordFileChange:
    """record_file_change関数のテスト"""

    def test_record_new_session(self, temp_dir):
        """新規セッションのログ記録"""
        logs_path = temp_dir / "logs" / "file_changes"

        with patch('post_edit.LOGS_PATH', logs_path):
            result = record_file_change(
                session_id="test-session-001",
                tool_name="Edit",
                file_path="/project/main.py",
                lines_changed=10,
                change_type="modification"
            )
            assert result is True

            # ログファイルが作成されていること
            log_file = logs_path / "test-session-001.json"
            assert log_file.exists()

            # 内容確認
            data = json.loads(log_file.read_text())
            assert data["session_id"] == "test-session-001"
            assert len(data["changes"]) == 1
            assert data["summary"]["edits"] == 1

    def test_record_append_to_existing(self, temp_dir):
        """既存ログへの追記"""
        logs_path = temp_dir / "logs" / "file_changes"
        logs_path.mkdir(parents=True)

        # 既存ログを作成
        existing_log = {
            "session_id": "test-session-002",
            "started_at": "2026-01-28T10:00:00",
            "changes": [],
            "summary": {"total_files": 0, "edits": 0, "writes": 0, "commits": 0}
        }
        log_file = logs_path / "test-session-002.json"
        log_file.write_text(json.dumps(existing_log))

        with patch('post_edit.LOGS_PATH', logs_path):
            # 2回記録
            record_file_change("test-session-002", "Edit", "/a.py", 5, "modification")
            record_file_change("test-session-002", "Write", "/b.py", 10, "creation")

            data = json.loads(log_file.read_text())
            assert len(data["changes"]) == 2
            assert data["summary"]["edits"] == 1
            assert data["summary"]["writes"] == 1
            assert data["summary"]["total_files"] == 2


class TestRotateOldLogs:
    """rotate_old_logs関数のテスト"""

    def test_rotate_old_files(self, temp_dir):
        """古いファイルが削除されること"""
        import os
        import time

        logs_path = temp_dir / "logs" / "file_changes"
        logs_path.mkdir(parents=True)

        # 古いファイルを作成（10日前に設定）
        old_log = logs_path / "old-session.json"
        old_log.write_text('{"test": true}')
        old_time = time.time() - (10 * 24 * 60 * 60)  # 10日前
        os.utime(old_log, (old_time, old_time))

        # 新しいファイルを作成
        new_log = logs_path / "new-session.json"
        new_log.write_text('{"test": true}')

        with patch('post_edit.LOGS_PATH', logs_path):
            deleted = rotate_old_logs()

        # 古いファイルが削除されている
        assert not old_log.exists()
        # 新しいファイルは残っている
        assert new_log.exists()
        assert deleted == 1

    def test_rotate_no_directory(self, temp_dir):
        """ディレクトリがない場合0を返す"""
        with patch('post_edit.LOGS_PATH', temp_dir / "nonexistent"):
            result = rotate_old_logs()
            assert result == 0


class TestGetLatestCommitId:
    """get_latest_commit_id関数のテスト"""

    def test_returns_commit_hash(self):
        """コミットハッシュを返すこと"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(
                returncode=0,
                stdout="abc1234\n"
            )
            result = get_latest_commit_id()
            assert result == "abc1234"

    def test_returns_none_on_error(self):
        """エラー時Noneを返すこと"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(returncode=1)
            result = get_latest_commit_id()
            assert result is None


class TestMainFunction:
    """main関数のテスト"""

    def test_main_with_no_input(self, capsys):
        """入力なしで正常終了"""
        import io
        import post_edit

        # 空の入力をシミュレート
        with patch('sys.stdin', io.StringIO("")):
            result = post_edit.main()
            assert result == 0

    def test_main_with_valid_input(self, temp_dir, capsys):
        """有効な入力で処理実行"""
        import io
        import post_edit

        input_data = {
            "session_id": "test-session",
            "tool_name": "Edit",
            "tool_input": {
                "file_path": "/project/main.py",
                "old_string": "old",
                "new_string": "new"
            }
        }

        logs_path = temp_dir / "logs" / "file_changes"

        with patch('sys.stdin', io.StringIO(json.dumps(input_data))), \
             patch('post_edit.LOGS_PATH', logs_path), \
             patch('post_edit.git_add', return_value=True), \
             patch('post_edit.should_auto_commit', return_value=False):

            result = post_edit.main()
            assert result == 0

    def test_main_excludes_tracked_file(self, capsys):
        """追跡対象外ファイルはスキップ"""
        import io
        import post_edit

        input_data = {
            "session_id": "test-session",
            "tool_name": "Edit",
            "tool_input": {
                "file_path": "/tmp/cache.json",  # 追跡対象外
                "old_string": "old",
                "new_string": "new"
            }
        }

        with patch('sys.stdin', io.StringIO(json.dumps(input_data))):
            result = post_edit.main()
            assert result == 0

    def test_main_triggers_auto_commit(self, temp_dir, capsys):
        """自動コミットがトリガーされること"""
        import io
        import post_edit

        input_data = {
            "session_id": "test-session",
            "tool_name": "Edit",
            "tool_input": {
                "file_path": "/project/main.py",
                "old_string": "old",
                "new_string": "new"
            }
        }

        logs_path = temp_dir / "logs" / "file_changes"

        with patch('sys.stdin', io.StringIO(json.dumps(input_data))), \
             patch('post_edit.LOGS_PATH', logs_path), \
             patch('post_edit.git_add', return_value=True), \
             patch('post_edit.should_auto_commit', return_value=True), \
             patch('post_edit.git_status', return_value="M  main.py"), \
             patch('post_edit.git_commit', return_value=True) as mock_commit, \
             patch('post_edit.update_last_commit_time'), \
             patch('post_edit.get_latest_commit_id', return_value="abc1234"):

            result = post_edit.main()
            assert result == 0
            # git_commitが呼ばれたこと
            mock_commit.assert_called_once()


class TestRegisterSessionTask:
    """register_session_task関数のテスト（ISSUE-007対応）"""

    def test_register_new_session(self, temp_dir):
        """新規セッションのタスク登録"""
        tasks_file = temp_dir / "session_tasks.json"

        with patch('post_edit.SESSION_TASKS_FILE', tasks_file):
            result = register_session_task(
                session_id="test-session-001",
                tool_name="Edit",
                file_path="/project/main.py",
                lines_changed=15,
                change_type="modification"
            )
            assert result is True

            # ファイルが作成されていること
            assert tasks_file.exists()

            # 内容確認
            data = json.loads(tasks_file.read_text())
            assert "sessions" in data
            assert "test-session-001" in data["sessions"]
            session = data["sessions"]["test-session-001"]
            assert len(session["tasks"]) == 1
            assert session["tasks"][0]["file"] == "/project/main.py"
            assert session["tasks"][0]["lines"] == 15
            assert session["summary"]["files_modified"] == 1

    def test_register_multiple_files(self, temp_dir):
        """複数ファイルのタスク登録"""
        tasks_file = temp_dir / "session_tasks.json"

        with patch('post_edit.SESSION_TASKS_FILE', tasks_file):
            # 2つのファイルを登録
            register_session_task("session-002", "Edit", "/a.py", 10, "modification")
            register_session_task("session-002", "Write", "/b.py", 20, "creation")

            data = json.loads(tasks_file.read_text())
            session = data["sessions"]["session-002"]
            assert len(session["tasks"]) == 2
            assert session["summary"]["files_modified"] == 2
            assert session["summary"]["total_lines"] == 30

    def test_register_same_file_consolidation(self, temp_dir):
        """同一ファイルへの連続操作は統合される"""
        tasks_file = temp_dir / "session_tasks.json"

        with patch('post_edit.SESSION_TASKS_FILE', tasks_file):
            # 同じファイルに連続でEdit
            register_session_task("session-003", "Edit", "/main.py", 5, "modification")
            register_session_task("session-003", "Edit", "/main.py", 10, "modification")

            data = json.loads(tasks_file.read_text())
            session = data["sessions"]["session-003"]
            # 統合されて1つのタスクになる
            assert len(session["tasks"]) == 1
            # 行数は合計される
            assert session["tasks"][0]["lines"] == 15

    def test_register_different_tool_not_consolidated(self, temp_dir):
        """異なるツールの操作は統合されない"""
        tasks_file = temp_dir / "session_tasks.json"

        with patch('post_edit.SESSION_TASKS_FILE', tasks_file):
            register_session_task("session-004", "Edit", "/main.py", 5, "modification")
            register_session_task("session-004", "Write", "/main.py", 10, "modification")

            data = json.loads(tasks_file.read_text())
            session = data["sessions"]["session-004"]
            # 異なるツールなので統合されない
            assert len(session["tasks"]) == 2

    def test_register_multiple_sessions(self, temp_dir):
        """複数セッションのタスクを分離して保存"""
        tasks_file = temp_dir / "session_tasks.json"

        with patch('post_edit.SESSION_TASKS_FILE', tasks_file):
            register_session_task("session-A", "Edit", "/a.py", 10, "modification")
            register_session_task("session-B", "Write", "/b.py", 20, "creation")

            data = json.loads(tasks_file.read_text())
            assert "session-A" in data["sessions"]
            assert "session-B" in data["sessions"]
            assert data["sessions"]["session-A"]["tasks"][0]["file"] == "/a.py"
            assert data["sessions"]["session-B"]["tasks"][0]["file"] == "/b.py"

    def test_register_creates_directory(self, temp_dir):
        """親ディレクトリが存在しない場合は作成する"""
        tasks_file = temp_dir / "data" / "session" / "session_tasks.json"

        with patch('post_edit.SESSION_TASKS_FILE', tasks_file):
            result = register_session_task(
                "session-005", "Edit", "/file.py", 5, "modification"
            )
            assert result is True
            assert tasks_file.exists()

    def test_register_handles_corrupted_file(self, temp_dir):
        """破損したJSONファイルがあっても動作する"""
        tasks_file = temp_dir / "session_tasks.json"
        tasks_file.write_text("not valid json {{{")

        with patch('post_edit.SESSION_TASKS_FILE', tasks_file):
            result = register_session_task(
                "session-006", "Edit", "/file.py", 5, "modification"
            )
            assert result is True

            # 新しいデータで上書きされている
            data = json.loads(tasks_file.read_text())
            assert "sessions" in data


class TestFindTestFile:
    """find_test_file関数のテスト（ISSUE-010対応）"""

    def test_find_test_for_existing_test_file(self, temp_dir):
        """テストファイル自体は自分自身を返す"""
        test_file = temp_dir / "test_something.py"
        test_file.write_text("")

        result = find_test_file(str(test_file))
        assert result == str(test_file)

    def test_find_test_in_tests_dir(self, temp_dir):
        """tests/ディレクトリ内のファイルもテストファイルとして扱う"""
        test_file = temp_dir / "tests" / "check.py"
        test_file.parent.mkdir(parents=True)
        test_file.write_text("")

        result = find_test_file(str(test_file))
        assert result == str(test_file)

    def test_non_python_file_returns_none(self):
        """Python以外のファイルはNone"""
        result = find_test_file("/project/readme.md")
        assert result is None

    def test_init_file_returns_none(self):
        """__init__.pyはスキップ"""
        result = find_test_file("/project/__init__.py")
        assert result is None

    def test_conftest_returns_none(self):
        """conftest.pyはスキップ"""
        result = find_test_file("/project/conftest.py")
        assert result is None


class TestCheckTestExists:
    """check_test_exists関数のテスト（ISSUE-010対応）"""

    def test_tracks_untested_file(self, temp_dir):
        """テストがないファイルをトラッカーに記録"""
        tracker_file = temp_dir / "untested_files.json"

        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch('post_edit.find_test_file', return_value=None):
            has_test, test_path = check_test_exists("/project/module.py", "session-001")

            assert has_test is False
            assert test_path is None

            # トラッカーファイルが作成されている
            assert tracker_file.exists()
            data = json.loads(tracker_file.read_text())
            assert "session-001" in data["sessions"]
            assert "/project/module.py" in data["sessions"]["session-001"]["untested_files"]

    def test_does_not_track_tested_file(self, temp_dir):
        """テストがあるファイルは記録しない"""
        tracker_file = temp_dir / "untested_files.json"

        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch('post_edit.find_test_file', return_value="/tests/test_module.py"):
            has_test, test_path = check_test_exists("/project/module.py", "session-002")

            assert has_test is True
            assert test_path == "/tests/test_module.py"

            # トラッカーファイルは作成されない（またはセッションに追加されない）
            if tracker_file.exists():
                data = json.loads(tracker_file.read_text())
                sessions = data.get("sessions", {})
                if "session-002" in sessions:
                    assert "/project/module.py" not in sessions["session-002"].get("untested_files", [])

    def test_no_duplicate_entries(self, temp_dir):
        """同じファイルは重複登録されない"""
        tracker_file = temp_dir / "untested_files.json"

        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch('post_edit.find_test_file', return_value=None):
            # 同じファイルを2回チェック
            check_test_exists("/project/module.py", "session-003")
            check_test_exists("/project/module.py", "session-003")

            data = json.loads(tracker_file.read_text())
            untested = data["sessions"]["session-003"]["untested_files"]
            # 重複なし
            assert untested.count("/project/module.py") == 1


# =============================================================================
# T-007: ユニットテスト - 除外パターンと判定関数
# =============================================================================

class TestShouldRequireTest:
    """should_require_test関数のテスト（T-007: 除外パターンと判定）"""

    def test_should_require_test_excludes_config(self):
        """T-007-1: config/配下は除外"""
        assert should_require_test("/project/config/settings.py") is False
        assert should_require_test("config/database.py") is False

    def test_should_require_test_excludes_docs(self):
        """T-007-2: docs/配下は除外"""
        assert should_require_test("/project/docs/tutorial.py") is False
        assert should_require_test("docs/example.py") is False

    def test_should_require_test_excludes_examples(self):
        """T-007-3: examples/配下は除外"""
        assert should_require_test("/project/examples/demo.py") is False
        assert should_require_test("examples/sample.py") is False

    def test_should_require_test_excludes_init(self):
        """T-007-4: __init__.pyは除外"""
        assert should_require_test("/project/src/module/__init__.py") is False
        assert should_require_test("/src/chaincrew/__init__.py") is False

    def test_should_require_test_includes_src(self):
        """T-007-5: src/配下の.pyは対象"""
        assert should_require_test("/project/src/module/core.py") is True
        assert should_require_test("/src/chaincrew/orchestrator.py") is True

    def test_should_require_test_includes_scripts(self):
        """T-007-5b: scripts/配下の.pyも対象"""
        assert should_require_test("/project/scripts/hooks/handler.py") is True

    def test_should_require_test_excludes_non_python(self):
        """T-007-6: .md等は除外"""
        assert should_require_test("/project/src/README.md") is False
        assert should_require_test("/project/config/settings.json") is False
        assert should_require_test("/project/config/rules.yaml") is False
        assert should_require_test("/project/docs/guide.yml") is False

    def test_should_require_test_excludes_data(self):
        """data/配下は除外"""
        assert should_require_test("/project/data/session/state.py") is False

    def test_should_require_test_excludes_status(self):
        """status/配下は除外"""
        assert should_require_test("/project/status/current.py") is False

    def test_should_require_test_excludes_logs(self):
        """logs/配下は除外"""
        assert should_require_test("/project/logs/hooks/audit.py") is False

    def test_should_require_test_excludes_conftest(self):
        """conftest.pyは除外"""
        assert should_require_test("/project/tests/conftest.py") is False

    def test_should_require_test_excludes_setup(self):
        """setup.pyは除外"""
        assert should_require_test("/project/setup.py") is False

    def test_should_require_test_excludes_test_files(self):
        """テストファイル自体は除外"""
        assert should_require_test("/project/tests/test_core.py") is False
        assert should_require_test("/project/src/tests/test_module.py") is False
        assert should_require_test("/project/scripts/test_handler.py") is False


class TestTestCheckExcludePatterns:
    """TEST_CHECK_EXCLUDE_PATTERNS定数のテスト"""

    def test_patterns_include_expected_dirs(self):
        """期待されるディレクトリパターンが含まれる"""
        assert "config/" in TEST_CHECK_EXCLUDE_PATTERNS
        assert "docs/" in TEST_CHECK_EXCLUDE_PATTERNS
        assert "examples/" in TEST_CHECK_EXCLUDE_PATTERNS
        assert "data/" in TEST_CHECK_EXCLUDE_PATTERNS
        assert "status/" in TEST_CHECK_EXCLUDE_PATTERNS
        assert "logs/" in TEST_CHECK_EXCLUDE_PATTERNS

    def test_patterns_include_expected_files(self):
        """期待されるファイルパターンが含まれる"""
        assert "__init__.py" in TEST_CHECK_EXCLUDE_PATTERNS
        assert "conftest.py" in TEST_CHECK_EXCLUDE_PATTERNS
        assert "setup.py" in TEST_CHECK_EXCLUDE_PATTERNS

    def test_patterns_include_expected_extensions(self):
        """期待される拡張子パターンが含まれる"""
        assert "*.md" in TEST_CHECK_EXCLUDE_PATTERNS
        assert "*.json" in TEST_CHECK_EXCLUDE_PATTERNS
        assert "*.yaml" in TEST_CHECK_EXCLUDE_PATTERNS
        assert "*.yml" in TEST_CHECK_EXCLUDE_PATTERNS


# =============================================================================
# T-008: ユニットテスト - テスト実行とブロック機能
# =============================================================================

class TestRunPytestForFile:
    """run_pytest_for_file関数のテスト（T-008）"""

    def test_run_pytest_success(self):
        """T-008-1: pytest成功ケース"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(
                returncode=0,
                stdout="1 passed",
                stderr=""
            )
            success, message = run_pytest_for_file("/tests/test_module.py")

            assert success is True
            assert "passed" in message.lower()
            mock_run.assert_called_once()

    def test_run_pytest_failure(self):
        """T-008-2: pytest失敗ケース"""
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(
                returncode=1,
                stdout="FAILED test_something\nAssertionError",
                stderr=""
            )
            success, message = run_pytest_for_file("/tests/test_module.py")

            assert success is False
            assert "failed" in message.lower()

    def test_run_pytest_timeout(self):
        """T-008-3: タイムアウト処理"""
        import subprocess
        with patch('subprocess.run') as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="pytest", timeout=60)
            success, message = run_pytest_for_file("/tests/test_slow.py")

            assert success is False
            assert "timeout" in message.lower()

    def test_run_pytest_not_found(self):
        """pytestが見つからない場合"""
        with patch('subprocess.run') as mock_run:
            mock_run.side_effect = FileNotFoundError()
            success, message = run_pytest_for_file("/tests/test_module.py")

            assert success is False
            assert "pytest not found" in message.lower()

    def test_run_pytest_general_exception(self):
        """一般的な例外処理"""
        with patch('subprocess.run') as mock_run:
            mock_run.side_effect = Exception("Unknown error")
            success, message = run_pytest_for_file("/tests/test_module.py")

            assert success is False
            assert "error" in message.lower()

    def test_run_pytest_truncates_long_output(self):
        """長い出力が切り詰められる"""
        with patch('subprocess.run') as mock_run:
            long_output = "x" * 1000
            mock_run.return_value = MagicMock(
                returncode=1,
                stdout=long_output,
                stderr=""
            )
            success, message = run_pytest_for_file("/tests/test_module.py")

            assert success is False
            # 500文字 + "..." で切り詰められる
            assert "..." in message


class TestCheckTestBypass:
    """check_test_bypass関数のテスト（T-008）"""

    def test_bypass_skips_test_check_with_1(self):
        """T-008-7: バイパス時スキップ（値=1）"""
        with patch.dict('os.environ', {TEST_CHECK_BYPASS_ENV_VAR: "1"}):
            bypass, reason = check_test_bypass()
            assert bypass is True
            assert reason == "env_var"

    def test_bypass_skips_test_check_with_true(self):
        """バイパス時スキップ（値=true）"""
        with patch.dict('os.environ', {TEST_CHECK_BYPASS_ENV_VAR: "true"}):
            bypass, reason = check_test_bypass()
            assert bypass is True
            assert reason == "env_var"

    def test_bypass_skips_test_check_with_yes(self):
        """バイパス時スキップ（値=yes）"""
        with patch.dict('os.environ', {TEST_CHECK_BYPASS_ENV_VAR: "yes"}):
            bypass, reason = check_test_bypass()
            assert bypass is True
            assert reason == "env_var"

    def test_bypass_skips_test_check_with_TRUE_uppercase(self):
        """バイパス時スキップ（大文字）"""
        with patch.dict('os.environ', {TEST_CHECK_BYPASS_ENV_VAR: "TRUE"}):
            bypass, reason = check_test_bypass()
            assert bypass is True

    def test_no_bypass_when_not_set(self):
        """環境変数未設定時はバイパスしない"""
        with patch.dict('os.environ', {}, clear=True):
            # 環境変数をクリア
            import os
            if TEST_CHECK_BYPASS_ENV_VAR in os.environ:
                del os.environ[TEST_CHECK_BYPASS_ENV_VAR]
            bypass, reason = check_test_bypass()
            assert bypass is False
            assert reason == "none"

    def test_no_bypass_when_set_to_0(self):
        """環境変数が0の場合はバイパスしない"""
        with patch.dict('os.environ', {TEST_CHECK_BYPASS_ENV_VAR: "0"}):
            bypass, reason = check_test_bypass()
            assert bypass is False

    def test_no_bypass_when_set_to_false(self):
        """環境変数がfalseの場合はバイパスしない"""
        with patch.dict('os.environ', {TEST_CHECK_BYPASS_ENV_VAR: "false"}):
            bypass, reason = check_test_bypass()
            assert bypass is False


class TestEnforceTestPolicy:
    """enforce_test_policy関数のテスト（T-008）"""

    def test_enforce_test_policy_blocks_without_test(self, temp_dir):
        """T-008-4: テストなし時ブロック"""
        tracker_file = temp_dir / "untested_files.json"

        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch('post_edit.check_test_exists', return_value=(False, None)), \
             patch.dict('os.environ', {}, clear=True):

            allowed, output = enforce_test_policy("/project/src/module/core.py", "session-001")

            assert allowed is False
            assert any("[TEST-REQUIRED]" in line for line in output)

    def test_enforce_test_policy_blocks_on_test_failure(self, temp_dir):
        """T-008-5: テスト失敗時ブロック"""
        tracker_file = temp_dir / "untested_files.json"

        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch('post_edit.check_test_exists', return_value=(True, "/tests/test_core.py")), \
             patch('post_edit.run_pytest_for_file', return_value=(False, "AssertionError")), \
             patch.dict('os.environ', {}, clear=True):

            allowed, output = enforce_test_policy("/project/src/module/core.py", "session-001")

            assert allowed is False
            assert any("[TEST-FAILED]" in line for line in output)

    def test_enforce_test_policy_passes_on_success(self, temp_dir):
        """T-008-6: テスト成功時パス"""
        tracker_file = temp_dir / "untested_files.json"

        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch('post_edit.check_test_exists', return_value=(True, "/tests/test_core.py")), \
             patch('post_edit.run_pytest_for_file', return_value=(True, "All tests passed")), \
             patch.dict('os.environ', {}, clear=True):

            allowed, output = enforce_test_policy("/project/src/module/core.py", "session-001")

            assert allowed is True
            assert any("[TEST-PASSED]" in line for line in output)

    def test_enforce_test_policy_skips_excluded_files(self):
        """除外パターンのファイルはスキップ"""
        # config/ 配下
        allowed, output = enforce_test_policy("/project/config/settings.py", "session-001")
        assert allowed is True
        assert len(output) == 0

        # __init__.py
        allowed, output = enforce_test_policy("/project/src/module/__init__.py", "session-001")
        assert allowed is True
        assert len(output) == 0

    def test_enforce_test_policy_bypass_skips_check(self, temp_dir):
        """T-008-7: バイパス環境変数設定時スキップ"""
        tracker_file = temp_dir / "untested_files.json"

        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch.dict('os.environ', {TEST_CHECK_BYPASS_ENV_VAR: "1"}):

            allowed, output = enforce_test_policy("/project/src/module/core.py", "session-001")

            assert allowed is True
            assert any("[TEST-CHECK-BYPASS]" in line for line in output)


# =============================================================================
# T-009: 統合テスト - E2Eシナリオ
# =============================================================================

class TestEnforceTestPolicyE2E:
    """enforce_test_policy E2Eシナリオテスト（T-009）"""

    def test_e2e_scenario_1_blocks_untested_file(self, temp_dir):
        """T-009-1: テストなしファイル編集 → ブロック"""
        # 実際にテストファイルがないことをシミュレート
        tracker_file = temp_dir / "untested_files.json"
        src_file = temp_dir / "src" / "core.py"
        src_file.parent.mkdir(parents=True)
        src_file.write_text("# core module")

        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch('post_edit.BASE_PATH', temp_dir), \
             patch.dict('os.environ', {}, clear=True):

            # check_test_existsは実際のfind_test_fileを呼ぶ
            allowed, output = enforce_test_policy(str(src_file), "e2e-session-001")

            assert allowed is False
            assert any("TEST-REQUIRED" in line for line in output)
            assert any("ACTION REQUIRED" in line for line in output)

    def test_e2e_scenario_2_passes_with_successful_test(self, temp_dir):
        """T-009-2: テストあり・成功 → パス"""
        tracker_file = temp_dir / "untested_files.json"

        # テストが存在し、成功することをシミュレート
        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch('post_edit.check_test_exists', return_value=(True, "/tests/test_core.py")), \
             patch('post_edit.run_pytest_for_file', return_value=(True, "1 passed")), \
             patch.dict('os.environ', {}, clear=True):

            allowed, output = enforce_test_policy("/project/src/module/core.py", "e2e-session-002")

            assert allowed is True
            assert any("[TEST-PASSED]" in line for line in output)

    def test_e2e_scenario_3_bypass_with_env_var(self, temp_dir):
        """T-009-3: バイパス環境変数設定 → パス"""
        tracker_file = temp_dir / "untested_files.json"

        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch.dict('os.environ', {TEST_CHECK_BYPASS_ENV_VAR: "1"}):

            # テストがなくてもバイパスでパス
            allowed, output = enforce_test_policy("/project/src/module/untested.py", "e2e-session-003")

            assert allowed is True
            assert any("[TEST-CHECK-BYPASS]" in line for line in output)
            assert any("skipping" in line.lower() for line in output)

    def test_e2e_scenario_4_excluded_pattern_passes(self):
        """T-009-4: 除外パターンファイル → パス"""
        # config/ ディレクトリ
        allowed, output = enforce_test_policy("/project/config/database.py", "e2e-session-004")
        assert allowed is True
        assert len(output) == 0

        # docs/ ディレクトリ
        allowed, output = enforce_test_policy("/project/docs/tutorial.py", "e2e-session-004")
        assert allowed is True
        assert len(output) == 0

        # __init__.py
        allowed, output = enforce_test_policy("/project/src/module/__init__.py", "e2e-session-004")
        assert allowed is True
        assert len(output) == 0

        # 非Pythonファイル
        allowed, output = enforce_test_policy("/project/src/README.md", "e2e-session-004")
        assert allowed is True
        assert len(output) == 0

    def test_e2e_full_flow_with_mocked_pytest(self, temp_dir):
        """完全なフローテスト（pytestモック）"""
        tracker_file = temp_dir / "untested_files.json"

        # Step 1: テストなし → ブロック
        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch('post_edit.check_test_exists', return_value=(False, None)), \
             patch.dict('os.environ', {}, clear=True):

            allowed, _ = enforce_test_policy("/project/src/new_module.py", "full-flow")
            assert allowed is False

        # Step 2: テスト追加後、失敗 → ブロック
        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch('post_edit.check_test_exists', return_value=(True, "/tests/test_new_module.py")), \
             patch('post_edit.run_pytest_for_file', return_value=(False, "1 failed")), \
             patch.dict('os.environ', {}, clear=True):

            allowed, _ = enforce_test_policy("/project/src/new_module.py", "full-flow")
            assert allowed is False

        # Step 3: テスト修正後、成功 → パス
        with patch('post_edit.UNTESTED_FILES_TRACKER', tracker_file), \
             patch('post_edit.check_test_exists', return_value=(True, "/tests/test_new_module.py")), \
             patch('post_edit.run_pytest_for_file', return_value=(True, "1 passed")), \
             patch.dict('os.environ', {}, clear=True):

            allowed, _ = enforce_test_policy("/project/src/new_module.py", "full-flow")
            assert allowed is True
