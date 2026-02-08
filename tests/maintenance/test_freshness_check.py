#!/usr/bin/env python3
"""
test_freshness_check.py - 鮮度チェッカーのテスト
"""

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# Add scripts to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts" / "maintenance"))

from freshness_check import (
    get_file_age_days,
    calculate_freshness_score,
    get_freshness_category,
    scan_directory,
    format_report,
)


class TestGetFileAgeDays:
    """get_file_age_days() のテスト"""

    def test_recent_file(self, tmp_path):
        """最近のファイルは0日"""
        test_file = tmp_path / "test.md"
        test_file.write_text("test")

        age = get_file_age_days(test_file)
        assert age == 0

    def test_nonexistent_file(self):
        """存在しないファイルは-1"""
        age = get_file_age_days(Path("/nonexistent/file.md"))
        assert age == -1

    def test_old_file(self, tmp_path):
        """古いファイルの日数計算"""
        test_file = tmp_path / "old.md"
        test_file.write_text("old content")

        # 30日前に変更されたことにする
        old_time = (datetime.now() - timedelta(days=30)).timestamp()
        os.utime(test_file, (old_time, old_time))

        age = get_file_age_days(test_file)
        assert age == 30


class TestCalculateFreshnessScore:
    """calculate_freshness_score() のテスト"""

    def test_new_file_score_100(self):
        """新しいファイル（0日）はスコア100"""
        score = calculate_freshness_score(0)
        assert score == 100

    def test_half_ttl_score_50(self):
        """TTLの半分（45日/90日）はスコア50"""
        score = calculate_freshness_score(45, ttl_days=90)
        assert score == 50

    def test_full_ttl_score_0(self):
        """TTL超過（90日以上）はスコア0"""
        score = calculate_freshness_score(90, ttl_days=90)
        assert score == 0

    def test_over_ttl_score_0(self):
        """TTL大幅超過でもスコア0（負にならない）"""
        score = calculate_freshness_score(180, ttl_days=90)
        assert score == 0

    def test_negative_age_score_0(self):
        """負の日数はスコア0"""
        score = calculate_freshness_score(-1)
        assert score == 0

    def test_custom_ttl(self):
        """カスタムTTLでの計算"""
        score = calculate_freshness_score(15, ttl_days=30)
        assert score == 50


class TestGetFreshnessCategory:
    """get_freshness_category() のテスト"""

    def test_fresh_category(self):
        """スコア80以上はfresh"""
        assert get_freshness_category(100) == "fresh"
        assert get_freshness_category(80) == "fresh"

    def test_stale_category(self):
        """スコア50-79はstale"""
        assert get_freshness_category(79) == "stale"
        assert get_freshness_category(50) == "stale"

    def test_archive_candidate_category(self):
        """スコア20-49はarchive_candidate"""
        assert get_freshness_category(49) == "archive_candidate"
        assert get_freshness_category(20) == "archive_candidate"

    def test_obsolete_category(self):
        """スコア0-19はobsolete"""
        assert get_freshness_category(19) == "obsolete"
        assert get_freshness_category(0) == "obsolete"


class TestScanDirectory:
    """scan_directory() のテスト"""

    def test_empty_directory(self, tmp_path):
        """空ディレクトリは空リスト"""
        results = scan_directory(tmp_path)
        assert results == []

    def test_nonexistent_directory(self, tmp_path):
        """存在しないディレクトリは空リスト"""
        results = scan_directory(tmp_path / "nonexistent")
        assert results == []

    def test_scans_md_files(self, tmp_path):
        """MDファイルをスキャン"""
        (tmp_path / "test.md").write_text("# Test")

        results = scan_directory(tmp_path)
        assert len(results) == 1
        assert results[0]["path"].endswith("test.md")

    def test_ignores_other_extensions(self, tmp_path):
        """指定外の拡張子は無視"""
        (tmp_path / "test.py").write_text("# Python")

        results = scan_directory(tmp_path, extensions=[".md"])
        assert len(results) == 0

    def test_excludes_patterns(self, tmp_path):
        """除外パターンにマッチするファイルは無視"""
        (tmp_path / "README.md").write_text("# README")
        (tmp_path / "other.md").write_text("# Other")

        results = scan_directory(tmp_path, exclude_patterns=["README.md"])
        assert len(results) == 1
        assert "other.md" in results[0]["path"]

    def test_result_structure(self, tmp_path):
        """結果の構造が正しい"""
        (tmp_path / "test.md").write_text("content")

        results = scan_directory(tmp_path)
        assert len(results) == 1

        result = results[0]
        assert "path" in result
        assert "age_days" in result
        assert "score" in result
        assert "category" in result
        assert "size_bytes" in result
        assert "modified" in result

    def test_recursive_scan(self, tmp_path):
        """サブディレクトリも再帰的にスキャン"""
        subdir = tmp_path / "subdir"
        subdir.mkdir()
        (subdir / "nested.md").write_text("# Nested")

        results = scan_directory(tmp_path)
        assert len(results) == 1
        assert "subdir" in results[0]["path"]


class TestFormatReport:
    """format_report() のテスト"""

    def test_empty_results(self):
        """空の結果でもレポート生成"""
        report = format_report([])
        assert len(report) > 0
        assert "サマリー" in "\n".join(report)

    def test_includes_summary(self):
        """サマリーセクションが含まれる"""
        results = [
            {"path": "test.md", "age_days": 0, "score": 100, "category": "fresh"},
        ]
        report = format_report(results)
        report_text = "\n".join(report)

        assert "サマリー" in report_text
        assert "新鮮" in report_text

    def test_categorizes_files(self):
        """ファイルがカテゴリ別に分類される"""
        results = [
            {"path": "fresh.md", "age_days": 0, "score": 100, "category": "fresh"},
            {"path": "stale.md", "age_days": 45, "score": 50, "category": "stale"},
            {"path": "old.md", "age_days": 90, "score": 10, "category": "obsolete"},
        ]
        report = format_report(results, show_all=True)
        report_text = "\n".join(report)

        assert "fresh.md" in report_text
        assert "stale.md" in report_text
        assert "old.md" in report_text

    def test_archive_only_filter(self):
        """archive_onlyで絞り込み"""
        results = [
            {"path": "fresh.md", "age_days": 0, "score": 100, "category": "fresh"},
            {"path": "old.md", "age_days": 90, "score": 10, "category": "obsolete"},
        ]
        report = format_report(results, archive_only=True)
        report_text = "\n".join(report)

        assert "fresh.md" not in report_text
        assert "old.md" in report_text


class TestIntegration:
    """統合テスト"""

    def test_full_workflow(self, tmp_path):
        """完全なワークフロー"""
        # ファイル作成
        (tmp_path / "new.md").write_text("# New")

        old_file = tmp_path / "old.md"
        old_file.write_text("# Old")
        old_time = (datetime.now() - timedelta(days=100)).timestamp()
        os.utime(old_file, (old_time, old_time))

        # スキャン
        results = scan_directory(tmp_path)
        assert len(results) == 2

        # カテゴリ確認
        categories = {r["path"].split("/")[-1]: r["category"] for r in results}
        assert categories["new.md"] == "fresh"
        assert categories["old.md"] == "obsolete"

        # レポート生成
        report = format_report(results)
        assert len(report) > 0
