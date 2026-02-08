#!/usr/bin/env python3
"""
課題トラッキングシステム

監査で検出された課題のライフサイクル管理を行う。
- 課題の登録・更新・クローズ
- 重複検出
- ステータス管理
- CLI操作

課題ID体系: {カテゴリ}-{チェックID}-{連番}
例: S-01-001, R-02-003
"""

import argparse
import json
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Any

# プロジェクトルートをパスに追加
SCRIPT_DIR = Path(__file__).resolve().parent
_SCRIPT_GRANDPARENT = SCRIPT_DIR.parent.parent
sys.path.insert(0, str(_SCRIPT_GRANDPARENT / "src"))
sys.path.insert(0, str(_SCRIPT_GRANDPARENT / "scripts"))
from chaincrew.paths import get_project_root

PROJECT_ROOT = get_project_root()

from audit.models import AuditReport, AuditIssue


class IssueStatus(Enum):
    """課題ステータス"""
    DETECTED = "detected"       # 検出
    REGISTERED = "registered"   # 登録
    IN_PROGRESS = "in_progress" # 対応中
    FIXED = "fixed"             # 修正済み
    VERIFIED = "verified"       # 検証済み
    CLOSED = "closed"           # クローズ

    @classmethod
    def from_string(cls, value: str) -> "IssueStatus":
        """文字列からステータスを取得"""
        for status in cls:
            if status.value == value:
                return status
        raise ValueError(f"Invalid status: {value}. Valid: {[s.value for s in cls]}")


@dataclass
class TrackedIssue:
    """トラッキング対象の課題"""
    id: str                              # 課題ID (例: S-01-001)
    category: str                        # カテゴリ
    check_id: str                        # チェックID
    severity: str                        # 重要度
    file: str                            # 対象ファイル
    message: str                         # 課題の説明
    status: str = IssueStatus.DETECTED.value  # ステータス
    line: Optional[int] = None           # 行番号
    fix_hint: Optional[str] = None       # 修正ヒント
    detected_at: str = ""                # 検出日時
    updated_at: str = ""                 # 更新日時
    closed_at: Optional[str] = None      # クローズ日時
    close_reason: Optional[str] = None   # クローズ理由
    assignee: Optional[str] = None       # 担当者
    fix_pr: Optional[str] = None         # 修正PR
    notes: List[str] = field(default_factory=list)  # メモ

    def to_dict(self) -> Dict[str, Any]:
        """辞書形式に変換"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TrackedIssue":
        """辞書から生成"""
        # notes がない場合の互換性
        if "notes" not in data:
            data["notes"] = []
        return cls(**data)

    @classmethod
    def from_audit_issue(cls, audit_issue: AuditIssue) -> "TrackedIssue":
        """AuditIssueから生成"""
        now = datetime.now().isoformat()
        return cls(
            id=audit_issue.id,
            category=audit_issue.category,
            check_id=audit_issue.check_id,
            severity=audit_issue.severity,
            file=audit_issue.file,
            message=audit_issue.message,
            line=audit_issue.line,
            fix_hint=audit_issue.fix_hint,
            detected_at=now,
            updated_at=now,
        )

    def get_duplicate_key(self) -> str:
        """重複検出用キーを生成"""
        return f"{self.file}:{self.line or 0}:{self.check_id}"


@dataclass
class IssueHistory:
    """課題の変更履歴"""
    issue_id: str
    action: str                   # registered, status_change, assigned, closed
    old_value: Optional[str]
    new_value: str
    timestamp: str
    actor: str = "system"

    def to_dict(self) -> Dict[str, Any]:
        """辞書形式に変換"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "IssueHistory":
        """辞書から生成"""
        return cls(**data)


class IssueTracker:
    """課題トラッキングシステム"""

    def __init__(self, issues_dir: Optional[Path] = None):
        """
        初期化

        Args:
            issues_dir: 課題データの保存ディレクトリ
        """
        if issues_dir is None:
            issues_dir = PROJECT_ROOT / "data" / "issues"

        self.issues_dir = Path(issues_dir)
        self.issues_dir.mkdir(parents=True, exist_ok=True)

        self.issues_file = self.issues_dir / "detected_issues.json"
        self.history_file = self.issues_dir / "fix_history.json"

        # データをロード
        self._issues: Dict[str, TrackedIssue] = {}
        self._history: List[IssueHistory] = []
        self._issue_counters: Dict[str, int] = {}  # check_id -> counter

        self._load()

    def _load(self) -> None:
        """ファイルからデータをロード"""
        # 課題データをロード
        if self.issues_file.exists():
            try:
                data = json.loads(self.issues_file.read_text(encoding="utf-8"))
                self._issues = {
                    k: TrackedIssue.from_dict(v)
                    for k, v in data.get("issues", {}).items()
                }
                self._issue_counters = data.get("counters", {})
            except (json.JSONDecodeError, KeyError) as e:
                print(f"Warning: Failed to load issues file: {e}", file=sys.stderr)
                self._issues = {}
                self._issue_counters = {}

        # 履歴データをロード
        if self.history_file.exists():
            try:
                data = json.loads(self.history_file.read_text(encoding="utf-8"))
                self._history = [
                    IssueHistory.from_dict(h) for h in data.get("history", [])
                ]
            except (json.JSONDecodeError, KeyError) as e:
                print(f"Warning: Failed to load history file: {e}", file=sys.stderr)
                self._history = []

    def _save(self) -> None:
        """データをファイルに保存"""
        # 課題データを保存
        issues_data = {
            "issues": {k: v.to_dict() for k, v in self._issues.items()},
            "counters": self._issue_counters,
            "updated_at": datetime.now().isoformat(),
        }
        self.issues_file.write_text(
            json.dumps(issues_data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

        # 履歴データを保存
        history_data = {
            "history": [h.to_dict() for h in self._history],
            "updated_at": datetime.now().isoformat(),
        }
        self.history_file.write_text(
            json.dumps(history_data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

    def _generate_issue_id(self, check_id: str) -> str:
        """課題IDを生成"""
        # カテゴリプレフィックス（S, R, E, L）とチェック番号を使用
        counter = self._issue_counters.get(check_id, 0) + 1
        self._issue_counters[check_id] = counter
        return f"{check_id}-{counter:03d}"

    def _is_duplicate(self, issue: TrackedIssue) -> Optional[str]:
        """
        重複をチェック

        同一ファイル・同一行・同一チェックIDの課題は重複とみなす

        Returns:
            重複している既存課題のID、または None
        """
        new_key = issue.get_duplicate_key()
        for existing_id, existing in self._issues.items():
            # クローズ済みは重複チェック対象外
            if existing.status == IssueStatus.CLOSED.value:
                continue
            if existing.get_duplicate_key() == new_key:
                return existing_id
        return None

    def _add_history(
        self,
        issue_id: str,
        action: str,
        old_value: Optional[str],
        new_value: str,
        actor: str = "system"
    ) -> None:
        """履歴を追加"""
        self._history.append(IssueHistory(
            issue_id=issue_id,
            action=action,
            old_value=old_value,
            new_value=new_value,
            timestamp=datetime.now().isoformat(),
            actor=actor,
        ))

    def register_issues(self, report: AuditReport) -> Dict[str, List[str]]:
        """
        監査レポートから課題を登録

        Args:
            report: 監査レポート

        Returns:
            {"registered": [...], "duplicates": [...]}
        """
        registered = []
        duplicates = []

        for audit_issue in report.issues:
            tracked = TrackedIssue.from_audit_issue(audit_issue)

            # 重複チェック
            dup_id = self._is_duplicate(tracked)
            if dup_id:
                duplicates.append(f"{audit_issue.id} (duplicate of {dup_id})")
                continue

            # 新しいIDを生成
            new_id = self._generate_issue_id(audit_issue.check_id)
            tracked.id = new_id
            tracked.status = IssueStatus.REGISTERED.value
            tracked.updated_at = datetime.now().isoformat()

            self._issues[new_id] = tracked
            self._add_history(new_id, "registered", None, "registered")
            registered.append(new_id)

        self._save()
        return {"registered": registered, "duplicates": duplicates}

    def update_status(
        self,
        issue_id: str,
        new_status: str,
        actor: str = "system"
    ) -> bool:
        """
        課題ステータスを更新

        Args:
            issue_id: 課題ID
            new_status: 新しいステータス
            actor: 更新者

        Returns:
            成功したかどうか
        """
        if issue_id not in self._issues:
            print(f"Error: Issue not found: {issue_id}", file=sys.stderr)
            return False

        # ステータスのバリデーション
        try:
            IssueStatus.from_string(new_status)
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            return False

        issue = self._issues[issue_id]
        old_status = issue.status

        if old_status == new_status:
            print(f"Status unchanged: {issue_id} is already {new_status}")
            return True

        issue.status = new_status
        issue.updated_at = datetime.now().isoformat()

        self._add_history(issue_id, "status_change", old_status, new_status, actor)
        self._save()

        print(f"Updated: {issue_id} {old_status} -> {new_status}")
        return True

    def assign(self, issue_id: str, assignee: str) -> bool:
        """
        課題を担当者にアサイン

        Args:
            issue_id: 課題ID
            assignee: 担当者

        Returns:
            成功したかどうか
        """
        if issue_id not in self._issues:
            print(f"Error: Issue not found: {issue_id}", file=sys.stderr)
            return False

        issue = self._issues[issue_id]
        old_assignee = issue.assignee
        issue.assignee = assignee
        issue.updated_at = datetime.now().isoformat()

        self._add_history(issue_id, "assigned", old_assignee, assignee)
        self._save()

        print(f"Assigned: {issue_id} -> {assignee}")
        return True

    def close(
        self,
        issue_id: str,
        reason: Optional[str] = None,
        fix_pr: Optional[str] = None
    ) -> bool:
        """
        課題をクローズ

        Args:
            issue_id: 課題ID
            reason: クローズ理由
            fix_pr: 修正PR

        Returns:
            成功したかどうか
        """
        if issue_id not in self._issues:
            print(f"Error: Issue not found: {issue_id}", file=sys.stderr)
            return False

        issue = self._issues[issue_id]

        if issue.status == IssueStatus.CLOSED.value:
            print(f"Warning: {issue_id} is already closed")
            return True

        old_status = issue.status
        issue.status = IssueStatus.CLOSED.value
        issue.closed_at = datetime.now().isoformat()
        issue.updated_at = issue.closed_at
        issue.close_reason = reason
        if fix_pr:
            issue.fix_pr = fix_pr

        self._add_history(issue_id, "closed", old_status, IssueStatus.CLOSED.value)
        self._save()

        print(f"Closed: {issue_id}" + (f" (reason: {reason})" if reason else ""))
        return True

    def add_note(self, issue_id: str, note: str) -> bool:
        """
        課題にメモを追加

        Args:
            issue_id: 課題ID
            note: メモ

        Returns:
            成功したかどうか
        """
        if issue_id not in self._issues:
            print(f"Error: Issue not found: {issue_id}", file=sys.stderr)
            return False

        issue = self._issues[issue_id]
        timestamped_note = f"[{datetime.now().isoformat()}] {note}"
        issue.notes.append(timestamped_note)
        issue.updated_at = datetime.now().isoformat()

        self._save()
        print(f"Note added to {issue_id}")
        return True

    def get_issue(self, issue_id: str) -> Optional[TrackedIssue]:
        """課題を取得"""
        return self._issues.get(issue_id)

    def get_all_issues(self) -> List[TrackedIssue]:
        """全課題を取得"""
        return list(self._issues.values())

    def get_open_issues(self) -> List[TrackedIssue]:
        """未解決課題を取得"""
        return [
            issue for issue in self._issues.values()
            if issue.status != IssueStatus.CLOSED.value
        ]

    def get_issues_by_status(self, status: str) -> List[TrackedIssue]:
        """ステータスで課題をフィルタ"""
        return [
            issue for issue in self._issues.values()
            if issue.status == status
        ]

    def get_issues_by_severity(self, severity: str) -> List[TrackedIssue]:
        """重要度で課題をフィルタ"""
        return [
            issue for issue in self._issues.values()
            if issue.severity == severity
        ]

    def get_summary(self) -> Dict[str, Any]:
        """
        サマリーを取得

        Returns:
            統計情報を含む辞書
        """
        total = len(self._issues)
        by_status = {}
        by_severity = {}
        by_category = {}

        for issue in self._issues.values():
            by_status[issue.status] = by_status.get(issue.status, 0) + 1
            by_severity[issue.severity] = by_severity.get(issue.severity, 0) + 1
            by_category[issue.category] = by_category.get(issue.category, 0) + 1

        open_count = sum(
            count for status, count in by_status.items()
            if status != IssueStatus.CLOSED.value
        )

        return {
            "total": total,
            "open": open_count,
            "closed": by_status.get(IssueStatus.CLOSED.value, 0),
            "by_status": by_status,
            "by_severity": by_severity,
            "by_category": by_category,
        }

    def get_history(self, issue_id: Optional[str] = None) -> List[IssueHistory]:
        """
        履歴を取得

        Args:
            issue_id: 特定課題のみの場合はそのID
        """
        if issue_id:
            return [h for h in self._history if h.issue_id == issue_id]
        return self._history


def format_issue_table(issues: List[TrackedIssue]) -> str:
    """課題をテーブル形式でフォーマット"""
    if not issues:
        return "No issues found."

    # ヘッダー
    lines = [
        f"{'ID':<12} {'Status':<12} {'Severity':<8} {'File':<40} Message",
        "-" * 100,
    ]

    for issue in issues:
        file_display = issue.file[-37:] + "..." if len(issue.file) > 40 else issue.file
        message_display = issue.message[:50] + "..." if len(issue.message) > 50 else issue.message
        lines.append(
            f"{issue.id:<12} {issue.status:<12} {issue.severity:<8} {file_display:<40} {message_display}"
        )

    return "\n".join(lines)


def cmd_list(args: argparse.Namespace, tracker: IssueTracker) -> int:
    """list コマンド: 課題一覧を表示"""
    issues = tracker.get_all_issues()

    # フィルタ
    if args.status:
        issues = [i for i in issues if i.status == args.status]
    if args.severity:
        issues = [i for i in issues if i.severity == args.severity]
    if args.open_only:
        issues = [i for i in issues if i.status != IssueStatus.CLOSED.value]

    print(format_issue_table(issues))
    print(f"\nTotal: {len(issues)} issue(s)")
    return 0


def cmd_add(args: argparse.Namespace, tracker: IssueTracker) -> int:
    """add コマンド: 監査レポートから課題を追加"""
    audit_file = Path(args.from_audit)

    if not audit_file.exists():
        print(f"Error: Audit file not found: {audit_file}", file=sys.stderr)
        return 1

    try:
        report = AuditReport.from_json(audit_file.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"Error: Failed to parse audit file: {e}", file=sys.stderr)
        return 1

    result = tracker.register_issues(report)

    print(f"Registered: {len(result['registered'])} issue(s)")
    for issue_id in result['registered']:
        print(f"  - {issue_id}")

    if result['duplicates']:
        print(f"\nSkipped (duplicates): {len(result['duplicates'])}")
        for dup in result['duplicates']:
            print(f"  - {dup}")

    return 0


def cmd_update(args: argparse.Namespace, tracker: IssueTracker) -> int:
    """update コマンド: ステータスを更新"""
    success = tracker.update_status(args.issue_id, args.status, args.actor or "cli")
    return 0 if success else 1


def cmd_close(args: argparse.Namespace, tracker: IssueTracker) -> int:
    """close コマンド: 課題をクローズ"""
    success = tracker.close(args.issue_id, args.reason, args.fix_pr)
    return 0 if success else 1


def cmd_show(args: argparse.Namespace, tracker: IssueTracker) -> int:
    """show コマンド: 課題の詳細を表示"""
    issue = tracker.get_issue(args.issue_id)

    if not issue:
        print(f"Error: Issue not found: {args.issue_id}", file=sys.stderr)
        return 1

    print(f"Issue: {issue.id}")
    print(f"  Status:     {issue.status}")
    print(f"  Severity:   {issue.severity}")
    print(f"  Category:   {issue.category}")
    print(f"  Check ID:   {issue.check_id}")
    print(f"  File:       {issue.file}")
    if issue.line:
        print(f"  Line:       {issue.line}")
    print(f"  Message:    {issue.message}")
    if issue.fix_hint:
        print(f"  Fix Hint:   {issue.fix_hint}")
    print(f"  Detected:   {issue.detected_at}")
    print(f"  Updated:    {issue.updated_at}")
    if issue.assignee:
        print(f"  Assignee:   {issue.assignee}")
    if issue.closed_at:
        print(f"  Closed:     {issue.closed_at}")
        if issue.close_reason:
            print(f"  Reason:     {issue.close_reason}")
    if issue.fix_pr:
        print(f"  Fix PR:     {issue.fix_pr}")
    if issue.notes:
        print("  Notes:")
        for note in issue.notes:
            print(f"    - {note}")

    # 履歴を表示
    if args.history:
        history = tracker.get_history(args.issue_id)
        if history:
            print("\n  History:")
            for h in history:
                print(f"    [{h.timestamp}] {h.action}: {h.old_value} -> {h.new_value}")

    return 0


def cmd_stats(args: argparse.Namespace, tracker: IssueTracker) -> int:
    """stats コマンド: 統計情報を表示"""
    summary = tracker.get_summary()

    print("=== Issue Statistics ===\n")
    print(f"Total:  {summary['total']}")
    print(f"Open:   {summary['open']}")
    print(f"Closed: {summary['closed']}")

    print("\n--- By Status ---")
    for status, count in sorted(summary['by_status'].items()):
        print(f"  {status}: {count}")

    print("\n--- By Severity ---")
    for severity in ["critical", "high", "medium", "low"]:
        count = summary['by_severity'].get(severity, 0)
        print(f"  {severity}: {count}")

    print("\n--- By Category ---")
    for category, count in sorted(summary['by_category'].items()):
        print(f"  {category}: {count}")

    return 0


def cmd_assign(args: argparse.Namespace, tracker: IssueTracker) -> int:
    """assign コマンド: 担当者をアサイン"""
    success = tracker.assign(args.issue_id, args.assignee)
    return 0 if success else 1


def cmd_note(args: argparse.Namespace, tracker: IssueTracker) -> int:
    """note コマンド: メモを追加"""
    success = tracker.add_note(args.issue_id, args.message)
    return 0 if success else 1


def main():
    """メインエントリポイント"""
    parser = argparse.ArgumentParser(
        description="Issue Tracking System for ChainCrew Audit",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # List all issues
  python issue_tracker.py list

  # List open issues only
  python issue_tracker.py list --open

  # List by status
  python issue_tracker.py list --status in_progress

  # List by severity
  python issue_tracker.py list --severity critical

  # Add issues from audit report
  python issue_tracker.py add --from-audit data/audit/audit_report.json

  # Update issue status
  python issue_tracker.py update S-01-001 --status in_progress

  # Close an issue
  python issue_tracker.py close S-01-001 --reason "Fixed in PR #42"

  # Show issue details
  python issue_tracker.py show S-01-001 --history

  # Show statistics
  python issue_tracker.py stats
"""
    )

    parser.add_argument(
        "--issues-dir",
        type=str,
        help="Directory for issue data files"
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # list コマンド
    list_parser = subparsers.add_parser("list", help="List issues")
    list_parser.add_argument("--status", help="Filter by status")
    list_parser.add_argument("--severity", help="Filter by severity")
    list_parser.add_argument("--open", dest="open_only", action="store_true", help="Show open issues only")

    # add コマンド
    add_parser = subparsers.add_parser("add", help="Add issues from audit report")
    add_parser.add_argument("--from-audit", required=True, help="Path to audit report JSON")

    # update コマンド
    update_parser = subparsers.add_parser("update", help="Update issue status")
    update_parser.add_argument("issue_id", help="Issue ID")
    update_parser.add_argument("--status", required=True,
                               choices=[s.value for s in IssueStatus],
                               help="New status")
    update_parser.add_argument("--actor", help="Actor name")

    # close コマンド
    close_parser = subparsers.add_parser("close", help="Close an issue")
    close_parser.add_argument("issue_id", help="Issue ID")
    close_parser.add_argument("--reason", help="Close reason")
    close_parser.add_argument("--fix-pr", help="Fix PR reference")

    # show コマンド
    show_parser = subparsers.add_parser("show", help="Show issue details")
    show_parser.add_argument("issue_id", help="Issue ID")
    show_parser.add_argument("--history", action="store_true", help="Show history")

    # stats コマンド
    subparsers.add_parser("stats", help="Show statistics")

    # assign コマンド
    assign_parser = subparsers.add_parser("assign", help="Assign issue to someone")
    assign_parser.add_argument("issue_id", help="Issue ID")
    assign_parser.add_argument("--assignee", required=True, help="Assignee name")

    # note コマンド
    note_parser = subparsers.add_parser("note", help="Add note to issue")
    note_parser.add_argument("issue_id", help="Issue ID")
    note_parser.add_argument("--message", "-m", required=True, help="Note message")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 1

    # トラッカーを初期化
    issues_dir = Path(args.issues_dir) if args.issues_dir else None
    tracker = IssueTracker(issues_dir)

    # コマンドを実行
    commands = {
        "list": cmd_list,
        "add": cmd_add,
        "update": cmd_update,
        "close": cmd_close,
        "show": cmd_show,
        "stats": cmd_stats,
        "assign": cmd_assign,
        "note": cmd_note,
    }

    return commands[args.command](args, tracker)


if __name__ == "__main__":
    sys.exit(main())
