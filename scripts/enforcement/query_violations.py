#!/usr/bin/env python3
"""
Audit Log Query Tool for Role Enforcement Violations

Query and report on role enforcement violations logged to violations.json.

Usage:
    python query_violations.py --summary
    python query_violations.py --role system-monitor
    python query_violations.py --date 2026-02-04
    python query_violations.py --role system-monitor --date 2026-02-04 --summary
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))
from chaincrew.paths import get_project_root

# Default paths
BASE_PATH = get_project_root()
DEFAULT_VIOLATIONS_FILE = BASE_PATH / "logs" / "enforcement" / "violations.json"


def load_violations(file_path: Path) -> List[Dict[str, Any]]:
    """
    Load violations from JSON file.

    Args:
        file_path: Path to violations.json

    Returns:
        List of violation entries

    Raises:
        FileNotFoundError: If file doesn't exist
        json.JSONDecodeError: If file is invalid JSON
    """
    if not file_path.exists():
        raise FileNotFoundError(f"Violations file not found: {file_path}")

    content = file_path.read_text(encoding='utf-8')
    if not content.strip():
        return []

    data = json.loads(content)

    # Handle both old format (list) and new format (dict with entries)
    if isinstance(data, list):
        return data
    elif isinstance(data, dict) and "entries" in data:
        return data["entries"]
    else:
        return []


def filter_by_role(violations: List[Dict], role: str) -> List[Dict]:
    """Filter violations by agent role."""
    return [v for v in violations if v.get("agent_role") == role]


def filter_by_date(violations: List[Dict], date_str: str) -> List[Dict]:
    """
    Filter violations by date.

    Args:
        violations: List of violation entries
        date_str: Date string in YYYY-MM-DD format

    Returns:
        Filtered list of violations
    """
    filtered = []
    for v in violations:
        timestamp = v.get("timestamp", "")
        # Handle both formats: "2026-02-04T12:34:56" and ISO format
        if timestamp.startswith(date_str):
            filtered.append(v)
    return filtered


def generate_summary(violations: List[Dict]) -> Dict[str, Any]:
    """
    Generate summary statistics from violations.

    Returns:
        Dictionary with summary statistics
    """
    if not violations:
        return {
            "total": 0,
            "blocked": 0,
            "bypassed": 0,
            "by_role": {},
            "by_path": {},
        }

    blocked = sum(1 for v in violations if v.get("action") == "blocked" or not v.get("bypass_used", False))
    bypassed = sum(1 for v in violations if v.get("action") == "bypassed" or v.get("bypass_used", False))

    # Count by role
    by_role: Dict[str, int] = {}
    for v in violations:
        role = v.get("agent_role", "unknown")
        by_role[role] = by_role.get(role, 0) + 1

    # Count by path prefix
    by_path: Dict[str, int] = {}
    for v in violations:
        file_path = v.get("file_path", "")
        # Extract first path component
        parts = file_path.split("/")
        for part in parts:
            if part and part not in ("", ".", ".."):
                prefix = part + "/"
                by_path[prefix] = by_path.get(prefix, 0) + 1
                break

    return {
        "total": len(violations),
        "blocked": blocked,
        "bypassed": bypassed,
        "by_role": by_role,
        "by_path": by_path,
    }


def format_violation(v: Dict) -> str:
    """Format a single violation for display."""
    timestamp = v.get("timestamp", "N/A")
    role = v.get("agent_role", "unknown")
    file_path = v.get("file_path", "N/A")
    action = v.get("action", "blocked")
    bypass_used = v.get("bypass_used", False)

    status = "BYPASSED" if bypass_used or action == "bypassed" else "BLOCKED"

    return f"[{timestamp}] {role}: {file_path} ({status})"


def format_summary(summary: Dict[str, Any]) -> str:
    """Format summary for display."""
    lines = [
        "=" * 60,
        "ROLE ENFORCEMENT VIOLATIONS SUMMARY",
        "=" * 60,
        "",
        f"Total Violations: {summary['total']}",
        f"  - Blocked: {summary['blocked']}",
        f"  - Bypassed: {summary['bypassed']}",
        "",
    ]

    if summary["by_role"]:
        lines.append("By Role:")
        for role, count in sorted(summary["by_role"].items(), key=lambda x: -x[1]):
            lines.append(f"  - {role}: {count}")
        lines.append("")

    if summary["by_path"]:
        lines.append("By Path Prefix:")
        for path, count in sorted(summary["by_path"].items(), key=lambda x: -x[1]):
            lines.append(f"  - {path}: {count}")
        lines.append("")

    lines.append("=" * 60)
    return "\n".join(lines)


def format_violations_list(violations: List[Dict]) -> str:
    """Format list of violations for display."""
    if not violations:
        return "No violations found."

    lines = [
        "=" * 60,
        "ROLE ENFORCEMENT VIOLATIONS",
        "=" * 60,
        "",
    ]

    for v in violations:
        lines.append(format_violation(v))

    lines.append("")
    lines.append(f"Total: {len(violations)} violations")
    lines.append("=" * 60)
    return "\n".join(lines)


def main(args: Optional[List[str]] = None) -> int:
    """
    Main entry point.

    Args:
        args: Command line arguments (for testing)

    Returns:
        Exit code (0 for success, 1 for error)
    """
    parser = argparse.ArgumentParser(
        description="Query role enforcement violations",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python query_violations.py --summary
  python query_violations.py --role system-monitor
  python query_violations.py --date 2026-02-04
  python query_violations.py --role pmo-director --summary
        """
    )

    parser.add_argument(
        "--role", "-r",
        help="Filter by agent role (e.g., system-monitor, pmo-director)"
    )
    parser.add_argument(
        "--date", "-d",
        help="Filter by date (YYYY-MM-DD format)"
    )
    parser.add_argument(
        "--summary", "-s",
        action="store_true",
        help="Show summary statistics"
    )
    parser.add_argument(
        "--file", "-f",
        type=Path,
        default=DEFAULT_VIOLATIONS_FILE,
        help=f"Path to violations.json (default: {DEFAULT_VIOLATIONS_FILE})"
    )
    parser.add_argument(
        "--json", "-j",
        action="store_true",
        help="Output in JSON format"
    )

    parsed_args = parser.parse_args(args)

    try:
        violations = load_violations(parsed_args.file)
    except FileNotFoundError:
        if parsed_args.json:
            print(json.dumps({"error": "File not found", "violations": []}))
        else:
            print(f"No violations file found at: {parsed_args.file}")
            print("No violations have been recorded yet.")
        return 0
    except json.JSONDecodeError as e:
        if parsed_args.json:
            print(json.dumps({"error": f"Invalid JSON: {e}", "violations": []}))
        else:
            print(f"Error: Invalid JSON in violations file: {e}")
        return 1

    # Apply filters
    if parsed_args.role:
        violations = filter_by_role(violations, parsed_args.role)

    if parsed_args.date:
        violations = filter_by_date(violations, parsed_args.date)

    # Output
    if parsed_args.json:
        if parsed_args.summary:
            output = generate_summary(violations)
        else:
            output = {"violations": violations, "count": len(violations)}
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        if parsed_args.summary:
            print(format_summary(generate_summary(violations)))
        else:
            print(format_violations_list(violations))

    return 0


if __name__ == "__main__":
    sys.exit(main())
