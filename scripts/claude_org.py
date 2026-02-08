#!/usr/bin/env python3
"""
claude_org.py v3.7 - ChainCrew 組織実行エンジン

v3.3の機能:
- 独立Claudeによる出力チェック（QAValidator）
- current.md/completed.md自動更新（StatusUpdater）
- 完了条件のPythonロジックチェック（CompletionChecker）
- QA NG時のリトライ・改善ロジック（RetryHandler）
- 動的データフロー（FlowRouter）
- 中間出力のファイル化（OutputFileManager）
- PMO Taskエージェントとの連携（PMOTaskIntegrator）

使い方:
  python3 claude_org.py "タスク内容" --flow content
  python3 claude_org.py "タスク内容" --flow auto
  python3 claude_org.py --list-flows
"""

import asyncio
import argparse
import json
import sys
import uuid
from datetime import datetime
from pathlib import Path

# ChainCrew v3.7パッケージをインポート
from chaincrew import (
    TaskOrchestrator,
    FLOWS,
    BASE_PATH,
)
from task_stack_manager import TaskStackManager
from task_state_guard import TaskStateGuard, PriorityViolationError

__version__ = "3.11.0"


def build_reminder() -> str:
    """リマインダーを構築（忘却防止）"""
    claude_md_path = BASE_PATH / "CLAUDE.md"
    violations = ""

    if claude_md_path.exists():
        content = claude_md_path.read_text()
        if "## 過去の違反履歴" in content:
            start = content.find("## 過去の違反履歴")
            remaining = content[start + 20:]
            end_markers = ["\n## ", "\n---"]
            end_pos = len(remaining)
            for marker in end_markers:
                pos = remaining.find(marker)
                if pos != -1 and pos < end_pos:
                    end_pos = pos
            violations = remaining[:end_pos].strip()

    return f"""
---
=== リマインダー（必読） ===

【絶対禁止パターン】
1. コピペ形式違反
   - ❌ 単一Markdownファイルで作成
   - ❌ タグを縦並びで書く
   - ✅ 正しい: ディレクトリ形式、#A #B #C形式

2. 確認なしに嘘を書く
   - ❌ 機能の存在を確認せずに主張
   - ✅ 正しい: 先に確認してから書く

3. オーナー軽視
   - ❌ オーナーの質問を無視
   - ✅ 正しい: 質問に答える

4. リスク評価なし
   - ❌ 外部サービスへの自動ログイン（絶対禁止）
   - ✅ 正しい: リスクを考えてから実行

5. Markdownテーブル使用禁止
   - ❌ |で囲んだテーブル
   - ✅ 正しい: 箇条書きに変換

【必須ルール】
- 秘書として機能する。自分で制作作業しない
- タスクはclaude_org.pyに任せろ
- 費用発生時は根拠・リスクを提示して承認を待て
- 記録を残せ（current.md, completed.md）

{violations}
"""


def format_output(result, task: str, flow_name: str) -> str:
    """結果を秘書向けにフォーマット"""
    status = "完了" if result.success else "失敗"
    reminder = build_reminder()

    output = f"""
=== ChainCrew v{__version__} 実行結果 ===
タスク: {task}
フロー: {flow_name}
ステータス: {status}
タスクID: {result.task_id}
リトライ回数: {result.retry_count}
所要時間: {result.duration_seconds:.1f}秒

=== 成果物 ===
{result.output[:2000]}{"..." if len(result.output) > 2000 else ""}

{reminder}
"""
    return output


def log_result(result, task: str, flow_name: str) -> Path:
    """結果をログに記録"""
    logs_path = BASE_PATH / "logs" / "automation"
    today = datetime.now().strftime("%Y-%m-%d")
    log_dir = logs_path / today
    log_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%H%M%S")
    log_file = log_dir / f"{flow_name}_{timestamp}.json"

    log_data = {
        "version": __version__,
        "timestamp": datetime.now().isoformat(),
        "flow": flow_name,
        "task": task,
        "task_id": result.task_id,
        "success": result.success,
        "retry_count": result.retry_count,
        "duration_seconds": result.duration_seconds,
        "error": result.error,
        "needs_decomposition": result.needs_decomposition,
    }

    log_file.write_text(json.dumps(log_data, ensure_ascii=False, indent=2))
    return log_file


async def main():
    parser = argparse.ArgumentParser(
        description=f"ChainCrew v{__version__} - 組織実行エンジン"
    )
    parser.add_argument("task", nargs="?", help="実行するタスク")
    parser.add_argument("--flow", "-f", default="auto", help="使用するフロー（autoで自動選択）")
    parser.add_argument("--list-flows", action="store_true", help="利用可能なフロー一覧")
    parser.add_argument("--verbose", "-v", action="store_true", help="詳細出力")
    parser.add_argument("--version", action="store_true", help="バージョン表示")
    parser.add_argument("--resume", help="中断タスクを再開")
    parser.add_argument("--priority", "-p", default="P2", help="タスク優先度（P0/P1/P2）")
    parser.add_argument("--force", action="store_true", help="P0チェックをバイパス（緊急時のみ）")

    args = parser.parse_args()

    if args.version:
        print(f"ChainCrew v{__version__}")
        return

    if args.list_flows:
        print(f"=== ChainCrew v{__version__} 利用可能なフロー ===")
        for name, config in FLOWS.items():
            print(f"  {name}: {config['description']}")
            print(f"    エージェント: {' → '.join(config['agents'])}")
            print(f"    max_turns: {config.get('max_turns', 20)}, max_retries: {config.get('max_retries', 2)}")
        return

    # TaskStackManager初期化
    task_stack = TaskStackManager()

    # --resume オプションの処理
    if args.resume:
        entry = task_stack.resume(args.resume)
        if not entry:
            print(f"エラー: タスク {args.resume} が見つかりません")
            sys.exit(1)
        print(f"タスク再開: {entry.task}")
        # 再開タスクの情報でargs上書き
        args.task = entry.task
        args.flow = entry.flow_name

    if not args.task:
        parser.print_help()
        sys.exit(1)

    if args.verbose:
        print(f"[ChainCrew v{__version__}] タスク開始: {args.task[:50]}...")
        print(f"[フロー] {args.flow}")

    # P0ブロッキングチェック（--force でバイパス可能）
    if not args.force and not args.resume:
        guard = TaskStateGuard()
        allowed, reason = guard.can_start_new_task(args.priority.upper())
        if not allowed:
            print("=" * 60)
            print("❌ タスク開始がブロックされました")
            print("=" * 60)
            print(f"理由: {reason}")
            print("")
            print("【対応方法】")
            print("1. P0タスクを先に完了させる")
            print("2. 中断タスクを再開する: --resume <task_id>")
            print("3. 緊急時のみ: --force でバイパス")
            print("=" * 60)
            sys.exit(1)

    # タスク開始前にスタック管理（resumeでない場合のみ）
    if not args.resume:
        if task_stack.has_active_task():
            active = task_stack.get_active_task()
            print(f"警告: 既存タスクを中断します: {active.task[:50]}")
            # 新規タスク用のtask_idを生成（UUIDの先頭8文字）
            new_task_id = str(uuid.uuid4())[:8]
            task_stack.push(
                task_id=new_task_id,
                task=args.task,
                flow_name=args.flow,
                interrupt=True,
                reason=f"新規タスク: {args.task[:30]}"
            )
        else:
            new_task_id = str(uuid.uuid4())[:8]
            task_stack.push(
                task_id=new_task_id,
                task=args.task,
                flow_name=args.flow
            )

    # TaskOrchestrator で実行
    orchestrator = TaskOrchestrator(BASE_PATH)
    result = await orchestrator.execute(
        task=args.task,
        flow_name=args.flow
    )

    # ログ記録
    log_file = log_result(result, args.task, args.flow)

    # 成功時にスタックからpop＋中断タスク確認
    if result.success:
        completed, suspended = task_stack.pop_and_check_resume()
        if suspended:
            print("\n" + "=" * 60)
            print("⏸️ 中断タスクを検出 - 再開必須")
            print("=" * 60)
            print(f"タスク: {suspended.task[:60]}")
            print(f"中断理由: {suspended.interrupted_reason}")
            print(f"中断日時: {suspended.interrupted_at}")
            print(f"\n【再開コマンド】")
            print(f"python3 scripts/claude_org.py --resume {suspended.task_id}")
            print("=" * 60 + "\n")

    # 出力（秘書が読む）
    print(format_output(result, args.task, args.flow))

    if args.verbose:
        print(f"\n[ログ保存先: {log_file}]")
        print(f"[中間出力: /outputs/tasks/{result.task_id}/]")

    sys.exit(0 if result.success else 1)


if __name__ == "__main__":
    asyncio.run(main())
