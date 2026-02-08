"""
report_issue.py テスト

BUG-001対応: バグ集Markdown出力機能のテスト
"""

import pytest
import json
from pathlib import Path
from unittest.mock import patch, MagicMock
from datetime import datetime

import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

# report_issueモジュールが存在するかチェック
try:
    from report_issue import (
        generate_issue_hash,
        load_issues_log,
        save_issues_log,
        check_duplicate,
        report_issue,
        list_recent_issues,
        generate_bugs_md,
        _format_issue_md,
        SEVERITY_TO_PRIORITY,
        CATEGORIES,
    )
    REPORT_ISSUE_AVAILABLE = True
except ImportError:
    REPORT_ISSUE_AVAILABLE = False
    # ダミー定義
    generate_issue_hash = None
    load_issues_log = None
    save_issues_log = None
    check_duplicate = None
    report_issue = None
    list_recent_issues = None
    generate_bugs_md = None
    _format_issue_md = None
    SEVERITY_TO_PRIORITY = {}
    CATEGORIES = []

pytestmark = pytest.mark.skipif(
    not REPORT_ISSUE_AVAILABLE,
    reason="report_issue module not available"
)


class TestGenerateIssueHash:
    """generate_issue_hash()のテスト"""

    def test_generates_8_char_hash(self):
        """8文字のハッシュを生成する"""
        result = generate_issue_hash("テストバグ", "script")
        assert len(result) == 8

    def test_same_input_same_hash(self):
        """同じ入力で同じハッシュ"""
        hash1 = generate_issue_hash("同じ説明", "chaincrew")
        hash2 = generate_issue_hash("同じ説明", "chaincrew")
        assert hash1 == hash2

    def test_different_category_different_hash(self):
        """カテゴリが違えばハッシュも違う"""
        hash1 = generate_issue_hash("説明", "script")
        hash2 = generate_issue_hash("説明", "workflow")
        assert hash1 != hash2

    def test_normalizes_whitespace(self):
        """空白を正規化する"""
        hash1 = generate_issue_hash("テスト 説明", "script")
        hash2 = generate_issue_hash("テスト説明", "script")
        assert hash1 == hash2


class TestLoadSaveIssuesLog:
    """load_issues_log()とsave_issues_log()のテスト"""

    def test_load_returns_empty_if_not_exists(self, tmp_path):
        """ファイルがなければ空のログを返す"""
        with patch('report_issue.ISSUES_LOG', tmp_path / "issues.json"):
            result = load_issues_log()
            assert result == {"issues": [], "hashes": []}

    def test_save_and_load(self, tmp_path):
        """保存と読み込みが正しく動作する"""
        log_file = tmp_path / "issues.json"
        with patch('report_issue.ISSUES_LOG', log_file):
            data = {"issues": [{"id": "test"}], "hashes": ["abc123"]}
            save_issues_log(data)
            loaded = load_issues_log()
            assert loaded == data


class TestCheckDuplicate:
    """check_duplicate()のテスト"""

    def test_finds_duplicate(self):
        """重複を検出する"""
        issues_log = {
            "issues": [
                {"hash": "abc12345", "id": "issue-1"}
            ],
            "hashes": ["abc12345"]
        }
        result = check_duplicate("abc12345", issues_log)
        assert result is not None
        assert result["id"] == "issue-1"

    def test_returns_none_if_no_duplicate(self):
        """重複がなければNone"""
        issues_log = {"issues": [], "hashes": []}
        result = check_duplicate("abc12345", issues_log)
        assert result is None


class TestReportIssue:
    """report_issue()のテスト"""

    def test_invalid_severity_returns_error(self, tmp_path):
        """無効な重大度でエラー"""
        with patch('report_issue.ISSUES_LOG', tmp_path / "issues.json"):
            result = report_issue("テスト", severity="invalid")
            assert result["success"] is False
            assert "無効な重大度" in result["error"]

    def test_invalid_category_returns_error(self, tmp_path):
        """無効なカテゴリでエラー"""
        with patch('report_issue.ISSUES_LOG', tmp_path / "issues.json"):
            result = report_issue("テスト", category="invalid")
            assert result["success"] is False
            assert "無効なカテゴリ" in result["error"]


class TestListRecentIssues:
    """list_recent_issues()のテスト"""

    def test_returns_sorted_by_date(self, tmp_path):
        """日付でソートされる"""
        log_file = tmp_path / "issues.json"
        data = {
            "issues": [
                {"id": "old", "reported_at": "2026-01-01T00:00:00"},
                {"id": "new", "reported_at": "2026-01-02T00:00:00"},
            ],
            "hashes": []
        }
        log_file.write_text(json.dumps(data))
        with patch('report_issue.ISSUES_LOG', log_file):
            result = list_recent_issues(10)
            assert result[0]["id"] == "new"
            assert result[1]["id"] == "old"

    def test_respects_limit(self, tmp_path):
        """limitを尊重する"""
        log_file = tmp_path / "issues.json"
        data = {
            "issues": [
                {"id": f"issue-{i}", "reported_at": f"2026-01-0{i}T00:00:00"}
                for i in range(1, 6)
            ],
            "hashes": []
        }
        log_file.write_text(json.dumps(data))
        with patch('report_issue.ISSUES_LOG', log_file):
            result = list_recent_issues(2)
            assert len(result) == 2


class TestGenerateBugsMd:
    """generate_bugs_md()のテスト"""

    def test_returns_error_if_no_issues(self, tmp_path):
        """バグがなければエラー"""
        log_file = tmp_path / "issues.json"
        log_file.write_text('{"issues": [], "hashes": []}')
        with patch('report_issue.ISSUES_LOG', log_file):
            result = generate_bugs_md()
            assert result["success"] is False

    def test_generates_md_file(self, tmp_path):
        """Markdownファイルを生成する"""
        log_file = tmp_path / "issues.json"
        bugs_file = tmp_path / "status" / "bugs.md"
        data = {
            "issues": [
                {
                    "id": "issue-1",
                    "hash": "abc12345",
                    "description": "テストバグ",
                    "severity": "high",
                    "category": "script",
                    "priority": "P0",
                    "reported_at": "2026-01-28T10:00:00",
                    "status": "pending"
                }
            ],
            "hashes": ["abc12345"]
        }
        log_file.write_text(json.dumps(data))
        with patch('report_issue.ISSUES_LOG', log_file), \
             patch('report_issue.BUGS_MD', bugs_file):
            result = generate_bugs_md()
            assert result["success"] is True
            assert result["total"] == 1
            assert result["pending"] == 1
            assert bugs_file.exists()

    def test_separates_pending_and_fixed(self, tmp_path):
        """未解決と解決済みを分ける"""
        log_file = tmp_path / "issues.json"
        bugs_file = tmp_path / "status" / "bugs.md"
        data = {
            "issues": [
                {
                    "id": "pending-1",
                    "hash": "aaa",
                    "description": "未解決バグ",
                    "severity": "high",
                    "category": "script",
                    "priority": "P0",
                    "reported_at": "2026-01-28T10:00:00",
                    "status": "pending"
                },
                {
                    "id": "fixed-1",
                    "hash": "bbb",
                    "description": "解決済みバグ",
                    "severity": "medium",
                    "category": "workflow",
                    "priority": "P1",
                    "reported_at": "2026-01-27T10:00:00",
                    "status": "fixed",
                    "fixed_at": "2026-01-28T12:00:00"
                }
            ],
            "hashes": ["aaa", "bbb"]
        }
        log_file.write_text(json.dumps(data))
        with patch('report_issue.ISSUES_LOG', log_file), \
             patch('report_issue.BUGS_MD', bugs_file):
            result = generate_bugs_md()
            assert result["pending"] == 1
            assert result["fixed"] == 1
            content = bugs_file.read_text()
            assert "未解決バグ" in content
            assert "解決済みバグ" in content

    def test_includes_statistics(self, tmp_path):
        """統計セクションを含む"""
        log_file = tmp_path / "issues.json"
        bugs_file = tmp_path / "status" / "bugs.md"
        data = {
            "issues": [
                {
                    "id": "issue-1",
                    "hash": "abc",
                    "description": "バグ1",
                    "severity": "high",
                    "category": "script",
                    "priority": "P0",
                    "reported_at": "2026-01-28T10:00:00",
                    "status": "pending"
                }
            ],
            "hashes": ["abc"]
        }
        log_file.write_text(json.dumps(data))
        with patch('report_issue.ISSUES_LOG', log_file), \
             patch('report_issue.BUGS_MD', bugs_file):
            generate_bugs_md()
            content = bugs_file.read_text()
            assert "## 統計" in content
            assert "優先度別" in content
            assert "カテゴリ別" in content


class TestFormatIssueMd:
    """_format_issue_md()のテスト"""

    def test_formats_basic_issue(self):
        """基本的なバグをフォーマットする"""
        issue = {
            "hash": "abc12345",
            "description": "テストバグ",
            "category": "script",
            "priority": "P0",
            "reported_at": "2026-01-28T10:00:00",
            "status": "pending"
        }
        result = _format_issue_md(issue, show_fix=False)
        assert any("テストバグ" in line for line in result)
        assert any("abc12345" in line for line in result)
        assert any("script" in line for line in result)

    def test_includes_fix_info_when_fixed(self):
        """修正情報を含める"""
        issue = {
            "hash": "abc12345",
            "description": "解決済みバグ",
            "category": "script",
            "priority": "P0",
            "reported_at": "2026-01-28T10:00:00",
            "status": "fixed",
            "fixed_at": "2026-01-29T10:00:00",
            "fix_description": "修正内容の説明"
        }
        result = _format_issue_md(issue, show_fix=True)
        assert any("修正日" in line for line in result)
        assert any("修正内容の説明" in line for line in result)

    def test_includes_optional_fields(self):
        """オプションフィールドを含める"""
        issue = {
            "hash": "abc12345",
            "description": "バグ",
            "category": "workflow",
            "priority": "P0",
            "reported_at": "2026-01-28T10:00:00",
            "status": "pending",
            "root_cause": "根本原因の説明",
            "impact": "影響の説明",
            "note": "備考"
        }
        result = _format_issue_md(issue, show_fix=False)
        assert any("根本原因" in line for line in result)
        assert any("影響" in line for line in result)
        assert any("備考" in line for line in result)


class TestConstants:
    """定数のテスト"""

    def test_severity_to_priority_mapping(self):
        """重大度→優先度マッピングが正しい"""
        assert SEVERITY_TO_PRIORITY["critical"] == "P0"
        assert SEVERITY_TO_PRIORITY["high"] == "P0"
        assert SEVERITY_TO_PRIORITY["medium"] == "P1"
        assert SEVERITY_TO_PRIORITY["low"] == "P2"

    def test_categories_include_expected(self):
        """期待されるカテゴリが含まれている"""
        assert "chaincrew" in CATEGORIES
        assert "workflow" in CATEGORIES
        assert "script" in CATEGORIES
        assert "other" in CATEGORIES
