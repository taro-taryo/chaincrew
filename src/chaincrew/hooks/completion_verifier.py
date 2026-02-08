#!/usr/bin/env python3
"""
Completion Verifier - 完了検証ファサード

IMPROVE-016: ChecklistManagerとTaskCompletionValidatorを統合するファサード

機能:
- フェーズ完了検証（ChecklistManager経由）
- タスク完了検証（TaskCompletionValidator経由）
- 統一された完了検証インターフェース

設計書: /docs/designs/IMPROVE-016-completion-verifier-design.md
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .checklist_manager import (
    ChecklistManager,
    ChecklistValidationResult,
    ChecklistItem,
    UNSKIPPABLE_CATEGORIES
)
from .task_completion_validator import (
    TaskCompletionValidator,
    ValidationResult
)

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
STATE_DIR = BASE_PATH / "data" / "state"
LOG_DIR = BASE_PATH / "logs" / "completion_verifier"

PENDING_FLOW_FILE = STATE_DIR / "pending_flow.json"


class CompletionVerifier:
    """
    完了検証ファサード

    ChecklistManagerとTaskCompletionValidatorを統合し、
    統一された完了検証インターフェースを提供する。
    """

    def __init__(self, state_file: Path = PENDING_FLOW_FILE):
        """
        Args:
            state_file: フロー状態ファイルパス
        """
        self.state_file = state_file
        self.checklist_manager = ChecklistManager(state_file)
        self.task_validator = TaskCompletionValidator()

    def verify_phase_completion(
        self,
        phase_name: str,
        context: Optional[Dict] = None
    ) -> ChecklistValidationResult:
        """
        フェーズ完了を検証

        ChecklistManagerを呼び出してフェーズのチェックリストを検証し、
        構造化された結果を返す。

        Args:
            phase_name: フェーズ名
            context: 検証コンテキスト（出力データなど）

        Returns:
            ChecklistValidationResult: 構造化された検証結果
                - phase_verdict: "complete" | "blocked" | "review_required"
                - requires_decision: bool
                - blocking_items: List[ChecklistItem]
                - summary: Dict
        """
        result = self.checklist_manager.validate_checklist_structured(
            phase_name=phase_name,
            context=context
        )

        # ログ記録
        self._log_verification(
            verification_type="phase",
            target=phase_name,
            result=result.to_dict()
        )

        return result

    def verify_task_completion(
        self,
        task_id: str
    ) -> ValidationResult:
        """
        タスク完了を検証

        TaskCompletionValidatorを呼び出してタスクの完了状態を検証する。

        Args:
            task_id: タスクID

        Returns:
            ValidationResult: 検証結果
                - passed: bool
                - task_id: str
                - errors: List[str]
                - warnings: List[str]
                - checked_at: str
        """
        can_complete, errors = self.task_validator.check_can_mark_complete(task_id)

        result = ValidationResult(
            passed=can_complete,
            task_id=task_id,
            errors=errors,
            warnings=[],
            checked_at=datetime.now().isoformat()
        )

        # ログ記録
        self._log_verification(
            verification_type="task",
            target=task_id,
            result={
                "passed": result.passed,
                "task_id": result.task_id,
                "errors": result.errors,
                "warnings": result.warnings,
                "checked_at": result.checked_at
            }
        )

        return result

    def verify_full_completion(
        self,
        task_id: str,
        phases: Optional[List[str]] = None
    ) -> Tuple[bool, Dict]:
        """
        タスク全体の完了を検証

        全フェーズとタスク状態を一括で検証する。

        Args:
            task_id: タスクID
            phases: 検証対象フェーズリスト（Noneなら全フェーズ）

        Returns:
            (can_complete: bool, details: Dict)
        """
        details = {
            "task_id": task_id,
            "verified_at": datetime.now().isoformat(),
            "phase_results": {},
            "task_result": None,
            "overall_verdict": "unknown",
            "requires_decision": False,
            "blocking_summary": []
        }

        # フェーズリストを取得
        if phases is None:
            state = self._load_flow_state()
            if state:
                phases = list(state.get("checklist", {}).keys())
            else:
                phases = []

        all_phases_complete = True
        any_requires_decision = False

        # 各フェーズを検証
        for phase_name in phases:
            phase_result = self.verify_phase_completion(phase_name)
            details["phase_results"][phase_name] = phase_result.to_dict()

            if phase_result.phase_verdict != "complete":
                all_phases_complete = False
                for item in phase_result.blocking_items:
                    details["blocking_summary"].append({
                        "phase": phase_name,
                        "item_id": item.item_id,
                        "description": item.description,
                        "category": item.category
                    })

            if phase_result.requires_decision:
                any_requires_decision = True

        # タスク状態を検証
        task_result = self.verify_task_completion(task_id)
        details["task_result"] = {
            "passed": task_result.passed,
            "errors": task_result.errors,
            "warnings": task_result.warnings
        }

        # 総合判定
        can_complete = all_phases_complete and task_result.passed
        details["requires_decision"] = any_requires_decision

        if can_complete:
            details["overall_verdict"] = "complete"
        elif any_requires_decision:
            details["overall_verdict"] = "review_required"
        else:
            details["overall_verdict"] = "blocked"

        return can_complete, details

    def get_blocking_items(
        self,
        phase_name: Optional[str] = None
    ) -> List[ChecklistItem]:
        """
        ブロッキング項目を取得

        Args:
            phase_name: フェーズ名（Noneなら全フェーズ）

        Returns:
            ブロッキング項目のリスト
        """
        return self.checklist_manager.get_blocking_items(phase_name)

    def get_completion_summary(self) -> Dict:
        """
        完了状態のサマリーを取得

        Returns:
            サマリー情報
        """
        checklist_summary = self.checklist_manager.get_checklist_summary()

        state = self._load_flow_state()
        task_id = state.get("task_id", "unknown") if state else "unknown"

        return {
            "task_id": task_id,
            "checklist": checklist_summary,
            "retrieved_at": datetime.now().isoformat()
        }

    def _load_flow_state(self) -> Optional[Dict]:
        """フロー状態を読み込み"""
        if not self.state_file.exists():
            return None
        try:
            return json.loads(self.state_file.read_text(encoding='utf-8'))
        except Exception:
            return None

    def _log_verification(
        self,
        verification_type: str,
        target: str,
        result: Dict
    ) -> None:
        """検証ログを記録"""
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            log_file = LOG_DIR / f"{datetime.now().strftime('%Y-%m-%d')}.jsonl"

            entry = {
                "timestamp": datetime.now().isoformat(),
                "type": verification_type,
                "target": target,
                "result": result
            }

            with open(log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass  # ログ失敗は無視


def verify_phase(phase_name: str, context: Optional[Dict] = None) -> ChecklistValidationResult:
    """
    フェーズ完了検証のショートカット関数

    Args:
        phase_name: フェーズ名
        context: 検証コンテキスト

    Returns:
        ChecklistValidationResult
    """
    verifier = CompletionVerifier()
    return verifier.verify_phase_completion(phase_name, context)


def verify_task(task_id: str) -> ValidationResult:
    """
    タスク完了検証のショートカット関数

    Args:
        task_id: タスクID

    Returns:
        ValidationResult
    """
    verifier = CompletionVerifier()
    return verifier.verify_task_completion(task_id)


def can_complete(task_id: str) -> Tuple[bool, List[str]]:
    """
    タスク完了可否チェックのショートカット関数

    Args:
        task_id: タスクID

    Returns:
        (can_complete: bool, reasons: List[str])
    """
    verifier = CompletionVerifier()
    can_do, details = verifier.verify_full_completion(task_id)

    if can_do:
        return True, []

    reasons = []
    for blocking in details.get("blocking_summary", []):
        reasons.append(f"[{blocking['phase']}] {blocking['description']}")

    for error in details.get("task_result", {}).get("errors", []):
        reasons.append(f"[task] {error}")

    return False, reasons


def main():
    """CLI エントリーポイント"""
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Completion Verifier")
    parser.add_argument('--phase', help='検証するフェーズ名')
    parser.add_argument('--task-id', help='検証するタスクID')
    parser.add_argument('--full', action='store_true', help='全体検証を実行')
    parser.add_argument('--summary', action='store_true', help='サマリーを表示')
    parser.add_argument('--json', action='store_true', help='JSON形式で出力')

    args = parser.parse_args()

    verifier = CompletionVerifier()

    if args.phase:
        result = verifier.verify_phase_completion(args.phase)
        if args.json:
            print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
        else:
            print(f"[PHASE-VERIFICATION] {args.phase}")
            print(f"  Verdict: {result.phase_verdict}")
            print(f"  Requires Decision: {result.requires_decision}")
            print(f"  Blocking Items: {len(result.blocking_items)}")
            for item in result.blocking_items:
                print(f"    - [{item.category}] {item.description}")

    elif args.task_id and args.full:
        can_do, details = verifier.verify_full_completion(args.task_id)
        if args.json:
            print(json.dumps(details, indent=2, ensure_ascii=False))
        else:
            print(f"[FULL-VERIFICATION] {args.task_id}")
            print(f"  Can Complete: {can_do}")
            print(f"  Overall Verdict: {details['overall_verdict']}")
            print(f"  Requires Decision: {details['requires_decision']}")
            if details['blocking_summary']:
                print("  Blocking Items:")
                for item in details['blocking_summary']:
                    print(f"    - [{item['phase']}] {item['description']}")

    elif args.task_id:
        result = verifier.verify_task_completion(args.task_id)
        if args.json:
            print(json.dumps({
                "passed": result.passed,
                "task_id": result.task_id,
                "errors": result.errors,
                "warnings": result.warnings,
                "checked_at": result.checked_at
            }, indent=2, ensure_ascii=False))
        else:
            print(f"[TASK-VERIFICATION] {args.task_id}")
            print(f"  Passed: {result.passed}")
            if result.errors:
                print("  Errors:")
                for error in result.errors:
                    print(f"    - {error}")

    elif args.summary:
        summary = verifier.get_completion_summary()
        if args.json:
            print(json.dumps(summary, indent=2, ensure_ascii=False))
        else:
            print("[COMPLETION-SUMMARY]")
            print(f"  Task ID: {summary['task_id']}")
            checklist = summary.get('checklist', {})
            print(f"  Total Items: {checklist.get('total_items', 0)}")
            print(f"  Passed: {checklist.get('passed_items', 0)}")
            print(f"  Failed: {checklist.get('failed_items', 0)}")
            print(f"  Pending: {checklist.get('pending_items', 0)}")
            print(f"  Skipped: {checklist.get('skipped_items', 0)}")
            print(f"  Blocking: {checklist.get('blocking_count', 0)}")

    else:
        parser.print_help()
        sys.exit(1)


if __name__ == '__main__':
    main()
