#!/usr/bin/env python3
"""
Security Scanner - 機密情報検出ツール
Security Auditorエージェントが使用するPythonスクリプト

使用方法:
    python3 security_scanner.py scan <path>           # 基本スキャン
    python3 security_scanner.py scan <path> --verbose # 詳細スキャン
    python3 security_scanner.py scan <path> --secrets-only  # secrets検出のみ
    python3 security_scanner.py gitignore <path>      # .gitignoreチェック
    python3 security_scanner.py pre-push <path>       # GitHub公開前総合チェック
    python3 security_scanner.py pre-commit <path>     # コミット前チェック（secrets検出のみ・高速）
"""

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional

# Allowlistファイルパス
ALLOWLIST_PATH = Path(__file__).parent.parent / "data" / "security" / "allowlist.json"


class Severity(Enum):
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"
    INFO = "info"


@dataclass
class Finding:
    """検出された機密情報"""
    file_path: str
    line_number: int
    category: str
    pattern_name: str
    matched_text: str
    severity: Severity
    recommendation: str


@dataclass
class ScanResult:
    """スキャン結果"""
    scan_time: str
    target_path: str
    total_files_scanned: int
    findings: list[Finding] = field(default_factory=list)
    gitignore_issues: list[str] = field(default_factory=list)
    passed: bool = True


# 検出パターン定義
PATTERNS = {
    "api_keys": {
        "AWS Access Key": {
            "pattern": r"AKIA[0-9A-Z]{16}",
            "severity": Severity.CRITICAL,
            "recommendation": "環境変数AWS_ACCESS_KEY_IDに移行"
        },
        "AWS Secret Key": {
            "pattern": r"(?<![A-Za-z0-9/+])[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+])",
            "severity": Severity.INFO,  # 誤検知が多いためINFO
            "recommendation": "AWS Secret Keyの可能性あり。確認必要",
            "exclude_values": [r"^0+$"],  # git zero SHA等の誤検知を除外
        },
        "GitHub Token": {
            "pattern": r"ghp_[a-zA-Z0-9]{36}",
            "severity": Severity.CRITICAL,
            "recommendation": "環境変数GITHUB_TOKENに移行"
        },
        "GitHub OAuth": {
            "pattern": r"gho_[a-zA-Z0-9]{36}",
            "severity": Severity.CRITICAL,
            "recommendation": "環境変数に移行"
        },
        "OpenAI API Key": {
            "pattern": r"sk-[a-zA-Z0-9]{48}",
            "severity": Severity.CRITICAL,
            "recommendation": "環境変数OPENAI_API_KEYに移行"
        },
        "Anthropic API Key": {
            "pattern": r"sk-ant-[a-zA-Z0-9\-_]{90,100}",
            "severity": Severity.CRITICAL,
            "recommendation": "環境変数ANTHROPIC_API_KEYに移行"
        },
        "Slack Token": {
            "pattern": r"xox[baprs]-[0-9a-zA-Z\-]+",
            "severity": Severity.CRITICAL,
            "recommendation": "環境変数SLACK_TOKENに移行"
        },
        "Google API Key": {
            "pattern": r"AIza[0-9A-Za-z_\-]{35}",
            "severity": Severity.CRITICAL,
            "recommendation": "環境変数GOOGLE_API_KEYに移行"
        },
    },
    "passwords": {
        "Password Assignment": {
            "pattern": r"(?i)(password|passwd|pwd)\s*[:=]\s*['\"][^'\"]{4,}['\"]",
            "severity": Severity.CRITICAL,
            "recommendation": "環境変数または設定ファイルに移行"
        },
        "Bearer Token": {
            "pattern": r"Bearer\s+[a-zA-Z0-9_\-\.]+",
            "severity": Severity.MAJOR,
            "recommendation": "トークンをハードコードしない"
        },
        "Basic Auth": {
            "pattern": r"Basic\s+[a-zA-Z0-9+/=]{20,}",
            "severity": Severity.CRITICAL,
            "recommendation": "Basic認証情報を環境変数に移行"
        },
        "Secret Assignment": {
            "pattern": r"(?i)secret\s*[:=]\s*['\"][^'\"]{8,}['\"]",
            "severity": Severity.CRITICAL,
            "recommendation": "シークレットを環境変数に移行"
        },
    },
    "personal_info": {
        "Email Address": {
            "pattern": r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}",
            "severity": Severity.MINOR,
            "recommendation": "個人メールアドレスの場合は削除"
        },
    },
    "internal_info": {
        "Private IP (192.168.x.x)": {
            "pattern": r"192\.168\.\d{1,3}\.\d{1,3}",
            "severity": Severity.MINOR,
            "recommendation": "内部IPアドレスの公開を確認"
        },
        "Private IP (10.x.x.x)": {
            "pattern": r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}",
            "severity": Severity.MINOR,
            "recommendation": "内部IPアドレスの公開を確認"
        },
        "Localhost with Port": {
            "pattern": r"localhost:\d+",
            "severity": Severity.INFO,
            "recommendation": "開発用URLの確認"
        },
    },
}

# 必須.gitignoreパターン
REQUIRED_GITIGNORE_PATTERNS = [
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*cookies*.json",
    "credentials/",
    "secrets/",
    "__pycache__/",
    "*.log",
    "logs/",
]

# スキャン除外パターン
EXCLUDED_EXTENSIONS = {
    ".pyc", ".pyo", ".so", ".dylib", ".dll",
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg",
    ".woff", ".woff2", ".ttf", ".eot",
    ".zip", ".tar", ".gz", ".rar",
    ".exe", ".bin",
}

EXCLUDED_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv",
    ".idea", ".vscode", "dist", "build", ".cache",
}

# secrets検出のみで使用するカテゴリ
SECRETS_ONLY_CATEGORIES = {"api_keys", "passwords"}

# Allowlistキャッシュ
_allowlist_cache: Optional[dict] = None


def load_allowlist() -> dict:
    """Allowlistを読み込む（キャッシュ付き）"""
    global _allowlist_cache
    if _allowlist_cache is not None:
        return _allowlist_cache

    if not ALLOWLIST_PATH.exists():
        _allowlist_cache = {"allowed_files": [], "allowed_patterns": []}
        return _allowlist_cache

    try:
        with open(ALLOWLIST_PATH, "r", encoding="utf-8") as f:
            _allowlist_cache = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        print(f"Warning: allowlist読み込みエラー: {e}", file=sys.stderr)
        _allowlist_cache = {"allowed_files": [], "allowed_patterns": []}

    return _allowlist_cache


def is_file_allowed(file_path: Path, project_root: Path) -> bool:
    """ファイルがallowlistのallowed_filesに該当するかチェック"""
    allowlist = load_allowlist()
    relative_path = str(file_path.relative_to(project_root)) if file_path.is_relative_to(project_root) else str(file_path)

    for allowed in allowlist.get("allowed_files", []):
        allowed_path = allowed.get("path", "")
        # ディレクトリパターン（末尾が/）
        if allowed_path.endswith("/"):
            if relative_path.startswith(allowed_path) or f"/{allowed_path}" in f"/{relative_path}/":
                return True
        # 完全一致
        elif relative_path == allowed_path or relative_path.endswith(f"/{allowed_path}"):
            return True
        # ファイル名パターン
        elif file_path.name == allowed_path:
            return True

    return False


def is_pattern_allowed(file_path: Path, pattern_name: str, matched_text: str, project_root: Path) -> bool:
    """検出パターンがallowlistのallowed_patternsに該当するかチェック"""
    allowlist = load_allowlist()
    relative_path = str(file_path.relative_to(project_root)) if file_path.is_relative_to(project_root) else str(file_path)
    file_name = file_path.name

    for allowed in allowlist.get("allowed_patterns", []):
        allowed_file = allowed.get("file", "")
        allowed_pattern = allowed.get("pattern", "")

        # ファイルマッチ（完全一致または末尾一致）
        file_match = (
            relative_path == allowed_file or
            relative_path.endswith(f"/{allowed_file}") or
            file_name == allowed_file
        )

        if not file_match:
            continue

        # パターンマッチ（*は全パターン許可）
        if allowed_pattern == "*":
            return True

        # パターン名または検出テキストに含まれるかチェック
        if allowed_pattern.lower() in pattern_name.lower() or allowed_pattern.lower() in matched_text.lower():
            return True

    return False


def mask_secret(text: str, visible_chars: int = 4) -> str:
    """機密情報をマスク表示"""
    if len(text) <= visible_chars * 2:
        return "*" * len(text)
    return text[:visible_chars] + "*" * (len(text) - visible_chars * 2) + text[-visible_chars:]


def should_skip_file(file_path: Path) -> bool:
    """スキップすべきファイルか判定"""
    if file_path.suffix.lower() in EXCLUDED_EXTENSIONS:
        return True
    for part in file_path.parts:
        if part in EXCLUDED_DIRS:
            return True
    return False


def scan_file(file_path: Path, verbose: bool = False, secrets_only: bool = False, project_root: Optional[Path] = None) -> list[Finding]:
    """ファイルをスキャンして機密情報を検出"""
    findings = []

    # project_rootが指定されていない場合はfile_pathの親を使用
    if project_root is None:
        project_root = file_path.parent

    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
    except (OSError, IOError) as e:
        if verbose:
            print(f"  [SKIP] {file_path}: {e}", file=sys.stderr)
        return findings

    # secrets_onlyモードの場合、対象カテゴリを絞る
    target_patterns = PATTERNS
    if secrets_only:
        target_patterns = {k: v for k, v in PATTERNS.items() if k in SECRETS_ONLY_CATEGORIES}

    for line_num, line in enumerate(lines, 1):
        for category, patterns in target_patterns.items():
            for pattern_name, pattern_info in patterns.items():
                matches = re.finditer(pattern_info["pattern"], line)
                for match in matches:
                    matched_text = match.group()

                    # exclude_values による除外
                    exclude_patterns = pattern_info.get("exclude_values", [])
                    if any(re.match(ep, matched_text) for ep in exclude_patterns):
                        continue

                    # 誤検知フィルタリング
                    if _is_false_positive(matched_text, line, pattern_name):
                        continue

                    # Allowlistチェック（パターン単位）
                    if is_pattern_allowed(file_path, pattern_name, matched_text, project_root):
                        if verbose:
                            print(f"  [ALLOWLIST] {file_path}:{line_num} - {pattern_name}")
                        continue

                    findings.append(Finding(
                        file_path=str(file_path),
                        line_number=line_num,
                        category=category,
                        pattern_name=pattern_name,
                        matched_text=mask_secret(matched_text),
                        severity=pattern_info["severity"],
                        recommendation=pattern_info["recommendation"]
                    ))

    return findings


def _is_false_positive(matched_text: str, line: str, pattern_name: str) -> bool:
    """誤検知かどうか判定"""
    # テスト用のダミー値
    dummy_patterns = [
        "example", "test", "dummy", "sample", "placeholder",
        "your_", "xxx", "yyy", "zzz", "abc", "123",
        "TODO", "FIXME",
    ]

    lower_matched = matched_text.lower()
    lower_line = line.lower()

    for dummy in dummy_patterns:
        if dummy in lower_matched or dummy in lower_line:
            return True

    # コメント行
    stripped = line.strip()
    if stripped.startswith("#") or stripped.startswith("//") or stripped.startswith("*"):
        if "Email Address" in pattern_name:
            return False  # メールアドレスはコメント内でも検出
        return True

    # ドキュメント内のパターン例示
    if "pattern" in lower_line or "regex" in lower_line or "例:" in line:
        return True

    return False


def check_gitignore(project_path: Path) -> list[str]:
    """gitignoreの適切性をチェック"""
    issues = []
    gitignore_path = project_path / ".gitignore"

    if not gitignore_path.exists():
        issues.append(".gitignore ファイルが存在しません")
        return issues

    try:
        with open(gitignore_path, "r", encoding="utf-8") as f:
            content = f.read()
    except (OSError, IOError) as e:
        issues.append(f".gitignore 読み込みエラー: {e}")
        return issues

    for pattern in REQUIRED_GITIGNORE_PATTERNS:
        # パターンのエスケープを考慮
        escaped = pattern.replace(".", r"\.").replace("*", r".*")
        if not re.search(escaped, content) and pattern not in content:
            issues.append(f"必須パターン未設定: {pattern}")

    return issues


def find_project_root(start_path: Path) -> Path:
    """gitリポジトリのルートを探す"""
    current = start_path if start_path.is_dir() else start_path.parent
    while current != current.parent:
        if (current / ".git").exists():
            return current
        current = current.parent
    # .gitが見つからない場合は元のパスを返す
    return start_path if start_path.is_dir() else start_path.parent


def scan_directory(target_path: Path, verbose: bool = False, secrets_only: bool = False, skip_gitignore: bool = False) -> ScanResult:
    """ディレクトリ全体をスキャン"""
    result = ScanResult(
        scan_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        target_path=str(target_path),
        total_files_scanned=0
    )

    if not target_path.exists():
        print(f"Error: Path does not exist: {target_path}", file=sys.stderr)
        sys.exit(1)

    # プロジェクトルートを決定（.gitディレクトリを探す）
    project_root = find_project_root(target_path)

    if target_path.is_file():
        files = [target_path]
    else:
        files = list(target_path.rglob("*"))

    # スキップされたファイル数のカウント
    allowlist_skipped = 0

    for file_path in files:
        if not file_path.is_file():
            continue

        if should_skip_file(file_path):
            continue

        # Allowlistチェック（ファイル単位）
        if is_file_allowed(file_path, project_root):
            if verbose:
                print(f"  [ALLOWLIST SKIP] {file_path}")
            allowlist_skipped += 1
            continue

        result.total_files_scanned += 1

        if verbose:
            print(f"  Scanning: {file_path}")

        findings = scan_file(file_path, verbose, secrets_only, project_root)
        result.findings.extend(findings)

    # .gitignoreチェック（skip_gitignoreがFalseでディレクトリの場合のみ）
    if not skip_gitignore and target_path.is_dir():
        result.gitignore_issues = check_gitignore(target_path)

    # 合否判定
    critical_count = sum(1 for f in result.findings if f.severity == Severity.CRITICAL)
    major_count = sum(1 for f in result.findings if f.severity == Severity.MAJOR)

    if critical_count > 0 or major_count > 0:
        result.passed = False

    # gitignore問題は secrets_only モード以外でチェック
    if not secrets_only and len(result.gitignore_issues) > 0:
        result.passed = False

    return result


def scan_diff_files(project_path: Path, diff_files: list[str], verbose: bool = False) -> ScanResult:
    """差分ファイルのみをスキャン（pre-push高速モード）"""
    result = ScanResult(
        scan_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        target_path=str(project_path),
        total_files_scanned=0
    )

    if not project_path.exists():
        print(f"Error: Path does not exist: {project_path}", file=sys.stderr)
        sys.exit(1)

    for relative_path in diff_files:
        file_path = project_path / relative_path

        if not file_path.exists():
            if verbose:
                print(f"  [SKIP] {file_path}: ファイルが存在しません")
            continue

        if not file_path.is_file():
            continue

        if should_skip_file(file_path):
            continue

        # Allowlistチェック（ファイル単位）
        if is_file_allowed(file_path, project_path):
            if verbose:
                print(f"  [ALLOWLIST SKIP] {file_path}")
            continue

        result.total_files_scanned += 1

        if verbose:
            print(f"  Scanning: {file_path}")

        findings = scan_file(file_path, verbose, secrets_only=False, project_root=project_path)
        result.findings.extend(findings)

    # .gitignoreチェック（警告のみ、FAILにはしない）
    result.gitignore_issues = check_gitignore(project_path)

    # 合否判定（Critical/Majorのみ FAIL）
    critical_count = sum(1 for f in result.findings if f.severity == Severity.CRITICAL)
    major_count = sum(1 for f in result.findings if f.severity == Severity.MAJOR)

    if critical_count > 0 or major_count > 0:
        result.passed = False

    return result


def print_report(result: ScanResult, verbose: bool = False, compact: bool = False):
    """スキャン結果をレポート出力"""
    if compact:
        # pre-commit用のコンパクト出力
        if not result.passed:
            for finding in result.findings:
                if finding.severity in (Severity.CRITICAL, Severity.MAJOR):
                    sev_label = finding.severity.value.upper()
                    print(f"  [{sev_label}] {finding.pattern_name}")
                    print(f"    Line {finding.line_number}: {finding.matched_text}")
                    print(f"    {finding.recommendation}")
        return
    print("\n" + "=" * 60)
    print("【セキュリティ監査レポート】")
    print("=" * 60)
    print(f"日時: {result.scan_time}")
    print(f"対象: {result.target_path}")
    print(f"スキャンファイル数: {result.total_files_scanned}")
    print()

    # 総合判定
    if result.passed:
        print("■ 総合判定: ✅ PASS")
    else:
        print("■ 総合判定: ❌ FAIL")
    print()

    # カテゴリ別サマリー
    print("■ 検出サマリー")
    print("-" * 40)

    category_counts: dict[str, dict[str, int]] = {}
    for finding in result.findings:
        if finding.category not in category_counts:
            category_counts[finding.category] = {}
        sev = finding.severity.value
        category_counts[finding.category][sev] = category_counts[finding.category].get(sev, 0) + 1

    if category_counts:
        print(f"{'カテゴリ':<20} {'Critical':<10} {'Major':<10} {'Minor':<10} {'Info':<10}")
        print("-" * 60)
        for cat, counts in category_counts.items():
            print(f"{cat:<20} {counts.get('critical', 0):<10} {counts.get('major', 0):<10} {counts.get('minor', 0):<10} {counts.get('info', 0):<10}")
    else:
        print("検出なし")
    print()

    # 詳細（Critical/Majorのみ、または verbose時は全件）
    critical_major = [f for f in result.findings if f.severity in (Severity.CRITICAL, Severity.MAJOR)]

    if critical_major or (verbose and result.findings):
        print("■ 検出詳細")
        print("-" * 40)

        display_findings = result.findings if verbose else critical_major

        for i, finding in enumerate(display_findings, 1):
            sev_icon = {
                Severity.CRITICAL: "🔴",
                Severity.MAJOR: "🟠",
                Severity.MINOR: "🟡",
                Severity.INFO: "🔵"
            }.get(finding.severity, "⚪")

            print(f"{i}. {sev_icon} [{finding.severity.value.upper()}] {finding.pattern_name}")
            print(f"   ファイル: {finding.file_path}")
            print(f"   行番号: {finding.line_number}")
            print(f"   検出値: {finding.matched_text}")
            print(f"   対応: {finding.recommendation}")
            print()

    # .gitignoreチェック結果
    if result.gitignore_issues:
        print("■ .gitignore チェック")
        print("-" * 40)
        for issue in result.gitignore_issues:
            print(f"  ⚠️  {issue}")
        print()

    # 推奨対応
    if not result.passed:
        print("■ 推奨対応")
        print("-" * 40)
        print("1. Critical/Major の検出項目を修正してください")
        print("2. 機密情報は環境変数または.envファイルに移行してください")
        print("3. .gitignoreに必須パターンを追加してください")
        print("4. 修正後、再度スキャンを実行してください")
        print()

    print("=" * 60)


def save_report(result: ScanResult, output_dir: Optional[Path] = None):
    """レポートをJSONファイルに保存"""
    if output_dir is None:
        output_dir = Path(__file__).parent.parent / "data" / "security" / "audits"

    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = output_dir / f"security_audit_{timestamp}.json"

    # FindingをJSON化可能な形式に変換
    findings_data = []
    for f in result.findings:
        findings_data.append({
            "file_path": f.file_path,
            "line_number": f.line_number,
            "category": f.category,
            "pattern_name": f.pattern_name,
            "matched_text": f.matched_text,
            "severity": f.severity.value,
            "recommendation": f.recommendation
        })

    report_data = {
        "scan_time": result.scan_time,
        "target_path": result.target_path,
        "total_files_scanned": result.total_files_scanned,
        "passed": result.passed,
        "findings": findings_data,
        "gitignore_issues": result.gitignore_issues,
        "summary": {
            "critical": sum(1 for f in result.findings if f.severity == Severity.CRITICAL),
            "major": sum(1 for f in result.findings if f.severity == Severity.MAJOR),
            "minor": sum(1 for f in result.findings if f.severity == Severity.MINOR),
            "info": sum(1 for f in result.findings if f.severity == Severity.INFO),
        }
    }

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(report_data, f, ensure_ascii=False, indent=2)

    print(f"\nレポート保存: {output_file}")
    return output_file


def main():
    parser = argparse.ArgumentParser(
        description="Security Scanner - 機密情報検出ツール",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用例:
  python3 security_scanner.py scan .                    # カレントディレクトリをスキャン
  python3 security_scanner.py scan /path/to/project    # 指定パスをスキャン
  python3 security_scanner.py scan . --verbose         # 詳細出力
  python3 security_scanner.py gitignore .              # .gitignoreチェックのみ
  python3 security_scanner.py pre-push .               # GitHub公開前総合チェック
        """
    )

    subparsers = parser.add_subparsers(dest="command", help="コマンド")

    # scan コマンド
    scan_parser = subparsers.add_parser("scan", help="セキュリティスキャンを実行")
    scan_parser.add_argument("path", type=str, help="スキャン対象パス")
    scan_parser.add_argument("--verbose", "-v", action="store_true", help="詳細出力")
    scan_parser.add_argument("--save", "-s", action="store_true", help="レポートをファイル保存")
    scan_parser.add_argument("--secrets-only", action="store_true", help="secrets検出のみ（高速・軽量）")

    # gitignore コマンド
    gitignore_parser = subparsers.add_parser("gitignore", help=".gitignoreチェック")
    gitignore_parser.add_argument("path", type=str, help="プロジェクトパス")

    # pre-push コマンド
    prepush_parser = subparsers.add_parser("pre-push", help="GitHub公開前総合チェック")
    prepush_parser.add_argument("path", type=str, help="プロジェクトパス")
    prepush_parser.add_argument("--save", "-s", action="store_true", help="レポートをファイル保存")
    prepush_parser.add_argument("--diff-files", type=str, help="差分ファイルリスト（改行区切りのファイルパス）")

    # pre-commit コマンド（新規追加）
    precommit_parser = subparsers.add_parser("pre-commit", help="コミット前チェック（secrets検出のみ・高速）")
    precommit_parser.add_argument("path", type=str, help="スキャン対象パス（ファイルまたはディレクトリ）")

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(1)

    target_path = Path(args.path).resolve()

    if args.command == "scan":
        print(f"🔍 セキュリティスキャン開始: {target_path}")
        result = scan_directory(target_path, verbose=args.verbose, secrets_only=args.secrets_only)
        print_report(result, verbose=args.verbose)

        if args.save:
            save_report(result)

        sys.exit(0 if result.passed else 1)

    elif args.command == "gitignore":
        print(f"📋 .gitignore チェック: {target_path}")
        issues = check_gitignore(target_path)

        if issues:
            print("\n⚠️  問題が見つかりました:")
            for issue in issues:
                print(f"  - {issue}")
            sys.exit(1)
        else:
            print("\n✅ .gitignore は適切に設定されています")
            sys.exit(0)

    elif args.command == "pre-push":
        diff_files_path = getattr(args, 'diff_files', None)

        if diff_files_path and Path(diff_files_path).exists():
            # 差分ファイルモード: 指定されたファイルのみスキャン
            print(f"🚀 GitHub公開前チェック（差分モード）: {target_path}")
            print("-" * 40)

            with open(diff_files_path, 'r') as f:
                diff_files = [line.strip() for line in f if line.strip()]

            print(f"  対象ファイル数: {len(diff_files)} 件")
            result = scan_diff_files(target_path, diff_files, verbose=False)
        else:
            # 従来モード: プロジェクト全体スキャン（フォールバック）
            print(f"🚀 GitHub公開前チェック（フルスキャン）: {target_path}")
            print("-" * 40)
            result = scan_directory(target_path, verbose=False)

        print_report(result, verbose=False)

        if args.save:
            save_report(result)

        if result.passed:
            print("\n✅ 公開許可: 機密情報は検出されませんでした")
            print("   → git push を実行できます")
        else:
            print("\n❌ 公開禁止: 機密情報または設定の問題が検出されました")
            print("   → 上記の問題を修正してから再度チェックしてください")

        sys.exit(0 if result.passed else 1)

    elif args.command == "pre-commit":
        # pre-commitモード: secrets検出のみ、コンパクト出力、.gitignoreチェックなし
        result = scan_directory(target_path, verbose=False, secrets_only=True, skip_gitignore=True)

        if not result.passed:
            print_report(result, verbose=False, compact=True)

        sys.exit(0 if result.passed else 1)


if __name__ == "__main__":
    main()
