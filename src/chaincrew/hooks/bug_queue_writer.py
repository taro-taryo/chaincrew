#!/usr/bin/env python3
"""
バグチケットキュー書き込みモジュール

バグ検出結果をstatus/queue/p0.md, p1.mdに自動登録する。
inject_context.pyとpost_task.py（bug_detector）の両方から呼び出される。

設計書: docs/designs/BUG-013-auto-bug-filing-design.md
タスクID: BUG-013
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, List, Tuple
from dataclasses import dataclass, asdict
import difflib

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
QUEUE_PATH = BASE_PATH / "status" / "queue"
LOG_PATH = BASE_PATH / "logs" / "bug_queue"
ID_COUNTER_FILE = BASE_PATH / "data" / "state" / "bug_id_counter.json"

# 重複判定の閾値
DUPLICATE_TITLE_THRESHOLD = 0.8  # タイトル類似度80%以上で重複とみなす


@dataclass
class BugInfo:
    """バグ情報データクラス"""
    title: str
    description: str = ""
    severity: str = "medium"
    source: str = "unknown"
    context: str = ""
    detected_at: str = ""
    matched_pattern: str = ""

    def __post_init__(self):
        if not self.detected_at:
            self.detected_at = datetime.now().isoformat()


@dataclass
class RegistrationResult:
    """登録結果データクラス"""
    success: bool
    bug_id: Optional[str] = None
    queue_file: Optional[str] = None
    message: str = ""
    duplicate_of: Optional[str] = None


def log_registration(message: str, data: dict = None):
    """登録ログを記録"""
    try:
        LOG_PATH.mkdir(parents=True, exist_ok=True)
        log_file = LOG_PATH / f"registrations_{datetime.now().strftime('%Y%m%d')}.log"

        log_entry = f"[{datetime.now().isoformat()}] {message}"
        if data:
            log_entry += f" | {json.dumps(data, ensure_ascii=False)}"
        log_entry += "\n"

        with open(log_file, "a") as f:
            f.write(log_entry)
    except Exception:
        pass


def generate_bug_id() -> str:
    """
    新規バグIDを生成（BUG-NNN形式）

    既存のキューファイルからIDを取得し、最大値+1を返す
    """
    max_id = 0

    # キューファイルから既存IDを収集
    try:
        QUEUE_PATH.mkdir(parents=True, exist_ok=True)
        for queue_file in QUEUE_PATH.glob("p*.md"):
            try:
                content = queue_file.read_text(encoding="utf-8")
                # BUG-NNN パターンを検索
                matches = re.findall(r'BUG-(\d+)', content)
                for match in matches:
                    max_id = max(max_id, int(match))
            except Exception:
                continue
    except Exception:
        pass

    # カウンターファイルからも確認
    if ID_COUNTER_FILE.exists():
        try:
            counter_data = json.loads(ID_COUNTER_FILE.read_text())
            max_id = max(max_id, counter_data.get("last_bug_id", 0))
        except Exception:
            pass

    new_id = max_id + 1

    # カウンターファイルを更新
    try:
        ID_COUNTER_FILE.parent.mkdir(parents=True, exist_ok=True)
        ID_COUNTER_FILE.write_text(json.dumps({"last_bug_id": new_id}, indent=2))
    except Exception:
        pass

    return f"BUG-{new_id:03d}"


def get_existing_bugs() -> List[Dict]:
    """既存のバグチケット一覧を取得"""
    bugs = []

    try:
        QUEUE_PATH.mkdir(parents=True, exist_ok=True)
        for queue_file in QUEUE_PATH.glob("p*.md"):
            try:
                content = queue_file.read_text(encoding="utf-8")
                # ### BUG-NNN: タイトル 形式を検索
                pattern = r'###\s*(BUG-\d+)[:\s]*([^\n]+)'
                for match in re.finditer(pattern, content):
                    bugs.append({
                        "id": match.group(1),
                        "title": match.group(2).strip(),
                        "file": queue_file.name,
                    })
            except Exception:
                continue
    except Exception:
        pass

    return bugs


def check_duplicate(title: str, description: str = "") -> Optional[str]:
    """
    重複チェック

    タイトルの類似度が閾値以上の場合、重複とみなす
    """
    existing_bugs = get_existing_bugs()

    for bug in existing_bugs:
        # タイトル類似度チェック
        ratio = difflib.SequenceMatcher(
            None,
            title.lower(),
            bug["title"].lower()
        ).ratio()

        if ratio >= DUPLICATE_TITLE_THRESHOLD:
            log_registration("Duplicate detected", {
                "new_title": title,
                "existing_id": bug["id"],
                "similarity": ratio,
            })
            return bug["id"]

    return None


def determine_priority(severity: str) -> Tuple[str, str]:
    """
    重大度から優先度とキューファイルを決定

    Returns:
        (優先度, キューファイル名)
    """
    severity_map = {
        "critical": ("P0", "p0.md"),
        "high": ("P0", "p0.md"),
        "medium": ("P1", "p1.md"),
        "low": ("P2", "p2.md"),
    }

    return severity_map.get(severity.lower(), ("P1", "p1.md"))


def format_bug_entry(bug_id: str, bug_info: BugInfo) -> str:
    """
    バグエントリをMarkdown形式にフォーマット
    """
    lines = [
        f"\n### {bug_id}: {bug_info.title}",
        f"- **発見日**: {datetime.now().strftime('%Y-%m-%d')}",
        f"- **状態**: :red_circle: OPEN",
        f"- **重大度**: {bug_info.severity}",
        f"- **検出元**: {bug_info.source}",
    ]

    if bug_info.description:
        # 説明文は100文字まで
        desc = bug_info.description[:100]
        if len(bug_info.description) > 100:
            desc += "..."
        lines.append(f"- **症状**: {desc}")

    if bug_info.context:
        lines.append(f"- **コンテキスト**: {bug_info.context}")

    lines.append("")  # 空行で区切り

    return "\n".join(lines)


def register_bug(bug_info: BugInfo) -> RegistrationResult:
    """
    バグをキューに登録
    """
    try:
        # 1. 重複チェック
        duplicate_id = check_duplicate(bug_info.title, bug_info.description)
        if duplicate_id:
            return RegistrationResult(
                success=False,
                message="重複するバグが既に登録されています",
                duplicate_of=duplicate_id,
            )

        # 2. バグID生成
        bug_id = generate_bug_id()

        # 3. 優先度とキューファイルを決定
        priority, queue_filename = determine_priority(bug_info.severity)
        queue_file = QUEUE_PATH / queue_filename

        # 4. Markdownエントリを生成
        entry = format_bug_entry(bug_id, bug_info)

        # 5. キューファイルに追記
        QUEUE_PATH.mkdir(parents=True, exist_ok=True)

        if queue_file.exists():
            content = queue_file.read_text(encoding="utf-8")
        else:
            content = f"# {priority} - タスクキュー\n\n**更新:** {datetime.now().strftime('%Y-%m-%d')}\n\n---\n\n## アクティブタスク（OPEN）\n"

        # "## アクティブタスク" セクションの後に追加
        section_patterns = [
            r"##\s*アクティブタスク[^\n]*",
            r"##\s*Active\s*Tasks?[^\n]*",
            r"##\s*OPEN[^\n]*",
        ]
        insert_pos = None
        for pattern in section_patterns:
            match = re.search(pattern, content)
            if match:
                insert_pos = match.end() + 1  # 改行の後
                break

        if insert_pos:
            content = content[:insert_pos] + entry + content[insert_pos:]
        else:
            content += entry

        # TODO: 複数プロセス同時実行時の競合を防ぐため、fcntl.flockの導入を検討
        queue_file.write_text(content, encoding="utf-8")

        # 6. ログ記録
        log_registration("Bug registered", {
            "bug_id": bug_id,
            "title": bug_info.title,
            "severity": bug_info.severity,
            "queue_file": queue_filename,
        })

        return RegistrationResult(
            success=True,
            bug_id=bug_id,
            queue_file=queue_filename,
            message=f"{bug_id}を{queue_filename}に登録しました",
        )

    except Exception as e:
        log_registration(f"Registration failed: {e}")
        return RegistrationResult(
            success=False,
            message=f"登録失敗: {e}",
        )


# CLI対応（テスト用）
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python bug_queue_writer.py <title> [severity]")
        print("Severity: critical, high, medium, low")
        sys.exit(1)

    title = sys.argv[1]
    severity = sys.argv[2] if len(sys.argv) > 2 else "medium"

    bug = BugInfo(
        title=title,
        severity=severity,
        source="cli",
        context="CLI経由での手動登録",
    )

    result = register_bug(bug)

    if result.success:
        print(f"[BUG_REGISTERED] {result.bug_id} を {result.queue_file} に登録しました")
    elif result.duplicate_of:
        print(f"[BUG_DUPLICATE] {result.duplicate_of} と重複のためスキップ")
    else:
        print(f"[ERROR] {result.message}")
