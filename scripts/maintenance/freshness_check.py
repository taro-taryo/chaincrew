#!/usr/bin/env python3
"""
freshness_check.py - ドキュメント鮮度チェッカー

ファイルの最終更新日をベースに、陳腐化したドキュメントを検出します。

Usage:
    python3 scripts/maintenance/freshness_check.py [--days N] [--path DIR]
    python3 scripts/maintenance/freshness_check.py --help

Options:
    --days N    陳腐化閾値（デフォルト: 30日）
    --path DIR  チェック対象ディレクトリ（デフォルト: docs/）
    --json      JSON形式で出力
    --archive   アーカイブ候補のみ表示（60日以上）
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Tuple

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))
from chaincrew.paths import get_project_root

# プロジェクトルート
BASE_PATH = get_project_root()


def get_file_age_days(file_path: Path) -> int:
    """ファイルの経過日数を取得"""
    try:
        mtime = file_path.stat().st_mtime
        modified_date = datetime.fromtimestamp(mtime)
        age = datetime.now() - modified_date
        return age.days
    except (OSError, IOError):
        return -1


def calculate_freshness_score(age_days: int, ttl_days: int = 90) -> int:
    """
    鮮度スコアを計算（0-100）

    Args:
        age_days: ファイルの経過日数
        ttl_days: TTL日数（デフォルト90日）

    Returns:
        鮮度スコア（100=新鮮、0=陳腐化）
    """
    if age_days < 0:
        return 0

    # 経過日数による線形減衰
    score = max(0, 100 - int((age_days / ttl_days) * 100))
    return score


def get_freshness_category(score: int) -> str:
    """鮮度スコアからカテゴリを取得"""
    if score >= 80:
        return "fresh"
    elif score >= 50:
        return "stale"
    elif score >= 20:
        return "archive_candidate"
    else:
        return "obsolete"


def scan_directory(
    target_dir: Path,
    extensions: List[str] = None,
    exclude_patterns: List[str] = None,
    base_path: Path = None
) -> List[Dict]:
    """
    ディレクトリをスキャンしてファイル情報を収集

    Args:
        target_dir: スキャン対象ディレクトリ
        extensions: 対象拡張子（Noneで全て）
        exclude_patterns: 除外パターン
        base_path: 相対パス計算の基準（Noneでtarget_dir）

    Returns:
        ファイル情報のリスト
    """
    if extensions is None:
        extensions = [".md", ".txt", ".json"]

    if exclude_patterns is None:
        exclude_patterns = [
            "README.md",
            "INDEX.md",
            "__pycache__",
            ".git",
            "node_modules",
        ]

    # 相対パス計算の基準を決定
    if base_path is None:
        base_path = target_dir

    results = []

    if not target_dir.exists():
        return results

    for file_path in target_dir.rglob("*"):
        if not file_path.is_file():
            continue

        # 拡張子チェック
        if file_path.suffix.lower() not in extensions:
            continue

        # 除外パターンチェック
        try:
            relative_path = str(file_path.relative_to(base_path))
        except ValueError:
            # base_pathの外にある場合はtarget_dirからの相対パスを使用
            relative_path = str(file_path.relative_to(target_dir))
        skip = False
        for pattern in exclude_patterns:
            if pattern in relative_path:
                skip = True
                break
        if skip:
            continue

        # ファイル情報収集
        age_days = get_file_age_days(file_path)
        score = calculate_freshness_score(age_days)
        category = get_freshness_category(score)

        results.append({
            "path": relative_path,
            "age_days": age_days,
            "score": score,
            "category": category,
            "size_bytes": file_path.stat().st_size,
            "modified": datetime.fromtimestamp(file_path.stat().st_mtime).isoformat(),
        })

    return results


def format_report(
    results: List[Dict],
    show_all: bool = False,
    archive_only: bool = False
) -> List[str]:
    """レポートをフォーマット"""
    lines = []

    # カテゴリ別に分類
    categories = {
        "fresh": [],
        "stale": [],
        "archive_candidate": [],
        "obsolete": [],
    }

    for item in results:
        categories[item["category"]].append(item)

    # ソート（スコア昇順=古い順）
    for cat in categories:
        categories[cat].sort(key=lambda x: x["score"])

    # ヘッダー
    lines.append("=" * 60)
    lines.append("ドキュメント鮮度レポート")
    lines.append(f"生成日時: {datetime.now().isoformat()}")
    lines.append("=" * 60)
    lines.append("")

    # サマリー
    lines.append("## サマリー")
    lines.append(f"  新鮮 (80-100): {len(categories['fresh'])}件")
    lines.append(f"  やや古い (50-79): {len(categories['stale'])}件")
    lines.append(f"  アーカイブ候補 (20-49): {len(categories['archive_candidate'])}件")
    lines.append(f"  陳腐化 (0-19): {len(categories['obsolete'])}件")
    lines.append("")

    # 詳細（アーカイブ候補と陳腐化）
    if archive_only:
        target_categories = ["archive_candidate", "obsolete"]
    elif show_all:
        target_categories = ["obsolete", "archive_candidate", "stale", "fresh"]
    else:
        target_categories = ["obsolete", "archive_candidate", "stale"]

    for cat in target_categories:
        items = categories[cat]
        if not items:
            continue

        cat_name = {
            "fresh": "新鮮",
            "stale": "やや古い",
            "archive_candidate": "アーカイブ候補",
            "obsolete": "陳腐化",
        }[cat]

        lines.append(f"## {cat_name} ({len(items)}件)")
        for item in items[:10]:  # 各カテゴリ上位10件
            lines.append(f"  - {item['path']}")
            lines.append(f"    スコア: {item['score']}/100, 経過: {item['age_days']}日")
        if len(items) > 10:
            lines.append(f"  ... 他 {len(items) - 10}件")
        lines.append("")

    return lines


def main():
    parser = argparse.ArgumentParser(
        description="ドキュメント鮮度チェッカー"
    )
    parser.add_argument(
        "--days", type=int, default=30,
        help="陳腐化閾値（日数）"
    )
    parser.add_argument(
        "--path", type=str, default="docs",
        help="チェック対象ディレクトリ"
    )
    parser.add_argument(
        "--json", action="store_true",
        help="JSON形式で出力"
    )
    parser.add_argument(
        "--archive", action="store_true",
        help="アーカイブ候補のみ表示"
    )
    parser.add_argument(
        "--all", action="store_true",
        help="全ファイルを表示"
    )

    args = parser.parse_args()

    target_dir = BASE_PATH / args.path

    if not target_dir.exists():
        print(f"Error: Directory not found: {target_dir}", file=sys.stderr)
        sys.exit(1)

    # スキャン実行
    results = scan_directory(target_dir, base_path=BASE_PATH)

    if args.json:
        # JSON出力
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        # テキストレポート
        report = format_report(
            results,
            show_all=args.all,
            archive_only=args.archive
        )
        print("\n".join(report))

    # 終了コード（陳腐化ファイルがあれば1）
    obsolete_count = sum(1 for r in results if r["category"] == "obsolete")
    sys.exit(1 if obsolete_count > 0 else 0)


if __name__ == "__main__":
    main()
