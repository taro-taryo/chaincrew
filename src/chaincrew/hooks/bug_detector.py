#!/usr/bin/env python3
"""
バグ自動検知モジュール

Claude/サブエージェントの出力からバグ/不具合パターンを検出し、
自動的にissueとしてキューに登録する。

使用方法:
- post_task.py から呼び出し
- session_end.py から呼び出し
- 直接実行（テスト用）

設計: /docs/designs/auto-bug-detection.md（予定）
タスクID: 2.27
"""

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, List, Tuple

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
LOG_PATH = BASE_PATH / "logs" / "bug_detector"
REPORT_ISSUE_SCRIPT = BASE_PATH / "scripts" / "report_issue.py"

# バグ検知パターン（優先度順）
BUG_PATTERNS = {
    "critical": [
        (r"(エラーが発生|Error occurred|fatal error)", "エラー発生"),
        (r"(クラッシュ|crash|abort)", "クラッシュ検出"),
        (r"(データ[が損失|消失|破損])", "データ損失"),
        # Bashエラーパターン（ISSUE-008対応）
        (r"Traceback \(most recent call last\)", "Pythonトレースバック"),
        (r"ModuleNotFoundError:\s*No module named", "モジュール未インストール"),
        (r"command not found", "コマンド未発見"),
        (r"Permission denied", "パーミッションエラー"),
    ],
    "high": [
        (r"(動[かきくけこ]な[いかきくけこ]|doesn't work|not working)", "機能不全"),
        (r"(失敗しました|failed|failure)", "処理失敗"),
        (r"(代わりに|instead|workaround)", "回避策使用"),
        (r"(タイムアウト|timeout|timed out)", "タイムアウト"),
        (r"(接続[できなでき]|connection refused|couldn't connect)", "接続エラー"),
        # Bashエラーパターン（ISSUE-008対応）
        (r"ImportError:\s*", "インポートエラー"),
        (r"SyntaxError:\s*", "構文エラー"),
        (r"FileNotFoundError:\s*", "ファイル未発見"),
        (r"OSError:\s*\[Errno", "OSエラー"),
        (r"RuntimeError:\s*", "ランタイムエラー"),
    ],
    "medium": [
        (r"(予期[しせ]ない|unexpected|異常)", "予期しない動作"),
        (r"(想定[と外]|not as expected)", "想定外動作"),
        (r"(警告|warning|warn)", "警告検出"),
        (r"(非推奨|deprecated)", "非推奨機能使用"),
        (r"(スキップ|skip|省略)", "処理スキップ"),
        # Bashエラーパターン（ISSUE-008対応）
        (r"TypeError:\s*", "型エラー"),
        (r"ValueError:\s*", "値エラー"),
        (r"KeyError:\s*", "キーエラー"),
        (r"AttributeError:\s*", "属性エラー"),
        (r"IndexError:\s*", "インデックスエラー"),
    ],
    "low": [
        (r"(TODO|FIXME|HACK)", "TODO検出"),
        (r"(仮[の対応]|temporary|暫定)", "暫定対応"),
    ]
}

# 除外パターン（誤検知防止）
EXCLUDE_PATTERNS = [
    r"(成功|success|complete|done|finished)",  # 成功メッセージと一緒の場合
    r"(テスト|test|検証|verify)",  # テスト関連の出力
    r"(ログ|log|記録)",  # ログ関連の言及
    r"(履歴|history)",  # 履歴参照
    # Bash出力用除外パターン（ISSUE-008対応）
    r"pytest.*passed",  # pytestの成功メッセージ
    r"PASSED|FAILED.*assert",  # テスト結果のアサーション
    r"expected.*error",  # 期待されたエラー（テスト内）
    r"except.*Error",  # 例外ハンドリングコード
    r"raise.*Error",  # 意図的な例外発生コード
]


def log_detection(message: str, data: dict = None):
    """検出ログを記録"""
    try:
        LOG_PATH.mkdir(parents=True, exist_ok=True)
        log_file = LOG_PATH / f"detections_{datetime.now().strftime('%Y%m%d')}.log"

        log_entry = f"[{datetime.now().isoformat()}] {message}"
        if data:
            log_entry += f" | {json.dumps(data, ensure_ascii=False)}"
        log_entry += "\n"

        with open(log_file, "a") as f:
            f.write(log_entry)
    except Exception:
        pass


def should_exclude(text: str, match_context: str) -> bool:
    """
    誤検知かどうかを判定

    Args:
        text: 全文
        match_context: マッチした周辺コンテキスト

    Returns:
        除外すべき場合True
    """
    for pattern in EXCLUDE_PATTERNS:
        if re.search(pattern, match_context, re.IGNORECASE):
            return True
    return False


def extract_context(text: str, match_start: int, match_end: int, context_chars: int = 100) -> str:
    """マッチ箇所の周辺コンテキストを抽出"""
    start = max(0, match_start - context_chars)
    end = min(len(text), match_end + context_chars)
    return text[start:end]


def detect_bugs(text: str, source: str = "unknown") -> List[Dict]:
    """
    テキストからバグパターンを検出

    Args:
        text: 検査対象テキスト
        source: 検出元（"task_output", "session_end", etc.）

    Returns:
        検出されたバグのリスト
    """
    if not text or len(text.strip()) < 10:
        return []

    detected = []

    for severity, patterns in BUG_PATTERNS.items():
        for pattern, description in patterns:
            try:
                for match in re.finditer(pattern, text, re.IGNORECASE | re.MULTILINE):
                    context = extract_context(text, match.start(), match.end())

                    # 除外チェック
                    if should_exclude(text, context):
                        log_detection("Excluded (false positive)", {
                            "pattern": pattern,
                            "context": context[:200]
                        })
                        continue

                    bug_info = {
                        "severity": severity,
                        "description": description,
                        "pattern": pattern,
                        "matched_text": match.group(0),
                        "context": context,
                        "source": source,
                        "detected_at": datetime.now().isoformat()
                    }

                    detected.append(bug_info)
                    log_detection("Bug detected", {
                        "severity": severity,
                        "description": description,
                        "matched": match.group(0)
                    })

            except re.error as e:
                log_detection(f"Regex error: {e}", {"pattern": pattern})

    # 重複排除（同じdescriptionは1つだけ）
    seen_descriptions = set()
    unique_detected = []
    for bug in detected:
        if bug["description"] not in seen_descriptions:
            seen_descriptions.add(bug["description"])
            unique_detected.append(bug)

    return unique_detected


def report_bug(bug_info: Dict) -> bool:
    """
    検出したバグをreport_issue.pyで登録

    Args:
        bug_info: detect_bugs()で検出したバグ情報

    Returns:
        登録成功時True
    """
    if not REPORT_ISSUE_SCRIPT.exists():
        log_detection("report_issue.py not found")
        return False

    try:
        description = f"[自動検知] {bug_info['description']}: {bug_info['matched_text']}"

        # コンテキストを追加
        if bug_info.get("context"):
            description += f"\n\nコンテキスト:\n{bug_info['context'][:500]}"

        cmd = [
            "python3",
            str(REPORT_ISSUE_SCRIPT),
            description,
            "--severity", bug_info["severity"],
            "--category", "other",  # auto-detectedはotherカテゴリに分類
            "--context", f"auto-detected from {bug_info.get('source', 'unknown')}",
            "--check"  # まず重複チェック
        ]

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)

        if "既に登録済み" in result.stdout:
            log_detection("Bug already reported (duplicate)", {"description": bug_info['description']})
            return False

        # 重複でなければ登録
        cmd.remove("--check")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)

        if result.returncode == 0:
            log_detection("Bug reported successfully", {"description": bug_info['description']})
            return True
        else:
            log_detection("Bug report failed", {"stderr": result.stderr})
            return False

    except Exception as e:
        log_detection(f"Report error: {e}")
        return False


def analyze_and_report(text: str, source: str = "unknown") -> Tuple[int, int]:
    """
    テキストを分析し、検出したバグを報告

    Args:
        text: 検査対象テキスト
        source: 検出元

    Returns:
        (検出数, 報告成功数)
    """
    bugs = detect_bugs(text, source)

    if not bugs:
        return 0, 0

    reported = 0
    for bug in bugs:
        if report_bug(bug):
            reported += 1

    return len(bugs), reported


def main():
    """
    テスト用メインエントリ
    stdinからテキストを読み込んで分析
    """
    if sys.stdin.isatty():
        print("Usage: echo 'text to analyze' | python3 bug_detector.py")
        print("Or: python3 bug_detector.py < file.txt")
        return 0

    text = sys.stdin.read()
    detected, reported = analyze_and_report(text, "stdin_test")

    print(f"検出: {detected}件, 報告: {reported}件")

    return 0


if __name__ == "__main__":
    sys.exit(main())
