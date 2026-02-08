#!/usr/bin/env python3
"""
review_feedback.py - Code Reviewerフィードバックループモジュール

IMPROVE-007: Code Reviewerフィードバックループの確立

機能:
1. レビュー結果のパース
2. 問題の重大度に基づく処理分岐
3. 担当エージェントへのフィードバック依頼生成
4. 修正完了追跡・完了ブロック判定

Usage:
    from review_feedback import (
        parse_review_output,
        categorize_issues,
        generate_feedback_request,
        should_block_completion,
    )

    # レビュー結果をパース
    result = parse_review_output(review_text)

    # 問題をカテゴリ分け
    categorized = categorize_issues(result["issues"])

    # フィードバック依頼を生成
    feedback = generate_feedback_request(
        result["issues"],
        result["target"],
        "Automation Engineer"
    )

    # 完了ブロック判定
    if should_block_completion(result["issues"]):
        # タスク完了をブロック
        ...
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
FEEDBACK_LOG_DIR = BASE_PATH / "logs" / "review_feedback"


# 重大度レベル定義
SEVERITY_LEVELS = {
    "critical": {
        "label": "Critical",
        "requires_fix": True,
        "blocks_completion": True,
        "response_time": "immediate",
        "description": "即時修正必須、リリースブロック",
    },
    "major": {
        "label": "Major",
        "requires_fix": True,
        "blocks_completion": True,
        "response_time": "before_release",
        "description": "リリース前に修正必須",
    },
    "minor": {
        "label": "Minor",
        "requires_fix": False,
        "blocks_completion": False,
        "response_time": "next_release",
        "description": "修正推奨、次リリースでも可",
    },
    "info": {
        "label": "Info",
        "requires_fix": False,
        "blocks_completion": False,
        "response_time": "optional",
        "description": "改善提案、任意対応",
    },
}


def parse_review_output(review_text: str) -> Dict[str, Any]:
    """
    Code Reviewerの出力をパース

    Args:
        review_text: レビュー出力テキスト

    Returns:
        パース結果の辞書
        {
            "verdict": "PASS" | "PASS with Comments" | "FAIL" | None,
            "target": "ファイルパス",
            "issues": [{"severity": ..., "summary": ..., "location": ..., "action": ...}],
            "raw": "元のテキスト"
        }
    """
    result = {
        "verdict": None,
        "target": None,
        "issues": [],
        "raw": review_text,
    }

    if not review_text:
        return result

    # Verdictを抽出
    verdict_match = re.search(
        r"(?:Overall\s+)?Verdict:\s*(PASS(?:\s+with\s+Comments)?|FAIL)",
        review_text,
        re.IGNORECASE
    )
    if verdict_match:
        result["verdict"] = verdict_match.group(1).upper()
        # 正規化
        if "WITH COMMENTS" in result["verdict"]:
            result["verdict"] = "PASS with Comments"

    # Targetを抽出
    target_match = re.search(r"Target:\s*(.+?)(?:\n|$)", review_text)
    if target_match:
        result["target"] = target_match.group(1).strip()

    # Issuesを抽出
    # パターン: [Severity: Critical/Major/Minor/Info] 説明
    issue_pattern = re.compile(
        r"\[Severity:\s*(Critical|Major|Minor|Info)\]\s*(.+?)(?:\n|$)",
        re.IGNORECASE
    )

    for match in issue_pattern.finditer(review_text):
        severity = match.group(1).lower()
        summary = match.group(2).strip()

        issue = {
            "severity": severity,
            "summary": summary,
            "location": None,
            "action": None,
        }

        # 後続の行からLocation, Actionを抽出
        start_pos = match.end()
        remaining = review_text[start_pos:start_pos + 500]

        location_match = re.search(r"Location:\s*(.+?)(?:\n|$)", remaining)
        if location_match:
            issue["location"] = location_match.group(1).strip()

        action_match = re.search(
            r"(?:Recommended\s+)?[Aa]ction:\s*(.+?)(?:\n|$)",
            remaining
        )
        if action_match:
            issue["action"] = action_match.group(1).strip()

        result["issues"].append(issue)

    return result


def categorize_issues(issues: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """
    問題を重大度でカテゴリ分け

    Args:
        issues: 問題リスト

    Returns:
        カテゴリ別問題辞書
    """
    result = {
        "immediate_fix": [],   # critical: 即時修正
        "required_fix": [],    # major: リリース前修正
        "optional_fix": [],    # minor: 推奨修正
        "informational": [],   # info: 情報のみ
    }

    for issue in issues:
        severity = issue.get("severity", "info").lower()

        if severity == "critical":
            result["immediate_fix"].append(issue)
        elif severity == "major":
            result["required_fix"].append(issue)
        elif severity == "minor":
            result["optional_fix"].append(issue)
        else:
            result["informational"].append(issue)

    return result


def generate_feedback_request(
    issues: List[Dict[str, Any]],
    target: str,
    responsible_agent: str
) -> str:
    """
    担当エージェントへのフィードバック依頼を生成

    Args:
        issues: 問題リスト
        target: 対象ファイル
        responsible_agent: 担当エージェント名

    Returns:
        フィードバック依頼テキスト
    """
    if not issues:
        return ""

    lines = []
    categorized = categorize_issues(issues)

    lines.append("=" * 60)
    lines.append(f"[CODE REVIEW FEEDBACK REQUEST]")
    lines.append(f"To: {responsible_agent}")
    lines.append(f"Target: {target}")
    lines.append(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append("=" * 60)
    lines.append("")

    # 即時修正必須（Critical）
    if categorized["immediate_fix"]:
        lines.append("[IMMEDIATE FIX REQUIRED] - Critical Issues")
        lines.append("-" * 40)
        for issue in categorized["immediate_fix"]:
            lines.append(f"  * {issue['summary']}")
            if issue.get("location"):
                lines.append(f"    Location: {issue['location']}")
            if issue.get("action"):
                lines.append(f"    Action: {issue['action']}")
        lines.append("")
        lines.append(">>> これらの問題を即座に修正してください。")
        lines.append(">>> 修正完了まで、このタスクは完了とマークできません。")
        lines.append("")

    # リリース前修正必須（Major）
    if categorized["required_fix"]:
        lines.append("[FIX REQUIRED] - Major Issues")
        lines.append("-" * 40)
        for issue in categorized["required_fix"]:
            lines.append(f"  * {issue['summary']}")
            if issue.get("location"):
                lines.append(f"    Location: {issue['location']}")
            if issue.get("action"):
                lines.append(f"    Action: {issue['action']}")
        lines.append("")
        lines.append(">>> これらの問題を修正してください。")
        lines.append("")

    # 推奨修正（Minor）
    if categorized["optional_fix"]:
        lines.append("[FIX RECOMMENDED] - Minor Issues")
        lines.append("-" * 40)
        for issue in categorized["optional_fix"]:
            lines.append(f"  * {issue['summary']}")
            if issue.get("location"):
                lines.append(f"    Location: {issue['location']}")
        lines.append("")
        lines.append(">>> 可能であれば修正してください。")
        lines.append("")

    # 情報のみ（Info）
    if categorized["informational"]:
        lines.append("[INFO] - Improvement Suggestions")
        lines.append("-" * 40)
        for issue in categorized["informational"]:
            lines.append(f"  * {issue['summary']}")
        lines.append("")

    # アクション要求
    lines.append("=" * 60)
    lines.append("[ACTION REQUIRED]")

    if categorized["immediate_fix"] or categorized["required_fix"]:
        lines.append("1. 上記の問題を修正してください")
        lines.append("2. 修正完了後、再レビューを依頼してください")
        lines.append("3. 全ての問題が解決されるまでタスク完了は保留されます")
    else:
        lines.append("1. 推奨事項を確認してください")
        lines.append("2. 可能であれば改善してください（任意）")

    lines.append("=" * 60)

    return "\n".join(lines)


def should_block_completion(issues: List[Dict[str, Any]]) -> bool:
    """
    タスク完了をブロックすべきか判定

    Args:
        issues: 問題リスト

    Returns:
        ブロックすべきならTrue
    """
    for issue in issues:
        severity = issue.get("severity", "info").lower()
        severity_config = SEVERITY_LEVELS.get(severity, SEVERITY_LEVELS["info"])

        if severity_config.get("blocks_completion", False):
            return True

    return False


def process_review_feedback(
    review_output: str,
    responsible_agent: str
) -> Dict[str, Any]:
    """
    レビュー結果を処理してフィードバックを生成

    post_task.pyや他のフックから呼び出される統合関数。

    Args:
        review_output: Code Reviewerの出力
        responsible_agent: 担当エージェント名

    Returns:
        処理結果
        {
            "parsed": {...},
            "feedback": "フィードバックテキスト",
            "should_block": bool,
            "summary": "サマリー"
        }
    """
    # パース
    parsed = parse_review_output(review_output)

    # フィードバック生成
    feedback = ""
    if parsed["issues"]:
        feedback = generate_feedback_request(
            parsed["issues"],
            parsed.get("target", "unknown"),
            responsible_agent
        )

    # ブロック判定
    should_block = should_block_completion(parsed["issues"])

    # サマリー
    categorized = categorize_issues(parsed["issues"])
    summary_parts = []
    if categorized["immediate_fix"]:
        summary_parts.append(f"{len(categorized['immediate_fix'])} critical")
    if categorized["required_fix"]:
        summary_parts.append(f"{len(categorized['required_fix'])} major")
    if categorized["optional_fix"]:
        summary_parts.append(f"{len(categorized['optional_fix'])} minor")

    summary = ", ".join(summary_parts) if summary_parts else "no issues"

    # ログ記録
    _log_feedback(parsed, feedback, should_block)

    return {
        "parsed": parsed,
        "feedback": feedback,
        "should_block": should_block,
        "summary": summary,
    }


def _log_feedback(parsed: Dict, feedback: str, should_block: bool) -> None:
    """フィードバックをログに記録"""
    try:
        FEEDBACK_LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_file = FEEDBACK_LOG_DIR / f"{datetime.now().strftime('%Y-%m-%d')}.jsonl"

        entry = {
            "timestamp": datetime.now().isoformat(),
            "target": parsed.get("target"),
            "verdict": parsed.get("verdict"),
            "issues_count": len(parsed.get("issues", [])),
            "should_block": should_block,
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
    import sys

    parser = argparse.ArgumentParser(description="Review Feedback CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # parse コマンド
    parse_parser = subparsers.add_parser("parse", help="Parse review output")
    parse_parser.add_argument("file", help="Review output file")

    # feedback コマンド
    feedback_parser = subparsers.add_parser("feedback", help="Generate feedback")
    feedback_parser.add_argument("file", help="Review output file")
    feedback_parser.add_argument("--agent", default="Developer", help="Responsible agent")

    args = parser.parse_args()

    if args.command == "parse":
        content = Path(args.file).read_text()
        result = parse_review_output(content)
        print(f"Verdict: {result['verdict']}")
        print(f"Target: {result['target']}")
        print(f"Issues: {len(result['issues'])}")
        for issue in result["issues"]:
            print(f"  [{issue['severity'].upper()}] {issue['summary']}")

    elif args.command == "feedback":
        content = Path(args.file).read_text()
        result = process_review_feedback(content, args.agent)
        print(result["feedback"])
        print()
        print(f"Should block: {result['should_block']}")
        print(f"Summary: {result['summary']}")

    else:
        parser.print_help()
