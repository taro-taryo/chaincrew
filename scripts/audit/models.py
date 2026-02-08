"""
監査システム - データモデル定義

監査結果を格納するデータモデルを定義
"""

from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any
from datetime import datetime
import json


@dataclass
class AuditIssue:
    """監査で検出された課題"""
    id: str                      # 例: "S-01-001"
    category: str                # static_analysis, reference, runtime, logic
    check_id: str                # S-01, R-01, etc.
    severity: str                # critical, high, medium, low
    file: str                    # 対象ファイルパス
    message: str                 # 課題の説明
    line: Optional[int] = None   # 行番号（特定可能な場合）
    fix_hint: Optional[str] = None  # 修正のヒント

    def to_dict(self) -> Dict[str, Any]:
        """辞書形式に変換"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AuditIssue":
        """辞書から生成"""
        return cls(**data)

    def __post_init__(self):
        """バリデーション"""
        valid_categories = {"static_analysis", "reference", "runtime", "logic"}
        if self.category not in valid_categories:
            raise ValueError(f"Invalid category: {self.category}. Must be one of {valid_categories}")

        valid_severities = {"critical", "high", "medium", "low"}
        if self.severity not in valid_severities:
            raise ValueError(f"Invalid severity: {self.severity}. Must be one of {valid_severities}")


@dataclass
class AuditSummary:
    """監査結果サマリー"""
    total_issues: int = 0
    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0

    def to_dict(self) -> Dict[str, int]:
        """辞書形式に変換"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, int]) -> "AuditSummary":
        """辞書から生成"""
        return cls(**data)

    @classmethod
    def from_issues(cls, issues: List[AuditIssue]) -> "AuditSummary":
        """課題リストからサマリーを生成"""
        summary = cls(total_issues=len(issues))
        for issue in issues:
            if issue.severity == "critical":
                summary.critical += 1
            elif issue.severity == "high":
                summary.high += 1
            elif issue.severity == "medium":
                summary.medium += 1
            elif issue.severity == "low":
                summary.low += 1
        return summary


@dataclass
class AuditReport:
    """監査レポート"""
    timestamp: str                           # ISO 8601形式
    summary: AuditSummary                    # サマリー
    issues: List[AuditIssue] = field(default_factory=list)  # 検出された課題
    passed_checks: List[str] = field(default_factory=list)  # パスしたチェック
    skipped_checks: List[str] = field(default_factory=list)  # スキップしたチェック
    execution_time_sec: float = 0.0          # 実行時間（秒）
    target_path: str = ""                    # 監査対象パス
    audit_version: str = "1.0.0"             # 監査システムバージョン

    def to_dict(self) -> Dict[str, Any]:
        """辞書形式に変換"""
        return {
            "timestamp": self.timestamp,
            "summary": self.summary.to_dict(),
            "issues": [issue.to_dict() for issue in self.issues],
            "passed_checks": self.passed_checks,
            "skipped_checks": self.skipped_checks,
            "execution_time_sec": self.execution_time_sec,
            "target_path": self.target_path,
            "audit_version": self.audit_version,
        }

    def to_json(self, indent: int = 2) -> str:
        """JSON文字列に変換"""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AuditReport":
        """辞書から生成"""
        return cls(
            timestamp=data["timestamp"],
            summary=AuditSummary.from_dict(data["summary"]),
            issues=[AuditIssue.from_dict(i) for i in data.get("issues", [])],
            passed_checks=data.get("passed_checks", []),
            skipped_checks=data.get("skipped_checks", []),
            execution_time_sec=data.get("execution_time_sec", 0.0),
            target_path=data.get("target_path", ""),
            audit_version=data.get("audit_version", "1.0.0"),
        )

    @classmethod
    def from_json(cls, json_str: str) -> "AuditReport":
        """JSON文字列から生成"""
        data = json.loads(json_str)
        return cls.from_dict(data)

    def to_html(self) -> str:
        """HTMLレポートに変換"""
        severity_colors = {
            "critical": "#dc3545",  # red
            "high": "#fd7e14",      # orange
            "medium": "#ffc107",    # yellow
            "low": "#28a745",       # green
        }

        issues_html = ""
        for issue in self.issues:
            color = severity_colors.get(issue.severity, "#6c757d")
            fix_hint = f"<p><em>Fix hint: {issue.fix_hint}</em></p>" if issue.fix_hint else ""
            line_info = f" (line {issue.line})" if issue.line else ""
            issues_html += f"""
            <div class="issue" style="border-left: 4px solid {color}; padding: 10px; margin: 10px 0; background: #f8f9fa;">
                <strong>[{issue.severity.upper()}]</strong> {issue.id} - {issue.check_id}<br>
                <code>{issue.file}{line_info}</code><br>
                <p>{issue.message}</p>
                {fix_hint}
            </div>
            """

        passed_html = "".join(f"<li>{check}</li>" for check in self.passed_checks)
        skipped_html = "".join(f"<li>{check}</li>" for check in self.skipped_checks)

        return f"""<!DOCTYPE html>
<html lang="ja">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Audit Report - {self.timestamp}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 1200px; margin: 0 auto; padding: 20px; }}
        h1 {{ color: #333; }}
        .summary {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; margin: 20px 0; }}
        .summary-item {{ padding: 20px; text-align: center; border-radius: 8px; }}
        .summary-total {{ background: #e9ecef; }}
        .summary-critical {{ background: #f8d7da; }}
        .summary-high {{ background: #fff3cd; }}
        .summary-medium {{ background: #fff9c4; }}
        .summary-low {{ background: #d4edda; }}
        .summary-item h3 {{ margin: 0; font-size: 2em; }}
        .summary-item p {{ margin: 5px 0 0; color: #666; }}
        .section {{ margin: 30px 0; }}
        .section h2 {{ border-bottom: 2px solid #333; padding-bottom: 10px; }}
        code {{ background: #e9ecef; padding: 2px 6px; border-radius: 3px; }}
        ul {{ list-style-type: none; padding: 0; }}
        li {{ padding: 5px 0; }}
    </style>
</head>
<body>
    <h1>ChainCrew Audit Report</h1>
    <p>Generated: {self.timestamp} | Target: {self.target_path} | Duration: {self.execution_time_sec:.2f}s</p>

    <div class="summary">
        <div class="summary-item summary-total">
            <h3>{self.summary.total_issues}</h3>
            <p>Total Issues</p>
        </div>
        <div class="summary-item summary-critical">
            <h3>{self.summary.critical}</h3>
            <p>Critical</p>
        </div>
        <div class="summary-item summary-high">
            <h3>{self.summary.high}</h3>
            <p>High</p>
        </div>
        <div class="summary-item summary-medium">
            <h3>{self.summary.medium}</h3>
            <p>Medium</p>
        </div>
        <div class="summary-item summary-low">
            <h3>{self.summary.low}</h3>
            <p>Low</p>
        </div>
    </div>

    <div class="section">
        <h2>Issues ({self.summary.total_issues})</h2>
        {issues_html if issues_html else "<p>No issues found.</p>"}
    </div>

    <div class="section">
        <h2>Passed Checks ({len(self.passed_checks)})</h2>
        <ul>{passed_html if passed_html else "<li>None</li>"}</ul>
    </div>

    <div class="section">
        <h2>Skipped Checks ({len(self.skipped_checks)})</h2>
        <ul>{skipped_html if skipped_html else "<li>None</li>"}</ul>
    </div>

    <footer style="margin-top: 50px; padding-top: 20px; border-top: 1px solid #ddd; color: #666; font-size: 0.9em;">
        Audit Version: {self.audit_version}
    </footer>
</body>
</html>"""

    def save_html(self, output_dir: str) -> str:
        """HTMLレポートをファイルに保存"""
        from pathlib import Path

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        # タイムスタンプからファイル名を生成
        timestamp_clean = self.timestamp.replace(":", "-").replace(" ", "_")
        filename = f"audit_report_{timestamp_clean}.html"
        filepath = output_path / filename

        filepath.write_text(self.to_html(), encoding="utf-8")
        return str(filepath)

    def save_json(self, output_dir: str) -> str:
        """JSONレポートをファイルに保存"""
        from pathlib import Path

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        # タイムスタンプからファイル名を生成
        timestamp_clean = self.timestamp.replace(":", "-").replace(" ", "_")
        filename = f"audit_report_{timestamp_clean}.json"
        filepath = output_path / filename

        filepath.write_text(self.to_json(), encoding="utf-8")
        return str(filepath)

    @classmethod
    def create_empty(cls, target_path: str = "") -> "AuditReport":
        """空の監査レポートを生成"""
        return cls(
            timestamp=datetime.now().isoformat(),
            summary=AuditSummary(),
            target_path=target_path,
        )

    def add_issue(self, issue: AuditIssue) -> None:
        """課題を追加し、サマリーを更新"""
        self.issues.append(issue)
        self.summary = AuditSummary.from_issues(self.issues)

    def has_critical_issues(self) -> bool:
        """クリティカルな課題があるか"""
        return self.summary.critical > 0

    def has_issues(self) -> bool:
        """課題があるか"""
        return self.summary.total_issues > 0

    def get_issues_by_severity(self, severity: str) -> List[AuditIssue]:
        """重要度で課題をフィルタ"""
        return [i for i in self.issues if i.severity == severity]

    def get_issues_by_category(self, category: str) -> List[AuditIssue]:
        """カテゴリで課題をフィルタ"""
        return [i for i in self.issues if i.category == category]
