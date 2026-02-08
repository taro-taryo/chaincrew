#!/usr/bin/env python3
"""
Task Completion Validator - タスク完了判定強制システム

タスクを「完了」としてマークする前に、以下をチェック:
1. 全フェーズが完了しているか
2. 残作業リストが空か
3. Gate要件がすべて満たされているか

BUG-005対応: 未完了タスクを完了としてマークできる問題の修正
"""

import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
STATE_DIR = BASE_PATH / "data" / "state"
QUEUE_DIR = BASE_PATH / "status" / "queue"
LOG_DIR = BASE_PATH / "logs" / "task_completion"

PENDING_FLOW_FILE = STATE_DIR / "pending_flow.json"


@dataclass
class ValidationResult:
    """検証結果"""
    passed: bool
    task_id: str
    errors: List[str]
    warnings: List[str]
    checked_at: str


class TaskCompletionValidator:
    """タスク完了判定バリデータ"""

    def __init__(self):
        self.errors: List[str] = []
        self.warnings: List[str] = []

    def validate_flow_completion(self, flow_state: Dict) -> ValidationResult:
        """
        フロー完了の検証

        Args:
            flow_state: フロー状態（pending_flow.jsonの内容）

        Returns:
            ValidationResult
        """
        self.errors = []
        self.warnings = []
        task_id = flow_state.get('task_id', 'unknown')

        # 1. フローステータスチェック
        if flow_state.get('status') != 'completed':
            self.errors.append(f"フローステータスが 'completed' ではありません: {flow_state.get('status')}")

        # 2. 全フェーズ完了チェック
        phases = flow_state.get('phases', {})
        for phase_name, phase_data in phases.items():
            status = phase_data.get('status', 'unknown')
            if status not in ['completed', 'rolled_back']:
                self.errors.append(f"フェーズ '{phase_name}' が未完了: {status}")

        # 3. 現在フェーズが最終フェーズか
        current_phase = flow_state.get('current_phase')
        phase_order = flow_state.get('phase_order', [])
        if phase_order and current_phase:
            if current_phase != phase_order[-1]:
                self.warnings.append(f"現在フェーズ '{current_phase}' は最終フェーズではありません")

        # 4. エスカレーション状態チェック
        if flow_state.get('status') == 'escalated':
            self.errors.append("フローがエスカレーション状態です。人間の判断が必要です。")

        # 5. 保留中の判断チェック
        if flow_state.get('awaiting_decision'):
            self.errors.append("Flow Managerの判断待ち状態です")

        return ValidationResult(
            passed=len(self.errors) == 0,
            task_id=task_id,
            errors=self.errors.copy(),
            warnings=self.warnings.copy(),
            checked_at=datetime.now().isoformat()
        )

    def validate_queue_task(self, task_id: str, queue_content: str) -> ValidationResult:
        """
        キューファイル内のタスク完了を検証

        Args:
            task_id: タスクID
            queue_content: キューファイルの内容

        Returns:
            ValidationResult
        """
        self.errors = []
        self.warnings = []

        # タスクセクションを抽出
        task_pattern = rf"### {re.escape(task_id)}.*?(?=###|\Z)"
        match = re.search(task_pattern, queue_content, re.DOTALL)
        if not match:
            self.errors.append(f"タスク '{task_id}' がキューファイルに見つかりません")
            return ValidationResult(
                passed=False,
                task_id=task_id,
                errors=self.errors.copy(),
                warnings=self.warnings.copy(),
                checked_at=datetime.now().isoformat()
            )

        task_section = match.group(0)

        # 1. 残作業チェック（未チェックの[ ]がないか）
        unchecked_items = re.findall(r'- \[ \] (.+)', task_section)
        if unchecked_items:
            for item in unchecked_items:
                self.errors.append(f"未完了の残作業: {item}")

        # 2. 状態がDONEなのに残作業があるか
        if '✅ DONE' in task_section and unchecked_items:
            self.errors.append("状態がDONEですが、未完了の残作業があります")

        # 3. ブロッカーチェック
        blocker_match = re.search(r'\*\*ブロッカー\*\*:\s*(.+)', task_section)
        if blocker_match:
            blocker = blocker_match.group(1).strip()
            if blocker and blocker.lower() not in ['なし', 'none', '-']:
                self.warnings.append(f"ブロッカーが残っています: {blocker}")

        return ValidationResult(
            passed=len(self.errors) == 0,
            task_id=task_id,
            errors=self.errors.copy(),
            warnings=self.warnings.copy(),
            checked_at=datetime.now().isoformat()
        )

    def check_can_mark_complete(self, task_id: str) -> Tuple[bool, List[str]]:
        """
        タスクを完了としてマークできるかチェック

        Args:
            task_id: タスクID

        Returns:
            (can_complete: bool, reasons: List[str])
        """
        all_errors = []

        # 1. フロー状態をチェック
        if PENDING_FLOW_FILE.exists():
            try:
                flow_state = json.loads(PENDING_FLOW_FILE.read_text(encoding='utf-8'))
                if flow_state.get('task_id') == task_id:
                    result = self.validate_flow_completion(flow_state)
                    all_errors.extend(result.errors)
            except Exception as e:
                all_errors.append(f"フロー状態の読み込みエラー: {e}")

        # 2. キューファイルをチェック
        for queue_file in QUEUE_DIR.glob("p*.md"):
            try:
                content = queue_file.read_text(encoding='utf-8')
                if task_id in content:
                    result = self.validate_queue_task(task_id, content)
                    all_errors.extend(result.errors)
            except Exception as e:
                all_errors.append(f"キューファイル読み込みエラー: {e}")

        return len(all_errors) == 0, all_errors


def block_premature_completion(task_id: str) -> int:
    """
    タスク完了の早期マークをブロック

    Args:
        task_id: タスクID

    Returns:
        exit_code: 0=OK, 2=ブロック
    """
    validator = TaskCompletionValidator()
    can_complete, errors = validator.check_can_mark_complete(task_id)

    if not can_complete:
        print(f"[COMPLETION-BLOCKED] タスク '{task_id}' を完了としてマークできません")
        print("[COMPLETION-BLOCKED] 以下の問題を解決してください:")
        for error in errors:
            print(f"  - {error}")
        return 2  # ブロック

    return 0  # OK


def main():
    """CLI エントリーポイント"""
    import argparse

    parser = argparse.ArgumentParser(description="Task Completion Validator")
    parser.add_argument('--task-id', help='検証するタスクID')
    parser.add_argument('--check-flow', action='store_true', help='現在のフロー状態を検証')
    parser.add_argument('--block', action='store_true', help='完了不可の場合にexit_code=2で終了')

    args = parser.parse_args()

    validator = TaskCompletionValidator()

    if args.check_flow:
        if not PENDING_FLOW_FILE.exists():
            print("[INFO] アクティブなフローがありません")
            sys.exit(0)

        flow_state = json.loads(PENDING_FLOW_FILE.read_text(encoding='utf-8'))
        result = validator.validate_flow_completion(flow_state)

        if result.passed:
            print(f"[VALIDATION-PASSED] タスク '{result.task_id}' は完了可能です")
        else:
            print(f"[VALIDATION-FAILED] タスク '{result.task_id}' は完了できません")
            for error in result.errors:
                print(f"  [ERROR] {error}")
            for warning in result.warnings:
                print(f"  [WARN] {warning}")

            if args.block:
                sys.exit(2)

    elif args.task_id:
        can_complete, errors = validator.check_can_mark_complete(args.task_id)

        if can_complete:
            print(f"[VALIDATION-PASSED] タスク '{args.task_id}' は完了可能です")
        else:
            print(f"[VALIDATION-FAILED] タスク '{args.task_id}' は完了できません")
            for error in errors:
                print(f"  [ERROR] {error}")

            if args.block:
                sys.exit(2)

    else:
        parser.print_help()


if __name__ == '__main__':
    main()
