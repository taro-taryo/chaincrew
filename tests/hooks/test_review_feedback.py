#!/usr/bin/env python3
"""
test_review_feedback.py - Code Reviewerフィードバックループのテスト
"""

import json
import sys
from pathlib import Path
from datetime import datetime

import pytest

# モジュールパスを追加
HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from review_feedback import (
    parse_review_output,
    categorize_issues,
    generate_feedback_request,
    should_block_completion,
    SEVERITY_LEVELS,
)


class TestSeverityLevels:
    """重大度レベルテスト"""

    def test_severity_levels_defined(self):
        """重大度レベルが定義されている"""
        assert "critical" in SEVERITY_LEVELS
        assert "major" in SEVERITY_LEVELS
        assert "minor" in SEVERITY_LEVELS
        assert "info" in SEVERITY_LEVELS

    def test_critical_requires_immediate_fix(self):
        """criticalは即時修正が必要"""
        assert SEVERITY_LEVELS["critical"]["requires_fix"] is True
        assert SEVERITY_LEVELS["critical"]["blocks_completion"] is True

    def test_major_requires_fix(self):
        """majorは修正が必要"""
        assert SEVERITY_LEVELS["major"]["requires_fix"] is True

    def test_info_does_not_require_fix(self):
        """infoは修正不要"""
        assert SEVERITY_LEVELS["info"]["requires_fix"] is False


class TestParseReviewOutput:
    """レビュー出力パーステスト"""

    def test_parse_basic_review(self):
        """基本的なレビュー出力をパース"""
        review_output = """
[Code Review Report]
Target: src/example.py
Overall Verdict: PASS with Comments

■ Issues Found
1. [Severity: Major] Missing error handling
   - Location: line 42
   - Recommended action: Add try/except

2. [Severity: Minor] Unclear variable name
   - Location: line 15
   - Recommended action: Rename 'x' to 'counter'
"""
        result = parse_review_output(review_output)

        assert result["verdict"] == "PASS with Comments"
        assert len(result["issues"]) == 2
        assert result["issues"][0]["severity"] == "major"
        assert result["issues"][1]["severity"] == "minor"

    def test_parse_fail_verdict(self):
        """FAIL判定をパース"""
        review_output = """
[Code Review Report]
Overall Verdict: FAIL

■ Issues Found
1. [Severity: Critical] Security vulnerability
   - Location: auth.py:55
"""
        result = parse_review_output(review_output)

        assert result["verdict"] == "FAIL"
        assert len(result["issues"]) == 1
        assert result["issues"][0]["severity"] == "critical"

    def test_parse_pass_verdict(self):
        """PASS判定をパース"""
        review_output = """
Overall Verdict: PASS
■ Issues Found
(None)
"""
        result = parse_review_output(review_output)

        assert result["verdict"] == "PASS"
        assert len(result["issues"]) == 0

    def test_parse_extracts_target(self):
        """対象ファイルを抽出"""
        review_output = """
Target: src/hooks/example.py
Overall Verdict: PASS
"""
        result = parse_review_output(review_output)

        assert result["target"] == "src/hooks/example.py"

    def test_parse_empty_output(self):
        """空出力の処理"""
        result = parse_review_output("")

        assert result["verdict"] is None
        assert len(result["issues"]) == 0


class TestCategorizeIssues:
    """問題カテゴリ分けテスト"""

    def test_categorize_by_severity(self):
        """重大度でカテゴリ分け"""
        issues = [
            {"severity": "critical", "summary": "Issue 1"},
            {"severity": "major", "summary": "Issue 2"},
            {"severity": "minor", "summary": "Issue 3"},
            {"severity": "info", "summary": "Issue 4"},
        ]

        result = categorize_issues(issues)

        assert len(result["immediate_fix"]) == 1  # critical
        assert len(result["required_fix"]) == 1   # major
        assert len(result["optional_fix"]) == 1   # minor
        assert len(result["informational"]) == 1  # info

    def test_categorize_empty_list(self):
        """空リストの処理"""
        result = categorize_issues([])

        assert len(result["immediate_fix"]) == 0
        assert len(result["required_fix"]) == 0

    def test_categorize_all_critical(self):
        """全てcriticalの場合"""
        issues = [
            {"severity": "critical", "summary": "Issue 1"},
            {"severity": "critical", "summary": "Issue 2"},
        ]

        result = categorize_issues(issues)

        assert len(result["immediate_fix"]) == 2
        assert len(result["required_fix"]) == 0


class TestGenerateFeedbackRequest:
    """フィードバック依頼生成テスト"""

    def test_generate_for_critical_issue(self):
        """critical問題へのフィードバック依頼"""
        issues = [{"severity": "critical", "summary": "Security hole", "location": "auth.py:10"}]
        target = "auth.py"

        result = generate_feedback_request(issues, target, "Automation Engineer")

        assert "[IMMEDIATE FIX REQUIRED]" in result
        assert "auth.py" in result
        assert "Security hole" in result

    def test_generate_for_minor_issue(self):
        """minor問題へのフィードバック依頼"""
        issues = [{"severity": "minor", "summary": "Naming issue", "location": "util.py:5"}]
        target = "util.py"

        result = generate_feedback_request(issues, target, "Automation Engineer")

        assert "[FIX RECOMMENDED]" in result or "[OPTIONAL FIX]" in result

    def test_generate_includes_agent_name(self):
        """担当エージェント名が含まれる"""
        issues = [{"severity": "major", "summary": "Bug", "location": "x.py:1"}]

        result = generate_feedback_request(issues, "x.py", "Component Developer")

        assert "Component Developer" in result

    def test_generate_empty_issues(self):
        """問題なしの場合"""
        result = generate_feedback_request([], "file.py", "Agent")

        assert "no issues" in result.lower() or result == ""


class TestShouldBlockCompletion:
    """完了ブロック判定テスト"""

    def test_block_on_critical(self):
        """criticalがあれば完了ブロック"""
        issues = [{"severity": "critical", "summary": "Issue"}]

        result = should_block_completion(issues)

        assert result is True

    def test_block_on_major(self):
        """majorがあれば完了ブロック"""
        issues = [{"severity": "major", "summary": "Issue"}]

        result = should_block_completion(issues)

        assert result is True

    def test_no_block_on_minor_only(self):
        """minorのみなら完了許可"""
        issues = [{"severity": "minor", "summary": "Issue"}]

        result = should_block_completion(issues)

        assert result is False

    def test_no_block_on_info_only(self):
        """infoのみなら完了許可"""
        issues = [{"severity": "info", "summary": "Issue"}]

        result = should_block_completion(issues)

        assert result is False

    def test_no_block_on_empty(self):
        """問題なしなら完了許可"""
        result = should_block_completion([])

        assert result is False


class TestIntegration:
    """統合テスト"""

    def test_full_workflow_with_issues(self):
        """問題ありの完全ワークフロー"""
        review_output = """
[Code Review Report]
Target: src/module.py
Overall Verdict: FAIL

■ Issues Found
1. [Severity: Critical] SQL injection vulnerability
   - Location: db.py:42
   - Recommended action: Use parameterized queries

2. [Severity: Minor] Long function
   - Location: db.py:100
   - Recommended action: Split into smaller functions
"""
        # 1. パース
        parsed = parse_review_output(review_output)
        assert parsed["verdict"] == "FAIL"
        assert len(parsed["issues"]) == 2

        # 2. カテゴリ分け
        categorized = categorize_issues(parsed["issues"])
        assert len(categorized["immediate_fix"]) == 1

        # 3. フィードバック生成
        feedback = generate_feedback_request(
            parsed["issues"],
            parsed["target"],
            "Automation Engineer"
        )
        assert "SQL injection" in feedback

        # 4. 完了ブロック判定
        should_block = should_block_completion(parsed["issues"])
        assert should_block is True

    def test_full_workflow_pass(self):
        """問題なしの完全ワークフロー"""
        review_output = """
[Code Review Report]
Target: src/clean.py
Overall Verdict: PASS

■ Issues Found
(None)
"""
        parsed = parse_review_output(review_output)
        assert parsed["verdict"] == "PASS"

        should_block = should_block_completion(parsed["issues"])
        assert should_block is False
