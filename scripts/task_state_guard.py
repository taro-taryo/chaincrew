#!/usr/bin/env python3
"""
task_state_guard.py - タスク状態遷移ゲートキーパー

全てのタスク操作を監視し、不正な遷移をブロックする。

設計: Software Architect
Version: 1.0.0

機能:
1. P0未完了時にP1以降のタスク開始をブロック
2. 中断タスクがある場合に新規タスク開始をブロック
3. 完了報告時に機械的検証を強制
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Tuple
import json
import sys
import re

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

BASE_PATH = get_project_root()


class StateTransitionError(Exception):
    """不正な状態遷移"""
    pass


class PriorityViolationError(Exception):
    """優先度違反"""
    pass


class VerificationRequiredError(Exception):
    """検証未実施"""
    pass


@dataclass
class VerificationResult:
    """検証結果"""
    task_id: str
    success_marker: bool = False
    output_exists: bool = False
    output_files: List[str] = field(default_factory=list)
    empty_files: List[str] = field(default_factory=list)
    has_empty_files: bool = False
    verified: bool = False


class TaskStateGuard:
    """タスク状態遷移を強制する門番

    全てのタスク操作はこのクラスを経由する。
    不正な遷移は例外を発生させてブロックする。
    """

    ALLOWED_TRANSITIONS = {
        "pending": ["in_progress"],
        "in_progress": ["suspended", "verified"],
        "suspended": ["in_progress"],
        "verified": ["completed"],
        "completed": [],
    }

    def __init__(self, base_path: Optional[Path] = None):
        self.base_path = base_path or BASE_PATH
        self.stack_file = self.base_path / "data" / "tasks" / "task_stack.json"
        self.queue_md = self.base_path / "status" / "queue.md"
        self.log_file = self.base_path / "logs" / "state_guard.log"

    def can_transition(self, from_state: str, to_state: str) -> Tuple[bool, str]:
        """状態遷移が許可されているか"""
        allowed = self.ALLOWED_TRANSITIONS.get(from_state, [])
        if to_state in allowed:
            return True, ""
        return False, f"'{from_state}' から '{to_state}' への遷移は許可されていません"

    def can_start_new_task(self, task_priority: str) -> Tuple[bool, str]:
        """新規タスク開始可否を判定

        Returns:
            (allowed, reason): 開始可能か、不可の場合は理由
        """
        # 条件1: P0未完了チェック
        if task_priority != "P0":
            incomplete_p0 = self.get_incomplete_p0_tasks()
            if incomplete_p0:
                return False, f"P0タスク未完了: {incomplete_p0[0]}"

        # 条件2: 中断タスクチェック
        suspended = self.get_suspended_tasks()
        if suspended:
            return False, f"中断タスクあり: {suspended[0]['task_id']} - {suspended[0]['task'][:30]}"

        return True, ""

    def enforce_start(self, task_priority: str) -> None:
        """タスク開始を強制チェック（違反時は例外）

        Raises:
            PriorityViolationError: P0未完了または中断タスクがある場合
        """
        allowed, reason = self.can_start_new_task(task_priority)
        if not allowed:
            self._log(f"開始ブロック: {reason}")
            raise PriorityViolationError(reason)

    def enforce_transition(self, task_id: str, from_state: str, to_state: str) -> None:
        """状態遷移を強制チェック（違反時は例外）

        Raises:
            StateTransitionError: 許可されていない遷移の場合
        """
        allowed, reason = self.can_transition(from_state, to_state)
        if not allowed:
            self._log(f"遷移ブロック [{task_id}]: {reason}")
            raise StateTransitionError(reason)

    def get_incomplete_p0_tasks(self) -> List[str]:
        """未完了P0タスクを取得"""
        if not self.queue_md.exists():
            return []

        content = self.queue_md.read_text()
        incomplete = []

        # P0セクションを解析
        in_p0 = False
        for line in content.split("\n"):
            # P0セクションの開始を検出（P0-CriticalまたはP0:）
            if "## P0" in line:
                in_p0 = True
                continue
            # P1以降のセクションで終了
            if re.match(r"^## P[1-9]", line):
                in_p0 = False
                continue

            if in_p0 and line.strip().startswith("###"):
                # 🔴 または 未完了 が含まれている場合
                if "🔴" in line or ("未完了" in line and "✅" not in line):
                    task_name = line.replace("###", "").strip()
                    if task_name:
                        incomplete.append(task_name)
                # 完了マークがなく、断念や保留でもない場合
                elif "✅" not in line and "完了" not in line.lower() and "❌" not in line and "保留" not in line:
                    task_name = line.replace("###", "").strip()
                    if task_name:
                        incomplete.append(task_name)

        return incomplete

    def get_suspended_tasks(self) -> List[dict]:
        """中断タスクを取得"""
        if not self.stack_file.exists():
            return []

        try:
            data = json.loads(self.stack_file.read_text())
            return [e for e in data.get("stack", []) if e.get("status") == "suspended"]
        except Exception:
            return []

    def get_blocking_summary(self) -> str:
        """ブロッキング状態のサマリを取得"""
        lines = []

        incomplete_p0 = self.get_incomplete_p0_tasks()
        suspended = self.get_suspended_tasks()

        if not incomplete_p0 and not suspended:
            return ""

        lines.append("=" * 70)
        lines.append("!!! 警告: タスク開始ブロック中 !!!")
        lines.append("=" * 70)
        lines.append("")

        if incomplete_p0:
            lines.append("【P0未完了タスク】")
            for task in incomplete_p0:
                lines.append(f"  - {task}")
            lines.append("")

        if suspended:
            lines.append("【中断タスク】")
            for task in suspended:
                lines.append(f"  - [{task['task_id']}] {task['task'][:50]}")
            lines.append("")

        lines.append("【禁止事項】")
        if incomplete_p0:
            lines.append("- P1以降のタスク開始")
            lines.append("- 新規制作活動")
        if suspended:
            lines.append("- 新規タスク開始（中断タスク再開が必須）")

        lines.append("")
        lines.append("【必須行動】")
        if incomplete_p0:
            lines.append("- P0タスクを最優先で完了させる")
        if suspended:
            task = suspended[0]
            lines.append(f"- 中断タスクを再開: python3 scripts/claude_org.py --resume {task['task_id']}")

        lines.append("")
        lines.append("=" * 70)

        return "\n".join(lines)

    def _log(self, message: str) -> None:
        """ログ出力"""
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(self.log_file, "a") as f:
            f.write(f"[{timestamp}] {message}\n")


class CompletionVerifier:
    """完了検証システム

    自己申告の「完了」を排除し、機械的に検証する。
    """

    def __init__(self, base_path: Optional[Path] = None):
        self.base_path = base_path or BASE_PATH
        self.outputs_dir = self.base_path / "outputs" / "tasks"

    def verify(self, task_id: str) -> VerificationResult:
        """タスク完了を機械的に検証

        検証項目:
        1. .successマーカーの存在
        2. 出力ファイルの存在・非空

        Returns:
            VerificationResult: 検証結果
        """
        task_dir = self.outputs_dir / task_id
        result = VerificationResult(task_id=task_id)

        if not task_dir.exists():
            return result

        # 1. .successマーカー
        success_marker = task_dir / ".success"
        result.success_marker = success_marker.exists()

        # 2. 出力ファイル
        output_files = list(task_dir.glob("*.md")) + list(task_dir.glob("*.json"))
        result.output_exists = len(output_files) > 0
        result.output_files = [f.name for f in output_files]

        # 3. 空ファイルチェック
        for f in output_files:
            if f.stat().st_size == 0:
                result.empty_files.append(f.name)
        result.has_empty_files = len(result.empty_files) > 0

        # 総合判定
        result.verified = (
            result.success_marker and
            result.output_exists and
            not result.has_empty_files
        )

        return result


def main():
    """CLIエントリーポイント"""
    guard = TaskStateGuard()
    verifier = CompletionVerifier()

    if len(sys.argv) < 2:
        print("使用方法:")
        print("  python3 task_state_guard.py check-p0       # P0未完了チェック")
        print("  python3 task_state_guard.py check-suspended # 中断タスクチェック")
        print("  python3 task_state_guard.py check-all      # 全ブロッキングチェック")
        print("  python3 task_state_guard.py verify <task_id> # タスク完了検証")
        print("  python3 task_state_guard.py can-start <priority> # 開始可否チェック")
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "check-p0":
        incomplete = guard.get_incomplete_p0_tasks()
        if incomplete:
            print("❌ 未完了P0タスク:")
            for task in incomplete:
                print(f"  - {task}")
            sys.exit(1)
        else:
            print("✅ P0タスク全て完了")

    elif cmd == "check-suspended":
        suspended = guard.get_suspended_tasks()
        if suspended:
            print("❌ 中断タスク:")
            for task in suspended:
                print(f"  - [{task['task_id']}] {task['task'][:50]}")
            sys.exit(1)
        else:
            print("✅ 中断タスクなし")

    elif cmd == "check-all":
        summary = guard.get_blocking_summary()
        if summary:
            print(summary)
            sys.exit(1)
        else:
            print("✅ ブロッキングなし - タスク開始可能")

    elif cmd == "verify" and len(sys.argv) > 2:
        task_id = sys.argv[2]
        result = verifier.verify(task_id)
        print(f"タスク検証: {task_id}")
        print(f"  .success: {'✅' if result.success_marker else '❌'}")
        print(f"  出力ファイル: {'✅' if result.output_exists else '❌'} ({len(result.output_files)}件)")
        if result.output_files:
            for f in result.output_files:
                print(f"    - {f}")
        print(f"  空ファイル: {'❌ あり' if result.has_empty_files else '✅ なし'}")
        if result.empty_files:
            for f in result.empty_files:
                print(f"    - {f}")
        print(f"  総合: {'✅ 検証OK' if result.verified else '❌ 検証NG'}")
        sys.exit(0 if result.verified else 1)

    elif cmd == "can-start" and len(sys.argv) > 2:
        priority = sys.argv[2].upper()
        allowed, reason = guard.can_start_new_task(priority)
        if allowed:
            print(f"✅ {priority}タスク開始可能")
        else:
            print(f"❌ 開始不可: {reason}")
            sys.exit(1)

    else:
        print(f"不明なコマンド: {cmd}")
        sys.exit(1)


if __name__ == "__main__":
    main()
