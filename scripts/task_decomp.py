#!/usr/bin/env python3
"""
タスク分解スクリプト - 水平・垂直展開の実行

使用方法:
    # 水平・垂直両方（推奨）
    python3 scripts/task_decomp.py "タスク" --context "コンテキスト" --register

    # 水平展開のみ
    python3 scripts/task_decomp.py "タスク" --horizontal

    # 垂直展開のみ
    python3 scripts/task_decomp.py "タスク" --vertical --goal "上位目標"

    # 分解結果をqueue.md/task_stack.jsonに登録
    python3 scripts/task_decomp.py "タスク" --register

設計:
    - rules/task-decomposition.md で定義されたルールに従う
    - horizontal-expander, vertical-expander エージェントを呼び出す
    - 結果を統合してqueue.mdに登録（--register指定時）
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any

# BUG-004修正: src/chaincrew をsys.pathに追加（他のchaincrew importより先に）
# scripts/chaincrew がネームスペースパッケージとしてキャッシュされるのを防ぐ
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
AGENTS_PATH = BASE_PATH / "agents"
DATA_PATH = BASE_PATH / "data"
STATUS_PATH = BASE_PATH / "status"
QUEUE_PATH = STATUS_PATH / "queue"
TASK_STACK_FILE = DATA_PATH / "tasks" / "task_stack.json"
EXPANSIONS_PATH = DATA_PATH / "tasks" / "expansions"

# TestMode統合（テスト時はサンドボックスパスを使用）
_TEST_MODE_AVAILABLE = False
try:
    from chaincrew.test_mode import TestMode
    _TEST_MODE_AVAILABLE = True
except ImportError:
    TestMode = None


def get_queue_path() -> Path:
    """テストモード対応のQUEUE_PATHを取得"""
    if _TEST_MODE_AVAILABLE and TestMode and TestMode.is_enabled():
        return TestMode.convert_path(QUEUE_PATH)
    return QUEUE_PATH

# SDK依存チェック
_SDK_AVAILABLE = False
_SDK_IMPORT_ERROR = None
try:
    from chaincrew.utils import is_sdk_available
    from chaincrew.agents.agent_runner import AgentRunner
    _SDK_AVAILABLE = is_sdk_available()
except ImportError as e:
    _SDK_IMPORT_ERROR = str(e)
except Exception as e:
    _SDK_IMPORT_ERROR = f"Unexpected error: {e}"


def load_agent_definition(agent_name: str) -> Optional[str]:
    """エージェント定義ファイルを読み込む"""
    agent_file = AGENTS_PATH / f"{agent_name}.md"
    if agent_file.exists():
        return agent_file.read_text(encoding="utf-8")
    return None


def build_horizontal_prompt(task: str, context: str, depth: str = "standard") -> str:
    """水平展開用のプロンプトを構築"""
    return f"""以下のタスクを水平展開してください。

【タスク】
{task}

【コンテキスト】
{context}

【展開の深さ】
{depth}（浅い=1段階、標準=2段階、深い=3段階以上）

【出力形式】
JSON形式で出力してください:
{{
  "expansion_type": "horizontal",
  "original_task": "{task}",
  "axes": [
    {{
      "axis_name": "展開軸の名称",
      "discoveries": [
        {{
          "id": "H-001",
          "task": "発見したタスク",
          "relevance": "高/中/低",
          "priority": "P0/P1/P2",
          "dependencies": [],
          "rationale": "なぜ見落とされがちか"
        }}
      ]
    }}
  ],
  "summary": {{
    "total_axes": 0,
    "total_discoveries": 0,
    "p0_count": 0,
    "p1_count": 0,
    "p2_count": 0
  }}
}}

【依存関係の記述ルール】
- 他のタスクの完了が必要な場合、そのタスクIDを dependencies に記載
- 依存がない場合は空配列 []
- 循環依存は避けること
- 例: H-002がH-001の完了後に実行すべき場合、H-002の dependencies は ["H-001"]
"""


def build_vertical_prompt(task: str, context: str, goal: str) -> str:
    """垂直展開用のプロンプトを構築"""
    return f"""以下のタスクを垂直展開（俯瞰分析）してください。

【タスク】
{task}

【コンテキスト】
{context}

【上位目標】
{goal}

【出力形式】
JSON形式で出力してください:
{{
  "expansion_type": "vertical",
  "original_task": "{task}",
  "upper_goal": "{goal}",
  "levels": [
    {{
      "level": 1,
      "level_name": "直接上位（Why分析）",
      "alignment": "整合/一部不整合/不整合",
      "gaps": [
        {{
          "id": "V-001",
          "gap": "発見した漏れ",
          "impact": "致命的/重大/軽微",
          "dependencies": [],
          "rationale": "なぜ漏れが発生したか"
        }}
      ]
    }}
  ],
  "premises": [
    {{
      "id": "P-001",
      "current_premise": "現在の前提",
      "validity": "妥当/要検討/不妥当",
      "proposal": "見直し提案"
    }}
  ],
  "summary": {{
    "total_gaps": 0,
    "critical_gaps": 0,
    "major_gaps": 0,
    "minor_gaps": 0
  }}
}}

【依存関係の記述ルール】
- 他のタスクの完了が必要な場合、そのタスクIDを dependencies に記載
- 依存がない場合は空配列 []
- 循環依存は避けること
- 例: V-002がV-001の完了後に実行すべき場合、V-002の dependencies は ["V-001"]
"""


async def run_agent(agent_name: str, prompt: str) -> Optional[str]:
    """エージェントを実行（SDK必須）"""
    if not _SDK_AVAILABLE:
        return None

    try:
        runner = AgentRunner()
        result = await runner.run(
            agent_name=agent_name,
            task=prompt,
            context="",
            max_turns=15
        )
        return result
    except Exception as e:
        print(f"[ERROR] エージェント実行エラー: {e}", file=sys.stderr)
        return None


def parse_json_from_output(output: str) -> Optional[Dict]:
    """出力からJSONを抽出"""
    # JSON部分を抽出（```json ... ``` または { ... }）
    import re

    # コードブロック内のJSON
    match = re.search(r'```json\s*([\s\S]*?)\s*```', output)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # 直接のJSON
    match = re.search(r'\{[\s\S]*\}', output)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    return None


def save_expansion_result(result: Dict, expansion_type: str) -> Path:
    """展開結果を保存"""
    output_dir = EXPANSIONS_PATH / expansion_type
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = output_dir / f"{timestamp}.json"

    result["saved_at"] = datetime.now().isoformat()
    output_file.write_text(json.dumps(result, ensure_ascii=False, indent=2))

    return output_file


def register_to_queue(tasks: List[Dict], total_tasks: int = 0) -> int:
    """タスクをqueue.mdに登録（テストモード対応）

    Args:
        tasks: 登録するタスクリスト（execution_order付き推奨）
        total_tasks: 全タスク数（順序表示用）

    Returns:
        登録したタスク数
    """
    registered = 0
    queue_path = get_queue_path()  # テストモード対応パス取得

    # キューディレクトリがなければ作成（テストモード用サンドボックス対応）
    queue_path.mkdir(parents=True, exist_ok=True)

    # execution_order順にソート（すでにソート済みのはずだが念のため）
    sorted_tasks = sorted(tasks, key=lambda t: t.get("execution_order", 999))

    for task in sorted_tasks:
        priority = task.get("priority", "P2")
        task_content = task.get("task", "")
        rationale = task.get("rationale", "")
        execution_order = task.get("execution_order", 0)
        dependencies = task.get("dependencies", [])

        # 対応するキューファイルを選択
        if priority == "P0":
            queue_file = queue_path / "p0.md"
        elif priority == "P1":
            queue_file = queue_path / "p1.md"
        else:
            queue_file = queue_path / "p2.md"

        # キューに追記
        if queue_file.exists():
            content = queue_file.read_text(encoding="utf-8")
        else:
            content = f"# {priority} タスクキュー\n\n"

        # 重複チェック
        if task_content in content:
            continue

        # タスク追記
        entry = f"\n### {task_content}\n"
        entry += f"- **理由:** {rationale}\n"
        entry += f"- **登録日:** {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        entry += f"- **登録元:** task_decomp.py\n"

        # 実行順序情報を追加
        if execution_order > 0:
            total_str = f"/{total_tasks}" if total_tasks > 0 else ""
            entry += f"- **実行順序:** {execution_order}{total_str}\n"

        # 依存情報を追加
        if dependencies:
            entry += f"- **依存:** {', '.join(dependencies)}\n"

        content += entry
        queue_file.write_text(content, encoding="utf-8")
        registered += 1

    return registered


def extract_tasks_from_horizontal(result: Dict) -> List[Dict]:
    """水平展開結果からタスクリストを抽出"""
    tasks = []
    for axis in result.get("axes", []):
        for discovery in axis.get("discoveries", []):
            tasks.append({
                "id": discovery.get("id"),
                "task": discovery.get("task"),
                "priority": discovery.get("priority", "P2"),
                "rationale": discovery.get("rationale", ""),
                "dependencies": discovery.get("dependencies", []),
                "source": "horizontal"
            })
    return tasks


def extract_tasks_from_vertical(result: Dict) -> List[Dict]:
    """垂直展開結果からタスクリストを抽出"""
    tasks = []
    for level in result.get("levels", []):
        for gap in level.get("gaps", []):
            # 影響度から優先度を決定
            impact = gap.get("impact", "軽微")
            if impact == "致命的":
                priority = "P0"
            elif impact == "重大":
                priority = "P1"
            else:
                priority = "P2"

            tasks.append({
                "id": gap.get("id"),
                "task": f"[漏れ対応] {gap.get('gap')}",
                "priority": priority,
                "rationale": gap.get("rationale", ""),
                "dependencies": gap.get("dependencies", []),
                "source": "vertical"
            })
    return tasks


def priority_order(priority: str) -> int:
    """優先度を数値に変換（小さいほど高優先度）"""
    return {"P0": 0, "P1": 1, "P2": 2}.get(priority, 3)


def topological_sort(tasks: List[Dict]) -> List[Dict]:
    """
    Kahn's Algorithm によるトポロジカルソート

    Args:
        tasks: 依存関係を含むタスクリスト

    Returns:
        実行順序でソートされたタスクリスト

    Raises:
        ValueError: 循環依存が検出された場合
    """
    if not tasks:
        return []

    # タスクIDからタスクへのマップ
    task_map = {t["id"]: t for t in tasks}
    task_ids = set(task_map.keys())

    # 入次数（依存している数）を計算
    in_degree = {t["id"]: 0 for t in tasks}
    for task in tasks:
        deps = task.get("dependencies", [])
        # 存在するタスクIDのみカウント
        valid_deps = [d for d in deps if d in task_ids]
        in_degree[task["id"]] = len(valid_deps)

    # 入次数0のタスクをキューに追加
    queue = [tid for tid, deg in in_degree.items() if deg == 0]
    result = []

    while queue:
        # 優先度でソートして取り出し（P0 > P1 > P2、同優先度はID順）
        queue.sort(key=lambda tid: (priority_order(task_map[tid]["priority"]), tid))
        current_id = queue.pop(0)
        result.append(task_map[current_id])

        # このタスクに依存しているタスクの入次数を減らす
        for task in tasks:
            if current_id in task.get("dependencies", []):
                in_degree[task["id"]] -= 1
                if in_degree[task["id"]] == 0:
                    queue.append(task["id"])

    # 循環依存チェック
    if len(result) != len(tasks):
        # 循環依存検出時は警告を出してフォールバック
        remaining = [t for t in tasks if t["id"] not in [r["id"] for r in result]]
        print(f"[WARNING] 循環依存を検出: {[t['id'] for t in remaining]}", file=sys.stderr)
        print("[WARNING] 循環グループをID順で強制配置します", file=sys.stderr)
        # 循環グループを優先度→ID順でソートして追加
        remaining.sort(key=lambda t: (priority_order(t["priority"]), t["id"]))
        result.extend(remaining)

    return result


def assign_execution_order(tasks: List[Dict]) -> List[Dict]:
    """
    トポロジカルソート後、実行順序を付与

    Args:
        tasks: タスクリスト

    Returns:
        execution_order が付与されたタスクリスト
    """
    sorted_tasks = topological_sort(tasks)

    for i, task in enumerate(sorted_tasks, start=1):
        task["execution_order"] = i

    return sorted_tasks


def print_fallback_instructions(task: str, context: str, horizontal: bool, vertical: bool, goal: str):
    """SDKがない場合のフォールバック指示を表示"""
    print("=" * 60)
    print("[DECOMPOSE INSTRUCTIONS]")
    print("=" * 60)
    print()
    print(f"Task to decompose: {task[:200]}{'...' if len(task) > 200 else ''}")
    print()
    print("Since claude-agent-sdk is not installed, please decompose manually:")
    print()

    if horizontal:
        print("【Horizontal Expansion】")
        print("  Ask: What related tasks are needed alongside this?")
        print("  Consider: Dependencies, parallel work, prerequisites")
        print()

    if vertical:
        print("【Vertical Expansion】")
        print("  Ask: What subtasks make up this larger task?")
        print("  Consider: Steps, phases, deliverables")
        print()

    print("【Next Steps】")
    print("  1. Break this task into smaller, actionable items")
    print("  2. Add each subtask to status/queue/p0.md, p1.md, or p2.md")
    print("  3. Use /continue to start working on queued tasks")
    print("=" * 60)


async def main_async(args):
    """メイン処理（非同期）"""
    task = args.task
    context = args.context or ""
    goal = args.goal or "ミッション目標の達成"

    # 展開タイプの決定
    do_horizontal = args.horizontal or (not args.horizontal and not args.vertical)
    do_vertical = args.vertical or (not args.horizontal and not args.vertical)

    print(f"[task_decomp] タスク: {task}")
    print(f"[task_decomp] 水平展開: {'✓' if do_horizontal else '-'}")
    print(f"[task_decomp] 垂直展開: {'✓' if do_vertical else '-'}")
    print()

    # SDK確認
    if not _SDK_AVAILABLE:
        print_fallback_instructions(task, context, do_horizontal, do_vertical, goal)
        # Return 0 because fallback instructions were successfully printed
        # This allows inject_context.py to report success
        return 0

    all_tasks = []

    # 水平展開
    if do_horizontal:
        print("[task_decomp] 水平展開を実行中...")
        prompt = build_horizontal_prompt(task, context, args.depth)
        output = await run_agent("horizontal-expander", prompt)

        if output:
            result = parse_json_from_output(output)
            if result:
                save_path = save_expansion_result(result, "horizontal")
                print(f"[task_decomp] 水平展開結果を保存: {save_path}")
                all_tasks.extend(extract_tasks_from_horizontal(result))
            else:
                print("[task_decomp] 水平展開結果のパースに失敗")
                print(output[:500])
        else:
            print("[task_decomp] 水平展開の実行に失敗")

    # 垂直展開
    if do_vertical:
        print("[task_decomp] 垂直展開を実行中...")
        prompt = build_vertical_prompt(task, context, goal)
        output = await run_agent("vertical-expander", prompt)

        if output:
            result = parse_json_from_output(output)
            if result:
                save_path = save_expansion_result(result, "vertical")
                print(f"[task_decomp] 垂直展開結果を保存: {save_path}")
                all_tasks.extend(extract_tasks_from_vertical(result))
            else:
                print("[task_decomp] 垂直展開結果のパースに失敗")
                print(output[:500])
        else:
            print("[task_decomp] 垂直展開の実行に失敗")

    # 実行順序の自動決定
    if all_tasks:
        print()
        print("[task_decomp] 実行順序を自動決定中...")
        all_tasks = assign_execution_order(all_tasks)
        print(f"[task_decomp] {len(all_tasks)}件のタスクに実行順序を付与しました")

        # 実行順序を表示
        print()
        print("【実行順序】")
        for task in all_tasks:
            deps_str = f" (依存: {', '.join(task.get('dependencies', []))})" if task.get('dependencies') else ""
            print(f"  {task['execution_order']}. [{task['priority']}] {task['task'][:50]}...{deps_str}")

    # キュー登録
    if args.register and all_tasks:
        print()
        print(f"[task_decomp] {len(all_tasks)}件のタスクをキューに登録中...")
        registered = register_to_queue(all_tasks, total_tasks=len(all_tasks))
        print(f"[task_decomp] {registered}件を登録しました")

    # サマリー表示
    print()
    print("=" * 40)
    print("【分解結果サマリー】")
    print(f"  発見タスク数: {len(all_tasks)}件")

    p0_count = len([t for t in all_tasks if t.get("priority") == "P0"])
    p1_count = len([t for t in all_tasks if t.get("priority") == "P1"])
    p2_count = len([t for t in all_tasks if t.get("priority") == "P2"])

    print(f"  P0（緊急）: {p0_count}件")
    print(f"  P1（高優先度）: {p1_count}件")
    print(f"  P2（通常）: {p2_count}件")
    print("=" * 40)

    return 0


def main():
    """メイン処理"""
    parser = argparse.ArgumentParser(
        description="タスク分解スクリプト - 水平・垂直展開の実行",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
例:
  # 水平・垂直両方（推奨）
  python3 scripts/task_decomp.py "新機能を実装する" --context "ユーザー認証機能" --register

  # 水平展開のみ
  python3 scripts/task_decomp.py "記事を公開する" --horizontal

  # 垂直展開のみ
  python3 scripts/task_decomp.py "記事を公開する" --vertical --goal "目標達成"
"""
    )

    parser.add_argument("task", help="分解対象のタスク")
    parser.add_argument("--context", "-c", help="タスクのコンテキスト")
    parser.add_argument("--horizontal", "-H", action="store_true", help="水平展開のみ実行")
    parser.add_argument("--vertical", "-V", action="store_true", help="垂直展開のみ実行")
    parser.add_argument("--goal", "-g", help="上位目標（垂直展開時）")
    parser.add_argument("--depth", "-d", choices=["shallow", "standard", "deep"], default="standard",
                        help="展開の深さ（デフォルト: standard）")
    parser.add_argument("--register", "-r", action="store_true", help="結果をqueue.mdに登録")

    args = parser.parse_args()

    # 非同期実行
    import asyncio
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
