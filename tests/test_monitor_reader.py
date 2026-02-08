"""
test_monitor_reader.py - UX-004v4: monitor_reader.py のユニットテスト

テスト項目:
1. セッションID解決の3段フォールバック
2. ログファイル読み取りとJSONLinesパース
3. 優先度フィルタリング
4. count制限
5. セッション一覧表示
6. エラーハンドリング（ファイル未存在、空ファイル、JSON破損）
7. SystemExitキャッチ（argparseエラー時にexit code 0になること）
8. UX-004v4: 発話者検出
9. UX-004v4: タグ分類 (NOISE/SYSTEM/DEBUG)
10. UX-004v4: 反復抑制 (SuppressionState)
11. UX-004v4: 表示モード (default/verbose/show-system/debug/quiet)
"""

import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# monitor_reader.py をインポート
SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import monitor_reader


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def temp_log_dir(tmp_path):
    """テスト用のログディレクトリを作成"""
    log_dir = tmp_path / "logs" / "hooks"
    log_dir.mkdir(parents=True)
    return log_dir


@pytest.fixture
def sample_log_entries():
    """サンプルログエントリを返す"""
    return [
        {"timestamp": "2026-02-07T10:00:00", "tag": "[MISSION]", "message": "Mission loaded", "priority": "MEDIUM"},
        {"timestamp": "2026-02-07T10:01:00", "tag": "[BLOCKED]", "message": "Task blocked", "priority": "HIGH"},
        {"timestamp": "2026-02-07T10:02:00", "tag": "[OK]", "message": "All checks passed", "priority": "LOW"},
        {"timestamp": "2026-02-07T10:03:00", "tag": "[AUTO-DECOMPOSITION]", "message": "Task decomposed", "priority": "MEDIUM"},
        {"timestamp": "2026-02-07T10:04:00", "tag": "[ERROR]", "message": "Something failed", "priority": "HIGH"},
    ]


@pytest.fixture
def session_log_file(temp_log_dir, sample_log_entries):
    """サンプルログファイルを作成"""
    session_id = "test-session-001"
    log_file = temp_log_dir / f"{session_id}.log"
    with open(log_file, 'w') as f:
        for entry in sample_log_entries:
            f.write(json.dumps(entry) + "\n")
    return log_file, session_id


@pytest.fixture
def temp_session_file(tmp_path):
    """テスト用の .session/current.json を作成"""
    session_dir = tmp_path / ".session"
    session_dir.mkdir(parents=True)
    session_file = session_dir / "current.json"
    session_data = {"session_id": "fallback-session-123"}
    session_file.write_text(json.dumps(session_data))
    return session_file, tmp_path


# =============================================================================
# Test: セッションID解決の3段フォールバック
# =============================================================================

class TestResolveSessionId:
    """resolve_session_id() の3段フォールバックテスト"""

    def test_priority1_args_session_id(self):
        result = monitor_reader.resolve_session_id("arg-session-id")
        assert result == "arg-session-id"

    def test_priority1_args_overrides_env(self, monkeypatch):
        monkeypatch.setenv("CHAINCREW_SESSION_ID", "env-session-id")
        result = monitor_reader.resolve_session_id("arg-session-id")
        assert result == "arg-session-id"

    def test_priority2_env_chaincrew_session_id(self, monkeypatch, tmp_path):
        monkeypatch.delenv("CHAINCREW_SESSION_ID", raising=False)
        monkeypatch.delenv("SESSION_ID", raising=False)
        monkeypatch.setenv("CHAINCREW_SESSION_ID", "chaincrew-env-session")
        with patch.object(monitor_reader, 'get_project_root', return_value=tmp_path), \
             patch.object(monitor_reader, '_BRIDGE_AVAILABLE', False):
            result = monitor_reader.resolve_session_id(None)
        assert result == "chaincrew-env-session"

    def test_priority2_env_session_id(self, monkeypatch, tmp_path):
        monkeypatch.delenv("CHAINCREW_SESSION_ID", raising=False)
        monkeypatch.delenv("SESSION_ID", raising=False)
        monkeypatch.setenv("SESSION_ID", "legacy-env-session")
        with patch.object(monitor_reader, 'get_project_root', return_value=tmp_path), \
             patch.object(monitor_reader, '_BRIDGE_AVAILABLE', False):
            result = monitor_reader.resolve_session_id(None)
        assert result == "legacy-env-session"

    def test_priority2_chaincrew_overrides_session_id(self, monkeypatch, tmp_path):
        monkeypatch.setenv("CHAINCREW_SESSION_ID", "chaincrew-env")
        monkeypatch.setenv("SESSION_ID", "legacy-env")
        with patch.object(monitor_reader, 'get_project_root', return_value=tmp_path), \
             patch.object(monitor_reader, '_BRIDGE_AVAILABLE', False):
            result = monitor_reader.resolve_session_id(None)
        assert result == "chaincrew-env"

    def test_priority3_session_file_fallback(self, monkeypatch, temp_session_file):
        session_file, project_root = temp_session_file
        monkeypatch.delenv("CHAINCREW_SESSION_ID", raising=False)
        monkeypatch.delenv("SESSION_ID", raising=False)
        with patch.object(monitor_reader, 'get_project_root', return_value=project_root):
            result = monitor_reader.resolve_session_id(None)
        assert result == "fallback-session-123"

    def test_returns_none_when_no_source(self, monkeypatch, tmp_path):
        monkeypatch.delenv("CHAINCREW_SESSION_ID", raising=False)
        monkeypatch.delenv("SESSION_ID", raising=False)
        with patch.object(monitor_reader, 'get_project_root', return_value=tmp_path):
            result = monitor_reader.resolve_session_id(None)
        assert result is None

    def test_session_file_with_empty_session_id(self, monkeypatch, tmp_path):
        monkeypatch.delenv("CHAINCREW_SESSION_ID", raising=False)
        monkeypatch.delenv("SESSION_ID", raising=False)
        session_dir = tmp_path / ".session"
        session_dir.mkdir(parents=True)
        (session_dir / "current.json").write_text(json.dumps({"session_id": ""}))
        with patch.object(monitor_reader, 'get_project_root', return_value=tmp_path):
            result = monitor_reader.resolve_session_id(None)
        assert result is None

    def test_session_file_invalid_json(self, monkeypatch, tmp_path):
        monkeypatch.delenv("CHAINCREW_SESSION_ID", raising=False)
        monkeypatch.delenv("SESSION_ID", raising=False)
        session_dir = tmp_path / ".session"
        session_dir.mkdir(parents=True)
        (session_dir / "current.json").write_text("{broken json")
        with patch.object(monitor_reader, 'get_project_root', return_value=tmp_path):
            result = monitor_reader.resolve_session_id(None)
        assert result is None


# =============================================================================
# Test: ログファイル読み取りとJSONLinesパース
# =============================================================================

class TestReadLog:

    def test_reads_valid_jsonlines(self, temp_log_dir, sample_log_entries, capsys):
        session_id = "test-read-001"
        log_file = temp_log_dir / f"{session_id}.log"
        with open(log_file, 'w') as f:
            for entry in sample_log_entries:
                f.write(json.dumps(entry) + "\n")
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, None, None)
        captured = capsys.readouterr()
        assert f"Session: {session_id}" in captured.out
        assert "Entries: 5" in captured.out
        assert "[MISSION]" in captured.out
        assert "[BLOCKED]" in captured.out
        assert "Mission loaded" in captured.out

    def test_skips_invalid_json_lines(self, temp_log_dir, capsys):
        session_id = "test-skip-bad"
        log_file = temp_log_dir / f"{session_id}.log"
        log_file.write_text(
            '{"timestamp":"2026-02-07T10:00:00","tag":"[OK]","message":"good","priority":"MEDIUM"}\n'
            'THIS IS NOT JSON\n'
            '{"timestamp":"2026-02-07T10:01:00","tag":"[INFO]","message":"also good","priority":"MEDIUM"}\n'
        )
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, None, None)
        captured = capsys.readouterr()
        assert "Entries: 2" in captured.out
        assert "good" in captured.out
        assert "also good" in captured.out

    def test_all_lines_invalid(self, temp_log_dir, capsys):
        session_id = "test-all-bad"
        log_file = temp_log_dir / f"{session_id}.log"
        log_file.write_text("not json 1\nnot json 2\n")
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, None, None)
        captured = capsys.readouterr()
        assert "No valid log entries" in captured.out

    def test_empty_lines_skipped(self, temp_log_dir, capsys):
        session_id = "test-empty-lines"
        log_file = temp_log_dir / f"{session_id}.log"
        log_file.write_text(
            '\n\n'
            '{"timestamp":"2026-02-07T10:00:00","tag":"[OK]","message":"single","priority":"LOW"}\n'
            '\n'
        )
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, None, None)
        captured = capsys.readouterr()
        assert "Entries: 1" in captured.out


# =============================================================================
# Test: 優先度フィルタリング
# =============================================================================

class TestPriorityFilter:

    def test_filter_high_only(self, temp_log_dir, sample_log_entries, capsys):
        session_id = "test-filter-high"
        log_file = temp_log_dir / f"{session_id}.log"
        with open(log_file, 'w') as f:
            for entry in sample_log_entries:
                f.write(json.dumps(entry) + "\n")
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, ["HIGH"], None)
        captured = capsys.readouterr()
        assert "Entries: 2" in captured.out
        assert "[BLOCKED]" in captured.out
        assert "[ERROR]" in captured.out
        assert "[OK]" not in captured.out

    def test_filter_low_only(self, temp_log_dir, sample_log_entries, capsys):
        session_id = "test-filter-low"
        log_file = temp_log_dir / f"{session_id}.log"
        with open(log_file, 'w') as f:
            for entry in sample_log_entries:
                f.write(json.dumps(entry) + "\n")
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, ["LOW"], None, verbose=True)
        captured = capsys.readouterr()
        assert "Entries: 1" in captured.out
        assert "All checks passed" in captured.out

    def test_filter_multiple_priorities(self, temp_log_dir, sample_log_entries, capsys):
        session_id = "test-filter-multi"
        log_file = temp_log_dir / f"{session_id}.log"
        with open(log_file, 'w') as f:
            for entry in sample_log_entries:
                f.write(json.dumps(entry) + "\n")
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, ["HIGH", "MEDIUM"], None)
        captured = capsys.readouterr()
        assert "Entries: 4" in captured.out

    def test_filter_no_match(self, temp_log_dir, capsys):
        session_id = "test-filter-none"
        log_file = temp_log_dir / f"{session_id}.log"
        log_file.write_text(
            '{"timestamp":"2026-02-07T10:00:00","tag":"[OK]","message":"ok","priority":"LOW"}\n'
        )
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, ["HIGH"], None)
        captured = capsys.readouterr()
        assert "No entries matching priority filter" in captured.out

    def test_filter_case_insensitive(self, temp_log_dir, capsys):
        session_id = "test-filter-case"
        log_file = temp_log_dir / f"{session_id}.log"
        log_file.write_text(
            '{"timestamp":"2026-02-07T10:00:00","tag":"[ERROR]","message":"err","priority":"high"}\n'
        )
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, ["HIGH"], None)
        captured = capsys.readouterr()
        assert "Entries: 1" in captured.out

    def test_entry_without_priority_defaults_medium(self, temp_log_dir, capsys):
        session_id = "test-default-priority"
        log_file = temp_log_dir / f"{session_id}.log"
        log_file.write_text(
            '{"timestamp":"2026-02-07T10:00:00","tag":"[INFO]","message":"no priority"}\n'
        )
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, ["MEDIUM"], None)
        captured = capsys.readouterr()
        assert "Entries: 1" in captured.out
        assert "no priority" in captured.out


# =============================================================================
# Test: count制限
# =============================================================================

class TestCountLimit:

    def test_count_limits_output(self, temp_log_dir, sample_log_entries, capsys):
        session_id = "test-count-limit"
        log_file = temp_log_dir / f"{session_id}.log"
        with open(log_file, 'w') as f:
            for entry in sample_log_entries:
                f.write(json.dumps(entry) + "\n")
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, None, 2)
        captured = capsys.readouterr()
        assert "Entries: 2" in captured.out
        assert "[ERROR]" in captured.out
        assert "[AUTO-DECOMPOSITION]" in captured.out
        assert "[MISSION]" not in captured.out

    def test_count_larger_than_entries(self, temp_log_dir, sample_log_entries, capsys):
        session_id = "test-count-large"
        log_file = temp_log_dir / f"{session_id}.log"
        with open(log_file, 'w') as f:
            for entry in sample_log_entries:
                f.write(json.dumps(entry) + "\n")
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, None, 100)
        captured = capsys.readouterr()
        assert "Entries: 5" in captured.out

    def test_count_zero_shows_all(self, temp_log_dir, sample_log_entries, capsys):
        session_id = "test-count-zero"
        log_file = temp_log_dir / f"{session_id}.log"
        with open(log_file, 'w') as f:
            for entry in sample_log_entries:
                f.write(json.dumps(entry) + "\n")
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, None, 0)
        captured = capsys.readouterr()
        assert "Entries: 5" in captured.out

    def test_count_with_filter(self, temp_log_dir, sample_log_entries, capsys):
        session_id = "test-count-filter"
        log_file = temp_log_dir / f"{session_id}.log"
        with open(log_file, 'w') as f:
            for entry in sample_log_entries:
                f.write(json.dumps(entry) + "\n")
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, ["HIGH"], 1)
        captured = capsys.readouterr()
        assert "Entries: 1" in captured.out
        assert "[ERROR]" in captured.out


# =============================================================================
# Test: セッション一覧表示
# =============================================================================

class TestListSessions:

    def test_list_with_sessions(self, temp_log_dir, capsys):
        (temp_log_dir / "session-abc-123.log").write_text(
            '{"timestamp":"2026-02-07T10:00:00","tag":"[OK]","message":"test"}\n'
        )
        (temp_log_dir / "session-def-456.log").write_text(
            '{"timestamp":"2026-02-07T11:00:00","tag":"[OK]","message":"test2"}\n'
        )
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            with patch.object(monitor_reader, 'resolve_session_id', return_value="session-abc-123"):
                monitor_reader.list_sessions()
        captured = capsys.readouterr()
        assert "Available Sessions" in captured.out
        assert "session-abc-123" in captured.out
        assert "session-def-456" in captured.out
        assert "* = Current session" in captured.out

    def test_list_no_log_dir(self, tmp_path, capsys):
        nonexistent = tmp_path / "no-such-dir"
        with patch.object(monitor_reader, 'get_log_dir', return_value=nonexistent):
            monitor_reader.list_sessions()
        captured = capsys.readouterr()
        assert "Log directory not found" in captured.out

    def test_list_empty_log_dir(self, temp_log_dir, capsys):
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.list_sessions()
        captured = capsys.readouterr()
        assert "No log files found" in captured.out


# =============================================================================
# Test: エラーハンドリング
# =============================================================================

class TestErrorHandling:

    def test_file_not_found(self, temp_log_dir, capsys):
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log("nonexistent-session", None, None)
        captured = capsys.readouterr()
        assert "Log file not found for session: nonexistent-session" in captured.out
        assert "--list" in captured.out

    def test_empty_file(self, temp_log_dir, capsys):
        session_id = "test-empty"
        (temp_log_dir / f"{session_id}.log").write_text("")
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, None, None)
        captured = capsys.readouterr()
        assert "No log entries for session" in captured.out

    def test_corrupted_json_file(self, temp_log_dir, capsys):
        session_id = "test-corrupt"
        (temp_log_dir / f"{session_id}.log").write_text(
            "not a json line\n{broken: json}\nanother bad line\n"
        )
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, None, None)
        captured = capsys.readouterr()
        assert "No valid log entries" in captured.out

    def test_no_session_id_found(self, monkeypatch, tmp_path, capsys):
        monkeypatch.delenv("CHAINCREW_SESSION_ID", raising=False)
        monkeypatch.delenv("SESSION_ID", raising=False)
        with patch.object(monitor_reader, 'get_project_root', return_value=tmp_path):
            with patch('sys.argv', ['monitor_reader.py']):
                monitor_reader.main()
        captured = capsys.readouterr()
        assert "No session ID found" in captured.out


# =============================================================================
# Test: SystemExitキャッチ（exit code 0）
# =============================================================================

class TestSystemExitCatch:

    def test_invalid_args_exit_code_0(self):
        script_path = SCRIPTS_DIR / "monitor_reader.py"
        result = subprocess.run(
            [sys.executable, str(script_path), "--invalid-option"],
            capture_output=True, text=True, timeout=10,
        )
        assert result.returncode == 0

    def test_normal_execution_exit_code_0(self, monkeypatch):
        script_path = SCRIPTS_DIR / "monitor_reader.py"
        env = os.environ.copy()
        env.pop("CHAINCREW_SESSION_ID", None)
        env.pop("SESSION_ID", None)
        result = subprocess.run(
            [sys.executable, str(script_path)],
            capture_output=True, text=True, timeout=10, env=env,
        )
        assert result.returncode == 0

    def test_list_mode_exit_code_0(self):
        script_path = SCRIPTS_DIR / "monitor_reader.py"
        result = subprocess.run(
            [sys.executable, str(script_path), "--list"],
            capture_output=True, text=True, timeout=10,
        )
        assert result.returncode == 0

    def test_help_flag_exit_code_0(self):
        script_path = SCRIPTS_DIR / "monitor_reader.py"
        result = subprocess.run(
            [sys.executable, str(script_path), "--help"],
            capture_output=True, text=True, timeout=10,
        )
        assert result.returncode == 0

    def test_count_negative_exit_code_0(self):
        script_path = SCRIPTS_DIR / "monitor_reader.py"
        result = subprocess.run(
            [sys.executable, str(script_path), "--count", "abc"],
            capture_output=True, text=True, timeout=10,
        )
        assert result.returncode == 0


# =============================================================================
# Test: タイムスタンプ表示
# =============================================================================

class TestTimestampDisplay:

    def test_iso_format_timestamp(self, temp_log_dir, capsys):
        session_id = "test-timestamp"
        log_file = temp_log_dir / f"{session_id}.log"
        log_file.write_text(
            '{"timestamp":"2026-02-07T14:30:45","tag":"[MISSION]","message":"test","priority":"MEDIUM"}\n'
        )
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, None, None)
        captured = capsys.readouterr()
        assert "14:30:45" in captured.out

    def test_missing_timestamp(self, temp_log_dir, capsys):
        session_id = "test-no-ts"
        log_file = temp_log_dir / f"{session_id}.log"
        log_file.write_text(
            '{"tag":"[INFO]","message":"no timestamp","priority":"MEDIUM"}\n'
        )
        with patch.object(monitor_reader, 'get_log_dir', return_value=temp_log_dir):
            monitor_reader.read_log(session_id, None, None)
        captured = capsys.readouterr()
        assert "no timestamp" in captured.out
        assert "Entries: 1" in captured.out


# =============================================================================
# Test: format_entry UX-004v4 フォーマット（発話者ラベル付き）
# =============================================================================

class TestFormatEntry:
    """format_entry() のフォーマットテスト (UX-004v4: 発話者ラベル付き)"""

    def test_format_fallback_tag(self):
        """未知タグ: SYS + 汎用フォーマット"""
        entry = {
            "timestamp": "2026-02-07T14:30:45",
            "tag": "[BLOCKED]",
            "message": "Task blocked",
            "priority": "HIGH",
        }
        result = monitor_reader.format_entry(entry)
        assert "14:30:45" in result
        assert "SYS" in result
        assert "[BLOCKED]" in result
        assert "Task blocked" in result

    def test_format_entry_medium_priority(self):
        """MEDIUM優先度: SYS + 汎用フォーマット"""
        entry = {
            "timestamp": "2026-02-07T09:15:00",
            "tag": "[MISSION]",
            "message": "Mission loaded",
            "priority": "MEDIUM",
        }
        result = monitor_reader.format_entry(entry)
        assert "09:15:00" in result
        assert "SYS" in result
        assert "[MISSION]" in result
        assert "Mission loaded" in result

    def test_format_entry_low_priority_hidden(self):
        """LOW優先度（非コンテンツ）: デフォルトで非表示"""
        entry = {
            "timestamp": "2026-02-07T23:59:59",
            "tag": "[OK]",
            "message": "All checks passed",
            "priority": "LOW",
        }
        result_default = monitor_reader.format_entry(entry)
        assert result_default is None

        result_verbose = monitor_reader.format_entry(entry, verbose=True)
        assert result_verbose is not None
        assert "SYS" in result_verbose
        assert "All checks passed" in result_verbose

    def test_format_entry_bash_speaker_ai(self):
        """[BASH]タグ: 発話者=AI, $プレフィックス"""
        entry = {
            "timestamp": "2026-02-07T10:00:00",
            "tag": "[BASH]",
            "message": "Run tests: pytest -v",
            "priority": "MEDIUM",
        }
        result = monitor_reader.format_entry(entry)
        assert "AI" in result
        assert "$ Run tests" in result

    def test_format_entry_edit_speaker_ai(self):
        """[EDIT]タグ: 発話者=AI, +プレフィックス"""
        entry = {
            "timestamp": "2026-02-07T10:00:00",
            "tag": "[EDIT]",
            "message": "Fix: main.py",
            "priority": "MEDIUM",
        }
        result = monitor_reader.format_entry(entry)
        assert "AI" in result
        assert "+ Fix: main.py" in result

    def test_format_entry_user_speaker_you(self):
        """[USER]タグ (通常入力): 発話者=YOU"""
        entry = {
            "timestamp": "2026-02-07T10:00:00",
            "tag": "[USER]",
            "message": "タスク一覧を教えてください",
            "priority": "MEDIUM",
        }
        result = monitor_reader.format_entry(entry)
        assert "YOU" in result
        assert ">> タスク一覧を教えてください" in result

    def test_format_entry_task_notification_speaker(self):
        """[USER]タグ (task-notification): 発話者=エージェント名"""
        entry = {
            "timestamp": "2026-02-07T10:00:00",
            "tag": "[USER]",
            "message": '<task-notification> <task-id>abc</task-id> <status>completed</status> <summary>Agent "UX-004v3 P2 UX designer" completed</summary>',
            "priority": "MEDIUM",
        }
        result = monitor_reader.format_entry(entry)
        assert "designer" in result
        assert "完了" in result

    def test_format_entry_task_speaker(self):
        """[TASK]タグ: @ プレフィックス"""
        entry = {
            "timestamp": "2026-02-07T15:00:00",
            "tag": "[TASK]",
            "message": "Subagent completed",
            "priority": "MEDIUM",
            "metadata": {"task_id": "UX-004v3"},
        }
        result = monitor_reader.format_entry(entry)
        assert "AI" in result
        assert "@ Subagent completed" in result

    def test_format_entry_comply_hidden_default(self):
        """[COMPLY]タグ: SYSTEM_TAGSのためデフォルト非表示"""
        entry = {
            "timestamp": "2026-02-07T10:00:00",
            "tag": "[COMPLY]",
            "message": "チーム編成が必要です",
            "priority": "MEDIUM",
        }
        result_default = monitor_reader.format_entry(entry)
        assert result_default is None

        result_system = monitor_reader.format_entry(entry, mode='show-system')
        assert result_system is not None
        assert "SYS" in result_system
        assert "!! チーム編成が必要です" in result_system

    def test_format_entry_hook_fired_debug_only(self):
        """[HOOK-FIRED]タグ: DEBUG_TAGSのため--debugのみ表示"""
        entry = {
            "timestamp": "2026-02-07T16:00:00",
            "tag": "[HOOK-FIRED]",
            "message": "hook=inject_context",
            "priority": "LOW",
        }
        assert monitor_reader.format_entry(entry) is None
        assert monitor_reader.format_entry(entry, verbose=True) is None
        assert monitor_reader.format_entry(entry, mode='show-system') is None

        result_debug = monitor_reader.format_entry(entry, mode='debug')
        assert result_debug is not None
        assert "SYS" in result_debug
        assert "[HOOK-FIRED]" in result_debug

    def test_format_entry_phase_show_system(self):
        """[PHASE]タグ: SYSTEM_TAGSのため--show-system以上で表示"""
        entry = {
            "timestamp": "2026-02-07T10:00:00",
            "tag": "[PHASE]",
            "message": "現在のフェーズ: recovery",
            "priority": "MEDIUM",
        }
        assert monitor_reader.format_entry(entry) is None
        result = monitor_reader.format_entry(entry, mode='show-system')
        assert result is not None
        assert "---" in result
        assert "--- 現在のフェーズ: recovery ---" in result

    def test_format_entry_owner_alert(self):
        """[OWNER-ALERT]タグ: 常に表示、SYS発話者"""
        entry = {
            "timestamp": "2026-02-07T10:00:00",
            "tag": "[OWNER-ALERT]",
            "message": "違反が5回以上繰り返されています",
            "priority": "HIGH",
        }
        result = monitor_reader.format_entry(entry)
        assert result is not None
        assert "SYS" in result
        assert "!! 違反が5回以上繰り返されています" in result

    def test_format_entry_escalation(self):
        """[ESCALATION]タグ: 常に表示、ESCALATION:プレフィックス"""
        entry = {
            "timestamp": "2026-02-07T10:00:00",
            "tag": "[ESCALATION]",
            "message": "3回目の違反",
            "priority": "HIGH",
        }
        result = monitor_reader.format_entry(entry)
        assert "SYS" in result
        assert "!! ESCALATION: 3回目の違反" in result

    def test_format_entry_missing_fields(self):
        """フィールド欠損時のフォールバック"""
        result_empty = monitor_reader.format_entry({})
        assert result_empty is not None
        assert "SYS" in result_empty

        result_no_ts_v = monitor_reader.format_entry({
            "tag": "[WARN]",
            "message": "no timestamp",
            "priority": "LOW",
        }, verbose=True)
        assert "no timestamp" in result_no_ts_v

    def test_format_entry_quiet_mode(self):
        """quietモード: QUIET_TAGSのみ表示"""
        alert = {
            "timestamp": "2026-02-07T10:00:00",
            "tag": "[OWNER-ALERT]",
            "message": "alert",
            "priority": "HIGH",
        }
        assert monitor_reader.format_entry(alert, quiet=True) is not None

        info = {
            "timestamp": "2026-02-07T10:00:00",
            "tag": "[MISSION]",
            "message": "loaded",
            "priority": "MEDIUM",
        }
        assert monitor_reader.format_entry(info, quiet=True) is None


# =============================================================================
# Test: 発話者検出 (UX-004v4)
# =============================================================================

class TestSpeakerDetection:

    def test_user_tag_normal(self):
        entry = {"tag": "[USER]", "message": "hello"}
        assert monitor_reader._detect_speaker(entry) == "YOU"

    def test_user_tag_task_notification(self):
        entry = {
            "tag": "[USER]",
            "message": '<task-notification><summary>Agent "My Designer" completed</summary>',
        }
        assert monitor_reader._detect_speaker(entry) == "designer"

    def test_user_tag_task_notification_review(self):
        """review → reviewer に補正"""
        entry = {
            "tag": "[USER]",
            "message": '<task-notification><summary>Agent "UX-004v3 P2.5 design review" completed</summary>',
        }
        assert monitor_reader._detect_speaker(entry) == "reviewer"

    def test_user_tag_task_notification_execution(self):
        """execution → tester に補正"""
        entry = {
            "tag": "[USER]",
            "message": '<task-notification><summary>Agent "P5 test execution" completed</summary>',
        }
        assert monitor_reader._detect_speaker(entry) == "tester"

    def test_bash_tag(self):
        entry = {"tag": "[BASH]", "message": "ls"}
        assert monitor_reader._detect_speaker(entry) == "AI"

    def test_edit_tag(self):
        entry = {"tag": "[EDIT]", "message": "fix"}
        assert monitor_reader._detect_speaker(entry) == "AI"

    def test_task_tag_main(self):
        entry = {"tag": "[TASK]", "message": "run", "metadata": {"actor": "main"}}
        assert monitor_reader._detect_speaker(entry) == "AI"

    def test_task_tag_custom_actor(self):
        entry = {"tag": "[TASK]", "message": "run", "metadata": {"actor": "uxデザイナー（researcher）"}}
        speaker = monitor_reader._detect_speaker(entry)
        # 最後のトークン: "（researcher）" → shortened
        assert speaker != "AI"

    def test_flow_tag(self):
        entry = {"tag": "[FLOW]", "message": "start"}
        assert monitor_reader._detect_speaker(entry) == "---"

    def test_session_switch_tag(self):
        entry = {"tag": "[SESSION-SWITCH]", "message": ""}
        assert monitor_reader._detect_speaker(entry) == "---"

    def test_content_tags(self):
        for tag in ["[TASK-PROMPT]", "[BASH-OUTPUT]", "[EDIT-DIFF]"]:
            entry = {"tag": tag, "message": "content"}
            assert monitor_reader._detect_speaker(entry) == "---"

    def test_sys_default(self):
        entry = {"tag": "[COMPLY]", "message": "rule"}
        assert monitor_reader._detect_speaker(entry) == "SYS"

    def test_unknown_tag(self):
        entry = {"tag": "[UNKNOWN]", "message": "?"}
        assert monitor_reader._detect_speaker(entry) == "SYS"


# =============================================================================
# Test: タグ分類 (UX-004v4)
# =============================================================================

class TestTagClassification:
    """NOISE_TAGS, SYSTEM_TAGS, DEBUG_TAGSの重複がないこと"""

    def test_no_overlap_noise_system(self):
        overlap = monitor_reader.NOISE_TAGS & monitor_reader.SYSTEM_TAGS
        assert overlap == set(), f"NOISE_TAGS and SYSTEM_TAGS overlap: {overlap}"

    def test_no_overlap_noise_debug(self):
        overlap = monitor_reader.NOISE_TAGS & monitor_reader.DEBUG_TAGS
        assert overlap == set(), f"NOISE_TAGS and DEBUG_TAGS overlap: {overlap}"

    def test_no_overlap_system_debug(self):
        overlap = monitor_reader.SYSTEM_TAGS & monitor_reader.DEBUG_TAGS
        assert overlap == set(), f"SYSTEM_TAGS and DEBUG_TAGS overlap: {overlap}"

    def test_comply_in_system_not_noise(self):
        assert "[COMPLY]" in monitor_reader.SYSTEM_TAGS
        assert "[COMPLY]" not in monitor_reader.NOISE_TAGS

    def test_hook_fired_in_debug(self):
        assert "[HOOK-FIRED]" in monitor_reader.DEBUG_TAGS

    def test_integrity_violation_in_system(self):
        assert "[INTEGRITY-VIOLATION]" in monitor_reader.SYSTEM_TAGS


# =============================================================================
# Test: 反復抑制 SuppressionState (UX-004v4)
# =============================================================================

class TestSuppressionState:

    def test_60s_window_suppresses_duplicate(self):
        """同一メッセージが60秒以内に再出現 → 抑制"""
        state = monitor_reader.SuppressionState()
        entry1 = {"timestamp": "2026-02-07T10:00:00", "tag": "[COMPLY]", "message": "team needed", "source": "inject_context"}
        entry2 = {"timestamp": "2026-02-07T10:00:30", "tag": "[COMPLY]", "message": "team needed", "source": "inject_context"}
        assert state.should_suppress(entry1, 'default') is False
        assert state.should_suppress(entry2, 'default') is True

    def test_60s_window_allows_after_60s(self):
        """60秒経過後は再表示"""
        state = monitor_reader.SuppressionState()
        entry1 = {"timestamp": "2026-02-07T10:00:00", "tag": "[COMPLY]", "message": "team needed", "source": "x"}
        entry2 = {"timestamp": "2026-02-07T10:01:01", "tag": "[COMPLY]", "message": "team needed", "source": "x"}
        assert state.should_suppress(entry1, 'default') is False
        assert state.should_suppress(entry2, 'default') is False

    def test_owner_alert_state_change(self):
        """OWNER-ALERT: 同一メッセージ → 抑制、異なるメッセージ → 表示"""
        state = monitor_reader.SuppressionState()
        e1 = {"tag": "[OWNER-ALERT]", "message": "violation 5x"}
        e2 = {"tag": "[OWNER-ALERT]", "message": "violation 5x"}
        e3 = {"tag": "[OWNER-ALERT]", "message": "new violation"}
        assert state.should_suppress(e1, 'default') is False
        assert state.should_suppress(e2, 'default') is True
        assert state.should_suppress(e3, 'default') is False

    def test_phase_first_time_only(self):
        """PHASE: 同一メッセージは初回のみ"""
        state = monitor_reader.SuppressionState()
        e1 = {"tag": "[PHASE]", "message": "recovery"}
        e2 = {"tag": "[PHASE]", "message": "recovery"}
        e3 = {"tag": "[PHASE]", "message": "implementation"}
        assert state.should_suppress(e1, 'default') is False
        assert state.should_suppress(e2, 'default') is True
        assert state.should_suppress(e3, 'default') is False

    def test_strategy_warn_first_time_only(self):
        """STRATEGY_WARN: 同一rule_idは初回のみ"""
        state = monitor_reader.SuppressionState()
        e1 = {"tag": "[STRATEGY_WARN]", "message": "Consecutive exclamation marks (exclamation_excess, MEDIUM)"}
        e2 = {"tag": "[STRATEGY_WARN]", "message": "Consecutive exclamation marks (exclamation_excess, MEDIUM)"}
        e3 = {"tag": "[STRATEGY_WARN]", "message": "AI-sounding questions (rhetorical_question, MEDIUM)"}
        assert state.should_suppress(e1, 'default') is False
        assert state.should_suppress(e2, 'default') is True
        assert state.should_suppress(e3, 'default') is False

    def test_decomposition_hint_empty_suppressed(self):
        """DECOMPOSITION_HINT: 空メッセージは抑制"""
        state = monitor_reader.SuppressionState()
        empty = {"tag": "[DECOMPOSITION_HINT]", "message": ""}
        nonempty = {"tag": "[DECOMPOSITION_HINT]", "message": "hint text"}
        assert state.should_suppress(empty, 'default') is True
        assert state.should_suppress(nonempty, 'default') is False

    def test_debug_mode_no_suppression(self):
        """debugモード: 一切抑制しない"""
        state = monitor_reader.SuppressionState()
        e1 = {"tag": "[PHASE]", "message": "recovery"}
        e2 = {"tag": "[PHASE]", "message": "recovery"}
        assert state.should_suppress(e1, 'debug') is False
        assert state.should_suppress(e2, 'debug') is False

    def test_session_switch_resets_state(self):
        """SESSION-SWITCH: 抑制状態をリセット"""
        state = monitor_reader.SuppressionState()
        e1 = {"tag": "[PHASE]", "message": "recovery"}
        assert state.should_suppress(e1, 'default') is False
        assert state.should_suppress(e1, 'default') is True  # suppressed

        switch = {"tag": "[SESSION-SWITCH]", "message": ""}
        assert state.should_suppress(switch, 'default') is False  # not suppressed

        assert state.should_suppress(e1, 'default') is False  # reset, shows again


# =============================================================================
# Test: 表示モード (UX-004v4)
# =============================================================================

class TestDisplayModes:

    def test_default_hides_system_tags(self):
        """defaultモード: SYSTEM_TAGS非表示"""
        for tag in ["[COMPLY]", "[PROHIBITED]", "[PENDING-TASK]", "[PHASE]"]:
            entry = {"tag": tag, "message": "test", "priority": "MEDIUM"}
            assert monitor_reader.format_entry(entry) is None

    def test_default_hides_debug_tags(self):
        """defaultモード: DEBUG_TAGS非表示"""
        for tag in ["[HOOK-FIRED]", "[CTX]", "[CUMULATIVE-BLOCK]"]:
            entry = {"tag": tag, "message": "test", "priority": "LOW"}
            assert monitor_reader.format_entry(entry) is None

    def test_default_shows_action_tags(self):
        """defaultモード: アクションタグは表示"""
        for tag, expected in [("[BASH]", "$"), ("[EDIT]", "+"), ("[TASK]", "@")]:
            entry = {"tag": tag, "message": "action", "priority": "MEDIUM"}
            result = monitor_reader.format_entry(entry)
            assert result is not None
            assert expected in result

    def test_verbose_shows_noise_tags(self):
        """verboseモード: NOISE_TAGS表示"""
        entry = {"tag": "[STRATEGY_WARN]", "message": "warn (rule1, MEDIUM)", "priority": "MEDIUM"}
        assert monitor_reader.format_entry(entry) is None
        result = monitor_reader.format_entry(entry, verbose=True)
        assert result is not None

    def test_verbose_hides_debug_tags(self):
        """verboseモード: DEBUG_TAGSは非表示"""
        entry = {"tag": "[HOOK-FIRED]", "message": "test", "priority": "LOW"}
        assert monitor_reader.format_entry(entry, verbose=True) is None

    def test_show_system_shows_system_tags(self):
        """show-systemモード: SYSTEM_TAGS表示"""
        entry = {"tag": "[COMPLY]", "message": "compliance", "priority": "MEDIUM"}
        result = monitor_reader.format_entry(entry, mode='show-system')
        assert result is not None
        assert "SYS" in result

    def test_show_system_hides_debug_tags(self):
        """show-systemモード: DEBUG_TAGSは非表示"""
        entry = {"tag": "[HOOK-FIRED]", "message": "test", "priority": "LOW"}
        assert monitor_reader.format_entry(entry, mode='show-system') is None

    def test_debug_shows_everything(self):
        """debugモード: 全タグ表示"""
        for tag in ["[HOOK-FIRED]", "[CTX]", "[COMPLY]", "[BASH]", "[OWNER-ALERT]"]:
            entry = {"tag": tag, "message": "test", "priority": "LOW"}
            result = monitor_reader.format_entry(entry, mode='debug')
            assert result is not None, f"{tag} should be visible in debug mode"

    def test_quiet_only_shows_quiet_tags(self):
        """quietモード: QUIET_TAGSのみ"""
        alert = {"tag": "[OWNER-ALERT]", "message": "alert", "priority": "HIGH"}
        assert monitor_reader.format_entry(alert, quiet=True) is not None

        bash = {"tag": "[BASH]", "message": "cmd", "priority": "MEDIUM"}
        assert monitor_reader.format_entry(bash, quiet=True) is None


# =============================================================================
# Test: エージェント名抽出 (UX-004v4)
# =============================================================================

class TestAgentNameExtraction:

    def test_extract_agent_name_standard(self):
        msg = '<summary>Agent "UX-004v3 P2 UX designer" completed</summary>'
        assert monitor_reader._extract_agent_name(msg) == "designer"

    def test_extract_agent_name_review(self):
        msg = '<summary>Agent "P2.5 design review" completed</summary>'
        assert monitor_reader._extract_agent_name(msg) == "reviewer"

    def test_extract_agent_name_execution(self):
        msg = '<summary>Agent "P5 test execution" completed</summary>'
        assert monitor_reader._extract_agent_name(msg) == "tester"

    def test_extract_agent_name_no_summary(self):
        msg = "no summary tag here"
        assert monitor_reader._extract_agent_name(msg) is None

    def test_extract_agent_name_no_agent_pattern(self):
        msg = '<summary>Some other format</summary>'
        assert monitor_reader._extract_agent_name(msg) is None

    def test_shorten_name_long(self):
        assert len(monitor_reader._shorten_name("a" * 20)) <= 12

    def test_shorten_name_empty(self):
        assert monitor_reader._shorten_name("") == "agent"
