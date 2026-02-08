#!/usr/bin/env python3
"""
PostToolUse (Task/TaskUpdate) フック - サブエージェント実行後のルール検証・完了リマインダー

Claude Codeのフック機能により、Task実行後またはTaskUpdate完了時に自動実行。

【Task処理】
- サブエージェントの出力がルールに準拠しているか検証する

【TaskUpdate処理】
- status=completed の場合、レポート形式リマインダーを注入
- 参照: docs/user-facing-report-template.md

stdin: フック入力（JSON）
  Task:
    {
      "session_id": "...",
      "tool_name": "Task",
      "tool_input": {"prompt": "..."},
      "tool_result": {"output": "...", "success": true/false}
    }
  TaskUpdate:
    {
      "session_id": "...",
      "tool_name": "TaskUpdate",
      "tool_input": {"taskId": "...", "status": "completed", ...}
    }

stdout: 検証結果またはリマインダー（Claudeコンテキストに追加）
exit_code: 0=情報提供、2=ブロック

設計書: /docs/designs/subagent-config-interface-design.md
タスクID: TASK-023, CRITICAL-014, REPORT-FORMAT-INJECTION
"""

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple, List, Dict
import time

# フェールセーフモジュール（絶対パスでインポート）
HOOK_SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOK_SCRIPT_DIR))
try:
    from hook_failsafe import log_hook_error
    FAILSAFE_AVAILABLE = True
except ImportError:
    FAILSAFE_AVAILABLE = False

# Critical Quality Auditor モジュール（Phase 2: BC-005）
QUALITY_AUDIT_AVAILABLE = False
try:
    from quality_audit.gate_reviewer import detect_gate, review_gate
    from quality_audit.core import QualityAuditEngine
    QUALITY_AUDIT_AVAILABLE = True
except ImportError:
    pass

# === CRITICAL-014: ファイル変更検出・検証モジュール ===
TASK_CHANGE_DETECTOR_AVAILABLE = False
try:
    from task_change_detector import (
        detect_changed_files_git,
        extract_file_paths_from_output,
        merge_detected_files,
        get_python_source_files
    )
    TASK_CHANGE_DETECTOR_AVAILABLE = True
except ImportError:
    pass

# ロール制限エンフォースメント（CRITICAL-013）
MONITOR_ENFORCEMENT_AVAILABLE = False
try:
    from monitor_enforcement import enforce_role_restriction
    MONITOR_ENFORCEMENT_AVAILABLE = True
except ImportError:
    pass

# ディレクトリルール・テストポリシー（post_edit.py）
POST_EDIT_VALIDATION_AVAILABLE = False
try:
    from post_edit import check_directory_rules, enforce_test_policy
    POST_EDIT_VALIDATION_AVAILABLE = True
except ImportError:
    pass

# Phase完了検出・テスト自動実行（IMPROVE-003）
PHASE_COMPLETION_AVAILABLE = False
try:
    from phase_completion import check_phase_completion_in_output
    PHASE_COMPLETION_AVAILABLE = True
except ImportError:
    pass

# タスクライフサイクル管理（TASK-LIFECYCLE-001）
TASK_LIFECYCLE_AVAILABLE = False
try:
    from task_lifecycle import complete_task_lifecycle
    TASK_LIFECYCLE_AVAILABLE = True
except ImportError:
    pass

# === BUG-016: タスク完了ガード ===
# TaskCompletionValidator を再利用
TASK_COMPLETION_VALIDATOR_AVAILABLE = False
try:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src" / "chaincrew" / "hooks"))
    from task_completion_validator import TaskCompletionValidator
    TASK_COMPLETION_VALIDATOR_AVAILABLE = True
except ImportError:
    pass

# === BUG-008: コンプライアンス検知・是正モジュール ===
COMPLIANCE_CHECKER_AVAILABLE = False
try:
    # src/chaincrew/hooks/ からインポート
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src" / "chaincrew" / "hooks"))
    from compliance_checker import detect_violations, process_violations
    COMPLIANCE_CHECKER_AVAILABLE = True
except ImportError:
    pass

# === BUG-005: チェックリストマネージャー ===
CHECKLIST_MANAGER_AVAILABLE = False
try:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src" / "chaincrew" / "hooks"))
    from checklist_manager import ChecklistManager
    CHECKLIST_MANAGER_AVAILABLE = True
except ImportError:
    pass

# === IMPROVE-015: HiddenMessageMonitor統合 ===
HOOK_OUTPUT_BRIDGE_AVAILABLE = False
_hook_output_writer = None
try:
    sys.path.insert(0, str(HOOK_SCRIPT_DIR.parent / "utils"))
    from hook_output_bridge import HookOutputWriter, validate_session_id, SessionIdValidationError, resolve_session_id
    HOOK_OUTPUT_BRIDGE_AVAILABLE = True
except ImportError:
    pass

# === UX-004v3: Log enrichment utilities ===
LOG_ENRICHMENT_AVAILABLE = False
try:
    from chaincrew.utils.log_enrichment import (
        get_task_id, get_flow_info,
        resolve_agent_display_name, build_agent_chain_display,
        read_agent_chain,
    )
    LOG_ENRICHMENT_AVAILABLE = True
except ImportError:
    pass

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
RULES_PATH = BASE_PATH / "config" / "rules" / "agent-rules.json"
AGENTS_PATH = BASE_PATH / "agents"
LOG_PATH = BASE_PATH / "logs" / "agent-rules"


def load_agent_rules() -> dict:
    """エージェントルール設定を読み込み"""
    if RULES_PATH.exists():
        try:
            return json.loads(RULES_PATH.read_text())
        except Exception as e:
            log_error(f"agent-rules.json読み込みエラー: {e}")
    return {}


def log_error(message: str):
    """エラーログ記録"""
    LOG_PATH.mkdir(parents=True, exist_ok=True)
    log_file = LOG_PATH / f"{datetime.now().strftime('%Y-%m-%d')}.log"
    timestamp = datetime.now().isoformat()
    with open(log_file, "a") as f:
        f.write(f"[{timestamp}] ERROR: {message}\n")


def log_result(agent_id: str, violations: list, blocked: bool):
    """検証結果ログ記録"""
    LOG_PATH.mkdir(parents=True, exist_ok=True)
    log_file = LOG_PATH / f"{datetime.now().strftime('%Y-%m-%d')}.log"
    timestamp = datetime.now().isoformat()

    result = {
        "timestamp": timestamp,
        "agent_id": agent_id,
        "violations_count": len(violations),
        "blocked": blocked,
        "violations": violations
    }

    with open(log_file, "a") as f:
        f.write(f"[{timestamp}] RESULT: {json.dumps(result, ensure_ascii=False)}\n")


def extract_agent_id(prompt: str) -> Optional[str]:
    """
    Taskプロンプトからエージェント識別子を抽出

    期待フォーマット:
    - "あなたは[エージェント名]です。..."
    - "You are [AgentName]..."
    - "## Role: [AgentName]"
    """
    # 日本語パターン
    match = re.search(r'あなたは([^\s。]+)です', prompt)
    if match:
        agent_name = match.group(1)
        return normalize_agent_id(agent_name)

    # 英語パターン
    match = re.search(r'You are (?:a |the )?([A-Za-z\-]+)', prompt, re.IGNORECASE)
    if match:
        return normalize_agent_id(match.group(1))

    # Role指定パターン
    match = re.search(r'(?:Role|役割)[:：]\s*([^\n]+)', prompt)
    if match:
        return normalize_agent_id(match.group(1).strip())

    return None


def normalize_agent_id(agent_name: str) -> str:
    """
    エージェント名をIDに正規化

    例:
    - "Copywriter" -> "copywriter"
    - "Copy Editor" -> "copy-editor"
    - "QA Lead" -> "qa-lead"
    """
    # 小文字化
    agent_id = agent_name.lower()
    # スペースをハイフンに
    agent_id = agent_id.replace(' ', '-')
    # 日本語の場合はそのまま使用（エージェント定義ファイル名と一致させる）
    return agent_id


def get_applicable_rules(agent_id: str, rules_config: dict) -> list:
    """
    エージェントに適用されるルールリストを取得

    優先順位:
    1. agent_overrides.specific_rules
    2. agent_overrides.inherit から rule_sets を展開
    3. agent_overrides.disabled_rules を除外
    """
    rules = []

    # エージェント固有の設定を取得（なければデフォルト）
    overrides = rules_config.get("agent_overrides", {}).get(agent_id)
    if overrides is None:
        overrides = rules_config.get("default_rules", {
            "inherit": ["base"],
            "specific_rules": [],
            "disabled_rules": []
        })

    # 継承ルールセット展開
    for set_id in overrides.get("inherit", ["base"]):
        rule_set = rules_config.get("rule_sets", {}).get(set_id, {})
        rules.extend(rule_set.get("rules", []))

    # 固有ルール追加
    rules.extend(overrides.get("specific_rules", []))

    # 無効化ルール除外
    disabled = set(overrides.get("disabled_rules", []))
    rules = [r for r in rules if r.get("id") not in disabled]

    return rules


def check_rule(rule: dict, output: str) -> Optional[dict]:
    """
    単一ルールを検証

    Returns:
        違反検出時: {"rule_id": ..., "message": ..., "severity": ..., "action": ...}
        違反なし: None
    """
    check_type = rule.get("check_type")
    rule_id = rule.get("id", "unknown")
    severity = rule.get("severity", "info")
    action = rule.get("action", "warn")

    if check_type == "regex":
        patterns = rule.get("patterns", [])
        invert = rule.get("invert_match", False)

        for pattern in patterns:
            try:
                match = re.search(pattern, output, re.MULTILINE)
            except re.error as e:
                log_error(f"正規表現エラー rule={rule_id}: {e}")
                continue

            if invert:
                # invert_match=True: パターンがない場合に違反
                if not match:
                    return {
                        "rule_id": rule_id,
                        "message": rule.get("description", ""),
                        "severity": severity,
                        "action": action
                    }
            else:
                # 通常: パターンがある場合に違反
                if match:
                    return {
                        "rule_id": rule_id,
                        "message": rule.get("description", ""),
                        "severity": severity,
                        "action": action,
                        "matched": match.group(0)[:100]  # 最大100文字
                    }

    elif check_type == "keyword":
        keywords = rule.get("keywords", [])
        invert = rule.get("invert_match", False)

        found_keywords = [kw for kw in keywords if kw in output]

        if invert and not found_keywords:
            return {
                "rule_id": rule_id,
                "message": rule.get("description", ""),
                "severity": severity,
                "action": action
            }
        elif not invert and found_keywords:
            return {
                "rule_id": rule_id,
                "message": rule.get("description", ""),
                "severity": severity,
                "action": action,
                "matched_keywords": found_keywords[:5]  # 最大5個
            }

    elif check_type == "custom":
        validator = rule.get("validator")
        if validator == "output_not_empty":
            if not output or not output.strip():
                return {
                    "rule_id": rule_id,
                    "message": rule.get("description", "空出力検出"),
                    "severity": severity,
                    "action": action
                }

    return None


def format_time() -> str:
    """現在時刻をHH:MM:SS形式で返す"""
    return datetime.now().strftime("%H:%M:%S")


def format_output(agent_id: str, violations: list, rules_config: dict, duration_ms: int = 0) -> list:
    """
    検証結果をフォーマット

    仕様書準拠:
    - [HOOK-SUCCESS] hook=..., checks_passed=..., duration=...
    - [HOOK-FAILED] hook=..., check_failed=..., duration=...
    """
    output_lines = []
    total_checks = len(violations) if violations else 1
    passed_checks = total_checks - len([v for v in violations if v.get("action") in ["block", "block_on_fail"]])

    if not violations:
        # 仕様書準拠: [HOOK-SUCCESS]
        output_lines.append(f"[HOOK-SUCCESS] hook=post_task, checks_passed={total_checks}/{total_checks}, duration={duration_ms}ms")
    else:
        # 違反あり
        blocking_violations = [v for v in violations if v.get("action") in ["block", "block_on_fail"]]
        if blocking_violations:
            # 仕様書準拠: [HOOK-FAILED] (最大3行)
            first_violation = blocking_violations[0]
            output_lines.append(f"[HOOK-FAILED] hook=post_task, check_failed={first_violation['rule_id']}, duration={duration_ms}ms")
            output_lines.append(f"  エラー: {first_violation['message']}")
            output_lines.append(f"  → action: ルール {first_violation['rule_id']} に準拠するよう修正してください")
        else:
            # 警告のみ
            output_lines.append(f"[HOOK-SUCCESS] hook=post_task, checks_passed={passed_checks}/{total_checks}, duration={duration_ms}ms")
            for v in violations[:3]:  # 最大3件
                output_lines.append(f"  [{v['severity'].upper()}] {v['rule_id']}: {v['message']}")

    return output_lines


# === Critical Quality Auditor 統合 (Phase 2: BC-005) ===

def check_quality_audit(task_output: str, agent_id: str) -> Tuple[List[str], bool]:
    """
    Critical Quality Auditor による検証（Gate審査・テスト検証）

    設計書: /docs/designs/quality-auditor-hook-design.md

    Args:
        task_output: サブエージェントの出力
        agent_id: エージェント識別子

    Returns:
        Tuple[List[str], bool]: (出力行リスト, ブロックすべきか)
    """
    output_lines: List[str] = []
    should_block = False

    if not QUALITY_AUDIT_AVAILABLE:
        # Critical Quality Auditor モジュールが利用できない場合はスキップ
        return output_lines, should_block

    try:
        # 1. Gate検出・審査
        gate = detect_gate(task_output)
        if gate:
            lines, block = review_gate(
                content=task_output,
                gate=gate,
                context={"agent_id": agent_id}
            )
            output_lines.extend(lines)
            if block:
                should_block = True

        # 2. テスト成功報告の検証（Gate判定なしでも実行）
        # テスト成功パターンを検出した場合、追加検証
        test_success_patterns = [
            r"(\d+)\s*(tests?|テスト).*pass",
            r"all\s*tests?\s*pass",
            r"テスト.*成功",
            r"pytest.*pass",
        ]
        has_test_success = any(
            re.search(p, task_output, re.IGNORECASE) for p in test_success_patterns
        )

        if has_test_success and not gate:
            # Gate審査が行われていないテスト成功報告
            engine = QualityAuditEngine(BASE_PATH)
            report = engine.criticize(
                target="テスト成功報告",
                content=task_output,
                context={"agent_id": agent_id}
            )

            if report.items:
                engine.save_report(report)
                output_lines.extend(engine.format_output(report))

                if engine.should_block(report):
                    should_block = True

    except Exception as e:
        output_lines.append(f"[QUALITY_AUDIT] エラー: {e}")
        log_error(f"Critical Quality Auditor error: {e}")

    return output_lines, should_block


# === CRITICAL-014: タスク変更検証パイプライン ===

def validate_task_changes(
    changed_files: List[str],
    agent_id: str,
    task_output: str,
    session_id: str = "unknown"
) -> Tuple[List[str], bool]:
    """
    タスク実行による変更ファイルを検証するパイプライン

    検証内容:
    1. ロール制限（monitor_enforcement.enforce_role_restriction）
    2. ディレクトリルール（post_edit.check_directory_rules）
    3. テストポリシー（post_edit.enforce_test_policy）

    Args:
        changed_files: 変更されたファイルパスのリスト
        agent_id: エージェント識別子
        task_output: サブエージェントの出力
        session_id: セッションID

    Returns:
        Tuple[List[str], bool]: (出力メッセージリスト, ブロックすべきか)
    """
    output_lines: List[str] = []
    should_block = False

    if not changed_files:
        return output_lines, should_block

    # 検証対象ファイル数を報告
    output_lines.append(f"[TASK-CHANGES] {len(changed_files)} file(s) detected for validation")

    # 各ファイルに対して検証を実行
    for file_path in changed_files:
        file_violations: List[str] = []
        file_blocked = False

        # 1. ロール制限チェック（CRITICAL-013）
        if MONITOR_ENFORCEMENT_AVAILABLE:
            try:
                # ファイルパスを絶対パスに変換
                abs_path = str(BASE_PATH / file_path) if not file_path.startswith('/') else file_path
                allowed, role_messages = enforce_role_restriction(abs_path)
                if role_messages:
                    file_violations.extend(role_messages)
                if not allowed:
                    file_blocked = True
            except Exception as e:
                log_error(f"Role restriction check failed for {file_path}: {e}")

        # 2. ディレクトリルールチェック（TASK-DIR-001）
        if POST_EDIT_VALIDATION_AVAILABLE:
            try:
                abs_path = str(BASE_PATH / file_path) if not file_path.startswith('/') else file_path
                dir_allowed, dir_messages = check_directory_rules(abs_path, session_id)
                if dir_messages:
                    file_violations.extend(dir_messages)
                # Phase 1: 警告のみでブロックしない
                # if not dir_allowed:
                #     file_blocked = True
            except Exception as e:
                log_error(f"Directory rules check failed for {file_path}: {e}")

        # 3. テストポリシーチェック（ISSUE-010）
        if POST_EDIT_VALIDATION_AVAILABLE:
            try:
                abs_path = str(BASE_PATH / file_path) if not file_path.startswith('/') else file_path
                test_allowed, test_messages = enforce_test_policy(abs_path, session_id)
                if test_messages:
                    file_violations.extend(test_messages)
                if not test_allowed:
                    file_blocked = True
            except Exception as e:
                log_error(f"Test policy check failed for {file_path}: {e}")

        # ファイルごとの結果を集約
        if file_violations:
            output_lines.extend(file_violations)
        if file_blocked:
            should_block = True

    # サマリー出力
    if should_block:
        output_lines.append("")
        output_lines.append("[TASK-VALIDATION-BLOCKED] One or more files failed validation")
    elif output_lines and len(output_lines) > 1:
        output_lines.append("[TASK-VALIDATION-PASS] All files passed validation")

    return output_lines, should_block


def detect_and_validate_changes(
    task_output: str,
    agent_id: str,
    session_id: str = "unknown"
) -> Tuple[List[str], bool]:
    """
    タスク出力からファイル変更を検出し、検証を実行

    Args:
        task_output: サブエージェントの出力
        agent_id: エージェント識別子
        session_id: セッションID

    Returns:
        Tuple[List[str], bool]: (出力メッセージリスト, ブロックすべきか)
    """
    output_lines: List[str] = []
    should_block = False

    if not TASK_CHANGE_DETECTOR_AVAILABLE:
        return output_lines, should_block

    try:
        # 1. Git差分から変更ファイルを検出
        git_changes = detect_changed_files_git()

        # 2. Task出力からファイルパス参照を抽出
        output_changes = extract_file_paths_from_output(task_output)

        # 3. 検出結果をマージ
        merged = merge_detected_files(git_changes, output_changes)

        # 4. 検証対象（実在するPythonソースファイル）を抽出
        source_files = get_python_source_files(merged.get("verified_exists", []))

        if not source_files:
            # 検証対象ファイルなし
            return output_lines, should_block

        # 5. 検証パイプラインを実行
        validation_lines, validation_block = validate_task_changes(
            source_files,
            agent_id,
            task_output,
            session_id
        )

        output_lines.extend(validation_lines)
        if validation_block:
            should_block = True

    except Exception as e:
        log_error(f"Change detection/validation error: {e}")
        output_lines.append(f"[TASK-VALIDATION] Error: {e}")

    return output_lines, should_block


def detect_task_completion(input_data: dict) -> bool:
    """
    TaskUpdateツールが完了ステータスで呼ばれたかを検出

    Args:
        input_data: フック入力データ

    Returns:
        タスク完了ステータスの場合 True
    """
    tool_input = input_data.get("tool_input", {})

    # TaskUpdateツール呼び出しの検査
    if isinstance(tool_input, dict):
        status = tool_input.get("status")
        return status == "completed"

    return False


def inject_report_reminder() -> List[str]:
    """
    タスク完了時のレポート形式リマインダーを生成

    タスク完了報告のための形式ガイダンスを注入する
    参照: docs/user-facing-report-template.md
    """
    reminder_lines = [
        "",
        "[REPORT REMINDER] タスク完了報告は以下の形式で:",
        "  - 技術用語（コマンド、ファイルパス）は使わない",
        "  - 「何ができたか」「何が変わるか」を自然な言葉で",
        "  - 詳細: docs/user-facing-report-template.md"
    ]
    return reminder_lines


# === BUG-016: タスク完了ガード機能 ===

def get_task_current_state(task_id: str) -> str:
    """
    タスクの現在状態を取得

    状態ソース優先順位:
    1. task_stack.json（メイン状態ファイル）
    2. pending_assign.json（割り当て状態）
    3. queue/*.md（キューファイルから推定）

    Args:
        task_id: タスクID

    Returns:
        状態文字列 ("pending", "in_progress", "verified", "completed", "suspended", "unknown")
    """
    if not task_id:
        return "unknown"

    # 1. task_stack.jsonをチェック（主要ソース）
    stack_file = BASE_PATH / "data" / "tasks" / "task_stack.json"
    if stack_file.exists():
        try:
            data = json.loads(stack_file.read_text(encoding='utf-8'))
            for task in data.get("stack", []):
                if task.get("task_id") == task_id:
                    return task.get("status", "unknown")
        except Exception as e:
            log_error(f"BUG-016: task_stack.json読み込みエラー (task_id={task_id}): {e}")

    # 2. pending_assign.jsonをチェック（現在割り当て中）
    assign_file = BASE_PATH / "data" / "state" / "pending_assign.json"
    if assign_file.exists():
        try:
            data = json.loads(assign_file.read_text(encoding='utf-8'))
            if data.get("id") == task_id:
                # pending_assignがあれば作業中
                return "in_progress"
        except Exception as e:
            log_error(f"BUG-016: pending_assign.json読み込みエラー (task_id={task_id}): {e}")

    # 3. キューファイルから推定
    queue_dir = BASE_PATH / "status" / "queue"
    if queue_dir.exists():
        for queue_file in queue_dir.glob("p*.md"):
            try:
                content = queue_file.read_text(encoding='utf-8')
                if task_id in content:
                    if "✅ COMPLETE" in content or "✅ DONE" in content:
                        return "completed"
                    if "🟡" in content or "IN_PROGRESS" in content:
                        return "in_progress"
                    if "🔴" in content or "OPEN" in content:
                        return "pending"
            except Exception as e:
                log_error(f"BUG-016: キューファイル読み込みエラー ({queue_file.name}): {e}")

    return "unknown"


def enforce_completion_rules(tool_input: dict) -> Tuple[List[str], bool]:
    """
    タスク完了マーキングのルールを強制

    BUG-016: AIが直接タスクを完了にマークすることを防止
    状態遷移の強制: in_progress -> verified -> completed

    Args:
        tool_input: TaskUpdateのtool_input

    Returns:
        Tuple[List[str], bool]: (出力行, ブロックすべきか)
    """
    output_lines: List[str] = []
    should_block = False

    task_id = tool_input.get("taskId", "")
    if not task_id:
        return output_lines, should_block

    # 1. 現在の状態を取得
    current_state = get_task_current_state(task_id)

    # 2. verified状態かチェック（Design Critic指摘対応: unknownもブロック）
    if current_state not in ["verified", "completed"]:
        should_block = True
        if current_state == "unknown":
            output_lines.append("[COMPLETION-BLOCKED] タスク状態が確認できません")
            output_lines.append("[COMPLETION-BLOCKED] task_stack.jsonまたはキューファイルに状態が記録されていません")
        else:
            output_lines.append("[COMPLETION-BLOCKED] 直接完了マーキングは禁止されています")
            output_lines.append(f"[COMPLETION-BLOCKED] 現在状態: {current_state}")
        output_lines.append("[COMPLETION-BLOCKED] 必要: in_progress -> verified -> completed")
        output_lines.append("")
        output_lines.append("[COMPLY] タスク完了の直接マークは禁止です。")
        output_lines.append("[COMPLY] 以下のフローに従ってください:")
        output_lines.append("[COMPLY] 1. フローの全フェーズを完了する")
        output_lines.append("[COMPLY] 2. ユーザーテストを実施する")
        output_lines.append("[COMPLY] 3. verified状態に遷移する")
        output_lines.append("[COMPLY] 4. その後、completedにマーク可能")
        return output_lines, should_block

    # 3. task_completion_validatorでフロー完了チェック
    if TASK_COMPLETION_VALIDATOR_AVAILABLE:
        try:
            validator = TaskCompletionValidator()
            can_complete, errors = validator.check_can_mark_complete(task_id)
            if not can_complete:
                should_block = True
                output_lines.append("[COMPLETION-BLOCKED] フロー未完了:")
                for error in errors:
                    output_lines.append(f"  - {error}")
                output_lines.append("")
                output_lines.append("[COMPLY] 上記の問題を解決してから完了マークしてください。")
        except Exception as e:
            log_error(f"TaskCompletionValidator error: {e}")

    # 4. BUG-005: チェックリスト検証
    if CHECKLIST_MANAGER_AVAILABLE:
        try:
            checklist_manager = ChecklistManager()
            blocking_items = checklist_manager.get_blocking_items()

            if blocking_items:
                should_block = True
                output_lines.append("")
                output_lines.append("[CHECKLIST:BLOCKED] 未完了のチェック項目があります:")
                for item in blocking_items[:5]:  # 最大5件表示
                    output_lines.append(f"  - [{item.category}] {item.description}")
                if len(blocking_items) > 5:
                    output_lines.append(f"  ... 他 {len(blocking_items) - 5} 件")
                output_lines.append("")
                output_lines.append("[COMPLY] 全てのチェック項目を完了してからタスクを完了マークしてください。")
            else:
                # チェックリストサマリーを取得して表示
                summary = checklist_manager.get_checklist_summary()
                if summary.get("total_items", 0) > 0:
                    output_lines.append(f"[CHECKLIST:PASSED] 全チェック項目完了 ({summary.get('passed_items', 0)}/{summary.get('total_items', 0)})")

        except Exception as e:
            log_error(f"BUG-005 checklist validation error: {e}")
            # フェールセーフ: チェックリスト検証エラー時はブロック
            should_block = True
            output_lines.append("[CHECKLIST:ERROR] チェックリスト検証でエラーが発生しました")
            output_lines.append("[COMPLY] システム管理者に連絡してください。")

    return output_lines, should_block


def main():
    """メイン処理"""
    global _hook_output_writer
    start_time = time.time()
    output_lines = []
    should_block = False

    # stdinからフック入力を読み取り
    try:
        if sys.stdin.isatty():
            return 0  # 対話モードは終了
        raw_input = sys.stdin.read()
        if not raw_input:
            return 0  # 入力なしは正常終了
        input_data = json.loads(raw_input)
    except json.JSONDecodeError as e:
        log_error(f"JSON解析エラー: {e}")
        return 0
    except Exception as e:
        log_error(f"入力読み取りエラー: {e}")
        return 0

    tool_name = input_data.get("tool_name", "")

    # 仕様書準拠: [HOOK-FIRED] hook=..., trigger=...
    output_lines.append(f"[HOOK-FIRED] hook=post_task, trigger={tool_name}")

    # TaskUpdate完了検出・リマインダー注入・ライフサイクル処理
    if tool_name == "TaskUpdate":
        if detect_task_completion(input_data):
            tool_input = input_data.get("tool_input", {})

            # BUG-016: 完了ルール強制（状態遷移チェック）
            completion_lines, completion_blocked = enforce_completion_rules(tool_input)
            if completion_lines:
                output_lines.extend(completion_lines)

            if completion_blocked:
                # exit_code=0を維持（セッション継続）
                # [COMPLY]タグで是正指示を注入済み
                if output_lines:
                    print("\n".join(output_lines))
                return 0  # ブロックしてもexit_code=0

            # 既存: リマインダー注入（完了が許可された場合のみ）
            output_lines.extend(inject_report_reminder())

            # タスクライフサイクル処理（TASK-LIFECYCLE-001）
            if TASK_LIFECYCLE_AVAILABLE:
                try:
                    subject = tool_input.get("subject", "")
                    description = tool_input.get("description", "")

                    lifecycle_lines, success = complete_task_lifecycle(
                        subject=subject,
                        description=description
                    )
                    output_lines.extend(lifecycle_lines)

                except Exception as e:
                    output_lines.append(f"[TASK-LIFECYCLE:FAILED] error={e}")
                    log_error(f"Task lifecycle error: {e}")

            if output_lines:
                print("\n".join(output_lines))
            return 0

    # Task以外は処理しない
    if tool_name != "Task":
        return 0

    tool_input = input_data.get("tool_input", {})
    tool_result = input_data.get("tool_result", {})

    prompt = tool_input.get("prompt", "")
    description = tool_input.get("description", "")
    task_output = str(tool_result.get("output", ""))

    # UX-004v3: サブエージェント実行をモニターログに記録（enriched metadata）
    if HOOK_OUTPUT_BRIDGE_AVAILABLE:
        try:
            if _hook_output_writer is None:
                sid = resolve_session_id(BASE_PATH)
                if sid:
                    _hook_output_writer = HookOutputWriter(session_id=sid, source='post_task')
            if _hook_output_writer:
                if LOG_ENRICHMENT_AVAILABLE:
                    # Agent identification
                    agent_id = extract_agent_id(prompt) or "agent"
                    agent_display = resolve_agent_display_name(agent_id)

                    # Nested task chain -- file-based (Phase 1: depth=1 only)
                    agent_chain = read_agent_chain(session_id=_hook_output_writer.session_id)
                    if not agent_chain:
                        agent_chain = ["main"]
                    full_chain = agent_chain + [agent_id]
                    # Phase 1: cap at depth=1
                    if len(full_chain) > 2:
                        full_chain = ["main", agent_id]
                    chain_display = build_agent_chain_display(full_chain)

                    # Purpose / description
                    purpose = description or prompt[:100]

                    # Enrichment data
                    task_id = get_task_id(BASE_PATH)
                    flow = get_flow_info()
                    depth = len(full_chain) - 1  # Phase 1: always 1
                    parent = full_chain[-2] if len(full_chain) >= 2 else None

                    # Display message: "chain > Display Name: purpose"
                    display_msg = f"{chain_display}: {purpose}"

                    _hook_output_writer.write_message(
                        '[TASK]', display_msg, priority='MEDIUM',
                        metadata={
                            "task_id": task_id,
                            "actor": agent_id,
                            "actor_display": agent_display,
                            "purpose": purpose,
                            "flow": flow,
                            "depth": depth,
                            "parent_agent": parent,
                            "agent_chain": full_chain,
                        }
                    )
                else:
                    # Fallback: log_enrichment not available
                    label = description or prompt[:100]
                    _hook_output_writer.write_message('[TASK]', f'Subagent completed: {label}', priority='MEDIUM')

                # サブエージェントへの指示内容をそのまま記録
                if prompt:
                    _hook_output_writer.write_message(
                        '[TASK-PROMPT]', prompt, priority='MEDIUM',
                        metadata={"type": "subagent_prompt"}
                    )

                # サブエージェントからの結果をそのまま記録
                if task_output:
                    _hook_output_writer.write_message(
                        '[TASK-RESULT]', task_output, priority='MEDIUM',
                        metadata={"type": "subagent_result"}
                    )
        except Exception:
            pass

    if not task_output:
        return 0

    # エージェント識別
    agent_id = extract_agent_id(prompt)
    if not agent_id:
        output_lines.append("[POST-TASK] Agent not identifiable (rule check skipped)")
        print("\n".join(output_lines))
        return 0

    # ルール取得・検証
    rules_config = load_agent_rules()
    if not rules_config:
        output_lines.append("[POST-TASK] agent-rules.json load failed (rule check skipped)")
        print("\n".join(output_lines))
        return 0

    applicable_rules = get_applicable_rules(agent_id, rules_config)

    violations = []
    for rule in applicable_rules:
        violation = check_rule(rule, task_output)
        if violation:
            violations.append(violation)
            if violation.get("action") in ["block", "block_on_fail"]:
                should_block = True

    # 結果出力（durationは最後に計算するため一旦0）
    # 仕様書準拠: format_outputで[HOOK-SUCCESS]/[HOOK-FAILED]を生成
    duration_ms = int((time.time() - start_time) * 1000)
    output_lines.extend(format_output(agent_id, violations, rules_config, duration_ms))

    # ログ記録
    log_result(agent_id, violations, should_block)

    # バグ自動検知（2.27: Claude出力からバグ自動検知）
    # BUG-013: bug_queue_writerを使用してキューに直接登録
    try:
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).parent))
        from bug_detector import detect_bugs

        # BUG-013: bug_queue_writerを使用
        _src_hooks_path = Path(__file__).resolve().parent.parent.parent / "src" / "chaincrew" / "hooks"
        _sys.path.insert(0, str(_src_hooks_path))
        from bug_queue_writer import register_bug, BugInfo

        bugs = detect_bugs(task_output, source=f"task:{agent_id}")
        if bugs:
            registered_count = 0
            for bug_dict in bugs:
                bug_info = BugInfo(
                    title=f"[自動検知] {bug_dict['description']}",
                    description=bug_dict.get('context', ''),
                    severity=bug_dict.get('severity', 'medium'),
                    source=f"task:{agent_id}",
                    context="サブエージェント出力から自動検出",
                    matched_pattern=bug_dict.get('pattern', ''),
                )
                result = register_bug(bug_info)
                if result.success:
                    registered_count += 1
                    output_lines.append(f"[BUG_REGISTERED] {result.bug_id} を {result.queue_file} に登録")
                elif result.duplicate_of:
                    output_lines.append(f"[BUG_DUPLICATE] {result.duplicate_of} と重複のため登録スキップ")

            if registered_count > 0:
                output_lines.append(f"[BUG_DETECTED] {len(bugs)}件検出、{registered_count}件を自動登録")
            elif len(bugs) > 0:
                output_lines.append(f"[BUG_DETECTED] {len(bugs)}件検出（重複のため登録なし）")
    except ImportError as ie:
        log_error(f"bug_detector/bug_queue_writer import error: {ie}")
    except Exception as e:
        log_error(f"バグ検知エラー: {e}")

    # 設計決定自動検出・記録（2026-01-27: 設計決定自動記録システム）
    try:
        from decision_detector import detect_decisions, record_decision
        decisions = detect_decisions(task_output, source=f"task:{agent_id}")
        if decisions:
            recorded_count = 0
            for decision in decisions:
                record_id = record_decision(decision)
                if record_id:
                    recorded_count += 1
            if recorded_count > 0:
                output_lines.append(f"[DECISION_RECORDED] {recorded_count}件の設計決定を自動記録")
    except ImportError as ie:
        log_error(f"decision_detector import error: {ie}")
    except Exception as e:
        log_error(f"設計決定検知エラー: {e}")

    # === Critical Quality Auditor 検証 (Phase 2: BC-005) ===
    # 既存チェックより後に実行し、最終判断を下す
    # CRITICAL検出時は他の判定に関わらずブロック
    critic_lines, critic_block = check_quality_audit(task_output, agent_id)
    if critic_lines:
        output_lines.extend(critic_lines)
    if critic_block:
        should_block = True  # 強制ブロック

    # === CRITICAL-014: タスク変更検出・検証 ===
    # サブエージェントによるファイル変更を検出し、ポリシー検証を実行
    session_id = input_data.get("session_id", "unknown")
    change_lines, change_block = detect_and_validate_changes(
        task_output, agent_id, session_id
    )
    if change_lines:
        output_lines.extend(change_lines)
    if change_block:
        should_block = True

    # === IMPROVE-003: Phase完了検出・テスト自動実行 ===
    # サブエージェント出力からPhase完了を検出し、自動テスト実行
    if PHASE_COMPLETION_AVAILABLE:
        try:
            phase_lines, phase_block = check_phase_completion_in_output(
                task_output, agent_id
            )
            if phase_lines:
                output_lines.extend(phase_lines)
            if phase_block:
                should_block = True
        except Exception as e:
            log_error(f"Phase completion check error: {e}")

    # === BUG-008: コンプライアンス検知・是正 ===
    # サブエージェント出力から違反パターンを検知し、是正指示を注入
    # 注意: should_blockは変更しない（exit_code=0を維持）
    if COMPLIANCE_CHECKER_AVAILABLE:
        try:
            violations = detect_violations(task_output)
            if violations:
                compliance_lines, had_violations = process_violations(
                    violations, task_output, agent_id, session_id
                )
                if compliance_lines:
                    output_lines.extend(compliance_lines)
                # BUG-008設計: exit_code=0を維持（ブロックしない）
                # had_violations があっても should_block は変更しない
        except Exception as e:
            log_error(f"BUG-008 compliance check error: {e}")

    # IMPROVE-015: 隠しメッセージログに書き込み
    if HOOK_OUTPUT_BRIDGE_AVAILABLE:
        _write_to_hidden_message_log(output_lines, session_id)

    # stdout出力
    if output_lines:
        print("\n".join(output_lines))

    return 2 if should_block else 0


def _write_to_hidden_message_log(output_lines: List[str], session_id: str) -> None:
    """
    IMPROVE-015: 隠しメッセージログに書き込み

    HookOutputWriterを使用して、post_taskフック出力をログファイルに書き込む。
    これにより、HiddenMessageMonitorでサブエージェント出力も監視可能になる。

    Args:
        output_lines: フック出力行のリスト
        session_id: セッションID
    """
    global _hook_output_writer

    if not HOOK_OUTPUT_BRIDGE_AVAILABLE:
        return

    # セッションIDを取得（引数優先、なければ共通関数でフォールバック）
    effective_session_id = session_id if session_id and session_id != "unknown" else None
    if not effective_session_id:
        effective_session_id = resolve_session_id(BASE_PATH)
    if not effective_session_id:
        return

    # Writerを初期化（一度だけ）
    if _hook_output_writer is None:
        _hook_output_writer = HookOutputWriter(
            session_id=effective_session_id,
            source='post_task'
        )

    # タグパターン
    tag_pattern = re.compile(r'^\[([A-Z][A-Z0-9_:-]*)\]\s*(.*)$')

    # 各行を書き込み
    for line in output_lines:
        if not line:
            continue

        match = tag_pattern.match(line)
        if match:
            tag = f'[{match.group(1)}]'
            message = match.group(2).strip()

            # タグの優先度を判定
            if tag in ('[HOOK-FAILED]', '[BLOCKED]', '[VIOLATION]', '[ERROR]', '[CRITICAL]',
                       '[COMPLETION-BLOCKED]', '[TASK-VALIDATION-BLOCKED]', '[QUALITY_AUDIT:BLOCK]'):
                priority = 'HIGH'
            elif tag in ('[HOOK-SUCCESS]', '[OK]', '[DEBUG]', '[INFO]', '[TASK-VALIDATION-PASS]'):
                priority = 'LOW'
            else:
                priority = 'MEDIUM'

            _hook_output_writer.write_message(tag, message, priority)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # フェールセーフ: エラーを記録してもブロックしない
        if FAILSAFE_AVAILABLE:
            log_hook_error("PostToolUse", "post_task.py", e, os.getcwd())
        else:
            print(f"[HOOK FAILSAFE] post_task.py エラー: {e}", file=sys.stderr)
        sys.exit(0)  # ブロックしない
