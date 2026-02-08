#!/usr/bin/env python3
"""
doc_freshness.py - ドキュメント鮮度管理モジュール

IMPROVE-008: ドキュメント鮮度管理・陳腐化削除の仕組み設計

機能:
1. 鮮度判定基準（最終更新日、関連タスクの状態）
2. 陳腐化検出
3. 処理フロー（警告→アーカイブ→削除）
4. session_start.pyでの警告表示

Usage:
    from doc_freshness import detect_stale_documents, format_freshness_warnings

    # 陳腐化ドキュメントを検出
    result = detect_stale_documents("docs/")

    # 警告をフォーマット
    lines = format_freshness_warnings(result["stale_docs"])
"""

import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
ARCHIVE_DIR = BASE_PATH / "archive" / "stale_docs"
LOG_DIR = BASE_PATH / "logs" / "doc_freshness"


# 鮮度閾値（日数）
FRESHNESS_THRESHOLDS = {
    "warn_days": 30,      # 30日で警告
    "archive_days": 90,   # 90日でアーカイブ推奨
    "delete_days": 180,   # 180日で削除推奨
}


# 永続保存ドキュメント（陳腐化チェック対象外）
PERMANENT_DOCS = [
    "README.md",
    "CLAUDE.md",
    "LICENSE",
    "LICENSE.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "CHANGELOG.md",
    "setup.py",
    "pyproject.toml",
    "package.json",
    ".gitignore",
    ".env.example",
]


# チェック対象のディレクトリパターン
CHECK_DIRECTORIES = [
    "docs/",
    "status/",
    "data/",
]


# 対象ファイル拡張子
TARGET_EXTENSIONS = [".md", ".txt", ".json", ".yaml", ".yml"]


def check_document_freshness(file_path: str) -> Dict[str, Any]:
    """
    単一ドキュメントの鮮度をチェック

    Args:
        file_path: ファイルパス

    Returns:
        {
            "path": str,
            "is_fresh": bool,
            "days_since_update": int,
            "last_modified": str,
            "status": "fresh" | "warn" | "archive" | "delete"
        }
    """
    result = {
        "path": file_path,
        "is_fresh": True,
        "days_since_update": 0,
        "last_modified": None,
        "status": "fresh",
    }

    try:
        path = Path(file_path)
        if not path.exists():
            return result

        # 最終更新日を取得
        mtime = path.stat().st_mtime
        last_modified = datetime.fromtimestamp(mtime)
        days_ago = (datetime.now() - last_modified).days

        result["last_modified"] = last_modified.isoformat()
        result["days_since_update"] = days_ago
        result["status"] = get_freshness_status(days_ago)
        result["is_fresh"] = result["status"] == "fresh"

    except Exception as e:
        result["error"] = str(e)

    return result


def get_freshness_status(days_since_update: int) -> str:
    """
    日数から鮮度ステータスを判定

    Args:
        days_since_update: 更新からの経過日数

    Returns:
        "fresh" | "warn" | "archive" | "delete"
    """
    if days_since_update >= FRESHNESS_THRESHOLDS["delete_days"]:
        return "delete"
    elif days_since_update >= FRESHNESS_THRESHOLDS["archive_days"]:
        return "archive"
    elif days_since_update >= FRESHNESS_THRESHOLDS["warn_days"]:
        return "warn"
    else:
        return "fresh"


def should_warn(days_since_update: int) -> bool:
    """警告すべきか判定"""
    return days_since_update >= FRESHNESS_THRESHOLDS["warn_days"]


def should_archive(days_since_update: int) -> bool:
    """アーカイブすべきか判定"""
    return days_since_update >= FRESHNESS_THRESHOLDS["archive_days"]


def is_permanent_doc(file_path: str) -> bool:
    """
    永続保存ドキュメントか判定

    Args:
        file_path: ファイルパス

    Returns:
        永続保存対象ならTrue
    """
    file_name = Path(file_path).name

    # 完全一致
    if file_name in PERMANENT_DOCS:
        return True

    # パターンマッチ（小文字比較）
    file_lower = file_name.lower()
    for permanent in PERMANENT_DOCS:
        if permanent.lower() == file_lower:
            return True

    return False


def detect_stale_documents(
    directory: str,
    recursive: bool = True,
    extensions: List[str] = None
) -> Dict[str, Any]:
    """
    ディレクトリ内の陳腐化ドキュメントを検出

    Args:
        directory: 検索ディレクトリ
        recursive: 再帰検索するか
        extensions: 対象拡張子

    Returns:
        {
            "stale_docs": [...],
            "fresh_docs": int,
            "total_docs": int,
            "summary": {...}
        }
    """
    if extensions is None:
        extensions = TARGET_EXTENSIONS

    result = {
        "stale_docs": [],
        "fresh_count": 0,
        "total_count": 0,
        "summary": {
            "warn": 0,
            "archive": 0,
            "delete": 0,
        }
    }

    dir_path = Path(directory)
    if not dir_path.exists():
        return result

    # ファイルを検索
    if recursive:
        files = dir_path.rglob("*")
    else:
        files = dir_path.glob("*")

    for file_path in files:
        # ディレクトリはスキップ
        if file_path.is_dir():
            continue

        # 対象拡張子のみ
        if extensions and file_path.suffix.lower() not in extensions:
            continue

        # 永続保存ドキュメントはスキップ
        if is_permanent_doc(str(file_path)):
            continue

        result["total_count"] += 1

        # 鮮度チェック
        freshness = check_document_freshness(str(file_path))

        if freshness["is_fresh"]:
            result["fresh_count"] += 1
        else:
            stale_entry = {
                "path": str(file_path),
                "days": freshness["days_since_update"],
                "status": freshness["status"],
                "last_modified": freshness.get("last_modified"),
            }
            result["stale_docs"].append(stale_entry)
            result["summary"][freshness["status"]] += 1

    return result


def format_freshness_warnings(stale_docs: List[Dict[str, Any]]) -> List[str]:
    """
    陳腐化ドキュメントの警告をフォーマット

    Args:
        stale_docs: 陳腐化ドキュメントリスト

    Returns:
        表示用文字列リスト
    """
    if not stale_docs:
        return []

    lines = []
    lines.append("")
    lines.append("[DOC-FRESHNESS] 陳腐化ドキュメント検出")
    lines.append("-" * 40)

    # ステータス別に分類
    delete_docs = [d for d in stale_docs if d["status"] == "delete"]
    archive_docs = [d for d in stale_docs if d["status"] == "archive"]
    warn_docs = [d for d in stale_docs if d["status"] == "warn"]

    if delete_docs:
        lines.append("")
        lines.append(f"❌ 削除推奨 ({len(delete_docs)}件) - {FRESHNESS_THRESHOLDS['delete_days']}日以上未更新")
        for doc in delete_docs[:5]:  # 最大5件
            rel_path = _get_relative_path(doc["path"])
            lines.append(f"   - {rel_path} ({doc['days']}日)")
        if len(delete_docs) > 5:
            lines.append(f"   ... 他 {len(delete_docs) - 5}件")

    if archive_docs:
        lines.append("")
        lines.append(f"📦 アーカイブ推奨 ({len(archive_docs)}件) - {FRESHNESS_THRESHOLDS['archive_days']}日以上未更新")
        for doc in archive_docs[:5]:
            rel_path = _get_relative_path(doc["path"])
            lines.append(f"   - {rel_path} ({doc['days']}日)")
        if len(archive_docs) > 5:
            lines.append(f"   ... 他 {len(archive_docs) - 5}件")

    if warn_docs:
        lines.append("")
        lines.append(f"⚠️ 要確認 ({len(warn_docs)}件) - {FRESHNESS_THRESHOLDS['warn_days']}日以上未更新")
        for doc in warn_docs[:3]:  # 最大3件
            rel_path = _get_relative_path(doc["path"])
            lines.append(f"   - {rel_path} ({doc['days']}日)")
        if len(warn_docs) > 3:
            lines.append(f"   ... 他 {len(warn_docs) - 3}件")

    lines.append("")
    lines.append("[ACTION]")
    if delete_docs:
        lines.append("  1. 不要なドキュメントを削除してください")
    if archive_docs:
        lines.append("  2. 必要なドキュメントは更新、不要なものはアーカイブしてください")
    lines.append("  3. 永続保存が必要な場合は PERMANENT_DOCS に追加してください")
    lines.append("")

    return lines


def archive_document(file_path: str) -> bool:
    """
    ドキュメントをアーカイブ

    Args:
        file_path: ファイルパス

    Returns:
        成功したか
    """
    try:
        src = Path(file_path)
        if not src.exists():
            return False

        # アーカイブディレクトリを作成
        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

        # 日付付きでアーカイブ
        timestamp = datetime.now().strftime("%Y%m%d")
        dest = ARCHIVE_DIR / f"{timestamp}_{src.name}"

        shutil.move(str(src), str(dest))

        # ログ記録
        _log_action("archive", file_path, str(dest))

        return True

    except Exception:
        return False


def run_freshness_check(directories: List[str] = None) -> Dict[str, Any]:
    """
    鮮度チェックを実行（session_start.py統合用）

    Args:
        directories: チェック対象ディレクトリ

    Returns:
        {
            "warnings": [...],
            "summary": {...}
        }
    """
    if directories is None:
        directories = [str(BASE_PATH / d) for d in CHECK_DIRECTORIES]

    all_stale = []

    for directory in directories:
        if Path(directory).exists():
            result = detect_stale_documents(directory)
            all_stale.extend(result.get("stale_docs", []))

    warnings = format_freshness_warnings(all_stale)

    return {
        "warnings": warnings,
        "stale_count": len(all_stale),
        "summary": {
            "delete": len([d for d in all_stale if d["status"] == "delete"]),
            "archive": len([d for d in all_stale if d["status"] == "archive"]),
            "warn": len([d for d in all_stale if d["status"] == "warn"]),
        }
    }


def _get_relative_path(file_path: str) -> str:
    """BASE_PATHからの相対パスを取得"""
    try:
        return str(Path(file_path).relative_to(BASE_PATH))
    except ValueError:
        return file_path


def _log_action(action: str, src: str, dest: str = None) -> None:
    """アクションをログに記録"""
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_file = LOG_DIR / f"{datetime.now().strftime('%Y-%m-%d')}.jsonl"

        entry = {
            "timestamp": datetime.now().isoformat(),
            "action": action,
            "source": src,
            "destination": dest,
        }

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


# ========================================
# CLI
# ========================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Document Freshness CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # check コマンド
    check_parser = subparsers.add_parser("check", help="Check document freshness")
    check_parser.add_argument("directory", nargs="?", default="docs/", help="Directory to check")

    # scan コマンド
    scan_parser = subparsers.add_parser("scan", help="Scan all directories")

    # archive コマンド
    archive_parser = subparsers.add_parser("archive", help="Archive a document")
    archive_parser.add_argument("file", help="File to archive")

    args = parser.parse_args()

    if args.command == "check":
        result = detect_stale_documents(args.directory)
        print(f"Directory: {args.directory}")
        print(f"Total: {result['total_count']}")
        print(f"Fresh: {result['fresh_count']}")
        print(f"Stale: {len(result['stale_docs'])}")
        print()
        if result["stale_docs"]:
            lines = format_freshness_warnings(result["stale_docs"])
            for line in lines:
                print(line)

    elif args.command == "scan":
        result = run_freshness_check()
        if result["warnings"]:
            for line in result["warnings"]:
                print(line)
        else:
            print("No stale documents found.")
        print()
        print(f"Summary: {result['summary']}")

    elif args.command == "archive":
        if archive_document(args.file):
            print(f"Archived: {args.file}")
        else:
            print(f"Failed to archive: {args.file}")

    else:
        parser.print_help()
