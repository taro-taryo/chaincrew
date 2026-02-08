#!/usr/bin/env python3
"""
Issue Reporter - バグ/不備報告スクリプト
==========================================

バグや仕組みの不備を発見した際に、IDEAフロー（分解キュー）に
自動登録するためのスクリプト。

使用方法:
    python3 scripts/report_issue.py "説明" --severity high
    python3 scripts/report_issue.py "説明" --severity medium --category chaincrew
    python3 scripts/report_issue.py --check  # 重複チェックのみ
    python3 scripts/report_issue.py --generate-md  # status/bugs.md を生成

重大度レベル:
    critical: システム停止・データ損失リスク → P0
    high: 機能不全・ワークフロー阻害 → P0
    medium: 改善が望ましい → P1
    low: 軽微な問題 → P2

バージョン: 1.0.0
更新日: 2026-01-18
"""

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
PENDING_DIR = BASE_PATH / "data" / "tasks" / "pending"
ISSUES_LOG = BASE_PATH / "logs" / "issues.json"
BUGS_MD = BASE_PATH / "status" / "bugs.md"

# 重大度 → 優先度マッピング
SEVERITY_TO_PRIORITY = {
    "critical": "P0",
    "high": "P0",
    "medium": "P1",
    "low": "P2",
}

# カテゴリ一覧
CATEGORIES = [
    "chaincrew",      # ChainCrewシステム
    "hook",           # フック機能
    "mcp",            # MCPサーバー
    "script",         # スクリプト
    "workflow",       # ワークフロー
    "documentation",  # ドキュメント
    "ui",             # UI/UX
    "performance",    # パフォーマンス
    "security",       # セキュリティ
    "other",          # その他
]


def generate_issue_hash(description: str, category: str) -> str:
    """
    問題のハッシュを生成（重複検出用）

    Args:
        description: 問題の説明
        category: カテゴリ

    Returns:
        8文字のハッシュ
    """
    # 説明文を正規化（小文字化、空白除去）
    normalized = description.lower().replace(" ", "").replace("　", "")
    content = f"{category}:{normalized}"
    return hashlib.sha256(content.encode()).hexdigest()[:8]


def load_issues_log() -> Dict[str, Any]:
    """過去の問題ログを読み込み"""
    if ISSUES_LOG.exists():
        try:
            return json.loads(ISSUES_LOG.read_text(encoding='utf-8'))
        except Exception:
            pass
    return {"issues": [], "hashes": []}


def save_issues_log(data: Dict[str, Any]) -> None:
    """問題ログを保存"""
    ISSUES_LOG.parent.mkdir(parents=True, exist_ok=True)
    ISSUES_LOG.write_text(json.dumps(data, ensure_ascii=False, indent=2))


def check_duplicate(issue_hash: str, issues_log: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    重複チェック

    Args:
        issue_hash: 問題のハッシュ
        issues_log: 過去の問題ログ

    Returns:
        重複があれば既存の問題情報、なければNone
    """
    for issue in issues_log.get("issues", []):
        if issue.get("hash") == issue_hash:
            return issue
    return None


def queue_to_idea_flow(
    description: str,
    severity: str,
    category: str,
    issue_hash: str,
    context: Optional[str] = None
) -> str:
    """
    IDEAフロー（分解キュー）に問題を追加

    Args:
        description: 問題の説明
        severity: 重大度
        category: カテゴリ
        issue_hash: 問題ハッシュ
        context: 追加コンテキスト

    Returns:
        作成したファイルパス
    """
    PENDING_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_id = f"issue-{timestamp}"
    file_path = PENDING_DIR / f"{file_id}.json"

    priority = SEVERITY_TO_PRIORITY.get(severity, "P1")

    task_input = f"""【Issue Report】{description}

重大度: {severity} ({priority})
カテゴリ: {category}
報告日時: {datetime.now().isoformat()}
ハッシュ: {issue_hash}

{f"コンテキスト: {context}" if context else ""}

対応方針:
1. 問題の再現手順を確認
2. 根本原因を特定
3. 修正案を設計
4. 実装・テスト
5. 完了確認
"""

    data = {
        "id": file_id,
        "timestamp": datetime.now().isoformat(),
        "user_input": task_input,
        "context": {
            "source": "report_issue.py",
            "severity": severity,
            "category": category,
            "priority": priority,
        },
        "analysis": {
            "type": "new_task",
            "confidence": 0.9,
            "granularity": 3,
        },
        "status": "pending",
        "created_at": datetime.now().isoformat()
    }

    file_path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    return str(file_path)


def report_issue(
    description: str,
    severity: str = "medium",
    category: str = "other",
    context: Optional[str] = None,
    force: bool = False
) -> Dict[str, Any]:
    """
    問題を報告

    Args:
        description: 問題の説明
        severity: 重大度 (critical/high/medium/low)
        category: カテゴリ
        context: 追加コンテキスト
        force: 重複でも強制登録

    Returns:
        結果情報
    """
    # 入力検証
    if severity not in SEVERITY_TO_PRIORITY:
        return {
            "success": False,
            "error": f"無効な重大度: {severity}。有効な値: {list(SEVERITY_TO_PRIORITY.keys())}"
        }

    if category not in CATEGORIES:
        return {
            "success": False,
            "error": f"無効なカテゴリ: {category}。有効な値: {CATEGORIES}"
        }

    # ハッシュ生成
    issue_hash = generate_issue_hash(description, category)

    # 重複チェック
    issues_log = load_issues_log()
    duplicate = check_duplicate(issue_hash, issues_log)

    if duplicate and not force:
        return {
            "success": False,
            "error": "重複検出",
            "duplicate": {
                "hash": issue_hash,
                "original_id": duplicate.get("id"),
                "original_date": duplicate.get("reported_at"),
                "status": duplicate.get("status", "unknown")
            },
            "hint": "--forceオプションで強制登録可能"
        }

    # IDEAフローにキュー追加
    queue_path = queue_to_idea_flow(
        description=description,
        severity=severity,
        category=category,
        issue_hash=issue_hash,
        context=context
    )

    # ログに記録
    issue_record = {
        "id": Path(queue_path).stem,
        "hash": issue_hash,
        "description": description,
        "severity": severity,
        "category": category,
        "priority": SEVERITY_TO_PRIORITY[severity],
        "reported_at": datetime.now().isoformat(),
        "status": "pending",
        "queue_path": queue_path
    }

    issues_log["issues"].append(issue_record)
    if issue_hash not in issues_log.get("hashes", []):
        issues_log.setdefault("hashes", []).append(issue_hash)
    save_issues_log(issues_log)

    return {
        "success": True,
        "issue": issue_record,
        "queue_path": queue_path,
        "message": f"問題をIDEAフローに登録しました ({SEVERITY_TO_PRIORITY[severity]})"
    }


def list_recent_issues(limit: int = 10) -> List[Dict[str, Any]]:
    """最近の問題一覧を取得"""
    issues_log = load_issues_log()
    issues = issues_log.get("issues", [])
    return sorted(issues, key=lambda x: x.get("reported_at", ""), reverse=True)[:limit]


def generate_bugs_md() -> Dict[str, Any]:
    """
    issues.jsonからbugs.mdを生成

    Returns:
        生成結果情報
    """
    issues_log = load_issues_log()
    issues = issues_log.get("issues", [])

    if not issues:
        return {
            "success": False,
            "error": "記録されたバグがありません"
        }

    # ステータス別に分類
    pending_issues = [i for i in issues if i.get("status") == "pending"]
    fixed_issues = [i for i in issues if i.get("status") == "fixed"]
    other_issues = [i for i in issues if i.get("status") not in ["pending", "fixed"]]

    # 優先度でソート
    priority_order = {"P0": 0, "P1": 1, "P2": 2}
    pending_issues.sort(key=lambda x: (priority_order.get(x.get("priority", "P2"), 3), x.get("reported_at", "")))
    fixed_issues.sort(key=lambda x: x.get("fixed_at", x.get("reported_at", "")), reverse=True)

    # Markdown生成
    lines = [
        "# バグ・不備一覧",
        "",
        f"**更新日時:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"**総件数:** {len(issues)}件（未解決: {len(pending_issues)}、解決済み: {len(fixed_issues)}）",
        "",
        "---",
        "",
    ]

    # 未解決バグ
    if pending_issues:
        lines.extend([
            "## 🔴 未解決バグ",
            "",
        ])
        for issue in pending_issues:
            lines.extend(_format_issue_md(issue, show_fix=False))
        lines.append("")

    # 解決済みバグ
    if fixed_issues:
        lines.extend([
            "## ✅ 解決済みバグ",
            "",
        ])
        for issue in fixed_issues:
            lines.extend(_format_issue_md(issue, show_fix=True))
        lines.append("")

    # その他
    if other_issues:
        lines.extend([
            "## 📋 その他",
            "",
        ])
        for issue in other_issues:
            lines.extend(_format_issue_md(issue, show_fix=False))
        lines.append("")

    # 統計
    lines.extend([
        "---",
        "",
        "## 統計",
        "",
        "### 優先度別",
        "",
        f"| 優先度 | 未解決 | 解決済み |",
        f"|--------|--------|----------|",
    ])

    for priority in ["P0", "P1", "P2"]:
        pending_count = len([i for i in pending_issues if i.get("priority") == priority])
        fixed_count = len([i for i in fixed_issues if i.get("priority") == priority])
        lines.append(f"| {priority} | {pending_count} | {fixed_count} |")

    lines.extend([
        "",
        "### カテゴリ別",
        "",
        "| カテゴリ | 件数 |",
        "|----------|------|",
    ])

    category_counts = {}
    for issue in issues:
        cat = issue.get("category", "other")
        category_counts[cat] = category_counts.get(cat, 0) + 1

    for cat, count in sorted(category_counts.items(), key=lambda x: -x[1]):
        lines.append(f"| {cat} | {count} |")

    lines.extend([
        "",
        "---",
        "",
        f"*自動生成: scripts/report_issue.py --generate-md*",
    ])

    # ファイル書き込み
    BUGS_MD.parent.mkdir(parents=True, exist_ok=True)
    BUGS_MD.write_text("\n".join(lines), encoding="utf-8")

    return {
        "success": True,
        "path": str(BUGS_MD),
        "total": len(issues),
        "pending": len(pending_issues),
        "fixed": len(fixed_issues),
    }


def _format_issue_md(issue: Dict[str, Any], show_fix: bool = False) -> List[str]:
    """
    個別バグをMarkdown形式にフォーマット

    Args:
        issue: バグ情報
        show_fix: 修正情報を表示するか

    Returns:
        Markdown行のリスト
    """
    lines = []
    priority = issue.get("priority", "P2")
    description = issue.get("description", "（説明なし）")
    category = issue.get("category", "other")
    reported_at = issue.get("reported_at", "")[:10]
    issue_hash = issue.get("hash", "")[:8]

    lines.append(f"### [{priority}] {description[:80]}")
    lines.append("")
    lines.append(f"- **ハッシュ:** `{issue_hash}`")
    lines.append(f"- **カテゴリ:** {category}")
    lines.append(f"- **報告日:** {reported_at}")

    if issue.get("root_cause"):
        lines.append(f"- **根本原因:** {issue['root_cause']}")

    if issue.get("impact"):
        lines.append(f"- **影響:** {issue['impact']}")

    if show_fix and issue.get("status") == "fixed":
        fixed_at = issue.get("fixed_at", "")[:10]
        fix_desc = issue.get("fix_description", "")
        lines.append(f"- **修正日:** {fixed_at}")
        if fix_desc:
            lines.append(f"- **修正内容:** {fix_desc}")

    if issue.get("note"):
        lines.append(f"- **備考:** {issue['note']}")

    if issue.get("recommendation"):
        lines.append(f"- **推奨対応:** {issue['recommendation']}")

    lines.append("")
    return lines


def main():
    """メイン処理"""
    parser = argparse.ArgumentParser(
        description="Issue Reporter - バグ/不備報告スクリプト",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
例:
  python3 scripts/report_issue.py "ChainCrewタスクが正常に完了しない" --severity high --category chaincrew
  python3 scripts/report_issue.py "ドキュメントの記載が古い" --severity low --category documentation
  python3 scripts/report_issue.py --list  # 最近の問題一覧
        """
    )

    parser.add_argument(
        "description",
        nargs="?",
        help="問題の説明"
    )
    parser.add_argument(
        "--severity", "-s",
        choices=["critical", "high", "medium", "low"],
        default="medium",
        help="重大度 (default: medium)"
    )
    parser.add_argument(
        "--category", "-c",
        choices=CATEGORIES,
        default="other",
        help=f"カテゴリ (default: other)"
    )
    parser.add_argument(
        "--context", "-x",
        help="追加コンテキスト"
    )
    parser.add_argument(
        "--force", "-f",
        action="store_true",
        help="重複でも強制登録"
    )
    parser.add_argument(
        "--list", "-l",
        action="store_true",
        help="最近の問題一覧を表示"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="重複チェックのみ（登録しない）"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="JSON形式で出力"
    )
    parser.add_argument(
        "--generate-md",
        action="store_true",
        help="issues.jsonからstatus/bugs.mdを生成"
    )

    args = parser.parse_args()

    # Markdown生成
    if args.generate_md:
        result = generate_bugs_md()
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            if result["success"]:
                print(f"✅ bugs.mdを生成しました")
                print(f"   ファイル: {result['path']}")
                print(f"   総件数: {result['total']}件")
                print(f"   未解決: {result['pending']}件")
                print(f"   解決済み: {result['fixed']}件")
            else:
                print(f"❌ 生成失敗: {result['error']}")
                return 1
        return 0

    # 一覧表示
    if args.list:
        issues = list_recent_issues()
        if args.json:
            print(json.dumps(issues, ensure_ascii=False, indent=2))
        else:
            print(f"最近の問題 ({len(issues)}件):")
            for issue in issues:
                status_icon = "✅" if issue.get("status") == "resolved" else "🔴"
                print(f"  {status_icon} [{issue['priority']}] {issue['description'][:50]}...")
                print(f"      カテゴリ: {issue['category']}, 報告: {issue['reported_at'][:10]}")
        return 0

    # 説明が必要
    if not args.description:
        parser.print_help()
        return 1

    # 重複チェックのみ
    if args.check:
        issue_hash = generate_issue_hash(args.description, args.category)
        issues_log = load_issues_log()
        duplicate = check_duplicate(issue_hash, issues_log)

        if duplicate:
            print(f"重複検出: {duplicate['id']}")
            print(f"  報告日: {duplicate['reported_at']}")
            print(f"  ステータス: {duplicate.get('status', 'unknown')}")
            return 1
        else:
            print("重複なし - 登録可能")
            return 0

    # 問題報告
    result = report_issue(
        description=args.description,
        severity=args.severity,
        category=args.category,
        context=args.context,
        force=args.force
    )

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        if result["success"]:
            issue = result["issue"]
            print(f"✅ 問題を登録しました")
            print(f"   ID: {issue['id']}")
            print(f"   優先度: {issue['priority']}")
            print(f"   カテゴリ: {issue['category']}")
            print(f"   キュー: {result['queue_path']}")
        else:
            print(f"❌ 登録失敗: {result['error']}")
            if "duplicate" in result:
                dup = result["duplicate"]
                print(f"   既存ID: {dup['original_id']}")
                print(f"   報告日: {dup['original_date']}")
            if "hint" in result:
                print(f"   ヒント: {result['hint']}")
            return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
