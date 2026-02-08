#!/usr/bin/env python3
"""
ロールベースアクセス制御（RBAC）エンフォースメント - CRITICAL-013

Monitor/PMOなどの監視系ロールがsrc/やscripts/を直接編集することを
ブロックし、専門家へのデリゲーションを強制する。

Usage:
    from monitor_enforcement import enforce_role_restriction

    allowed, messages = enforce_role_restriction(file_path)
    if not allowed:
        print("\\n".join(messages))
        return 2  # ブロック

BUG-025: violation-history.md への自動追記機能を追加
"""

import json
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from chaincrew.paths import get_project_root

# BUG-025: violation_history_writer のインポート
try:
    from chaincrew.validation.violation_history_writer import (
        append_violation,
        ViolationRecord,
    )
    VIOLATION_HISTORY_AVAILABLE = True
except ImportError:
    VIOLATION_HISTORY_AVAILABLE = False

# パス設定
BASE_PATH = get_project_root()
CURRENT_AGENT_FILE = BASE_PATH / "data" / "session" / "current_agent.json"
VIOLATIONS_LOG_FILE = BASE_PATH / "logs" / "enforcement" / "violations.json"

# バイパス用環境変数
BYPASS_ENV_VAR = "CHAINCREW_BYPASS_ENFORCEMENT"

# セッションID（プロセス起動ごとに一意）
SESSION_ID = str(uuid.uuid4())[:8]


# =========================================
# T-001: RBAC設計 - ロール制限定義
# =========================================

ROLE_RESTRICTIONS: Dict[str, Dict] = {
    "system-monitor": {
        "forbidden_paths": ["src/", "scripts/"],
        "allowed_paths": ["status/", "docs/", "config/"],
        "action": "block",  # exit(2)
        "reason": "system-monitor の役割は監視・報告であり、直接実装は禁止されています",
    },
    "pmo-director": {
        "forbidden_paths": ["src/"],
        "allowed_paths": ["status/", "docs/"],
        "action": "block",
        "reason": "pmo-director の役割はプロジェクト管理であり、直接実装は禁止されています",
    },
}


# =========================================
# T-002: エンフォースメント関数
# =========================================

def get_current_agent_role() -> Optional[str]:
    """
    current_agent.jsonからロールを取得

    Returns:
        エージェントロール文字列（例: "system-monitor"）またはNone
    """
    if not CURRENT_AGENT_FILE.exists():
        return None

    try:
        data = json.loads(CURRENT_AGENT_FILE.read_text(encoding='utf-8'))
        return data.get("agent_role")
    except (json.JSONDecodeError, IOError, OSError):
        return None


def is_path_forbidden(role: str, file_path: str) -> Tuple[bool, Optional[str]]:
    """
    指定されたロールに対してパスが禁止されているか判定

    Args:
        role: エージェントロール
        file_path: チェック対象のファイルパス

    Returns:
        Tuple[禁止されているか, 禁止理由またはNone]
    """
    restrictions = ROLE_RESTRICTIONS.get(role)
    if not restrictions:
        return False, None

    # 相対パスに変換（BASE_PATHからの相対パス）
    try:
        rel_path = str(Path(file_path).relative_to(BASE_PATH))
    except ValueError:
        # BASE_PATH外のファイルはそのまま使用
        rel_path = file_path

    # 許可パスを先にチェック（許可パスに含まれていれば禁止しない）
    for allowed in restrictions.get("allowed_paths", []):
        if rel_path.startswith(allowed):
            return False, None

    # 禁止パスをチェック
    for forbidden in restrictions.get("forbidden_paths", []):
        if rel_path.startswith(forbidden):
            return True, restrictions.get("reason", "禁止されたパスです")

    return False, None


def check_bypass() -> Tuple[bool, str]:
    """
    CHAINCREW_BYPASS_ENFORCEMENT環境変数チェック

    Returns:
        Tuple[バイパスがアクティブか, バイパスタイプ]
    """
    env_value = os.environ.get(BYPASS_ENV_VAR, "").lower()
    if env_value in ("1", "true", "yes"):
        return True, "env_var"
    return False, "none"


# =========================================
# T-005: 監査ログ実装
# =========================================

def log_violation(
    agent_role: str,
    file_path: str,
    action: str,
    bypass_used: bool = False
) -> None:
    """
    違反を監査ログに記録

    Args:
        agent_role: エージェントロール（例: "system-monitor"）
        file_path: 違反対象ファイルパス
        action: 実行されたアクション（"blocked" or "bypassed"）
        bypass_used: バイパスが使用されたか
    """
    log_entry = {
        "timestamp": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "agent_role": agent_role,
        "file_path": file_path,
        "action": action,
        "bypass_used": bypass_used,
        "session_id": SESSION_ID
    }

    # ログディレクトリを確保
    VIOLATIONS_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

    # 既存のログを読み込み（存在しなければ空リスト）
    violations: List[Dict] = []
    if VIOLATIONS_LOG_FILE.exists():
        try:
            content = VIOLATIONS_LOG_FILE.read_text(encoding='utf-8')
            if content.strip():
                data = json.loads(content)
                # Handle both old format (list) and new format (dict with entries)
                if isinstance(data, list):
                    violations = data
                elif isinstance(data, dict) and "entries" in data:
                    violations = data["entries"]
                else:
                    violations = []
        except (json.JSONDecodeError, IOError):
            violations = []

    # 新しいエントリを追加
    violations.append(log_entry)

    # ファイルに書き込み（新しい形式で保存）
    try:
        VIOLATIONS_LOG_FILE.write_text(
            json.dumps(violations, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )
    except IOError:
        # ログ書き込み失敗はサイレントに無視（本体処理に影響させない）
        pass


def enforce_role_restriction(file_path: str) -> Tuple[bool, List[str]]:
    """
    ロール制限を強制するメイン関数

    Args:
        file_path: チェック対象ファイルパス

    Returns:
        Tuple[許可されているか（Falseでブロック）, 出力メッセージのリスト]
    """
    output: List[str] = []

    # 1. 現在のエージェントロールを取得
    role = get_current_agent_role()
    if not role:
        # ロール未設定：制限なし
        return True, output

    # 2. このロールに制限があるかチェック
    if role not in ROLE_RESTRICTIONS:
        # 制限対象外のロール
        return True, output

    # 3. パスが禁止されているかチェック
    is_forbidden, reason = is_path_forbidden(role, file_path)
    if not is_forbidden:
        return True, output

    # 4. バイパスをチェック
    bypass_active, bypass_type = check_bypass()

    if bypass_active:
        output.append(f"[ROLE-VIOLATION-BYPASS] {role} が {file_path} を編集 (bypass: {bypass_type})")
        # 監査ログ記録（バイパス使用）
        log_violation(role, file_path, "bypassed", bypass_used=True)
        return True, output

    # 5. 監査ログ記録（ブロック）
    log_violation(role, file_path, "blocked", bypass_used=False)

    # 6. ブロック：UX改善されたメッセージを生成（T-006）
    # 表示用の短縮パス
    try:
        display_path = str(Path(file_path).relative_to(BASE_PATH))
    except ValueError:
        display_path = file_path

    output.append("")
    output.append("+" + "=" * 62 + "+")
    output.append("|  [ROLE-VIOLATION-BLOCK]" + " " * 38 + "|")
    output.append(f"|  {role} は {display_path} を編集できません")
    output.append("+" + "-" * 62 + "+")
    output.append(f"|  理由: {reason}")
    output.append("|" + " " * 63 + "|")
    output.append("|  解決方法:" + " " * 52 + "|")
    output.append("|    /assign [タスク内容] で専門家をアサインしてください" + " " * 6 + "|")
    output.append("|" + " " * 63 + "|")
    output.append("|  緊急バイパス（非推奨）:" + " " * 38 + "|")
    output.append(f"|    export {BYPASS_ENV_VAR}=1")
    output.append("+" + "=" * 62 + "+")
    output.append("")

    return False, output


# =========================================
# CLI用エントリポイント（テスト・デバッグ用）
# =========================================

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python monitor_enforcement.py <file_path>")
        print("\nCurrent agent role:", get_current_agent_role())
        print("Bypass active:", check_bypass()[0])
        sys.exit(0)

    test_path = sys.argv[1]
    allowed, messages = enforce_role_restriction(test_path)

    if messages:
        print("\n".join(messages))

    if allowed:
        print(f"[OK] {test_path} is allowed")
        sys.exit(0)
    else:
        sys.exit(2)
