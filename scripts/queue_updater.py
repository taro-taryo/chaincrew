#!/usr/bin/env python3
"""
queue_updater.py - タスク分解結果をキューに登録するユーティリティ

pmo_integrator.py（AI分解）の出力をタスクキューに自動登録する。

機能:
- DecomposeResult → StackEntry[] 変換
- task_stack.json への一括登録
- queue.md への追記

Version: 1.0.0
Created: 2026-01-18
"""

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import sys

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

# パス定義
BASE_PATH = get_project_root()
QUEUE_MD_PATH = BASE_PATH / "status" / "queue.md"
STACK_FILE = BASE_PATH / "data" / "tasks" / "task_stack.json"
DECOMPOSE_DIR = BASE_PATH / "data" / "tasks" / "integrated"


@dataclass
class ConvertedTask:
    """変換後のタスク"""
    task_id: str
    name: str
    description: str
    priority: str  # P0/P1/P2
    source: str  # initial/horizontal/vertical
    flow_name: str
    dependencies: List[str]
    parent_task_id: Optional[str]


def convert_decompose_result(result: Dict[str, Any], parent_task_id: str = None) -> List[ConvertedTask]:
    """
    分解結果（pmo_integrator.py or process_pending_analysis.pyの出力）をConvertedTask[]に変換

    Args:
        result: AI分解のJSON出力
        parent_task_id: 親タスクID（オプション）

    Returns:
        ConvertedTask のリスト
    """
    tasks = []

    # integrationセクションから最終タスクリストを取得
    integration = result.get("integration", {})
    final_tasks = integration.get("tasks", [])

    if not final_tasks:
        # integrationがない場合、horizontal/verticalから直接取得
        horizontal = result.get("horizontal_expansion", {})
        vertical = result.get("vertical_expansion", {})

        final_tasks = horizontal.get("discovered_tasks", [])
        final_tasks.extend([
            {
                "id": g.get("id", f"V-{i}"),
                "name": g.get("suggested_task", g.get("description", "")),
                "description": g.get("description", ""),
                "priority": _severity_to_priority(g.get("severity", "minor")),
                "source": "vertical",
                "rationale": g.get("rationale", ""),
                "dependencies": [],
            }
            for i, g in enumerate(vertical.get("gaps", []))
            if g.get("suggested_task")
        ])

    for task_data in final_tasks:
        task_id = str(uuid.uuid4())[:8]

        # 優先度マッピング
        priority = task_data.get("priority", "P1")
        if priority not in ["P0", "P1", "P2"]:
            priority = "P1"

        # フロー名を推定
        flow_name = _infer_flow_name(task_data.get("name", ""), task_data.get("description", ""))

        tasks.append(ConvertedTask(
            task_id=task_id,
            name=task_data.get("name", ""),
            description=task_data.get("description", ""),
            priority=priority,
            source=task_data.get("source", "initial"),
            flow_name=flow_name,
            dependencies=task_data.get("dependencies", []),
            parent_task_id=parent_task_id
        ))

    return tasks


def _severity_to_priority(severity: str) -> str:
    """Gap severity → Priority変換"""
    mapping = {
        "critical": "P0",
        "major": "P1",
        "minor": "P2"
    }
    return mapping.get(severity.lower(), "P1")


def _infer_flow_name(name: str, description: str) -> str:
    """タスク名・説明からフロー名を推定"""
    combined = (name + " " + description).lower()

    if any(kw in combined for kw in ["content", "article", "記事", "執筆"]):
        return "content"
    elif any(kw in combined for kw in ["market", "research", "調査", "分析"]):
        return "research"
    elif any(kw in combined for kw in ["feasibility", "技術検証", "実現可能性"]):
        return "feasibility"
    elif any(kw in combined for kw in ["test", "qa", "quality", "テスト"]):
        return "qa"
    elif any(kw in combined for kw in ["infra", "deploy", "infrastructure"]):
        return "infra"
    else:
        return "auto"


def register_to_stack(tasks: List[ConvertedTask], interrupt: bool = False) -> int:
    """
    TaskStackManagerにタスクを登録

    Args:
        tasks: ConvertedTaskのリスト
        interrupt: 既存タスクを中断するか

    Returns:
        登録した件数
    """
    from task_stack_manager import TaskStackManager

    manager = TaskStackManager()
    registered = 0

    # 優先度順にソート（P0 → P1 → P2）
    sorted_tasks = sorted(tasks, key=lambda t: t.priority)

    for task in sorted_tasks:
        try:
            # 最初のタスクのみinterrupt適用
            should_interrupt = interrupt and registered == 0

            manager.push(
                task_id=task.task_id,
                task=f"[分解] {task.name[:80]}",
                flow_name=task.flow_name,
                interrupt=should_interrupt,
                reason="タスク分解による自動登録" if should_interrupt else None
            )
            registered += 1
        except Exception as e:
            print(f"警告: タスク登録失敗 - {task.task_id}: {e}")

    return registered


def push_batch_to_stack(tasks: List[ConvertedTask]) -> int:
    """
    バッチでスタックに登録（依存関係を考慮）

    Args:
        tasks: ConvertedTaskのリスト

    Returns:
        登録した件数
    """
    if not tasks:
        return 0

    # スタックファイル読み込み
    if STACK_FILE.exists():
        data = json.loads(STACK_FILE.read_text())
    else:
        data = {
            "schema_version": "1.0",
            "updated_at": datetime.now().isoformat(),
            "stack": [],
            "completed_today": 0,
            "stats": {"total_interrupts": 0, "active_count": 0, "suspended_count": 0}
        }

    stack = data.get("stack", [])

    # 優先度順にソート（P0が先）
    sorted_tasks = sorted(tasks, key=lambda t: t.priority)

    now = datetime.now().isoformat()
    registered = 0

    for task in sorted_tasks:
        entry = {
            "task_id": task.task_id,
            "task": f"[分解] {task.name[:80]}",
            "flow_name": task.flow_name,
            "started_at": now,
            "interrupted_at": None,
            "interrupted_reason": None,
            "context_snapshot": {
                "source": task.source,
                "priority": task.priority,
                "parent_task_id": task.parent_task_id,
                "dependencies": task.dependencies
            },
            "status": "pending"  # 新規追加: pending状態で登録
        }
        stack.append(entry)
        registered += 1

    # 保存
    data["stack"] = stack
    data["updated_at"] = now
    data["stats"]["active_count"] = len([e for e in stack if e.get("status") == "active"])
    data["stats"]["suspended_count"] = len([e for e in stack if e.get("status") == "suspended"])

    STACK_FILE.parent.mkdir(parents=True, exist_ok=True)
    STACK_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2))

    return registered


def append_to_queue_md(tasks: List[ConvertedTask], decompose_source: str = "") -> None:
    """
    queue.mdにタスクを追記

    Args:
        tasks: ConvertedTaskのリスト
        decompose_source: 分解元のタスク名
    """
    if not tasks:
        return

    # 優先度別に分類
    p0_tasks = [t for t in tasks if t.priority == "P0"]
    p1_tasks = [t for t in tasks if t.priority == "P1"]
    p2_tasks = [t for t in tasks if t.priority == "P2"]

    lines = [
        "",
        "---",
        "",
        f"## タスク分解結果（{datetime.now().strftime('%Y-%m-%d %H:%M')}）",
        "",
    ]

    if decompose_source:
        lines.append(f"**分解元:** {decompose_source}")
        lines.append("")

    def format_task_section(priority: str, task_list: List[ConvertedTask]) -> List[str]:
        if not task_list:
            return []

        section = [f"### {priority}: タスク分解結果"]
        for task in task_list:
            status_icon = ""
            section.append(f"- [{task.task_id}] {task.name} {status_icon}")
            if task.description:
                section.append(f"  - 説明: {task.description[:100]}")
            section.append(f"  - フロー: {task.flow_name}")
            section.append(f"  - ソース: {task.source}")
        section.append("")
        return section

    lines.extend(format_task_section("P0", p0_tasks))
    lines.extend(format_task_section("P1", p1_tasks))
    lines.extend(format_task_section("P2", p2_tasks))

    # queue.mdに追記
    if QUEUE_MD_PATH.exists():
        content = QUEUE_MD_PATH.read_text()
    else:
        content = "# タスクキュー\n"

    # 最終更新日時を更新
    today = datetime.now().strftime("%Y-%m-%d")
    if "**最終更新:**" in content:
        import re
        content = re.sub(
            r"\*\*最終更新:\*\* .+",
            f"**最終更新:** {today} タスク分解結果追加",
            content
        )

    content += "\n".join(lines)
    QUEUE_MD_PATH.write_text(content)


def register_decompose_result(
    result_path: str = None,
    result_dict: Dict[str, Any] = None,
    parent_task_id: str = None,
    to_stack: bool = True,
    to_queue_md: bool = True
) -> Dict[str, Any]:
    """
    タスク分解結果をキューに登録（メイン関数）

    Args:
        result_path: 分解結果JSONファイルパス
        result_dict: 分解結果辞書（result_pathより優先）
        parent_task_id: 親タスクID
        to_stack: task_stack.jsonに登録するか
        to_queue_md: queue.mdに追記するか

    Returns:
        登録結果
    """
    # 結果取得
    if result_dict:
        result = result_dict
    elif result_path:
        with open(result_path, 'r', encoding='utf-8') as f:
            result = json.load(f)
    else:
        raise ValueError("result_path または result_dict が必要")

    # 変換
    tasks = convert_decompose_result(result, parent_task_id)

    if not tasks:
        return {
            "status": "no_tasks",
            "message": "登録可能なタスクがありません",
            "registered": 0
        }

    # 登録
    stack_count = 0
    if to_stack:
        stack_count = push_batch_to_stack(tasks)

    if to_queue_md:
        decompose_source = result.get("task", "不明")
        append_to_queue_md(tasks, decompose_source)

    return {
        "status": "success",
        "message": f"{len(tasks)}件のタスクを登録",
        "registered": stack_count,
        "tasks": [
            {
                "task_id": t.task_id,
                "name": t.name,
                "priority": t.priority,
                "flow_name": t.flow_name
            }
            for t in tasks
        ]
    }


def check_duplicates(tasks: List[ConvertedTask]) -> List[str]:
    """
    重複タスクをチェック

    Args:
        tasks: チェック対象タスク

    Returns:
        重複タスク名のリスト
    """
    if not STACK_FILE.exists():
        return []

    data = json.loads(STACK_FILE.read_text())
    existing_tasks = [e.get("task", "") for e in data.get("stack", [])]

    duplicates = []
    for task in tasks:
        task_name = f"[分解] {task.name[:80]}"
        for existing in existing_tasks:
            # 簡易的な類似度チェック（同一名）
            if task_name == existing:
                duplicates.append(task.name)
                break

    return duplicates


def main():
    """CLIエントリーポイント"""
    import argparse

    parser = argparse.ArgumentParser(
        description="タスク分解結果をキューに登録"
    )

    parser.add_argument(
        "result_file",
        nargs="?",
        help="分解結果JSONファイルパス"
    )

    parser.add_argument(
        "--parent-task-id", "-p",
        help="親タスクID"
    )

    parser.add_argument(
        "--no-stack",
        action="store_true",
        help="task_stack.jsonへの登録をスキップ"
    )

    parser.add_argument(
        "--no-queue-md",
        action="store_true",
        help="queue.mdへの追記をスキップ"
    )

    parser.add_argument(
        "--latest",
        action="store_true",
        help="最新の分解結果を使用"
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="登録せず変換結果のみ表示"
    )

    args = parser.parse_args()

    # 結果ファイル決定
    result_path = args.result_file

    if args.latest or not result_path:
        # 最新ファイルを探す
        if DECOMPOSE_DIR.exists():
            files = sorted(DECOMPOSE_DIR.glob("decompose_*.json"), reverse=True)
            if files:
                result_path = str(files[0])
                print(f"最新ファイル使用: {result_path}")
            else:
                print("エラー: 分解結果ファイルが見つかりません")
                return

    if not result_path:
        print("エラー: result_file または --latest を指定してください")
        return

    # ファイル読み込み
    with open(result_path, 'r', encoding='utf-8') as f:
        result = json.load(f)

    # 変換
    tasks = convert_decompose_result(result, args.parent_task_id)

    if args.dry_run:
        print(f"\n=== Dry Run: {len(tasks)}件のタスク ===\n")
        for task in tasks:
            print(f"[{task.priority}] {task.task_id}: {task.name[:60]}")
            print(f"       フロー: {task.flow_name}, ソース: {task.source}")
        return

    # 重複チェック
    duplicates = check_duplicates(tasks)
    if duplicates:
        print(f"警告: {len(duplicates)}件の重複タスクがあります")
        for name in duplicates[:5]:
            print(f"  - {name[:50]}")

    # 登録
    result_info = register_decompose_result(
        result_dict=result,
        parent_task_id=args.parent_task_id,
        to_stack=not args.no_stack,
        to_queue_md=not args.no_queue_md
    )

    print(f"\n=== 登録結果 ===")
    print(f"ステータス: {result_info['status']}")
    print(f"メッセージ: {result_info['message']}")
    print(f"登録件数: {result_info['registered']}")

    if result_info.get("tasks"):
        print("\n登録タスク:")
        for t in result_info["tasks"][:10]:
            print(f"  [{t['priority']}] {t['task_id']}: {t['name'][:50]}")


if __name__ == "__main__":
    main()
