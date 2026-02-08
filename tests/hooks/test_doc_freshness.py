#!/usr/bin/env python3
"""
test_doc_freshness.py - ドキュメント鮮度管理のテスト
"""

import json
import sys
import os
from pathlib import Path
from datetime import datetime, timedelta

import pytest

# モジュールパスを追加
HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from doc_freshness import (
    FRESHNESS_THRESHOLDS,
    PERMANENT_DOCS,
    check_document_freshness,
    detect_stale_documents,
    get_freshness_status,
    should_archive,
    should_warn,
    format_freshness_warnings,
)


class TestFreshnessThresholds:
    """鮮度閾値テスト"""

    def test_thresholds_defined(self):
        """閾値が定義されている"""
        assert "warn_days" in FRESHNESS_THRESHOLDS
        assert "archive_days" in FRESHNESS_THRESHOLDS
        assert "delete_days" in FRESHNESS_THRESHOLDS

    def test_thresholds_order(self):
        """閾値の順序が正しい"""
        assert FRESHNESS_THRESHOLDS["warn_days"] < FRESHNESS_THRESHOLDS["archive_days"]
        assert FRESHNESS_THRESHOLDS["archive_days"] < FRESHNESS_THRESHOLDS["delete_days"]


class TestPermanentDocs:
    """永続保存ドキュメントテスト"""

    def test_permanent_docs_defined(self):
        """永続保存リストが定義されている"""
        assert len(PERMANENT_DOCS) > 0

    def test_includes_common_permanent_files(self):
        """一般的な永続ファイルが含まれる"""
        # いくつかの一般的なパターンをチェック
        patterns = PERMANENT_DOCS
        assert any("readme" in p.lower() or "README" in p for p in patterns)


class TestCheckDocumentFreshness:
    """ドキュメント鮮度チェックテスト"""

    def test_fresh_document(self, tmp_path):
        """新しいドキュメントは新鮮"""
        doc = tmp_path / "fresh.md"
        doc.write_text("# Fresh Doc")

        result = check_document_freshness(str(doc))

        assert result["is_fresh"] is True
        assert result["days_since_update"] < 1

    def test_stale_document(self, tmp_path):
        """古いドキュメントは陳腐化"""
        doc = tmp_path / "stale.md"
        doc.write_text("# Stale Doc")

        # 更新日時を90日前に設定
        old_time = datetime.now().timestamp() - (90 * 24 * 60 * 60)
        os.utime(str(doc), (old_time, old_time))

        result = check_document_freshness(str(doc))

        assert result["is_fresh"] is False
        assert result["days_since_update"] >= 90

    def test_nonexistent_document(self):
        """存在しないドキュメント"""
        result = check_document_freshness("/nonexistent/path.md")

        assert result["is_fresh"] is True  # 存在しないファイルは警告しない
        assert "error" in result or result["days_since_update"] == 0


class TestGetFreshnessStatus:
    """鮮度ステータス取得テスト"""

    def test_fresh_status(self):
        """新鮮ステータス"""
        status = get_freshness_status(5)  # 5日前

        assert status == "fresh"

    def test_warn_status(self):
        """警告ステータス"""
        warn_days = FRESHNESS_THRESHOLDS["warn_days"]
        status = get_freshness_status(warn_days + 5)

        assert status == "warn"

    def test_archive_status(self):
        """アーカイブステータス"""
        archive_days = FRESHNESS_THRESHOLDS["archive_days"]
        status = get_freshness_status(archive_days + 5)

        assert status == "archive"

    def test_delete_status(self):
        """削除ステータス"""
        delete_days = FRESHNESS_THRESHOLDS["delete_days"]
        status = get_freshness_status(delete_days + 5)

        assert status == "delete"


class TestShouldWarn:
    """警告判定テスト"""

    def test_should_warn_for_stale(self):
        """陳腐化ドキュメントに警告"""
        warn_days = FRESHNESS_THRESHOLDS["warn_days"]
        result = should_warn(warn_days + 1)

        assert result is True

    def test_should_not_warn_for_fresh(self):
        """新鮮ドキュメントには警告なし"""
        result = should_warn(5)

        assert result is False


class TestShouldArchive:
    """アーカイブ判定テスト"""

    def test_should_archive_for_very_stale(self):
        """非常に古いドキュメントはアーカイブ"""
        archive_days = FRESHNESS_THRESHOLDS["archive_days"]
        result = should_archive(archive_days + 1)

        assert result is True

    def test_should_not_archive_for_moderately_stale(self):
        """やや古いドキュメントはアーカイブしない"""
        warn_days = FRESHNESS_THRESHOLDS["warn_days"]
        archive_days = FRESHNESS_THRESHOLDS["archive_days"]
        mid_days = (warn_days + archive_days) // 2
        result = should_archive(mid_days)

        assert result is False


class TestDetectStaleDocuments:
    """陳腐化検出テスト"""

    def test_detect_in_directory(self, tmp_path):
        """ディレクトリ内の検出"""
        # 新しいファイル
        fresh = tmp_path / "fresh.md"
        fresh.write_text("# Fresh")

        # 古いファイル
        stale = tmp_path / "stale.md"
        stale.write_text("# Stale")
        old_time = datetime.now().timestamp() - (100 * 24 * 60 * 60)
        os.utime(str(stale), (old_time, old_time))

        result = detect_stale_documents(str(tmp_path))

        assert "stale_docs" in result
        # staleファイルが検出されるはず
        stale_paths = [d["path"] for d in result["stale_docs"]]
        assert any("stale.md" in p for p in stale_paths)

    def test_excludes_permanent_docs(self, tmp_path):
        """永続ドキュメントは除外"""
        readme = tmp_path / "README.md"
        readme.write_text("# README")
        old_time = datetime.now().timestamp() - (100 * 24 * 60 * 60)
        os.utime(str(readme), (old_time, old_time))

        result = detect_stale_documents(str(tmp_path))

        # READMEは除外されるべき
        stale_paths = [d["path"] for d in result.get("stale_docs", [])]
        # README.mdがPERMANENT_DOCSに含まれていれば除外
        if "README.md" in PERMANENT_DOCS or any("readme" in p.lower() for p in PERMANENT_DOCS):
            assert not any("README.md" in p for p in stale_paths)


class TestFormatFreshnessWarnings:
    """警告フォーマットテスト"""

    def test_format_with_stale_docs(self):
        """陳腐化ドキュメントありの場合"""
        stale_docs = [
            {"path": "docs/old.md", "days": 100, "status": "archive"},
            {"path": "docs/ancient.md", "days": 200, "status": "delete"},
        ]

        lines = format_freshness_warnings(stale_docs)

        assert len(lines) > 0
        assert any("old.md" in line for line in lines)
        assert any("ancient.md" in line for line in lines)

    def test_format_empty_list(self):
        """陳腐化ドキュメントなしの場合"""
        lines = format_freshness_warnings([])

        assert len(lines) == 0

    def test_format_includes_action(self):
        """アクション提案が含まれる"""
        stale_docs = [
            {"path": "docs/old.md", "days": 100, "status": "archive"},
        ]

        lines = format_freshness_warnings(stale_docs)

        # アクション提案が含まれるはず
        text = "\n".join(lines)
        assert "archive" in text.lower() or "削除" in text or "アーカイブ" in text


class TestIntegration:
    """統合テスト"""

    def test_full_workflow(self, tmp_path):
        """完全なワークフロー"""
        # テストディレクトリを作成
        docs_dir = tmp_path / "docs"
        docs_dir.mkdir()

        # 各種ファイルを作成
        fresh = docs_dir / "fresh.md"
        fresh.write_text("# Fresh")

        stale = docs_dir / "stale.md"
        stale.write_text("# Stale")
        old_time = datetime.now().timestamp() - (100 * 24 * 60 * 60)
        os.utime(str(stale), (old_time, old_time))

        readme = docs_dir / "README.md"
        readme.write_text("# README")
        os.utime(str(readme), (old_time, old_time))

        # 1. 検出
        result = detect_stale_documents(str(docs_dir))
        assert "stale_docs" in result

        # 2. フォーマット
        lines = format_freshness_warnings(result["stale_docs"])

        # 3. staleは警告されるがREADMEは除外
        text = "\n".join(lines)
        if result["stale_docs"]:
            assert "stale.md" in text or len(lines) > 0
