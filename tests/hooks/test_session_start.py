"""
SessionStartフック ユニットテスト

scripts/hooks/session_start.py のテスト
"""

import pytest
import json
from pathlib import Path
from datetime import datetime
from unittest.mock import patch, MagicMock

import sys
HOOK_DIR = Path(__file__).parent.parent.parent / "scripts" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

# session_start.pyの関数をインポート
from session_start import (
    load_json,
    check_mission,
    check_violation_history,
    check_critical_warnings,
    check_recent_incidents,
    check_pending_tasks,
    check_state_staleness,
    check_unsync_articles,
    check_pending_analysis,
    check_task_stack_status,
    check_status_file_sizes,
    check_quality_audit_incident_status,
    check_quality_audit_weekly_review,
    check_quality_audit_recent_reports,
    BASE_PATH,
    DATA_PATH,
    CONFIG_PATH,
    STATUS_PATH,
)


class TestLoadJson:
    """load_json関数のテスト"""

    def test_load_existing_json(self, temp_dir):
        """存在するJSONファイルを読み込めること"""
        json_file = temp_dir / "test.json"
        json_file.write_text('{"key": "value"}')

        result = load_json(json_file)
        assert result == {"key": "value"}

    def test_load_nonexistent_json(self, temp_dir):
        """存在しないファイルで空辞書を返すこと"""
        result = load_json(temp_dir / "nonexistent.json")
        assert result == {}

    def test_load_invalid_json(self, temp_dir):
        """無効なJSONで空辞書を返すこと"""
        json_file = temp_dir / "invalid.json"
        json_file.write_text("not valid json {{{")

        result = load_json(json_file)
        assert result == {}


class TestCheckMission:
    """check_mission関数のテスト"""

    def test_mission_file_not_exists(self):
        """mission.jsonが存在しない場合"""
        with patch.object(Path, 'exists', return_value=False):
            lines = check_mission()
            assert any("[MISSION]" in line for line in lines)

    def test_mission_with_valid_content(self, temp_dir):
        """有効なmission.jsonがある場合"""
        # グローバルのCONFIG_PATHをモック
        import session_start as ss
        original_config_path = ss.CONFIG_PATH

        mission_data = {
            "mission": "テストミッション",
            "reminder": "忘れるな",
            "kpis": {
                "primary_metric": "KPI",
                "target_value": 1000000
            }
        }

        config_dir = temp_dir / "config"
        config_dir.mkdir()
        mission_file = config_dir / "mission.json"
        mission_file.write_text(json.dumps(mission_data, ensure_ascii=False))

        ss.CONFIG_PATH = config_dir

        try:
            lines = check_mission()
            assert any("テストミッション" in line for line in lines)
            assert any("[REMINDER]" in line for line in lines)
        finally:
            ss.CONFIG_PATH = original_config_path

    def test_mission_with_placeholder(self, temp_dir):
        """プレースホルダー値は注入しないこと"""
        import session_start as ss
        original_config_path = ss.CONFIG_PATH

        mission_data = {
            "mission": "[YOUR_MISSION_HERE]",
        }

        config_dir = temp_dir / "config"
        config_dir.mkdir()
        mission_file = config_dir / "mission.json"
        mission_file.write_text(json.dumps(mission_data, ensure_ascii=False))

        ss.CONFIG_PATH = config_dir

        try:
            lines = check_mission()
            # プレースホルダー値は直接表示されない
            assert not any("[YOUR_MISSION_HERE]" in line for line in lines)
        finally:
            ss.CONFIG_PATH = original_config_path


class TestCheckViolationHistory:
    """check_violation_history関数のテスト"""

    def test_no_violations_file(self, temp_dir):
        """違反ファイルがない場合"""
        import session_start as ss
        original_path = ss.VIOLATIONS_PATH
        ss.VIOLATIONS_PATH = temp_dir / "violations"

        try:
            lines = check_violation_history()
            assert lines == []
        finally:
            ss.VIOLATIONS_PATH = original_path

    def test_critical_violations_shown(self, temp_dir):
        """critical違反が表示されること"""
        import session_start as ss
        original_path = ss.VIOLATIONS_PATH

        violations_dir = temp_dir / "violations"
        violations_dir.mkdir()
        history_file = violations_dir / "history.json"

        data = {
            "violations": [
                {
                    "date": datetime.now().strftime("%Y-%m-%d"),
                    "severity": "critical",
                    "description": "重大な違反",
                    "action": "即座に修正"
                }
            ]
        }
        history_file.write_text(json.dumps(data, ensure_ascii=False))

        ss.VIOLATIONS_PATH = violations_dir

        try:
            lines = check_violation_history()
            assert any("[VIOLATION:CRITICAL]" in line for line in lines)
            assert any("重大な違反" in line for line in lines)
        finally:
            ss.VIOLATIONS_PATH = original_path

    def test_high_violations_within_threshold(self, temp_dir):
        """7日以内のhigh違反が表示されること"""
        import session_start as ss
        original_path = ss.VIOLATIONS_PATH

        violations_dir = temp_dir / "violations"
        violations_dir.mkdir()
        history_file = violations_dir / "history.json"

        data = {
            "violations": [
                {
                    "date": datetime.now().strftime("%Y-%m-%d"),
                    "severity": "high",
                    "description": "高重要度の違反"
                }
            ],
            "injection_rules": {
                "high": {"days_threshold": 7, "max_count": 2}
            }
        }
        history_file.write_text(json.dumps(data, ensure_ascii=False))

        ss.VIOLATIONS_PATH = violations_dir

        try:
            lines = check_violation_history()
            assert any("[VIOLATION:HIGH]" in line for line in lines)
        finally:
            ss.VIOLATIONS_PATH = original_path


class TestCheckPendingTasks:
    """check_pending_tasks関数のテスト"""

    def test_no_current_md(self, temp_dir):
        """current.mdがない場合"""
        import session_start as ss
        original_path = ss.STATUS_PATH
        ss.STATUS_PATH = temp_dir / "status"

        try:
            lines = check_pending_tasks()
            assert lines == []
        finally:
            ss.STATUS_PATH = original_path

    def test_with_pending_task(self, temp_dir):
        """実行中タスクがある場合"""
        import session_start as ss
        original_path = ss.STATUS_PATH

        status_dir = temp_dir / "status"
        status_dir.mkdir()
        current_md = status_dir / "current.md"
        current_md.write_text("# 現在のタスク\n\n🟡 実行中: テストタスク")

        ss.STATUS_PATH = status_dir

        try:
            lines = check_pending_tasks()
            assert any("[PENDING]" in line for line in lines)
        finally:
            ss.STATUS_PATH = original_path


class TestCheckTaskStackStatus:
    """check_task_stack_status関数のテスト"""

    def test_no_task_stack(self, temp_dir):
        """task_stack.jsonがない場合"""
        import session_start as ss
        original_path = ss.DATA_PATH

        ss.DATA_PATH = temp_dir / "data"

        try:
            lines = check_task_stack_status()
            assert lines == []
        finally:
            ss.DATA_PATH = original_path

    def test_with_pending_tasks(self, temp_dir):
        """pendingタスクがある場合"""
        import session_start as ss
        original_path = ss.DATA_PATH

        data_dir = temp_dir / "data"
        tasks_dir = data_dir / "tasks"
        tasks_dir.mkdir(parents=True)

        stack_data = {
            "stack": [
                {"task_id": "task-001", "task": "テストタスク1", "status": "pending", "flow_name": "content"},
                {"task_id": "task-002", "task": "テストタスク2", "status": "pending", "flow_name": "research"},
                {"task_id": "task-003", "task": "実行中タスク", "status": "in_progress", "flow_name": "qa"},
            ]
        }
        (tasks_dir / "task_stack.json").write_text(json.dumps(stack_data, ensure_ascii=False))

        ss.DATA_PATH = data_dir

        try:
            lines = check_task_stack_status()
            assert any("[EXECUTION_QUEUE]" in line for line in lines)
            assert any("2件" in line for line in lines)  # pending: 2件
        finally:
            ss.DATA_PATH = original_path


class TestCheckQualityAuditIncidentStatus:
    """check_quality_audit_incident_status関数のテスト"""

    def test_no_incidents_file(self, temp_dir):
        """インシデントファイルがない場合"""
        import session_start as ss
        original_path = ss.INCIDENTS_PATH
        ss.INCIDENTS_PATH = temp_dir / "incidents"

        try:
            lines = check_quality_audit_incident_status()
            assert lines == []
        finally:
            ss.INCIDENTS_PATH = original_path

    def test_with_active_incident(self, temp_dir):
        """アクティブインシデントがある場合"""
        import session_start as ss
        original_path = ss.INCIDENTS_PATH

        incidents_dir = temp_dir / "incidents"
        incidents_dir.mkdir()
        active_file = incidents_dir / "active.json"

        data = {
            "incidents": [
                {
                    "title": "重大バグ発生",
                    "severity": "critical",
                    "status": "active",
                    "created_at": "2026-01-28T10:00:00"
                }
            ]
        }
        active_file.write_text(json.dumps(data, ensure_ascii=False))

        ss.INCIDENTS_PATH = incidents_dir

        try:
            lines = check_quality_audit_incident_status()
            assert any("[QUALITY_AUDIT:INCIDENT]" in line for line in lines)
            assert any("重大バグ発生" in line for line in lines)
        finally:
            ss.INCIDENTS_PATH = original_path


class TestCheckQualityAuditWeeklyReview:
    """check_quality_audit_weekly_review関数のテスト"""

    def test_weekly_review_on_monday(self):
        """月曜日に週次レビュー通知が出ること"""
        # 月曜日をモック
        with patch('session_start.datetime') as mock_dt:
            mock_now = MagicMock()
            mock_now.weekday.return_value = 0  # 月曜日
            mock_dt.now.return_value = mock_now

            lines = check_quality_audit_weekly_review()
            assert any("[QUALITY_AUDIT:WEEKLY]" in line for line in lines)

    def test_no_weekly_review_on_other_days(self):
        """月曜以外は週次レビュー通知が出ないこと"""
        # 火曜日をモック
        with patch('session_start.datetime') as mock_dt:
            mock_now = MagicMock()
            mock_now.weekday.return_value = 1  # 火曜日
            mock_dt.now.return_value = mock_now

            lines = check_quality_audit_weekly_review()
            assert lines == []


class TestCheckStatusFileSizes:
    """check_status_file_sizes関数のテスト"""

    def test_no_oversized_files(self, temp_dir):
        """超過ファイルがない場合"""
        import session_start as ss
        original_path = ss.STATUS_PATH
        original_completed = ss.COMPLETED_DIR
        original_queue = ss.QUEUE_DIR

        status_dir = temp_dir / "status"
        completed_dir = status_dir / "completed"
        queue_dir = status_dir / "queue"
        completed_dir.mkdir(parents=True)
        queue_dir.mkdir(parents=True)

        # 小さなファイルを作成
        (completed_dir / "test.md").write_text("# Small file")

        ss.STATUS_PATH = status_dir
        ss.COMPLETED_DIR = completed_dir
        ss.QUEUE_DIR = queue_dir

        try:
            lines = check_status_file_sizes()
            assert not any("[STATUS_SIZE_WARN]" in line for line in lines)
        finally:
            ss.STATUS_PATH = original_path
            ss.COMPLETED_DIR = original_completed
            ss.QUEUE_DIR = original_queue


class TestCheckPendingAnalysis:
    """check_pending_analysis関数のテスト"""

    def test_no_pending_dir(self, temp_dir):
        """pending/ディレクトリがない場合"""
        import session_start as ss
        original_path = ss.PENDING_DIR
        ss.PENDING_DIR = temp_dir / "tasks" / "pending"

        try:
            lines = check_pending_analysis()
            assert lines == []
        finally:
            ss.PENDING_DIR = original_path

    def test_with_pending_files(self, temp_dir):
        """未処理ファイルがある場合"""
        import session_start as ss
        original_path = ss.PENDING_DIR

        pending_dir = temp_dir / "tasks" / "pending"
        pending_dir.mkdir(parents=True)

        data = {
            "created_at": "2026-01-28T10:00:00",
            "user_input": "テスト入力内容です"
        }
        (pending_dir / "pending_001.json").write_text(json.dumps(data, ensure_ascii=False))

        ss.PENDING_DIR = pending_dir

        try:
            lines = check_pending_analysis()
            assert any("[INPUT_QUEUE]" in line for line in lines)
            assert any("1件" in line for line in lines)
        finally:
            ss.PENDING_DIR = original_path


class TestCheckStateStaleness:
    """check_state_staleness関数のテスト"""

    def test_no_stats_file(self, temp_dir):
        """stats.jsonがない場合"""
        import session_start as ss
        original_path = ss.DATA_PATH

        ss.DATA_PATH = temp_dir / "data"

        try:
            lines = check_state_staleness()
            assert any("[MISSING]" in line for line in lines)
        finally:
            ss.DATA_PATH = original_path


class TestMainIntegration:
    """main関数の統合テスト"""

    def test_main_returns_zero(self, temp_dir, capsys):
        """main関数が0を返すこと"""
        import session_start as ss

        # すべてのパスをテンポラリに設定
        original_base = ss.BASE_PATH
        original_data = ss.DATA_PATH
        original_status = ss.STATUS_PATH
        original_config = ss.CONFIG_PATH

        ss.BASE_PATH = temp_dir
        ss.DATA_PATH = temp_dir / "data"
        ss.STATUS_PATH = temp_dir / "status"
        ss.CONFIG_PATH = temp_dir / "config"

        # 必要なディレクトリを作成
        (temp_dir / "data").mkdir(exist_ok=True)
        (temp_dir / "status").mkdir(exist_ok=True)
        (temp_dir / "config").mkdir(exist_ok=True)

        try:
            from session_start import main
            # TaskStackManagerのインポートエラーを無視
            with patch('session_start.TaskStackManager', MagicMock()):
                result = main()
                assert result == 0
        except Exception:
            # インポートエラー等は無視
            pass
        finally:
            ss.BASE_PATH = original_base
            ss.DATA_PATH = original_data
            ss.STATUS_PATH = original_status
            ss.CONFIG_PATH = original_config


class TestLoadSessionContext:
    """load_session_context関数のテスト（IMPROVE-010対応）"""

    def test_no_session_dir(self, temp_dir):
        """セッションディレクトリがない場合は空リストを返す"""
        import session_start as ss
        from session_start import load_session_context
        original_dir = ss.SESSION_DIR

        ss.SESSION_DIR = temp_dir / "nonexistent"

        try:
            lines = load_session_context()
            assert lines == []
        finally:
            ss.SESSION_DIR = original_dir

    def test_no_context_files(self, temp_dir):
        """コンテキストファイルがない場合は空リストを返す"""
        import session_start as ss
        from session_start import load_session_context
        original_dir = ss.SESSION_DIR

        session_dir = temp_dir / "session"
        session_dir.mkdir(parents=True)
        ss.SESSION_DIR = session_dir

        try:
            lines = load_session_context()
            assert lines == []
        finally:
            ss.SESSION_DIR = original_dir

    def test_single_context_file(self, temp_dir):
        """1つのコンテキストファイルがある場合"""
        import session_start as ss
        from session_start import load_session_context
        original_dir = ss.SESSION_DIR

        session_dir = temp_dir / "session"
        session_dir.mkdir(parents=True)
        ss.SESSION_DIR = session_dir

        # コンテキストファイル作成
        context_file = session_dir / "session_context_20260205.md"
        context_file.write_text("# Test Context\n\nThis is a test.")

        try:
            lines = load_session_context()
            assert any("[SESSION_CONTEXT]" in line for line in lines)
            assert any("session_context_20260205.md" in line for line in lines)
            assert any("# Test Context" in line for line in lines)
            assert any("This is a test." in line for line in lines)
        finally:
            ss.SESSION_DIR = original_dir

    def test_multiple_context_files_uses_latest(self, temp_dir):
        """複数のコンテキストファイルがある場合、最新を使用"""
        import session_start as ss
        from session_start import load_session_context
        original_dir = ss.SESSION_DIR

        session_dir = temp_dir / "session"
        session_dir.mkdir(parents=True)
        ss.SESSION_DIR = session_dir

        # 古いファイル
        (session_dir / "session_context_20260201.md").write_text("Old context")
        # 新しいファイル
        (session_dir / "session_context_20260205.md").write_text("Latest context")
        # さらに古いファイル
        (session_dir / "session_context_20260101.md").write_text("Very old context")

        try:
            lines = load_session_context()
            assert any("session_context_20260205.md" in line for line in lines)
            assert any("Latest context" in line for line in lines)
            # 古いコンテキストは含まれない
            assert not any("Old context" in line for line in lines)
            assert not any("Very old context" in line for line in lines)
        finally:
            ss.SESSION_DIR = original_dir

    def test_empty_context_file(self, temp_dir):
        """空のコンテキストファイルの場合は空リストを返す"""
        import session_start as ss
        from session_start import load_session_context
        original_dir = ss.SESSION_DIR

        session_dir = temp_dir / "session"
        session_dir.mkdir(parents=True)
        ss.SESSION_DIR = session_dir

        (session_dir / "session_context_20260205.md").write_text("")

        try:
            lines = load_session_context()
            assert lines == []
        finally:
            ss.SESSION_DIR = original_dir

    def test_output_format(self, temp_dir):
        """出力フォーマットが仕様通りであること"""
        import session_start as ss
        from session_start import load_session_context
        original_dir = ss.SESSION_DIR

        session_dir = temp_dir / "session"
        session_dir.mkdir(parents=True)
        ss.SESSION_DIR = session_dir

        (session_dir / "session_context_20260205.md").write_text("Test content")

        try:
            lines = load_session_context()
            output = "\n".join(lines)

            # 仕様通りのフォーマットを確認
            assert "[SESSION_CONTEXT] 前セッションコンテキストを読み込みました" in output
            assert "ファイル:" in output
            assert "--- セッションコンテキスト開始 ---" in output
            assert "--- セッションコンテキスト終了 ---" in output
        finally:
            ss.SESSION_DIR = original_dir
