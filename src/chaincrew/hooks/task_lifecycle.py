#!/usr/bin/env python3
"""
タスクライフサイクル管理モジュール

TaskCreate/TaskUpdate時に呼び出され、以下を管理:
1. task_stack.json との同期
2. status/queue/p*.md との同期
3. closed/ アーカイブ（セッション終了時）

設計書: /docs/designs/task-lifecycle-automation-design.md
タスクID: TASK-LIFECYCLE-001
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple, List

from chaincrew.paths import get_project_root

# パス定義
BASE_PATH = get_project_root()
QUEUE_DIR = BASE_PATH / "status" / "queue"
CLOSED_DIR = QUEUE_DIR / "closed"
STACK_FILE = BASE_PATH / "data" / "tasks" / "task_stack.json"
PROGRESS_DIR = BASE_PATH / "data" / "progress"


def extract_chaincrew_task_id(subject: str, description: str = "") -> Optional[str]:
    """
    タスク説明文からChainCrew タスクIDを抽出

    Args:
        subject: タスクの件名（TaskUpdate.subject）
        description: タスクの説明（TaskUpdate.description）

    Returns:
        抽出されたタスクID、見つからない場合はNone

    パターン:
    - "TASK-20260205_140558: ..."
    - "[TASK-20260205_140558] ..."
    - "タスクID: TASK-20260205_140558"
    - "BUG-003", "IMPROVE-009", "CRITICAL-014", "UX-001"
    """
    combined_text = f"{subject} {description}"

    patterns = [
        r'(TASK-\d{8}_\d{6})',
        r'\[(TASK-\d{8}_\d{6})\]',
        r'タスクID:\s*(TASK-\d{8}_\d{6})',
        r'(BUG-\d{3})',
        r'(IMPROVE-\d{3})',
        r'(CRITICAL-\d{3})',
        r'(UX-\d{3})',
        r'(DEBT-\d{3})',
        r'(REPORT-[A-Z]+-[A-Z]+)',
    ]

    for pattern in patterns:
        match = re.search(pattern, combined_text)
        if match:
            return match.group(1)

    return None


def find_queue_file_for_task(task_id: str) -> Optional[Path]:
    """
    タスクIDを含むキューファイルを検索

    Args:
        task_id: 検索するタスクID

    Returns:
        該当ファイルのPath、見つからない場合はNone
    """
    for filename in ["p0.md", "p1.md", "p2.md"]:
        queue_file = QUEUE_DIR / filename
        if queue_file.exists():
            try:
                content = queue_file.read_text(encoding="utf-8")
                if task_id in content:
                    return queue_file
            except Exception:
                continue

    return None


def mark_queue_item_completed(task_id: str) -> Tuple[bool, str]:
    """
    キューファイル内の該当タスクに完了マークを付与

    マーク方式:
    - セクションヘッダー(### TASK-xxx または ### BUG-xxx)に "✅ DONE (YYYY-MM-DD)" を追加
    - 既に完了マークがある場合はスキップ

    Args:
        task_id: 完了マークを付与するタスクID

    Returns:
        (成功フラグ, メッセージ)
    """
    queue_file = find_queue_file_for_task(task_id)
    if not queue_file:
        return False, f"task_not_in_queue"

    try:
        content = queue_file.read_text(encoding="utf-8")
    except Exception as e:
        return False, f"read_error: {e}"

    # 既に完了マークがある場合はスキップ
    lines_check = content.split('\n')
    in_target_check = False
    for line in lines_check:
        if task_id in line and line.startswith('###'):
            if "DONE" in line or "COMPLETE" in line or "RESOLVED" in line:
                return True, "already_marked"
            in_target_check = True
            continue
        if in_target_check:
            if line.startswith('###'):
                in_target_check = False
                continue
            if re.match(r'^- \*\*状態\*\*:', line) and re.search(r'COMPLETE|DONE|RESOLVED', line):
                return True, "already_marked"

    today = datetime.now().strftime("%Y-%m-%d")
    lines = content.split('\n')
    new_lines = []
    in_target = False
    updated = False

    for i, line in enumerate(lines):
        # セクションヘッダー検出
        if line.startswith('###') and task_id in line:
            in_target = True
            # ヘッダーに完了マークを追加（まだない場合）
            if "DONE" not in line and "COMPLETE" not in line:
                line = f"{line} - COMPLETE ({today})"
            new_lines.append(line)
            continue

        if in_target and line.startswith('###'):
            in_target = False  # 次のセクションに到達

        # 対象セクション内の状態行を更新
        if in_target and re.match(r'^- \*\*状態\*\*:', line):
            new_lines.append(f"- **状態**: 🟢 COMPLETE")
            # 次の行が完了日でなければ追加
            if i + 1 < len(lines) and not lines[i + 1].startswith('- **完了日**'):
                new_lines.append(f"- **完了日**: {today}")
            updated = True
            continue

        # 既存の完了日行を更新
        if in_target and re.match(r'^- \*\*完了日\*\*:', line):
            new_lines.append(f"- **完了日**: {today}")
            continue

        new_lines.append(line)

    if not updated:
        return False, "status_field_not_found"

    new_content = '\n'.join(new_lines)
    try:
        queue_file.write_text(new_content, encoding="utf-8")
    except Exception as e:
        return False, f"write_error: {e}"

    return True, f"{queue_file.name}"


def update_task_stack_status(task_id: str, status: str = "completed") -> Tuple[bool, str]:
    """
    task_stack.json 内のタスクステータスを更新

    タスクIDまたはsubject（タスク内容）で検索

    Args:
        task_id: 更新するタスクID
        status: 新しいステータス（デフォルト: "completed"）

    Returns:
        (成功フラグ, メッセージ)
    """
    if not STACK_FILE.exists():
        return False, "stack_file_not_found"

    try:
        data = json.loads(STACK_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        return False, f"read_error: {e}"

    stack = data.get("stack", [])

    updated = False
    updated_task_id = None

    for entry in stack:
        # task_id でマッチ
        if entry.get("task_id") == task_id:
            entry["status"] = status
            updated = True
            updated_task_id = entry.get("task_id")
            break

        # task（subject）でマッチ（タスクIDを含む場合）
        task_subject = entry.get("task", "")
        if task_id in task_subject:
            entry["status"] = status
            updated = True
            updated_task_id = entry.get("task_id")
            break

        # context_snapshot 内の id でマッチ
        ctx = entry.get("context_snapshot", {})
        if ctx.get("id") == task_id:
            entry["status"] = status
            updated = True
            updated_task_id = entry.get("task_id")
            break

    if not updated:
        return False, "task_not_in_stack"

    try:
        data["updated_at"] = datetime.now().isoformat()
        STACK_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
    except Exception as e:
        return False, f"write_error: {e}"

    return True, updated_task_id or task_id


def complete_task_lifecycle(
    subject: str,
    description: str = ""
) -> Tuple[List[str], bool]:
    """
    タスク完了時のライフサイクル処理（メイン関数）

    TaskUpdate(status=completed)検出時に呼び出される

    Args:
        subject: タスクの件名（TaskUpdate.subject）
        description: タスクの説明（TaskUpdate.description）

    Returns:
        (出力メッセージリスト, 処理成功フラグ)

    出力フォーマット:
    - 成功: [TASK-LIFECYCLE] task_id=..., queue_updated=true, stack_updated=true
    - 失敗: [TASK-LIFECYCLE:FAILED] task_id=..., reason=...
    """
    output_lines = []

    # 1. タスクIDを抽出
    task_id = extract_chaincrew_task_id(subject, description)

    if not task_id:
        # ChainCrew IDなし = Claude内蔵タスクのみ（失敗ではない）
        output_lines.append("[TASK-LIFECYCLE] task_id=none (claude-builtin-only)")
        return output_lines, True

    # 2. task_stack.json 更新
    stack_updated, stack_msg = update_task_stack_status(task_id, "completed")

    # 3. キューファイル更新
    queue_updated, queue_msg = mark_queue_item_completed(task_id)

    # 4. 結果出力（BUG-033: ユーザーフレンドリーな完了報告）
    if stack_updated or queue_updated:
        output_lines.append(f"[TASK-COMPLETE] {task_id}")
        if queue_updated:
            output_lines.append(f"[TASK-COMPLETE] キュー状態を更新: {queue_msg}")
        if stack_updated:
            output_lines.append(f"[TASK-COMPLETE] タスクスタックを更新: completed")
        return output_lines, True
    else:
        reasons = []
        if not stack_updated:
            reasons.append(f"stack={stack_msg}")
        if not queue_updated:
            reasons.append(f"queue={queue_msg}")
        reason_str = ", ".join(reasons)
        output_lines.append(
            f"[TASK-COMPLETE:WARN] {task_id}: 自動更新できませんでした ({reason_str})"
        )
        return output_lines, False


def register_new_task(
    subject: str,
    description: str = "",
    priority: str = "P1"
) -> Tuple[List[str], str]:
    """
    新規タスク登録時のライフサイクル処理

    TaskCreate時に呼び出される（Phase 3: オプション機能）

    Args:
        subject: タスクの件名（TaskCreate.subject）
        description: タスクの説明
        priority: 優先度（P0/P1/P2）

    Returns:
        (出力メッセージリスト, 生成されたタスクID)
    """
    output_lines = []

    # ChainCrew タスクID生成
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    task_id = f"TASK-{timestamp}"

    # task_stack.json に登録
    try:
        if STACK_FILE.exists():
            data = json.loads(STACK_FILE.read_text(encoding="utf-8"))
        else:
            data = {
                "schema_version": "1.0",
                "stack": [],
                "completed_today": 0,
                "stats": {}
            }

        entry = {
            "task_id": task_id[:8],  # 短縮ID
            "task": subject[:100],
            "flow_name": "auto",
            "started_at": datetime.now().isoformat(),
            "interrupted_at": None,
            "interrupted_reason": None,
            "context_snapshot": {
                "id": task_id,
                "priority": priority,
                "source": "TaskCreate",
                "description": description[:500]
            },
            "status": "active"
        }

        data["stack"].append(entry)
        data["updated_at"] = datetime.now().isoformat()

        STACK_FILE.parent.mkdir(parents=True, exist_ok=True)
        STACK_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        output_lines.append(f"[TASK-LIFECYCLE] registered: {task_id}")

    except Exception as e:
        output_lines.append(f"[TASK-LIFECYCLE:FAILED] register_error: {e}")
        return output_lines, ""

    return output_lines, task_id


# テスト用エントリーポイント
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python task_lifecycle.py <subject> [description]")
        print("Example: python task_lifecycle.py 'BUG-003: Fix issue'")
        sys.exit(1)

    subject = sys.argv[1]
    description = sys.argv[2] if len(sys.argv) > 2 else ""

    lines, success = complete_task_lifecycle(subject, description)
    for line in lines:
        print(line)

    sys.exit(0 if success else 1)
