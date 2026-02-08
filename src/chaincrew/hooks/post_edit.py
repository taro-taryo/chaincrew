#!/usr/bin/env python3
"""
PostToolUse フック - Edit/Write後の自動処理

Claude Codeのフック機能により、Edit/Write実行後に自動実行。
- ファイル変更をログに記録
- 変更をステージング
- 一定間隔でコミット
- エージェントロール制限の強制（CRITICAL-007）

stdin: フック入力（JSON）
  {
    "session_id": "...",
    "tool_name": "Edit",
    "tool_input": {"file_path": "...", ...},
    "tool_result": {...}
  }
"""

import fnmatch
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple

# フェールセーフモジュール（絶対パスでインポート）
HOOK_SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOK_SCRIPT_DIR))
try:
    from hook_failsafe import log_hook_error
    FAILSAFE_AVAILABLE = True
except ImportError:
    FAILSAFE_AVAILABLE = False

# Checkpoint Manager インポート（CRITICAL-005対応）
try:
    from checkpoint import get_checkpoint_manager
    CHECKPOINT_AVAILABLE = True
except ImportError:
    CHECKPOINT_AVAILABLE = False

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
LOGS_PATH = BASE_PATH / "logs" / "file_changes"
COMMIT_TRACKER = Path("/tmp/claude_last_commit.txt")
SESSION_TASKS_FILE = BASE_PATH / "data" / "session" / "session_tasks.json"
UNTESTED_FILES_TRACKER = BASE_PATH / "data" / "session" / "untested_files.json"

# エージェントエンフォースメント関連（CRITICAL-007）
CURRENT_AGENT_FILE = BASE_PATH / "data" / "session" / "current_agent.json"
ENFORCEMENT_LOG = BASE_PATH / "logs" / "enforcement" / "violations.json"
AGENT_RULES_FILE = BASE_PATH / "config" / "rules" / "agent-rules.json"
BYPASS_ENV_VAR = "CHAINCREW_BYPASS_ENFORCEMENT"

# ディレクトリルール関連（TASK-DIR-001）
DIRECTORY_RULES_FILE = BASE_PATH / "config" / "rules" / "directory-rules.json"
DIRECTORY_RULES_LOG = BASE_PATH / "logs" / "enforcement" / "directory-rules"
DIRECTORY_RULES_BYPASS_ENV = "SKIP_DIRECTORY_RULES"
DIRECTORY_RULES_BYPASS_FILE = BASE_PATH / ".skip_directory_rules"

# BUG-002: pending_assign違反チェック
PENDING_ASSIGN_FILE = BASE_PATH / "data" / "state" / "pending_assign.json"
PENDING_ASSIGN_VIOLATION_LOG = BASE_PATH / "logs" / "enforcement" / "pending_assign_violations.jsonl"

# TASK-001: 現在のタスクコンテキスト記録ファイル
CURRENT_TASK_FILE = BASE_PATH / "data" / "state" / "current_task.json"

# 自動コミットの間隔（秒）
AUTO_COMMIT_INTERVAL = 300  # 5分

# ログローテーション設定
LOG_RETENTION_DAYS = 7
LOG_MAX_SIZE_MB = 100

# 除外パターン
EXCLUDE_PATTERNS = [
    "/tmp/",
    ".pyc",
    "__pycache__",
    ".git/",
    "node_modules/",
    ".env",
    "credentials",
    "secret",
]

# テストチェック除外パターン（T-001: テスト必須チェックから除外するファイル/ディレクトリ）
TEST_CHECK_EXCLUDE_PATTERNS = [
    "config/",
    "docs/",
    "examples/",
    "data/",
    "status/",
    "logs/",
    "*.md",
    "*.json",
    "*.yaml",
    "*.yml",
    "__init__.py",
    "conftest.py",
    "setup.py",
]

# テストチェックバイパス用環境変数（T-004）
TEST_CHECK_BYPASS_ENV_VAR = "CHAINCREW_BYPASS_TEST_CHECK"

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
    from chaincrew.utils.log_enrichment import get_task_id, get_flow_info, classify_edit_purpose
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


# UX-004v3: 直接書き込み済みタグ（relay関数で重複防止）
_DIRECT_WRITTEN_TAGS = {'[EDIT]', '[EDIT-DIFF]', '[EDIT-CONTENT]'}

_TAG_PATTERN = re.compile(r'^\[([A-Z][A-Z0-9_: -]*)\]\s*(.*)$')


def _write_to_hidden_message_log(output_lines: list) -> None:
    """UX-004v3: stdout出力タグをモニターログファイルにリレーする。"""
    if not HOOK_OUTPUT_AVAILABLE:
        return
    try:
        sid = resolve_session_id(BASE_PATH)
        if not sid:
            return
        w = HookOutputWriter(session_id=sid, source='post_edit')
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
            if tag in ('[ENFORCEMENT_WARNING]', '[TEST-REQUIRED]', '[TEST-FAILED]',
                       '[ERROR]', '[CRITICAL]'):
                priority = 'HIGH'
            elif tag in ('[FILE-CHANGE]', '[TASK-REGISTERED]', '[TEST-PASSED]'):
                priority = 'LOW'
            else:
                priority = 'MEDIUM'
            w.write_message(tag, message, priority)
    except Exception:
        pass


def should_track(file_path: str) -> bool:
    """ファイルを追跡すべきか判定"""
    for pattern in EXCLUDE_PATTERNS:
        if pattern in file_path.lower():
            return False
    return True


# =========================================
# エージェントエンフォースメント機能（CRITICAL-007）
# =========================================

def get_current_agent() -> Optional[str]:
    """
    現在のエージェントロールをセッションコンテキストから取得

    Returns:
        エージェントロール文字列（例: "system-monitor"）またはNone
    """
    if not CURRENT_AGENT_FILE.exists():
        return None

    try:
        data = json.loads(CURRENT_AGENT_FILE.read_text(encoding='utf-8'))
        return data.get("agent_role")
    except Exception:
        return None


def load_agent_rules() -> dict:
    """エージェントルール設定を読み込み"""
    if AGENT_RULES_FILE.exists():
        try:
            return json.loads(AGENT_RULES_FILE.read_text(encoding='utf-8'))
        except Exception:
            pass
    return {}


def is_tool_prohibited_for_agent(
    agent_role: str,
    tool_name: str,
    file_path: str,
    rules_config: dict
) -> Tuple[bool, Optional[dict]]:
    """
    指定されたエージェントに対してツール使用が禁止されているか確認

    Args:
        agent_role: エージェントのロール識別子
        tool_name: ツール名（Edit/Write）
        file_path: 対象ファイルパス
        rules_config: ロードされたエージェントルール

    Returns:
        Tuple[禁止されているか, ルール辞書またはNone]
    """
    # エージェントの適用ルールを取得
    overrides = rules_config.get("agent_overrides", {}).get(agent_role)
    if not overrides:
        return False, None

    # 継承されたルールセットをチェック
    for set_id in overrides.get("inherit", []):
        rule_set = rules_config.get("rule_sets", {}).get(set_id, {})
        for rule in rule_set.get("rules", []):
            if rule.get("check_type") == "tool_usage":
                prohibited_tools = rule.get("prohibited_tools", [])
                if tool_name in prohibited_tools:
                    # 除外パターンを先にチェック
                    exclude_patterns = rule.get("exclude_patterns", [])
                    for pattern in exclude_patterns:
                        # パスの正規化（BASE_PATHからの相対パス）
                        try:
                            rel_path = Path(file_path).relative_to(BASE_PATH)
                        except ValueError:
                            rel_path = Path(file_path)
                        if fnmatch.fnmatch(str(rel_path), pattern):
                            return False, None

                    # ファイルパターンをチェック
                    file_patterns = rule.get("file_patterns", [])
                    for pattern in file_patterns:
                        if fnmatch.fnmatch(file_path, f"*{pattern}") or fnmatch.fnmatch(file_path, pattern):
                            return True, rule

    # エージェント固有のルールもチェック
    for rule in overrides.get("specific_rules", []):
        if rule.get("check_type") == "tool_usage":
            prohibited_tools = rule.get("prohibited_tools", [])
            if tool_name in prohibited_tools:
                # 除外パターンを先にチェック
                exclude_patterns = rule.get("exclude_patterns", [])
                for pattern in exclude_patterns:
                    try:
                        rel_path = Path(file_path).relative_to(BASE_PATH)
                    except ValueError:
                        rel_path = Path(file_path)
                    if fnmatch.fnmatch(str(rel_path), pattern):
                        return False, None

                # ファイルパターンをチェック
                file_patterns = rule.get("file_patterns", [])
                for pattern in file_patterns:
                    if fnmatch.fnmatch(file_path, f"*{pattern}") or fnmatch.fnmatch(file_path, pattern):
                        return True, rule

    return False, None


def check_bypass_mechanism() -> Tuple[bool, str]:
    """
    エンフォースメントバイパスがアクティブか確認

    Returns:
        Tuple[バイパスがアクティブか, バイパスタイプ]
    """
    env_value = os.environ.get(BYPASS_ENV_VAR, "").lower()
    if env_value in ("1", "true", "yes"):
        return True, "env_var"
    return False, "none"


def log_enforcement_event(
    agent_role: str,
    tool_name: str,
    file_path: str,
    rule: dict,
    bypassed: bool,
    bypass_type: str,
    session_id: str
) -> None:
    """
    エンフォースメントイベントを監査用にログ記録
    """
    try:
        ENFORCEMENT_LOG.parent.mkdir(parents=True, exist_ok=True)

        if ENFORCEMENT_LOG.exists():
            try:
                log_data = json.loads(ENFORCEMENT_LOG.read_text(encoding='utf-8'))
            except (json.JSONDecodeError, IOError):
                log_data = {"entries": [], "summary": {"total_violations": 0, "total_bypasses": 0}}
        else:
            log_data = {"entries": [], "summary": {"total_violations": 0, "total_bypasses": 0}}

        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "agent_role": agent_role,
            "tool": tool_name,
            "file_path": file_path,
            "rule_id": rule.get("id"),
            "severity": rule.get("severity"),
            "bypassed": bypassed,
            "bypass_type": bypass_type if bypassed else None,
            "session_id": session_id
        }

        log_data["entries"].append(entry)
        log_data["summary"]["total_violations"] += 1
        if bypassed:
            log_data["summary"]["total_bypasses"] += 1

        # 最新200件のみ保持
        if len(log_data["entries"]) > 200:
            log_data["entries"] = log_data["entries"][-200:]

        ENFORCEMENT_LOG.write_text(
            json.dumps(log_data, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )
    except Exception:
        pass  # ログ失敗でワークフローを壊さない


def check_enforcement(tool_name: str, file_path: str, session_id: str) -> List[str]:
    """
    エンフォースメントチェックのメイン関数

    Args:
        tool_name: Edit または Write
        file_path: 対象ファイルパス
        session_id: セッションID

    Returns:
        出力する警告行のリスト
    """
    output = []

    # 1. 現在のエージェントを取得
    agent_role = get_current_agent()
    if not agent_role:
        return output  # ロール未設定、エンフォースメントスキップ

    # 2. ルールをロード
    rules_config = load_agent_rules()
    if not rules_config:
        return output

    # 3. 禁止されているかチェック
    is_prohibited, rule = is_tool_prohibited_for_agent(
        agent_role, tool_name, file_path, rules_config
    )

    if not is_prohibited:
        return output

    # 4. バイパスをチェック
    bypass_active, bypass_type = check_bypass_mechanism()

    # 5. イベントをログ
    log_enforcement_event(
        agent_role, tool_name, file_path, rule, bypass_active, bypass_type, session_id
    )

    # 6. 出力を生成
    if bypass_active:
        output.append(f"[ENFORCEMENT_BYPASS] {agent_role} used {tool_name} on {file_path}")
        output.append(f"  Bypass active ({bypass_type}) - logged for audit")
    else:
        output.append("")
        output.append("[ENFORCEMENT_WARNING] Role violation detected")
        output.append(f"  Agent: {agent_role}")
        output.append(f"  Action: {tool_name} on {file_path}")
        output.append(f"  Rule: {rule.get('id')} - {rule.get('description')}")
        output.append("")
        output.append("[RECOMMENDED ACTION]")
        output.append("  1. Delegate to appropriate specialist subagent via Task tool")
        output.append("  2. Use /assign to form a team for this work")
        output.append("")
        output.append("[EMERGENCY BYPASS]")
        output.append(f"  export {BYPASS_ENV_VAR}=1  # for current session only")
        output.append("")

    return output


# =========================================
# ディレクトリルール強制機能（TASK-DIR-001）
# =========================================

def load_directory_rules() -> dict:
    """
    ディレクトリルール設定を読み込み

    Returns:
        ルール設定の辞書。読み込み失敗時は空の辞書
    """
    if DIRECTORY_RULES_FILE.exists():
        try:
            return json.loads(DIRECTORY_RULES_FILE.read_text(encoding='utf-8'))
        except (json.JSONDecodeError, IOError):
            pass
    return {}


def check_directory_rules_bypass() -> Tuple[bool, str]:
    """
    ディレクトリルールバイパスがアクティブか確認

    Returns:
        Tuple[バイパスがアクティブか, バイパスタイプ]
    """
    # 環境変数チェック
    env_value = os.environ.get(DIRECTORY_RULES_BYPASS_ENV, "").lower()
    if env_value in ("1", "true", "yes"):
        return True, "env_var"

    # バイパスファイルチェック
    if DIRECTORY_RULES_BYPASS_FILE.exists():
        try:
            # ファイル内容を読み込んで有効期限をチェック
            content = json.loads(DIRECTORY_RULES_BYPASS_FILE.read_text(encoding='utf-8'))
            expires_at = content.get("expires_at")
            if expires_at:
                from datetime import datetime
                expire_time = datetime.fromisoformat(expires_at.replace('Z', '+00:00'))
                if datetime.now(timezone.utc) < expire_time:
                    return True, "skip_file"
                # 期限切れの場合はバイパス無効
            else:
                # 期限なしの場合は有効
                return True, "skip_file"
        except (json.JSONDecodeError, IOError, ValueError):
            # ファイルがあれば有効とみなす（単純なマーカーファイル）
            return True, "skip_file"

    return False, "none"


def is_file_in_root(file_path: str) -> bool:
    """
    ファイルがプロジェクトルートに直接作成されているか判定

    Args:
        file_path: チェック対象のファイルパス

    Returns:
        ルート直下の場合True
    """
    try:
        abs_path = Path(file_path).resolve()
        # ファイルの親ディレクトリがBASE_PATHと一致するかチェック
        return abs_path.parent == BASE_PATH
    except Exception:
        return False


def get_file_extension(file_path: str) -> str:
    """ファイル拡張子を取得（小文字）"""
    return Path(file_path).suffix.lower()


def get_file_name(file_path: str) -> str:
    """ファイル名を取得"""
    return Path(file_path).name


def check_directory_rules(file_path: str, session_id: str) -> Tuple[bool, List[str]]:
    """
    ファイルパスがディレクトリルールに違反していないか確認

    Args:
        file_path: チェック対象のファイルパス
        session_id: セッションID

    Returns:
        Tuple[処理を続行できるか, 出力メッセージのリスト]
    """
    output = []

    # 1. ルート直下のファイルのみチェック
    if not is_file_in_root(file_path):
        return True, output

    # 2. ルールを読み込み
    rules = load_directory_rules()
    if not rules:
        return True, output

    # 3. バイパスチェック
    bypass_active, bypass_type = check_directory_rules_bypass()
    if bypass_active:
        output.append(f"[DIRECTORY-RULE-BYPASS] {file_path}")
        output.append(f"  Bypass active ({bypass_type}) - skipping directory rules check")
        return True, output

    file_name = get_file_name(file_path)
    file_ext = get_file_extension(file_path)

    # 4. 許可リストにあるファイルかチェック
    allowed_files = rules.get("root_allowed_files", {}).get("files", [])
    allowed_names = [f.get("name") for f in allowed_files if f.get("name")]
    if file_name in allowed_names:
        return True, output

    # 5. 禁止拡張子チェック
    prohibited_extensions = rules.get("root_prohibited_extensions", {}).get("extensions", [])
    for ext_rule in prohibited_extensions:
        if ext_rule.get("ext") == file_ext:
            # 例外ファイルかチェック
            exceptions = ext_rule.get("exceptions", [])
            if file_name in exceptions:
                return True, output

            # 違反検出
            reason = ext_rule.get("reason", "File should not be in root directory")
            redirect_to = ext_rule.get("redirect_to", "appropriate directory")

            # type_mappingから推奨パスを取得
            recommended_path = get_recommended_path(file_name, rules)
            if not recommended_path:
                recommended_path = redirect_to

            # ログに記録
            log_directory_rule_violation(
                file_path=file_path,
                file_name=file_name,
                reason=reason,
                recommended_path=recommended_path,
                session_id=session_id,
                bypassed=False
            )

            # Phase 1: 警告のみ（exit code 0）
            output.append("")
            output.append("[DIRECTORY-RULE] ルート配置警告")
            output.append(f"  File: {file_name}")
            output.append(f"  Reason: {reason}")
            output.append(f"  Recommended: {recommended_path}{file_name}")
            output.append("")
            output.append("[SUGGESTED ACTION]")
            output.append(f"  mv {file_path} {BASE_PATH / recommended_path / file_name}")
            output.append("")
            output.append("[BYPASS]")
            output.append(f"  export {DIRECTORY_RULES_BYPASS_ENV}=1  # for current session")
            output.append(f"  または touch {DIRECTORY_RULES_BYPASS_FILE}")
            output.append("")

            # Phase 1は警告のみで続行可能
            return True, output

    # 6. type_mappingでファイル名パターンチェック
    type_mappings = rules.get("type_mapping", {}).get("mappings", [])
    for mapping in type_mappings:
        pattern = mapping.get("pattern", "")
        if fnmatch.fnmatch(file_name, pattern):
            recommended_path = mapping.get("recommended_path", "")
            description = mapping.get("description", "")

            # ログに記録
            log_directory_rule_violation(
                file_path=file_path,
                file_name=file_name,
                reason=description,
                recommended_path=recommended_path,
                session_id=session_id,
                bypassed=False
            )

            output.append("")
            output.append("[DIRECTORY-RULE] ファイルタイプ配置警告")
            output.append(f"  File: {file_name}")
            output.append(f"  Type: {mapping.get('type', 'unknown')}")
            output.append(f"  Recommended: {recommended_path}{file_name}")
            output.append("")
            output.append("[SUGGESTED ACTION]")
            output.append(f"  mv {file_path} {BASE_PATH / recommended_path / file_name}")
            output.append("")

            return True, output

    return True, output


def get_recommended_path(file_name: str, rules: dict) -> Optional[str]:
    """
    ファイル名に基づいて推奨パスを取得

    Args:
        file_name: ファイル名
        rules: ルール設定

    Returns:
        推奨パス（見つからない場合はNone）
    """
    type_mappings = rules.get("type_mapping", {}).get("mappings", [])
    for mapping in type_mappings:
        pattern = mapping.get("pattern", "")
        if fnmatch.fnmatch(file_name, pattern):
            return mapping.get("recommended_path")
    return None


def log_directory_rule_violation(
    file_path: str,
    file_name: str,
    reason: str,
    recommended_path: str,
    session_id: str,
    bypassed: bool
) -> None:
    """
    ディレクトリルール違反をログに記録

    Args:
        file_path: 違反ファイルのパス
        file_name: ファイル名
        reason: 違反理由
        recommended_path: 推奨パス
        session_id: セッションID
        bypassed: バイパスされたか
    """
    try:
        DIRECTORY_RULES_LOG.mkdir(parents=True, exist_ok=True)

        log_file = DIRECTORY_RULES_LOG / f"{datetime.now().strftime('%Y-%m-%d')}.jsonl"

        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "file_path": file_path,
            "file_name": file_name,
            "reason": reason,
            "recommended_path": recommended_path,
            "session_id": session_id,
            "bypassed": bypassed,
            "action": "warn"  # Phase 1
        }

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    except Exception:
        pass  # ログ失敗でワークフローを壊さない


# =========================================
# BUG-002: pending_assign違反チェック
# =========================================

def check_pending_assign_violation(
    tool_name: str,
    file_path: str,
    session_id: str
) -> Tuple[List[str], bool]:
    """
    pending_assign状態でEdit/Writeが使われた場合に誘導

    Args:
        tool_name: ツール名（Edit/Write/Bash）
        file_path: 対象ファイルパス
        session_id: セッションID

    Returns:
        Tuple[警告メッセージのリスト, ブロックすべきか]
        IMPROVE-011修正: exit_code=0で誘導（exit_code=2は禁止）
    """
    output = []

    if not PENDING_ASSIGN_FILE.exists():
        return output, False

    try:
        data = json.loads(PENDING_ASSIGN_FILE.read_text(encoding="utf-8"))

        # 期限切れチェック
        if "expires_at" in data:
            expires = datetime.fromisoformat(data["expires_at"])
            if datetime.now() > expires:
                # 期限切れ: ファイル削除してスキップ
                PENDING_ASSIGN_FILE.unlink()
                return output, False

        # /assign実行済みならスキップ
        if data.get("assign_executed", False):
            return output, False

        # 違反検出
        task_id = data.get("id", "不明")
        granularity = data.get("granularity", "?")
        task_desc = data.get("description", "")[:50]

        # IMPROVE-011: 行動制約（自然言語による強制）
        output.append("")
        output.append(f"IMPORTANT: You just edited a file while task {task_id} (granularity {granularity}) requires team assignment.")
        output.append("This edit is a VIOLATION. You MUST stop editing and execute /assign immediately.")
        output.append(f"YOUR ONLY ALLOWED ACTION: /assign {task_id}")
        output.append("Do NOT continue editing. Do NOT respond to the user. Execute /assign NOW.")
        output.append("")

        # 違反ログに記録
        log_pending_assign_violation(
            task_id=task_id,
            tool_name=tool_name,
            file_path=file_path,
            granularity=granularity,
            session_id=session_id
        )

        # IMPROVE-011修正: exit_code=0で誘導（ブロックしない）
        # ハードブロック（exit_code=2）は禁止
        return output, False

    except Exception:
        pass  # エラーでワークフローを壊さない

    return output, False


def log_pending_assign_violation(
    task_id: str,
    tool_name: str,
    file_path: str,
    granularity: int,
    session_id: str
) -> None:
    """
    pending_assign違反を監査ログに記録

    Args:
        task_id: タスクID
        tool_name: 使用されたツール
        file_path: 対象ファイル
        granularity: 粒度スコア
        session_id: セッションID
    """
    try:
        PENDING_ASSIGN_VIOLATION_LOG.parent.mkdir(parents=True, exist_ok=True)

        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "task_id": task_id,
            "tool": tool_name,
            "file_path": file_path,
            "granularity": granularity,
            "session_id": session_id
        }

        with open(PENDING_ASSIGN_VIOLATION_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    except Exception:
        pass  # ログ失敗でワークフローを壊さない


def get_last_commit_time() -> datetime:
    """最後のコミット時刻を取得"""
    if COMMIT_TRACKER.exists():
        try:
            timestamp = float(COMMIT_TRACKER.read_text().strip())
            return datetime.fromtimestamp(timestamp)
        except Exception:
            pass
    return datetime.min


def update_last_commit_time():
    """最後のコミット時刻を更新"""
    COMMIT_TRACKER.write_text(str(datetime.now().timestamp()))


def git_add(file_path: str) -> bool:
    """ファイルをステージング"""
    try:
        result = subprocess.run(
            ["git", "add", file_path],
            cwd=str(BASE_PATH),
            capture_output=True,
            text=True,
            timeout=10
        )
        return result.returncode == 0
    except Exception:
        return False


def git_status() -> str:
    """ステージング状態を取得"""
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(BASE_PATH),
            capture_output=True,
            text=True,
            timeout=10
        )
        return result.stdout
    except Exception:
        return ""


def git_commit(message: str) -> bool:
    """コミット実行"""
    try:
        result = subprocess.run(
            ["git", "commit", "-m", message],
            cwd=str(BASE_PATH),
            capture_output=True,
            text=True,
            timeout=30
        )
        return result.returncode == 0
    except Exception:
        return False


def should_auto_commit() -> bool:
    """自動コミットすべきか判定"""
    last_commit = get_last_commit_time()
    elapsed = (datetime.now() - last_commit).total_seconds()
    return elapsed >= AUTO_COMMIT_INTERVAL


def get_current_task_context() -> Optional[Dict[str, Any]]:
    """現在のタスクコンテキストを読み取る (TASK-001)"""
    try:
        if CURRENT_TASK_FILE.exists():
            data = json.loads(CURRENT_TASK_FILE.read_text(encoding="utf-8"))
            if data.get("task_id"):
                return data
    except (json.JSONDecodeError, OSError):
        pass
    return None


def update_current_task_files(file_path: str) -> None:
    """現在のタスクの変更ファイルリストを更新 (TASK-001)"""
    try:
        if not CURRENT_TASK_FILE.exists():
            return
        data = json.loads(CURRENT_TASK_FILE.read_text(encoding="utf-8"))
        files = data.get("files_modified", [])
        if file_path not in files:
            files.append(file_path)
            data["files_modified"] = files
            CURRENT_TASK_FILE.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
    except (json.JSONDecodeError, OSError):
        pass


def build_auto_commit_message(staged_files: List[str]) -> str:
    """ステージ済みファイルとタスクコンテキストから意味のあるコミットメッセージを生成 (TASK-001)"""
    file_count = len(staged_files)
    task = get_current_task_context()

    # ファイル種別を分類
    purposes = set()
    if LOG_ENRICHMENT_AVAILABLE:
        for line in staged_files:
            fp = line[3:].strip()
            purposes.add(classify_edit_purpose(fp))
    purpose_str = ", ".join(sorted(purposes)) if purposes else "changes"

    if task:
        task_id = task.get("task_id", "")
        summary = task.get("summary", "")
        if summary:
            return f"auto({task_id}): {summary} [{purpose_str}, {file_count} file(s)]"
        return f"auto({task_id}): {purpose_str} — {file_count} file(s)"

    # タスクコンテキストなし — ファイル種別で分類
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"auto: {purpose_str} — {file_count} file(s) at {timestamp}"


def count_lines_changed(tool_input: Dict[str, Any]) -> int:
    """
    変更された行数を推定

    Args:
        tool_input: ツール入力データ

    Returns:
        変更行数（推定）
    """
    if "new_string" in tool_input and "old_string" in tool_input:
        # Edit の場合
        old_lines = len(tool_input.get("old_string", "").split("\n"))
        new_lines = len(tool_input.get("new_string", "").split("\n"))
        return abs(new_lines - old_lines) + min(old_lines, new_lines)
    elif "content" in tool_input:
        # Write の場合
        return len(tool_input.get("content", "").split("\n"))
    return 0


def get_change_type(tool_name: str, file_path: str) -> str:
    """
    変更タイプを判定

    Args:
        tool_name: ツール名（Edit/Write）
        file_path: ファイルパス

    Returns:
        変更タイプ（creation/modification）
    """
    if tool_name == "Write":
        if Path(file_path).exists():
            return "modification"
        return "creation"
    return "modification"


def record_file_change(
    session_id: str,
    tool_name: str,
    file_path: str,
    lines_changed: int,
    change_type: str,
    commit_id: Optional[str] = None
) -> bool:
    """
    ファイル変更をログに記録

    Args:
        session_id: セッションID
        tool_name: ツール名
        file_path: ファイルパス
        lines_changed: 変更行数
        change_type: 変更タイプ
        commit_id: コミットID（オプション）

    Returns:
        成功したかどうか
    """
    try:
        LOGS_PATH.mkdir(parents=True, exist_ok=True)

        log_file = LOGS_PATH / f"{session_id}.json"
        now = datetime.now(timezone.utc)

        # 既存ログを読み込み
        if log_file.exists():
            try:
                log_data = json.loads(log_file.read_text())
            except (json.JSONDecodeError, IOError):
                log_data = {
                    "session_id": session_id,
                    "started_at": now.isoformat(),
                    "changes": [],
                    "summary": {"total_files": 0, "edits": 0, "writes": 0, "commits": 0}
                }
        else:
            log_data = {
                "session_id": session_id,
                "started_at": now.isoformat(),
                "changes": [],
                "summary": {"total_files": 0, "edits": 0, "writes": 0, "commits": 0}
            }

        # 変更を追加
        change_record = {
            "timestamp": now.isoformat(),
            "tool": tool_name,
            "file_path": file_path,
            "lines_changed": lines_changed,
            "change_type": change_type,
            "commit_id": commit_id
        }
        log_data["changes"].append(change_record)

        # サマリー更新
        log_data["summary"]["total_files"] = len(set(
            c["file_path"] for c in log_data["changes"]
        ))
        if tool_name == "Edit":
            log_data["summary"]["edits"] += 1
        elif tool_name == "Write":
            log_data["summary"]["writes"] += 1

        # ファイルに書き込み
        log_file.write_text(
            json.dumps(log_data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        return True
    except Exception as e:
        print(f"[ERROR] ログ記録失敗: {str(e)[:50]}", file=sys.stderr)
        return False


def rotate_old_logs() -> int:
    """
    古いログファイルを削除

    Returns:
        削除したファイル数
    """
    if not LOGS_PATH.exists():
        return 0

    deleted = 0
    cutoff = datetime.now().timestamp() - (LOG_RETENTION_DAYS * 24 * 60 * 60)

    for log_file in LOGS_PATH.glob("*.json"):
        try:
            if log_file.stat().st_mtime < cutoff:
                log_file.unlink()
                deleted += 1
        except Exception:
            pass

    return deleted


def register_session_task(
    session_id: str,
    tool_name: str,
    file_path: str,
    lines_changed: int,
    change_type: str
) -> bool:
    """
    セッション中のタスクを自動登録

    Args:
        session_id: セッションID
        tool_name: ツール名（Edit/Write）
        file_path: 変更ファイルパス
        lines_changed: 変更行数
        change_type: 変更タイプ（creation/modification）

    Returns:
        登録成功したかどうか
    """
    try:
        # ディレクトリ作成
        SESSION_TASKS_FILE.parent.mkdir(parents=True, exist_ok=True)

        # 既存データ読み込み
        if SESSION_TASKS_FILE.exists():
            try:
                tasks_data = json.loads(SESSION_TASKS_FILE.read_text())
            except (json.JSONDecodeError, IOError):
                tasks_data = {"sessions": {}}
        else:
            tasks_data = {"sessions": {}}

        # セッションデータ初期化
        if session_id not in tasks_data["sessions"]:
            tasks_data["sessions"][session_id] = {
                "started_at": datetime.now(timezone.utc).isoformat(),
                "tasks": [],
                "summary": {"files_modified": 0, "total_lines": 0}
            }

        session_data = tasks_data["sessions"][session_id]

        # タスクエントリ作成
        task_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tool": tool_name,
            "file": file_path,
            "lines": lines_changed,
            "type": change_type
        }

        # 重複チェック（同一ファイル・同一ツールの連続操作は統合）
        if session_data["tasks"]:
            last_task = session_data["tasks"][-1]
            if last_task["file"] == file_path and last_task["tool"] == tool_name:
                # 既存エントリを更新
                last_task["lines"] += lines_changed
                last_task["timestamp"] = task_entry["timestamp"]
            else:
                session_data["tasks"].append(task_entry)
        else:
            session_data["tasks"].append(task_entry)

        # サマリー更新
        unique_files = set(t["file"] for t in session_data["tasks"])
        session_data["summary"]["files_modified"] = len(unique_files)
        session_data["summary"]["total_lines"] = sum(
            t["lines"] for t in session_data["tasks"]
        )

        # ファイル書き込み
        SESSION_TASKS_FILE.write_text(
            json.dumps(tasks_data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        return True
    except Exception as e:
        print(f"[ERROR] タスク登録失敗: {str(e)[:50]}", file=sys.stderr)
        return False


def find_test_file(source_path: str) -> Optional[str]:
    """
    ソースファイルに対応するテストファイルを探す

    Args:
        source_path: ソースファイルのパス

    Returns:
        テストファイルのパス（存在する場合）、なければNone
    """
    source = Path(source_path)

    # テストファイル自体は対象外
    if source.name.startswith("test_") or "/tests/" in source_path:
        return source_path  # テストファイル自身を返す

    # Pythonファイル以外は対象外
    if source.suffix != ".py":
        return None

    # 設定ファイル・スクリプト等は除外
    skip_patterns = ["__init__", "conftest", "setup", "config"]
    if any(pat in source.name for pat in skip_patterns):
        return None

    filename = source.stem  # 拡張子なしのファイル名

    # 検索するテストファイルパターン
    test_patterns = [
        # プロジェクトルートからの相対パスで検索
        BASE_PATH / "tests" / f"test_{filename}.py",
        BASE_PATH / "tests" / source.parent.name / f"test_{filename}.py",
        # 同じディレクトリにテストがある場合
        source.parent / f"test_{filename}.py",
    ]

    # ソースがscripts/hooksにある場合
    if "scripts/hooks" in source_path:
        test_patterns.append(BASE_PATH / "tests" / "hooks" / f"test_{filename}.py")

    # ソースがscripts/chaincrewにある場合
    if "scripts/chaincrew" in source_path:
        test_patterns.append(BASE_PATH / "tests" / "chaincrew" / f"test_{filename}.py")

    for test_path in test_patterns:
        if test_path.exists():
            return str(test_path)

    return None


def check_test_exists(file_path: str, session_id: str) -> Tuple[bool, Optional[str]]:
    """
    ソースファイルにテストが存在するかチェックし、
    存在しない場合はトラッカーに記録

    Args:
        file_path: チェック対象ファイル
        session_id: セッションID

    Returns:
        (テスト存在するか, テストファイルパス or None)
    """
    test_file = find_test_file(file_path)

    if test_file:
        return True, test_file

    # テストが存在しない場合、トラッカーに記録
    try:
        UNTESTED_FILES_TRACKER.parent.mkdir(parents=True, exist_ok=True)

        if UNTESTED_FILES_TRACKER.exists():
            try:
                tracker_data = json.loads(UNTESTED_FILES_TRACKER.read_text())
            except (json.JSONDecodeError, IOError):
                tracker_data = {"sessions": {}}
        else:
            tracker_data = {"sessions": {}}

        if session_id not in tracker_data["sessions"]:
            tracker_data["sessions"][session_id] = {
                "started_at": datetime.now(timezone.utc).isoformat(),
                "untested_files": []
            }

        # 重複チェック
        session_files = tracker_data["sessions"][session_id]["untested_files"]
        if file_path not in session_files:
            session_files.append(file_path)

        UNTESTED_FILES_TRACKER.write_text(
            json.dumps(tracker_data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

    except Exception:
        pass

    return False, None


# =========================================
# テスト必須ポリシー機能（ISSUE-010強化）
# =========================================

def should_require_test(file_path: str) -> bool:
    """
    T-002: ファイルがテスト必須かどうかを判定

    Args:
        file_path: チェック対象のファイルパス

    Returns:
        テストが必要な場合True
    """
    # Pythonファイル以外は対象外
    if not file_path.endswith(".py"):
        return False

    # 除外パターンにマッチするか確認
    for pattern in TEST_CHECK_EXCLUDE_PATTERNS:
        if pattern.startswith("*"):
            # ワイルドカードパターン（拡張子など）
            if file_path.endswith(pattern[1:]):
                return False
        elif pattern.endswith("/"):
            # ディレクトリパターン
            if f"/{pattern}" in file_path or file_path.startswith(pattern):
                return False
        else:
            # ファイル名パターン
            if file_path.endswith(f"/{pattern}") or file_path.endswith(pattern):
                return False

    # src/ または scripts/ 配下の実装コードのみテスト必須
    if "/src/" in file_path or "/scripts/" in file_path:
        # テストファイル自体は除外
        if "/tests/" in file_path or Path(file_path).name.startswith("test_"):
            return False
        return True

    return False


def check_test_bypass() -> Tuple[bool, str]:
    """
    T-004: テストチェックバイパスがアクティブか確認

    Returns:
        Tuple[バイパスがアクティブか, バイパス理由]
    """
    env_value = os.environ.get(TEST_CHECK_BYPASS_ENV_VAR, "").lower()
    if env_value in ("1", "true", "yes"):
        return True, "env_var"
    return False, "none"


def run_pytest_for_file(test_file_path: str) -> Tuple[bool, str]:
    """
    T-003: テストファイルに対してpytestを実行

    Args:
        test_file_path: テストファイルのパス

    Returns:
        Tuple[成功/失敗, 出力メッセージ]
    """
    try:
        result = subprocess.run(
            ["python", "-m", "pytest", test_file_path, "-v", "--tb=short"],
            cwd=str(BASE_PATH),
            capture_output=True,
            text=True,
            timeout=60
        )

        if result.returncode == 0:
            return True, f"Tests passed: {test_file_path}"
        else:
            # テスト失敗時はエラー出力を含める
            error_output = result.stdout + result.stderr
            # 出力を適度な長さに制限
            if len(error_output) > 500:
                error_output = error_output[:500] + "..."
            return False, f"Tests failed:\n{error_output}"

    except subprocess.TimeoutExpired:
        return False, f"Test timeout (60s): {test_file_path}"
    except FileNotFoundError:
        return False, "pytest not found. Install with: pip install pytest"
    except Exception as e:
        return False, f"Test execution error: {str(e)[:100]}"


def enforce_test_policy(file_path: str, session_id: str) -> Tuple[bool, List[str]]:
    """
    T-005: テスト必須ポリシーを強制するメイン関数

    Args:
        file_path: チェック対象ファイル
        session_id: セッションID

    Returns:
        Tuple[処理を続行できるか, 出力メッセージのリスト]
    """
    output = []

    # 1. テスト必須かどうかを判定
    if not should_require_test(file_path):
        return True, output

    # 2. バイパスチェック
    bypass_active, bypass_type = check_test_bypass()
    if bypass_active:
        output.append(f"[TEST-CHECK-BYPASS] {file_path}")
        output.append(f"  Bypass active ({bypass_type}) - skipping test requirement")
        return True, output

    # 3. テストファイルの存在チェック
    has_test, test_path = check_test_exists(file_path, session_id)

    if not has_test:
        # テストが存在しない: ブロック
        output.append("")
        output.append("[TEST-REQUIRED] テストなしの変更はブロックされました")
        output.append(f"  File: {file_path}")
        output.append(f"  Required: tests/test_{Path(file_path).stem}.py")
        output.append("")
        output.append("[ACTION REQUIRED]")
        output.append("  1. 対応するテストファイルを作成してください")
        output.append("  2. テストが通ることを確認してから再度編集してください")
        output.append("")
        output.append("[EMERGENCY BYPASS]")
        output.append(f"  export {TEST_CHECK_BYPASS_ENV_VAR}=1  # for current session only")
        output.append("")
        return False, output

    # 4. テストを実行
    test_passed, test_message = run_pytest_for_file(test_path)

    if not test_passed:
        # テスト失敗: ブロック
        output.append("")
        output.append("[TEST-FAILED] テストが失敗したため変更はブロックされました")
        output.append(f"  File: {file_path}")
        output.append(f"  Test: {test_path}")
        output.append("")
        output.append(f"  {test_message}")
        output.append("")
        output.append("[ACTION REQUIRED]")
        output.append("  1. 失敗したテストを修正してください")
        output.append("  2. テストが通ることを確認してから再度編集してください")
        output.append("")
        output.append("[EMERGENCY BYPASS]")
        output.append(f"  export {TEST_CHECK_BYPASS_ENV_VAR}=1  # for current session only")
        output.append("")
        return False, output

    # テスト成功
    output.append(f"[TEST-PASSED] {test_path}")
    return True, output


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
            log_id = logger.start("PostToolUse", "scripts/hooks/post_edit.py", input_data=input_data)
        except Exception:
            pass

    tool_name = input_data.get("tool_name", "")
    tool_input = input_data.get("tool_input", {})
    session_id = input_data.get("session_id", "unknown")
    file_path = tool_input.get("file_path", "")

    if not file_path:
        return 0

    # UX-004v2 + UX-004v3: ファイル編集をモニターログに記録
    if HOOK_OUTPUT_AVAILABLE:
        try:
            sid = resolve_session_id(BASE_PATH)
            if sid:
                w = HookOutputWriter(session_id=sid, source='post_edit')
                # UX-004v3: purpose classification and enriched metadata
                if LOG_ENRICHMENT_AVAILABLE:
                    purpose = classify_edit_purpose(file_path)
                else:
                    purpose = "Edit"
                filename = Path(file_path).name
                display_msg = f"{purpose}: {filename}"
                edit_metadata = {
                    "file_path": file_path,
                }
                if LOG_ENRICHMENT_AVAILABLE:
                    try:
                        tid = get_task_id(BASE_PATH)
                        if tid:
                            edit_metadata['task_id'] = tid
                        edit_metadata['actor'] = 'main'
                        edit_metadata['purpose'] = purpose
                        fi = get_flow_info()
                        if fi:
                            edit_metadata['flow'] = fi
                    except Exception:
                        pass
                w.write_message(
                    '[EDIT]', display_msg, priority='MEDIUM',
                    metadata=edit_metadata
                )

                # 編集内容をそのまま記録
                if tool_name == "Edit":
                    old_str = tool_input.get("old_string", "")
                    new_str = tool_input.get("new_string", "")
                    if old_str or new_str:
                        diff_text = f"--- old\n{old_str}\n+++ new\n{new_str}"
                        w.write_message(
                            '[EDIT-DIFF]', diff_text, priority='LOW',
                            metadata={"file": filename, "type": "edit_diff"}
                        )
                elif tool_name == "Write":
                    content = tool_input.get("content", "")
                    if content:
                        w.write_message(
                            '[EDIT-CONTENT]', content, priority='LOW',
                            metadata={"file": filename, "type": "write_content"}
                        )
        except Exception:
            pass

    # 追跡対象外はスキップ
    if not should_track(file_path):
        return 0

    # 変更情報を計算
    lines_changed = count_lines_changed(tool_input)
    change_type = get_change_type(tool_name, file_path)

    # ロール制限チェック（CRITICAL-013）
    try:
        from monitor_enforcement import enforce_role_restriction

        allowed, role_messages = enforce_role_restriction(file_path)
        if role_messages:
            output.extend(role_messages)
        if not allowed:
            _write_to_hidden_message_log(output)
            print("\n".join(output))
            return 2  # ブロック
    except ImportError:
        pass  # モジュール未インストール時はスキップ

    # エージェントエンフォースメントチェック（CRITICAL-007）
    enforcement_output = check_enforcement(tool_name, file_path, session_id)
    if enforcement_output:
        output.extend(enforcement_output)

    # BUG-003修正: pending_assign違反チェック（ブロッキング）
    pending_assign_output, should_block_assign = check_pending_assign_violation(tool_name, file_path, session_id)
    if pending_assign_output:
        output.extend(pending_assign_output)

    # BUG-030: pending_assign 違反を history.json に記録
    # return 2 の前に配置し、ブロック時も記録を保証
    if COMPLIANCE_CHECKER_AVAILABLE and pending_assign_output:
        try:
            synthetic_violation = [{
                "pattern_id": "solo_implementation",
                "matched": f"Edit/Write during pending_assign: {Path(file_path).name}",
                "severity": "high",
                "category": "team",
                "description": "チーム編成前の単独実装",
            }]
            write_to_violation_history(synthetic_violation, agent_id="", session_id=session_id)
        except Exception:
            pass

    if should_block_assign:
        _write_to_hidden_message_log(output)
        print("\n".join(output))
        return 2  # ハードブロック

    # ディレクトリルールチェック（TASK-DIR-001）
    # Phase 1: 警告のみ（exit code 0で続行可能）
    dir_allowed, dir_output = check_directory_rules(file_path, session_id)
    if dir_output:
        output.extend(dir_output)
    # Phase 2/3 で blocking を有効にする場合は以下をアンコメント:
    # if not dir_allowed:
    #     print("\n".join(output))
    #     return 2  # ブロック

    # ファイル変更ログに記録（新規追加）
    commit_id = None
    if record_file_change(session_id, tool_name, file_path, lines_changed, change_type):
        output.append(f"[FILE-CHANGE] {tool_name}: {file_path}")
        output.append(f"  - lines changed: {lines_changed}")

    # セッションタスクとして登録（ISSUE-007対応）
    if register_session_task(session_id, tool_name, file_path, lines_changed, change_type):
        output.append(f"[TASK-REGISTERED] {file_path}")

    # テスト必須ポリシー強制（ISSUE-010強化: ブロッキング）
    test_allowed, test_output = enforce_test_policy(file_path, session_id)
    if test_output:
        output.extend(test_output)
    if not test_allowed:
        # テストなし or テスト失敗: exit code 2 でブロック
        _write_to_hidden_message_log(output)
        print("\n".join(output))
        return 2

    # 古いログをローテーション（たまに実行）
    if datetime.now().second < 10:  # 10%の確率で実行
        rotate_old_logs()

    # TASK-001: 現在タスクの変更ファイルリストを更新
    update_current_task_files(file_path)

    # ファイルをステージング
    if git_add(file_path):
        # 自動コミット判定
        if should_auto_commit():
            # ステージングされたファイルがあるか確認
            status = git_status()
            staged_files = [line for line in status.split('\n') if line.startswith(('A ', 'M ', 'D '))]

            if staged_files:
                message = build_auto_commit_message(staged_files)

                if git_commit(message):
                    update_last_commit_time()
                    commit_id = get_latest_commit_id()
                    output.append(f"[AUTO-COMMIT] {message}")

                    # ログにコミットIDを更新
                    if commit_id:
                        record_file_change(session_id, tool_name, file_path, 0, "commit", commit_id)

    # UX-004v3: stdout出力をモニターログにリレー
    _write_to_hidden_message_log(output)

    # 出力
    if output:
        print("\n".join(output))

    # チェックポイント保存（CRITICAL-005対応）
    if CHECKPOINT_AVAILABLE:
        try:
            mgr = get_checkpoint_manager()
            mgr.save_checkpoint(
                state={
                    "current_task": None,
                    "modified_files": [file_path],
                    "pending_operations": [],
                    "context_snapshot": {
                        "tool_name": tool_name,
                        "lines_changed": lines_changed,
                        "change_type": change_type
                    }
                },
                hook_source="post_edit",
                tool_name=tool_name,
                file_path=file_path
            )
        except Exception:
            pass  # チェックポイント失敗してもブロックしない

    # ログ完了（オプション）
    if HOOK_LOGGER_AVAILABLE and log_id:
        try:
            logger = get_logger()
            logger.add_check(log_id, "file_change_log", True, "info", f"{file_path}")
            if commit_id:
                logger.add_check(log_id, "auto_commit", True, "info", commit_id)
            stdout_content = "\n".join(output)
            logger.finish(
                log_id,
                status="success",
                exit_code=0,
                output={
                    "stdout_lines": len(output),
                    "tags_detected": HookLogger.extract_tags(stdout_content) if output else [],
                    "file_path": file_path,
                    "lines_changed": lines_changed,
                }
            )
        except Exception:
            pass

    return 0


def get_latest_commit_id() -> Optional[str]:
    """最新のコミットIDを取得"""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(BASE_PATH),
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass
    return None


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # フェールセーフ: エラーを記録してもブロックしない
        if FAILSAFE_AVAILABLE:
            log_hook_error("PostToolUse", "post_edit.py", e, os.getcwd())
        else:
            print(f"[HOOK FAILSAFE] post_edit.py エラー: {e}", file=sys.stderr)
        sys.exit(0)  # ブロックしない
