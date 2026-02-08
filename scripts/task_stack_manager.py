"""
task_stack_manager.py - LIFOタスクスタック管理

タスクの割り込み対応とLIFOスタック管理を行うシステム。
JSONが真のソース、current.md/queue.mdは参照用ビュー。

機能:
- push/pop/peek による基本スタック操作
- interrupt による割り込み対応
- resume による中断タスク再開
- get_pending_summary によるコンテキスト注入用サマリ生成
- validate/cleanup による整合性チェック・クリーンアップ
- 再分解判定（v1.1.0追加 - タスクID: 2.30）

Version: 1.2.0
Created: 2026-01-15
Updated: 2026-01-29
"""

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Dict, Any, List
import json
import re
import sys
import uuid

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

# パス定義
BASE_PATH = get_project_root()
STACK_FILE = BASE_PATH / "data" / "tasks" / "task_stack.json"
CONFIG_FILE = BASE_PATH / "config" / "task_stack_config.json"
STATUS_PATH = BASE_PATH / "status"
CURRENT_MD = STATUS_PATH / "current.md"

# スキーマバージョン
SCHEMA_VERSION = "1.0"


@dataclass
class StackEntry:
    """スタックエントリ

    Attributes:
        task_id: タスクID（8文字UUID）
        task: タスク内容（最大100文字）
        flow_name: フロー名（quick/content/feasibility等）
        started_at: 開始日時（ISO形式）
        interrupted_at: 中断日時（ISO形式、オプション）
        interrupted_reason: 中断理由（オプション）
        context_snapshot: 状態スナップショット（オプション）
        status: active/suspended/completed
    """
    task_id: str
    task: str
    flow_name: str
    started_at: str
    interrupted_at: Optional[str] = None
    interrupted_reason: Optional[str] = None
    context_snapshot: Optional[Dict[str, Any]] = None
    status: str = "active"

    def to_dict(self) -> Dict[str, Any]:
        """辞書形式に変換"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StackEntry":
        """辞書から生成"""
        return cls(
            task_id=data.get("task_id", ""),
            task=data.get("task", ""),
            flow_name=data.get("flow_name", ""),
            started_at=data.get("started_at", ""),
            interrupted_at=data.get("interrupted_at"),
            interrupted_reason=data.get("interrupted_reason"),
            context_snapshot=data.get("context_snapshot"),
            status=data.get("status", "active")
        )

    def get_summary(self) -> str:
        """1行サマリを取得"""
        status_mark = {
            "active": "🟡",
            "suspended": "⏸️",
            "completed": "✅"
        }.get(self.status, "❓")
        return f"{status_mark} [{self.task_id}] {self.task[:50]}"


@dataclass
class ValidationResult:
    """検証結果

    Attributes:
        valid: 検証成功かどうか
        issues: 検出された問題のリスト
        stale_task_ids: 古いタスクのIDリスト
        duplicate_task_ids: 重複タスクのIDリスト
    """
    valid: bool
    issues: List[str]
    stale_task_ids: List[str]
    duplicate_task_ids: List[str]


class TaskStackManager:
    """LIFOタスクスタック管理

    責務:
    - タスクのpush/pop/peek
    - 割り込み時の自動中断
    - 状態スナップショットの保存/復元
    - セッション開始時のサマリ生成
    """

    def __init__(self, base_path: Optional[Path] = None):
        """初期化

        Args:
            base_path: ベースパス（テスト用にオーバーライド可能）
        """
        self.base_path = base_path or BASE_PATH
        self.stack_file = self.base_path / "data" / "tasks" / "task_stack.json"
        self.config_file = self.base_path / "config" / "task_stack_config.json"
        self._ensure_files()
        self.config = self._load_config()

    # ========================================
    # 基本操作
    # ========================================

    def push(self, task_id: str, task: str, flow_name: str,
             interrupt: bool = False, reason: str = None) -> StackEntry:
        """タスクをスタックに追加

        Args:
            task_id: タスクID
            task: タスク内容
            flow_name: フロー名
            interrupt: 既存タスクを中断するか
            reason: 中断理由（interrupt=True時）

        Returns:
            作成されたStackEntry
        """
        entries = self._load_stack()

        # 割り込みの場合、現在のactiveタスクを中断
        if interrupt:
            for entry in entries:
                if entry.status == "active":
                    entry.status = "suspended"
                    entry.interrupted_at = datetime.now().isoformat()
                    entry.interrupted_reason = reason or "新規タスク割り込み"
                    self._log(f"タスク中断: {entry.task_id}")

        # スタック深さチェック
        max_depth = self.config.get("max_stack_depth", 10)
        if len([e for e in entries if e.status != "completed"]) >= max_depth:
            self._log(f"警告: スタック深さが上限({max_depth})に達しています")

        # 新規エントリを作成
        new_entry = StackEntry(
            task_id=task_id,
            task=task[:100],  # 100文字に切り詰め
            flow_name=flow_name,
            started_at=datetime.now().isoformat(),
            status="active"
        )

        entries.append(new_entry)
        self._save_stack(entries)
        self._log(f"タスク追加: {task_id}")
        return new_entry

    def pop(self) -> Optional[StackEntry]:
        """最新タスクを完了として取り出し

        Returns:
            完了したStackEntry（スタックが空ならNone）
        """
        entries = self._load_stack()

        # activeなタスクを探す（最新から）
        for i in range(len(entries) - 1, -1, -1):
            if entries[i].status == "active":
                entries[i].status = "completed"
                self._save_stack(entries)
                self._log(f"タスク完了: {entries[i].task_id}")
                # current.mdから該当エントリを削除（同期）
                self._remove_from_current_md(entries[i].task_id)
                return entries[i]

        return None

    def _remove_from_current_md(self, task_id: str) -> None:
        """current.mdから指定タスクIDのエントリを削除

        task_stack.jsonとcurrent.mdの同期を維持するため、
        タスク完了時にcurrent.mdから該当エントリを削除する。
        """
        if not CURRENT_MD.exists():
            return

        content = CURRENT_MD.read_text()

        # task_idを含むセクションを検出して削除
        # パターン: "## 🟡 実行中:" から次の "## " または "---" まで
        pattern = rf"## 🟡 実行中:.*?{task_id}.*?(?=## |---|\Z)"
        new_content = re.sub(pattern, "", content, flags=re.DOTALL)

        # 連続する空行を1つにまとめる
        new_content = re.sub(r'\n{3,}', '\n\n', new_content)

        if new_content != content:
            CURRENT_MD.write_text(new_content)
            self._log(f"current.mdから削除: {task_id}")

    def peek(self) -> Optional[StackEntry]:
        """最新タスクを確認（取り出さない）

        Returns:
            最新のStackEntry（スタックが空ならNone）
        """
        entries = self._load_stack()

        # activeなタスクを探す（最新から）
        for i in range(len(entries) - 1, -1, -1):
            if entries[i].status == "active":
                return entries[i]

        return None

    def get_full_stack(self) -> List[StackEntry]:
        """スタック全体を取得

        Returns:
            全エントリのリスト
        """
        return self._load_stack()

    def save(self) -> None:
        """明示的な保存（通常は自動保存）"""
        # 現在のスタックを再保存
        entries = self._load_stack()
        self._save_stack(entries)

    def load(self) -> List[StackEntry]:
        """明示的な読み込み"""
        return self._load_stack()

    # ========================================
    # 割り込み操作
    # ========================================

    def interrupt(self, new_task_id: str, new_task: str, new_flow_name: str,
                  reason: str = None) -> StackEntry:
        """現在タスクをinterruptedに変更し、新タスクをpush

        Args:
            new_task_id: 新タスクID
            new_task: 新タスク内容
            new_flow_name: 新フロー名
            reason: 中断理由

        Returns:
            新しいStackEntry
        """
        return self.push(
            task_id=new_task_id,
            task=new_task,
            flow_name=new_flow_name,
            interrupt=True,
            reason=reason
        )

    def suspend_current(self, reason: str,
                        snapshot: Dict[str, Any] = None) -> bool:
        """現在のタスクを中断状態に

        Args:
            reason: 中断理由
            snapshot: 状態スナップショット

        Returns:
            成功したらTrue
        """
        entries = self._load_stack()

        for entry in entries:
            if entry.status == "active":
                entry.status = "suspended"
                entry.interrupted_at = datetime.now().isoformat()
                entry.interrupted_reason = reason
                if snapshot:
                    entry.context_snapshot = self._truncate_context_snapshot(snapshot)
                self._save_stack(entries)
                self._log(f"タスク中断: {entry.task_id} - {reason}")
                return True

        return False

    def resume(self, task_id: str = None) -> Optional[StackEntry]:
        """中断タスクを再開

        Args:
            task_id: 再開するタスクID（省略時は最新のsuspended）

        Returns:
            再開したStackEntry（見つからなければNone）
        """
        entries = self._load_stack()

        # 指定IDまたは最新のsuspendedを探す
        target_entry = None
        target_index = -1

        for i in range(len(entries) - 1, -1, -1):
            if entries[i].status == "suspended":
                if task_id is None or entries[i].task_id == task_id:
                    target_entry = entries[i]
                    target_index = i
                    break

        if target_entry is None:
            return None

        # activeに戻す
        entries[target_index].status = "active"
        entries[target_index].interrupted_at = None
        entries[target_index].interrupted_reason = None
        # context_snapshotは保持（再開時に利用）

        self._save_stack(entries)
        self._log(f"タスク再開: {target_entry.task_id}")
        return entries[target_index]

    def push_batch(self, entries_data: List[Dict[str, Any]],
                   status: str = "pending") -> List[StackEntry]:
        """複数タスクを一括登録（タスク分解結果用）

        Args:
            entries_data: タスクデータのリスト
                各要素は以下のキーを持つ:
                - task_id: タスクID
                - task: タスク内容
                - flow_name: フロー名
                - priority: 優先度（P0/P1/P2）オプション
                - dependencies: 依存タスクIDリスト（オプション）
                - source: ソース（horizontal/vertical/initial）オプション
                - parent_task_id: 親タスクID（オプション）
            status: 登録時のステータス（デフォルト: pending）

        Returns:
            作成されたStackEntryのリスト
        """
        entries = self._load_stack()
        created = []
        now = datetime.now().isoformat()

        # 優先度順にソート（P0 → P1 → P2）
        sorted_data = sorted(
            entries_data,
            key=lambda x: x.get("priority", "P1")
        )

        for data in sorted_data:
            task_id = data.get("task_id", str(uuid.uuid4())[:8])
            task = data.get("task", "")[:100]
            flow_name = data.get("flow_name", "auto")

            # コンテキストスナップショット
            context_snapshot = {
                "source": data.get("source", "decomposition"),
                "priority": data.get("priority", "P1"),
                "parent_task_id": data.get("parent_task_id"),
                "dependencies": data.get("dependencies", []),
                "registered_at": now,
                "registered_by": "push_batch"
            }

            new_entry = StackEntry(
                task_id=task_id,
                task=task,
                flow_name=flow_name,
                started_at=now,
                status=status,
                context_snapshot=context_snapshot
            )

            entries.append(new_entry)
            created.append(new_entry)

        self._save_stack(entries)
        self._log(f"バッチ登録完了: {len(created)}件")
        return created

    def get_pending_tasks(self, check_dependencies: bool = True) -> List[StackEntry]:
        """pending状態のタスクを取得（優先度順、依存関係チェック付き）

        Args:
            check_dependencies: 依存関係をチェックするか（デフォルトTrue）
                Trueの場合、依存関係が満たされたタスクのみ返す
                Falseの場合、全てのpendingタスクを返す（後方互換性のため）

        Returns:
            pendingタスクのリスト（優先度順）
        """
        entries = self._load_stack()
        pending = [e for e in entries if e.status == "pending"]

        # 依存関係チェック
        if check_dependencies:
            # task_idからステータスを引くためのマップを構築
            task_status_map = self._build_task_status_map(entries)
            pending = [e for e in pending if self._check_dependencies_satisfied(e, task_status_map)]

        # context_snapshotのpriorityでソート
        def get_priority(entry: StackEntry) -> str:
            if entry.context_snapshot and "priority" in entry.context_snapshot:
                return entry.context_snapshot["priority"]
            return "P1"

        return sorted(pending, key=lambda e: get_priority(e))

    def activate_next_pending(self, check_redecompose: bool = True,
                               check_dependencies: bool = True) -> Optional[StackEntry]:
        """次のpendingタスクをactiveに変更

        v1.1.0: 再分解判定を追加（タスクID: 2.30）
        - 登録から一定時間経過している場合
        - 状況変化フラグがある場合
        再分解が推奨される場合はcontext_snapshotにフラグを設定

        v1.2.0: 依存関係チェックを追加
        - context_snapshot.dependenciesに含まれるtask_idが全てcompletedでなければスキップ

        Args:
            check_redecompose: 再分解チェックを行うか（デフォルトTrue）
            check_dependencies: 依存関係チェックを行うか（デフォルトTrue）

        Returns:
            アクティブ化したタスク（なければNone）
            依存関係待ちの場合もNoneを返す
        """
        # 現在activeがなければ次のpendingをactivate
        if self.has_active_task():
            return None

        entries = self._load_stack()
        pending = self.get_pending_tasks(check_dependencies=check_dependencies)

        if not pending:
            # 依存関係待ちタスクがあるかログ出力
            all_pending = self.get_pending_tasks(check_dependencies=False)
            if all_pending and check_dependencies:
                task_status_map = self._build_task_status_map(entries)
                for entry in all_pending:
                    waiting_deps = self._get_waiting_dependencies(entry, task_status_map)
                    if waiting_deps:
                        self._log(f"依存待ち: {entry.task_id} -> 待機中: {waiting_deps}")
            return None

        # 最優先のpendingをactivate
        target = pending[0]
        for entry in entries:
            if entry.task_id == target.task_id:
                # v1.1.0: 再分解判定
                if check_redecompose:
                    redecompose_result = self.should_redecompose(entry)
                    if redecompose_result["should_redecompose"]:
                        # 再分解フラグを設定
                        if entry.context_snapshot is None:
                            entry.context_snapshot = {}
                        entry.context_snapshot["redecompose_recommended"] = True
                        entry.context_snapshot["redecompose_reason"] = redecompose_result["reason"]
                        self._log(f"再分解推奨: {entry.task_id} - {redecompose_result['reason']}")

                entry.status = "active"
                self._save_stack(entries)
                self._log(f"タスクアクティブ化: {entry.task_id}")
                return entry

        return None

    def should_redecompose(self, entry: StackEntry) -> Dict[str, Any]:
        """タスクの再分解が必要かを判定

        v1.1.0追加（タスクID: 2.30）

        判定基準:
        1. 登録から一定時間経過（デフォルト24時間）
        2. 関連する完了タスクがある（状況変化）
        3. 明示的な再分解フラグ

        Args:
            entry: 判定対象のタスクエントリ

        Returns:
            {"should_redecompose": bool, "reason": str, "score": int}
        """
        reasons = []
        score = 0

        # 1. 時間経過チェック
        redecompose_hours = self.config.get("redecompose_threshold_hours", 24)
        if entry.context_snapshot and "registered_at" in entry.context_snapshot:
            try:
                registered = datetime.fromisoformat(entry.context_snapshot["registered_at"])
                hours_elapsed = (datetime.now() - registered).total_seconds() / 3600
                if hours_elapsed > redecompose_hours:
                    reasons.append(f"登録から{hours_elapsed:.0f}時間経過")
                    score += 2
            except (ValueError, TypeError):
                pass

        # 2. 親タスク完了チェック（状況変化の可能性）
        if entry.context_snapshot and "parent_task_id" in entry.context_snapshot:
            parent_id = entry.context_snapshot["parent_task_id"]
            entries = self._load_stack()

            # 兄弟タスクの完了状況を確認
            sibling_completed = 0
            sibling_total = 0
            for e in entries:
                if (e.context_snapshot and
                    e.context_snapshot.get("parent_task_id") == parent_id and
                    e.task_id != entry.task_id):
                    sibling_total += 1
                    if e.status == "completed":
                        sibling_completed += 1

            if sibling_completed > 0:
                reasons.append(f"兄弟タスク{sibling_completed}件完了（状況変化の可能性）")
                score += 1

        # 3. 明示的な再分解フラグ
        if entry.context_snapshot and entry.context_snapshot.get("force_redecompose"):
            reasons.append("明示的な再分解指示あり")
            score += 3

        # 4. 粒度スコアが高い場合（元タスクが複雑だった）
        if entry.context_snapshot and entry.context_snapshot.get("original_granularity_score", 0) >= 4:
            reasons.append("元タスクの粒度が高い")
            score += 1

        # 閾値判定（デフォルト: 2以上で再分解推奨）
        threshold = self.config.get("redecompose_score_threshold", 2)

        return {
            "should_redecompose": score >= threshold,
            "reason": "; ".join(reasons) if reasons else "再分解不要",
            "score": score
        }

    def has_active_task(self) -> bool:
        """アクティブなタスクがあるか"""
        entries = self._load_stack()
        return any(e.status == "active" for e in entries)

    def get_active_task(self) -> Optional[StackEntry]:
        """アクティブなタスクを取得"""
        return self.peek()

    # ========================================
    # サマリ生成
    # ========================================

    def get_pending_summary(self) -> str:
        """未完了タスクのサマリ（コンテキスト注入用）

        セッション開始時にContextBuilderから呼ばれる。
        中断タスクがある場合は強制再開指示を出力。

        Returns:
            サマリ文字列（未完了なしの場合は空文字）
        """
        entries = self._load_stack()
        active = [e for e in entries if e.status == "active"]
        suspended = [e for e in entries if e.status == "suspended"]

        if not active and not suspended:
            return ""

        lines = []

        # 中断タスクがある場合は最優先で強制指示
        if suspended:
            lines.append("=" * 60)
            lines.append("!!! 警告: 中断タスクあり - 再開必須 !!!")
            lines.append("=" * 60)
            lines.append("")
            lines.append("【禁止事項】")
            lines.append("- 新規タスクの開始")
            lines.append("- 中断タスクの無視")
            lines.append("- 別の作業への着手")
            lines.append("")
            lines.append("【必須行動】")
            lines.append("以下のコマンドで中断タスクを再開する:")
            lines.append("")

            for entry in reversed(suspended):
                lines.append(f"  python3 scripts/claude_org.py --resume {entry.task_id}")
                lines.append(f"    タスク: {entry.task[:60]}")
                lines.append(f"    中断理由: {entry.interrupted_reason}")
                lines.append(f"    中断日時: {entry.interrupted_at}")
                if entry.context_snapshot:
                    lines.append(f"    最終エージェント: {entry.context_snapshot.get('last_agent', 'N/A')}")
                lines.append("")

            lines.append("=" * 60)
            lines.append("")

        # アクティブタスク情報も表示
        if active:
            lines.append("【現在実行中】")
            for entry in active:
                lines.append(f"  - {entry.task[:50]}... (ID: {entry.task_id})")
            lines.append("")

        return "\n".join(lines)

    def pop_and_check_resume(self) -> tuple:
        """タスク完了後、中断タスクがあれば返す

        Returns:
            (completed_entry, suspended_entry): 完了タスクと次に再開すべきタスク
        """
        completed = self.pop()
        if not completed:
            return None, None

        # 最新のsuspendedタスクを探す
        entries = self._load_stack()
        for entry in reversed(entries):
            if entry.status == "suspended":
                return completed, entry

        return completed, None

    def has_suspended_task(self) -> bool:
        """中断タスクがあるか"""
        entries = self._load_stack()
        return any(e.status == "suspended" for e in entries)

    def get_suspended_tasks(self) -> List[StackEntry]:
        """中断タスク一覧を取得"""
        entries = self._load_stack()
        return [e for e in entries if e.status == "suspended"]

    def get_stack_status(self) -> Dict[str, Any]:
        """スタック状態の詳細を取得

        Returns:
            スタック状態の辞書
        """
        entries = self._load_stack()

        return {
            "total": len(entries),
            "active": len([e for e in entries if e.status == "active"]),
            "suspended": len([e for e in entries if e.status == "suspended"]),
            "completed": len([e for e in entries if e.status == "completed"]),
            "entries": [e.to_dict() for e in entries]
        }

    # ========================================
    # 検証・クリーンアップ
    # ========================================

    def validate(self) -> ValidationResult:
        """スタック整合性チェック

        チェック項目:
        - 古いタスク（stale_threshold_hours超過）
        - 重複タスクID
        - スキーマバージョン互換性

        Returns:
            ValidationResult
        """
        issues = []
        stale_task_ids = []
        duplicate_task_ids = []

        entries = self._load_stack()

        # 1. 古いタスクチェック
        stale_hours = self.config.get("stale_threshold_hours", 24)
        threshold = datetime.now() - timedelta(hours=stale_hours)

        for entry in entries:
            if entry.status in ["active", "suspended"]:
                try:
                    started = datetime.fromisoformat(entry.started_at)
                    if started < threshold:
                        stale_task_ids.append(entry.task_id)
                        hours_elapsed = (datetime.now() - started).total_seconds() / 3600
                        issues.append(f"古いタスク: {entry.task_id} ({hours_elapsed:.1f}時間経過)")
                except (ValueError, TypeError):
                    pass

        # 2. 重複チェック
        task_ids = [e.task_id for e in entries]
        seen = set()
        for tid in task_ids:
            if tid in seen:
                duplicate_task_ids.append(tid)
                issues.append(f"重複タスクID: {tid}")
            seen.add(tid)

        return ValidationResult(
            valid=len(issues) == 0,
            issues=issues,
            stale_task_ids=stale_task_ids,
            duplicate_task_ids=duplicate_task_ids
        )

    def cleanup_completed(self) -> int:
        """完了済みタスクをクリーンアップ

        設定のcleanup_completed_after_hours以上経過した
        completedタスクを削除

        Returns:
            削除した件数
        """
        cleanup_hours = self.config.get("auto_cleanup", {}).get("cleanup_completed_after_hours", 48)
        if not self.config.get("auto_cleanup", {}).get("enabled", True):
            return 0

        entries = self._load_stack()
        threshold = datetime.now() - timedelta(hours=cleanup_hours)

        original_count = len(entries)
        new_entries = []

        for entry in entries:
            if entry.status == "completed":
                try:
                    started = datetime.fromisoformat(entry.started_at)
                    if started >= threshold:
                        new_entries.append(entry)
                    # else: 古いcompletedは除外
                except (ValueError, TypeError):
                    new_entries.append(entry)  # パースエラーは保持
            else:
                new_entries.append(entry)

        deleted_count = original_count - len(new_entries)

        if deleted_count > 0:
            self._save_stack(new_entries)
            self._log(f"クリーンアップ完了: {deleted_count}件削除")

        return deleted_count

    def sync_current_md(self) -> int:
        """current.mdをtask_stack.jsonと同期

        task_stack.jsonに存在しないか、completedになっているタスクを
        current.mdから削除する。

        Returns:
            削除した件数
        """
        if not CURRENT_MD.exists():
            return 0

        entries = self._load_stack()
        # active/suspendedなタスクのIDを収集
        valid_task_ids = {
            e.task_id for e in entries
            if e.status in ("active", "suspended")
        }

        content = CURRENT_MD.read_text()
        original_content = content

        # current.mdから「🟡 実行中」セクションのタスクIDを抽出
        # パターン: **タスクID:** XXXXXXXX
        task_id_pattern = r'\*\*タスクID:\*\*\s*(\w+)'
        section_pattern = r'(## 🟡 実行中:.*?)(?=## |---|\Z)'

        removed_count = 0
        for match in re.finditer(section_pattern, content, re.DOTALL):
            section = match.group(1)
            task_id_match = re.search(task_id_pattern, section)
            if task_id_match:
                task_id = task_id_match.group(1)
                if task_id not in valid_task_ids:
                    # このセクションを削除
                    content = content.replace(section, "")
                    removed_count += 1
                    self._log(f"current.mdから不整合エントリ削除: {task_id}")

        if removed_count > 0:
            # 連続する空行を1つにまとめる
            content = re.sub(r'\n{3,}', '\n\n', content)
            CURRENT_MD.write_text(content)
            self._log(f"current.md同期完了: {removed_count}件削除")

        return removed_count

    # ========================================
    # 内部メソッド
    # ========================================

    def _load_stack(self) -> List[StackEntry]:
        """スタックを読み込み"""
        if not self.stack_file.exists():
            return []

        try:
            data = json.loads(self.stack_file.read_text())
            stack_data = data.get("stack", [])
            return [StackEntry.from_dict(item) for item in stack_data]
        except (json.JSONDecodeError, KeyError) as e:
            self._log(f"スタック読み込みエラー: {e}")
            return []

    def _save_stack(self, entries: List[StackEntry]) -> None:
        """スタックを保存"""
        data = {
            "schema_version": SCHEMA_VERSION,
            "updated_at": datetime.now().isoformat(),
            "stack": [e.to_dict() for e in entries],
            "completed_today": len([e for e in entries if e.status == "completed"]),
            "stats": {
                "total_interrupts": len([e for e in entries if e.interrupted_at]),
                "active_count": len([e for e in entries if e.status == "active"]),
                "suspended_count": len([e for e in entries if e.status == "suspended"])
            }
        }

        self.stack_file.write_text(json.dumps(data, ensure_ascii=False, indent=2))

    def _ensure_files(self) -> None:
        """ディレクトリ/ファイル存在確認"""
        # データディレクトリ
        self.stack_file.parent.mkdir(parents=True, exist_ok=True)

        # スタックファイル初期化
        if not self.stack_file.exists():
            initial_data = {
                "schema_version": SCHEMA_VERSION,
                "updated_at": datetime.now().isoformat(),
                "stack": [],
                "completed_today": 0,
                "stats": {
                    "total_interrupts": 0,
                    "active_count": 0,
                    "suspended_count": 0
                }
            }
            self.stack_file.write_text(json.dumps(initial_data, ensure_ascii=False, indent=2))

    def _load_config(self) -> Dict[str, Any]:
        """設定読み込み"""
        if not self.config_file.exists():
            # デフォルト設定
            return {
                "stale_threshold_hours": 24,
                "max_stack_depth": 10,
                "context_snapshot_max_chars": 2000,
                "notification": {
                    "enabled": True,
                    "stale_warning_hours": 12,
                    "use_macos_notification": True
                },
                "auto_cleanup": {
                    "enabled": True,
                    "cleanup_completed_after_hours": 48
                }
            }

        try:
            return json.loads(self.config_file.read_text())
        except (json.JSONDecodeError, KeyError) as e:
            self._log(f"設定読み込みエラー: {e}")
            return {}

    def _truncate_context_snapshot(self, snapshot: Dict) -> Dict:
        """スナップショットを上限サイズに切り詰め"""
        max_chars = self.config.get("context_snapshot_max_chars", 2000)

        # JSON文字列化してサイズチェック
        json_str = json.dumps(snapshot, ensure_ascii=False)

        if len(json_str) <= max_chars:
            return snapshot

        # サイズ超過の場合、内容を削減
        truncated = {
            "truncated": True,
            "original_keys": list(snapshot.keys())
        }

        # 重要なキーのみ保持
        priority_keys = ["last_agent", "agent_index", "last_output_file"]
        for key in priority_keys:
            if key in snapshot:
                truncated[key] = snapshot[key]

        return truncated

    def _build_task_status_map(self, entries: List[StackEntry]) -> Dict[str, str]:
        """タスクIDからステータスを引くためのマップを構築

        Args:
            entries: スタックエントリのリスト

        Returns:
            {task_id: status} のマップ
        """
        return {
            entry.task_id: entry.status
            for entry in entries if entry.task_id
        }

    def _check_dependencies_satisfied(self, entry: StackEntry,
                                       task_status_map: Dict[str, str]) -> bool:
        """タスクの依存関係が満たされているかチェック

        Args:
            entry: チェック対象のタスクエントリ
            task_status_map: {task_id: status} のマップ

        Returns:
            True: 依存関係が満たされている（実行可能）
            False: 依存関係が満たされていない（待機必要）
        """
        # context_snapshotがない、または空の場合は依存関係なしとして扱う
        if not entry.context_snapshot:
            return True

        dependencies = entry.context_snapshot.get("dependencies", [])

        # 依存関係がない場合は実行可能
        if not dependencies:
            return True

        # 全ての依存タスクがcompletedか確認
        for dep_task_id in dependencies:
            dep_status = task_status_map.get(dep_task_id)
            # 依存タスクが存在しない、またはcompleted以外の場合は待機
            if dep_status != "completed":
                return False

        return True

    def _get_waiting_dependencies(self, entry: StackEntry,
                                   task_status_map: Dict[str, str]) -> List[str]:
        """待機中の依存タスクIDリストを取得

        Args:
            entry: チェック対象のタスクエントリ
            task_status_map: {task_id: status} のマップ

        Returns:
            完了していない依存タスクIDのリスト
        """
        if not entry.context_snapshot:
            return []

        dependencies = entry.context_snapshot.get("dependencies", [])
        waiting = []

        for dep_task_id in dependencies:
            dep_status = task_status_map.get(dep_task_id)
            if dep_status != "completed":
                waiting.append(dep_task_id)

        return waiting

    def get_next_executable_task(self) -> Optional[StackEntry]:
        """依存関係を満たした次の実行可能タスクを取得

        peek()の代替として、依存関係チェック付きでタスクを取得する。
        activeタスクがあればそれを返し、なければpendingから取得する。

        Returns:
            実行可能なタスク（なければNone）
        """
        # activeタスクがあればそれを返す
        active = self.peek()
        if active:
            return active

        # pendingタスクから依存関係を満たしたものを取得
        pending = self.get_pending_tasks(check_dependencies=True)
        if pending:
            return pending[0]

        return None

    def _log(self, message: str) -> None:
        """ログ出力"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"[TaskStackManager {timestamp}] {message}")


# ========================================
# CLI エントリーポイント
# ========================================

def main():
    """
    CLIエントリーポイント

    使用方法:
        python3 task_stack_manager.py status  - スタック状態確認
        python3 task_stack_manager.py check   - 古いタスクチェック
        python3 task_stack_manager.py cleanup - 手動クリーンアップ
        python3 task_stack_manager.py list    - タスク一覧
        python3 task_stack_manager.py track "タスク内容" - 手動作業の追跡開始
        python3 task_stack_manager.py done    - 手動作業の完了
    """
    import sys

    manager = TaskStackManager()

    if len(sys.argv) < 2:
        print("使用方法:")
        print("  python3 task_stack_manager.py status  - スタック状態確認")
        print("  python3 task_stack_manager.py check   - 古いタスクチェック")
        print("  python3 task_stack_manager.py cleanup - 手動クリーンアップ")
        print("  python3 task_stack_manager.py list    - タスク一覧")
        print("  python3 task_stack_manager.py track \"タスク内容\" - 手動作業の追跡開始")
        print("  python3 task_stack_manager.py done    - 手動作業の完了")
        sys.exit(1)

    command = sys.argv[1]

    if command == "status":
        status = manager.get_stack_status()
        print("=" * 50)
        print("タスクスタック状態")
        print("=" * 50)
        print(f"  総タスク数: {status['total']}")
        print(f"  実行中: {status['active']}")
        print(f"  中断中: {status['suspended']}")
        print(f"  完了済: {status['completed']}")
        print("=" * 50)
        sys.exit(0)

    elif command == "check":
        result = manager.validate()
        if result.valid:
            print("✅ スタック整合性チェック: OK")
            sys.exit(0)
        else:
            print("⚠️ スタック整合性チェック: 問題あり")
            for issue in result.issues:
                print(f"  - {issue}")
            sys.exit(1)

    elif command == "cleanup":
        deleted = manager.cleanup_completed()
        print(f"✅ クリーンアップ完了: {deleted}件削除")
        sys.exit(0)

    elif command == "list":
        entries = manager.get_full_stack()
        if not entries:
            print("スタックは空です")
            sys.exit(0)

        print("=" * 60)
        print("タスク一覧（LIFO順）")
        print("=" * 60)
        for i, entry in enumerate(reversed(entries)):
            print(f"{i + 1}. {entry.get_summary()}")
            print(f"   フロー: {entry.flow_name}, 開始: {entry.started_at[:16]}")
            if entry.interrupted_reason:
                print(f"   中断理由: {entry.interrupted_reason}")
            print()
        sys.exit(0)

    elif command == "track":
        # 手動作業の追跡開始
        if len(sys.argv) < 3:
            print("使用方法: python3 task_stack_manager.py track \"タスク内容\" [--flow フロー名]")
            sys.exit(1)

        task = sys.argv[2]
        flow_name = "manual"  # デフォルト

        if "--flow" in sys.argv:
            flow_idx = sys.argv.index("--flow")
            if flow_idx + 1 < len(sys.argv):
                flow_name = sys.argv[flow_idx + 1]

        task_id = str(uuid.uuid4())[:8]

        # 既存タスクがあれば中断
        if manager.has_active_task():
            active = manager.get_active_task()
            print(f"⚠️ 既存タスク中断: {active.task[:30]}...")
            entry = manager.push(task_id, task, flow_name, interrupt=True, reason="手動作業開始")
        else:
            entry = manager.push(task_id, task, flow_name)

        print(f"✅ 追跡開始: {task_id}")
        print(f"   タスク: {task[:50]}")
        print(f"   フロー: {flow_name}")
        print(f"\n完了時: python3 scripts/task_stack_manager.py done")
        sys.exit(0)

    elif command == "done":
        # 手動作業の完了
        completed, suspended = manager.pop_and_check_resume()
        if completed:
            print(f"✅ タスク完了: {completed.task_id}")
            print(f"   タスク: {completed.task[:50]}")

            # 中断タスク確認
            if suspended:
                print(f"\n" + "=" * 50)
                print(f"⏸️ 中断タスクを検出")
                print(f"=" * 50)
                print(f"タスク: {suspended.task[:50]}")
                print(f"中断理由: {suspended.interrupted_reason}")
                print(f"\n【再開コマンド】")
                print(f"python3 scripts/claude_org.py --resume {suspended.task_id}")
                print(f"=" * 50)
        else:
            print("完了できるタスクがありません")
        sys.exit(0)

    else:
        print(f"不明なコマンド: {command}")
        print("使用方法:")
        print("  python3 task_stack_manager.py status  - スタック状態確認")
        print("  python3 task_stack_manager.py check   - 古いタスクチェック")
        print("  python3 task_stack_manager.py cleanup - 手動クリーンアップ")
        print("  python3 task_stack_manager.py list    - タスク一覧")
        print("  python3 task_stack_manager.py track \"タスク内容\" - 手動作業の追跡開始")
        print("  python3 task_stack_manager.py done    - 手動作業の完了")
        sys.exit(1)


if __name__ == "__main__":
    main()
