#!/usr/bin/env python3
"""
violation_history_writer.py - 違反履歴のMarkdown記録モジュール

BUG-025: 違反検出時にdocs/ja/violation-history.mdへ自動追記する。

設計書: docs/designs/BUG-025-violation-detection-design.md

Design Critic指摘対応:
- テーブル追記は単純な末尾追記
- fcntl.flock() でファイルロック
- フェールセーフ設計（例外時も継続）
"""

import fcntl
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
VIOLATION_HISTORY_PATH = BASE_PATH / "docs" / "ja" / "violation-history.md"

# 違反タイプの日本語マッピング
VIOLATION_TYPE_LABELS = {
    "flow_skip": "フロースキップ",
    "solo_implementation": "単独実装",
    "directive_ignored": "指示無視",
    "quality_bypass": "品質バイパス",
    "role_violation": "ロール違反",
}

# カテゴリ別の是正アクション
CORRECTIVE_ACTIONS = {
    "flow": "フローに従って作業を進める",
    "team": "/assignで専門家をアサイン",
    "compliance": "指示に従って再実行",
    "quality": "品質基準を満たしてから進む",
}


@dataclass
class ViolationRecord:
    """違反記録のデータ構造"""
    timestamp: datetime
    violation_type: str          # "flow_skip", "solo_implementation", etc.
    category: str                # "flow", "team", "compliance", "quality"
    severity: str                # "critical", "high", "medium", "low"
    description: str             # 違反の説明
    matched_text: Optional[str] = None   # マッチしたテキスト（最大100文字）
    agent_id: Optional[str] = None       # エージェントID（判明している場合）
    session_id: Optional[str] = None     # セッションID
    corrective_action: Optional[str] = None  # 是正アクション（日本語）


def format_violation_row(record: ViolationRecord) -> str:
    """
    違反記録をMarkdownテーブル行にフォーマット

    Args:
        record: ViolationRecord インスタンス

    Returns:
        Markdownテーブルの1行
        例: "| 2026-02-06 | フロースキップ | 設計なしで実装開始 | フローに従う |"
    """
    date_str = record.timestamp.strftime("%Y-%m-%d")

    # 違反タイプを日本語ラベルに変換
    violation_label = VIOLATION_TYPE_LABELS.get(
        record.violation_type,
        record.violation_type
    )

    # 説明文（長い場合は切り詰め）
    description = record.description
    if len(description) > 50:
        description = description[:47] + "..."

    # 是正アクション
    action = record.corrective_action or CORRECTIVE_ACTIONS.get(
        record.category,
        "ルールに従う"
    )

    return f"| {date_str} | {violation_label}: {description} | {action} |"


def _ensure_file_exists() -> bool:
    """
    violation-history.mdが存在しない場合は初期テンプレートで作成

    Returns:
        True: ファイル準備完了
        False: 作成失敗
    """
    if VIOLATION_HISTORY_PATH.exists():
        return True

    try:
        VIOLATION_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        template = """# Violation History and Operational Rules

**This file is referenced from CLAUDE.md. Read it at the start of every session.**

---

## Critical Incidents

### System Damage (Example)

**`pkill -f` crashed all windows**

- Cause: Executed `pkill -f "process_name"`
- Result: All user windows crashed
- Lesson: **This is a prohibited command**
- Action: **Use PID files to manage specific processes only. Never use pkill -f**

---

## Prohibited Actions (Zero Tolerance)

1. **Automatic login to external services** - Leads to account locks
2. **Automatic follow/like on external platforms** - Leads to account locks
3. **Execution without risk assessment** - "Let's try it" is prohibited
4. **Starting work without reading violation history** - Read it at the start of every session
5. **External platform automation is completely prohibited** - Manual posting only
6. **Using `pkill -f` command** - Use PID files to kill specific processes only
7. **Long-running tkinter GUI processes in background** - Cannot be force-terminated when frozen

---

## Violation History Table

| Date | Violation | Correct Response |
|------|-----------|-----------------|
"""
        VIOLATION_HISTORY_PATH.write_text(template, encoding='utf-8')
        return True
    except (IOError, OSError) as e:
        # ログ出力のみ、例外は投げない
        print(f"[VIOLATION-HISTORY] Failed to create file: {e}", file=sys.stderr)
        return False


def append_violation(record: ViolationRecord) -> bool:
    """
    violation-history.mdに違反記録を追記

    Design Critic指摘対応:
    - テーブル追記は単純な末尾追記（複雑なパース不要）
    - fcntl.flock() でファイルロック

    Args:
        record: ViolationRecord インスタンス

    Returns:
        True: 追記成功
        False: 追記失敗（ファイルI/Oエラー等）

    Note:
        - ファイルが存在しない場合はテンプレートを含めて作成
        - 追記失敗時はログ出力のみでエラーを投げない（フェールセーフ）
    """
    try:
        # ファイル存在確認・作成
        if not _ensure_file_exists():
            return False

        # テーブル行をフォーマット
        new_row = format_violation_row(record)

        # ファイルロック付きで追記（Design Critic指摘: 単純な末尾追記）
        with open(VIOLATION_HISTORY_PATH, "a", encoding="utf-8") as f:
            # ファイルロック取得（排他ロック）
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                f.write(new_row + "\n")
            finally:
                # ロック解放
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)

        return True

    except (IOError, OSError) as e:
        # フェールセーフ: エラーをログして継続
        print(f"[VIOLATION-HISTORY] Failed to append: {e}", file=sys.stderr)
        return False


def create_record_from_violation(
    violation: dict,
    agent_id: str = None,
    session_id: str = None
) -> ViolationRecord:
    """
    compliance_checker.pyの違反dictからViolationRecordを作成

    Args:
        violation: detect_violations()が返す違反dict
        agent_id: エージェントID
        session_id: セッションID

    Returns:
        ViolationRecord インスタンス
    """
    matched = violation.get("matched", "")
    return ViolationRecord(
        timestamp=datetime.now(),
        violation_type=violation.get("pattern_id", "unknown"),
        category=violation.get("category", "unknown"),
        severity=violation.get("severity", "medium"),
        description=violation.get("description", ""),
        matched_text=matched[:100] if matched else None,
        agent_id=agent_id,
        session_id=session_id,
        corrective_action=CORRECTIVE_ACTIONS.get(violation.get("category"))
    )
