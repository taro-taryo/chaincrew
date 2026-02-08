#!/usr/bin/env python3
"""
PostToolUse フック - Bash実行後のエラー検知

Claude Codeのフック機能により、Bash実行後に自動実行。
- Bashの出力からエラーパターンを検出
- 検出したエラーを自動でissueとして登録

stdin: フック入力（JSON）
  {
    "session_id": "...",
    "tool_name": "Bash",
    "tool_input": {"command": "...", ...},
    "tool_result": {"stdout": "...", "stderr": "...", "exit_code": ...}
  }

ISSUE-008対応: Bashエラーがバグ自動起票対象外だった問題を修正
"""

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional

# フェールセーフモジュール（絶対パスでインポート）
HOOK_SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOK_SCRIPT_DIR))
try:
    from hook_failsafe import log_hook_error
    FAILSAFE_AVAILABLE = True
except ImportError:
    FAILSAFE_AVAILABLE = False

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
LOGS_PATH = BASE_PATH / "logs" / "bash_errors"

# 終了コードでエラー判定
ERROR_EXIT_CODES = [1, 2, 126, 127, 128, 130, 255]

# 検知対象外のコマンドパターン（誤検知防止）
EXCLUDE_COMMAND_PATTERNS = [
    "pytest",  # テスト実行は失敗しても報告不要
    "test ",   # テストコマンド
    "git status",  # 情報取得系
    "git log",
    "git diff",
    "ls ",
    "cat ",
    "head ",
    "tail ",
    "echo ",
    "grep ",  # 検索系（マッチなしで exit 1 になる）
    "find ",  # 検索系
]

# HookLogger インポート（オプション）
try:
    from hook_logger import get_logger, HookLogger
    HOOK_LOGGER_AVAILABLE = True
except ImportError:
    HOOK_LOGGER_AVAILABLE = False

# HookOutputWriter（UX-004v2: ログ可視化）
try:
    sys.path.insert(0, str(BASE_PATH / "src"))
    from chaincrew.utils.hook_output_bridge import HookOutputWriter, resolve_session_id
    HOOK_OUTPUT_AVAILABLE = True
except ImportError:
    HOOK_OUTPUT_AVAILABLE = False

# UX-004v3: Log enrichment utilities
try:
    from chaincrew.utils.log_enrichment import get_task_id, get_flow_info, classify_bash_purpose
    LOG_ENRICHMENT_AVAILABLE = True
except ImportError:
    LOG_ENRICHMENT_AVAILABLE = False

# BUG-030: compliance_checker 接続
COMPLIANCE_CHECKER_AVAILABLE = False
try:
    from chaincrew.hooks.compliance_checker import write_to_violation_history
    COMPLIANCE_CHECKER_AVAILABLE = True
except ImportError:
    COMPLIANCE_CHECKER_AVAILABLE = False

# BUG-030: pending_assign 状態チェック
PENDING_ASSIGN_FILE = BASE_PATH / "data" / "state" / "pending_assign.json"

# UX-004v3: 直接書き込み済みタグ（relay関数で重複防止）
_DIRECT_WRITTEN_TAGS = {'[BASH]', '[BASH-OUTPUT]', '[BASH-ERROR]'}

_TAG_PATTERN = re.compile(r'^\[([A-Z][A-Z0-9_:-]*)\]\s*(.*)$')


def _write_to_hidden_message_log(output_lines: list) -> None:
    """UX-004v3: stdout出力タグをモニターログファイルにリレーする。"""
    if not HOOK_OUTPUT_AVAILABLE:
        return
    try:
        sid = resolve_session_id(BASE_PATH)
        if not sid:
            return
        w = HookOutputWriter(session_id=sid, source='post_bash')
        for line in output_lines:
            if not line:
                continue
            match = _TAG_PATTERN.match(line)
            if not match:
                continue
            tag = f'[{match.group(1)}]'
            if tag in _DIRECT_WRITTEN_TAGS:
                continue
            message = match.group(2).strip()
            if tag in ('[ERROR]', '[CRITICAL]'):
                priority = 'HIGH'
            elif tag in ('[HOOK-FIRED]', '[HOOK-SUCCESS]'):
                priority = 'LOW'
            else:
                priority = 'MEDIUM'
            w.write_message(tag, message, priority)
    except Exception:
        pass


def should_check_for_bugs(command: str, exit_code: int) -> bool:
    """
    バグ検知を行うべきか判定

    Args:
        command: 実行されたコマンド
        exit_code: 終了コード

    Returns:
        検知すべき場合True
    """
    # 正常終了はスキップ
    if exit_code == 0:
        return False

    # 除外コマンドはスキップ
    command_lower = command.lower()
    for pattern in EXCLUDE_COMMAND_PATTERNS:
        if pattern in command_lower:
            return False

    return True


def extract_error_info(tool_result: Dict[str, Any]) -> Dict[str, Any]:
    """
    ツール結果からエラー情報を抽出

    Args:
        tool_result: Bashツールの結果

    Returns:
        エラー情報辞書
    """
    stdout = tool_result.get("stdout", "")
    stderr = tool_result.get("stderr", "")
    exit_code = tool_result.get("exit_code", 0)

    # ネストしている場合に対応
    if isinstance(tool_result.get("content"), str):
        content = tool_result["content"]
        stdout = content if not stdout else stdout

    return {
        "stdout": stdout,
        "stderr": stderr,
        "exit_code": exit_code,
        "combined_output": f"{stdout}\n{stderr}".strip()
    }


def log_bash_error(
    session_id: str,
    command: str,
    error_info: Dict[str, Any],
    bugs_detected: List[Dict]
) -> bool:
    """
    Bashエラーをログに記録

    Args:
        session_id: セッションID
        command: 実行コマンド
        error_info: エラー情報
        bugs_detected: 検出されたバグリスト

    Returns:
        成功したかどうか
    """
    try:
        LOGS_PATH.mkdir(parents=True, exist_ok=True)

        log_file = LOGS_PATH / f"{datetime.now().strftime('%Y%m%d')}.json"
        now = datetime.now(timezone.utc)

        # 既存ログ読み込み
        if log_file.exists():
            try:
                log_data = json.loads(log_file.read_text())
            except (json.JSONDecodeError, IOError):
                log_data = {"errors": []}
        else:
            log_data = {"errors": []}

        # エラー記録追加
        error_record = {
            "timestamp": now.isoformat(),
            "session_id": session_id,
            "command": command[:500],  # 長いコマンドは切り詰め
            "exit_code": error_info.get("exit_code"),
            "stderr_excerpt": error_info.get("stderr", "")[:500],
            "bugs_detected": len(bugs_detected),
            "bug_descriptions": [b.get("description") for b in bugs_detected]
        }
        log_data["errors"].append(error_record)

        # ファイル書き込み
        log_file.write_text(
            json.dumps(log_data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        return True
    except Exception as e:
        print(f"[ERROR] ログ記録失敗: {str(e)[:50]}", file=sys.stderr)
        return False


def main():
    """メイン処理"""
    output = []

    # stdinからフック入力を読み取り
    try:
        input_data = json.load(sys.stdin)
    except Exception:
        return 0  # 入力なしは正常終了

    # ログ開始（オプション）
    log_id = None
    if HOOK_LOGGER_AVAILABLE:
        try:
            logger = get_logger()
            log_id = logger.start("PostToolUse:Bash", "scripts/hooks/post_bash.py", input_data=input_data)
        except Exception:
            pass

    tool_name = input_data.get("tool_name", "")
    tool_input = input_data.get("tool_input", {})
    tool_result = input_data.get("tool_result", {})
    session_id = input_data.get("session_id", "unknown")

    # Bash以外はスキップ
    if tool_name != "Bash":
        return 0

    command = tool_input.get("command", "")
    if not command:
        return 0

    # UX-004v2 + UX-004v3: コマンド実行をモニターログに記録
    if HOOK_OUTPUT_AVAILABLE:
        try:
            sid = resolve_session_id(BASE_PATH)
            if sid:
                w = HookOutputWriter(session_id=sid, source='post_bash')
                description = tool_input.get("description", "")
                # UX-004v3: purpose classification
                if LOG_ENRICHMENT_AVAILABLE:
                    purpose = classify_bash_purpose(command, description)
                else:
                    purpose = ""
                display_msg = f"{purpose}: {command[:120]}" if purpose else command[:150]
                # UX-004v3: enriched metadata
                bash_metadata = {
                    "raw_command": command[:500],
                }
                if LOG_ENRICHMENT_AVAILABLE:
                    try:
                        tid = get_task_id(BASE_PATH)
                        if tid:
                            bash_metadata['task_id'] = tid
                        bash_metadata['actor'] = 'main'
                        if purpose:
                            bash_metadata['purpose'] = purpose
                        fi = get_flow_info()
                        if fi:
                            bash_metadata['flow'] = fi
                    except Exception:
                        pass
                w.write_message(
                    '[BASH]', display_msg, priority='MEDIUM',
                    metadata=bash_metadata
                )

                # コマンド出力をそのまま記録
                stdout = tool_result.get("stdout", "")
                stderr = tool_result.get("stderr", "")
                if stdout:
                    w.write_message(
                        '[BASH-OUTPUT]', stdout, priority='LOW',
                        metadata={"type": "stdout"}
                    )
                if stderr:
                    w.write_message(
                        '[BASH-ERROR]', stderr, priority='MEDIUM',
                        metadata={"type": "stderr"}
                    )
        except Exception:
            pass

    # =========================================
    # BUG-030: pending_assign 中の Bash 使用を違反記録
    # should_check_for_bugs() の早期リターンより前に配置
    # =========================================
    if COMPLIANCE_CHECKER_AVAILABLE and PENDING_ASSIGN_FILE.exists():
        try:
            pa_data = json.loads(PENDING_ASSIGN_FILE.read_text(encoding="utf-8"))
            if not pa_data.get("assign_executed", False):
                command_lower = command.lower().strip()
                first_token = command_lower.split()[0] if command_lower.split() else ""
                info_commands_prefix = [
                    "git status", "git log", "git diff", "git branch",
                    "git show", "git remote",
                ]
                info_commands_token = [
                    "ls", "cat", "head", "tail", "echo", "pwd",
                    "grep", "rg", "find", "wc", "which", "type",
                    "tree", "file", "du", "df", "env", "printenv",
                    "less", "more",
                ]
                is_info_prefix = any(command_lower.startswith(ic) for ic in info_commands_prefix)
                is_info_token = first_token in info_commands_token

                if not is_info_prefix and not is_info_token:
                    synthetic_violation = [{
                        "pattern_id": "solo_implementation",
                        "matched": f"Bash during pending_assign: {command[:80]}",
                        "severity": "medium",
                        "category": "team",
                        "description": "チーム編成前の単独コマンド実行",
                    }]
                    write_to_violation_history(synthetic_violation, agent_id="", session_id=session_id)
                    output.append(f"IMPORTANT: You ran a command while team assignment is pending. You MUST execute /assign before any other action.")
        except Exception:
            pass

    # エラー情報抽出
    error_info = extract_error_info(tool_result)
    exit_code = error_info.get("exit_code", 0)

    # バグ検知対象か判定
    if not should_check_for_bugs(command, exit_code):
        _write_to_hidden_message_log(output)
        if output:
            print("\n".join(output))
        return 0

    # bug_detectorでエラー検知
    bugs_detected = []
    try:
        from bug_detector import detect_bugs, report_bug

        # stdout + stderr を検査
        combined = error_info.get("combined_output", "")
        bugs = detect_bugs(combined, source=f"bash:{command[:50]}")

        if bugs:
            bugs_detected = bugs
            for bug in bugs:
                if report_bug(bug):
                    output.append(f"[BASH-BUG-REPORTED] {bug.get('description')}")

    except ImportError as ie:
        print(f"[WARN] bug_detector import error: {ie}", file=sys.stderr)
    except Exception as e:
        print(f"[WARN] バグ検知エラー: {e}", file=sys.stderr)

    # エラーをログに記録
    if exit_code != 0 or bugs_detected:
        if log_bash_error(session_id, command, error_info, bugs_detected):
            output.append(f"[BASH-ERROR-LOGGED] exit_code={exit_code}")

    # UX-004v3: stdout出力をモニターログにリレー
    _write_to_hidden_message_log(output)

    # 出力
    if output:
        print("\n".join(output))

    # ログ完了（オプション）
    if HOOK_LOGGER_AVAILABLE and log_id:
        try:
            logger = get_logger()
            logger.add_check(log_id, "bash_error_check", True, "info", f"exit={exit_code}")
            if bugs_detected:
                logger.add_check(log_id, "bugs_reported", True, "info", f"{len(bugs_detected)}件")
            stdout_content = "\n".join(output)
            logger.finish(
                log_id,
                status="success",
                exit_code=0,
                output={
                    "stdout_lines": len(output),
                    "tags_detected": HookLogger.extract_tags(stdout_content) if output else [],
                    "exit_code": exit_code,
                    "bugs_detected": len(bugs_detected),
                }
            )
        except Exception:
            pass

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # フェールセーフ: エラーを記録してもブロックしない
        if FAILSAFE_AVAILABLE:
            log_hook_error("PostToolUse:Bash", "post_bash.py", e, os.getcwd())
        else:
            print(f"[HOOK FAILSAFE] post_bash.py エラー: {e}", file=sys.stderr)
        sys.exit(0)  # ブロックしない
