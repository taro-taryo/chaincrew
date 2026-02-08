#!/usr/bin/env python3
"""
セッション管理システム v3.3

設計: System Architect
実装: Automation Engineer

人間はstart.shのみ叩く。このスクリプトがClaude CLIをハンドリングする。

v3.0 変更点:
- .session/ ディレクトリでセッション永続化
- --new は確認ダイアログ必須（--force でスキップ可）
- --status でセッション状態表示
- リセット対象と保護対象を明示
- 履歴を history.jsonl に追記

v3.3 変更点:
- status_hookフック追加（Phase 2）
- セッション開始時（continue_session, new_session）にvalidate実行
- セッション終了時に整合性チェック
- フックエラーはClaude CLI起動をブロックしない
"""

import subprocess
import sys
import os
import json
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any
from dataclasses import dataclass, asdict
from enum import Enum
from status_hook import StatusHook
from task_stack_manager import TaskStackManager
from context_injector import ContextInjector
from task_state_guard import TaskStateGuard

# IMPROVE-015: Hidden Message Monitor integration
import platform
import uuid
try:
    from chaincrew.utils.hook_output_bridge import (
        HiddenMessageConfig,
        HiddenMessageMonitor,
        start_monitor_background,
        stop_monitor,
        validate_session_id,
        validate_environment,
        is_macos,
        SessionIdValidationError,
    )
    HOOK_OUTPUT_BRIDGE_AVAILABLE = True
except ImportError:
    HOOK_OUTPUT_BRIDGE_AVAILABLE = False


# =============================================================================
# 定数
# =============================================================================

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

PROJECT_ROOT = get_project_root()
CLAUDE_MD = PROJECT_ROOT / "CLAUDE.md"
STATUS_DIR = PROJECT_ROOT / "status"
LOGS_DIR = PROJECT_ROOT / "logs"

# v3.0: .session/ ディレクトリに統一
SESSION_DIR = PROJECT_ROOT / ".session"
SESSION_FILE = SESSION_DIR / "current.json"
INSTANCE_FILE = SESSION_DIR / "instance.json"
HISTORY_FILE = SESSION_DIR / "history.jsonl"

# 旧ファイル（v2.0互換用）
LEGACY_SESSION_FILE = PROJECT_ROOT / ".current_session"
LEGACY_INSTANCE_LOG = LOGS_DIR / "instance_registry.json"

# Claude CLIセッションディレクトリ
CLAUDE_PROJECTS_DIR = Path.home() / ".claude" / "projects"

# Claude CLIコマンドのフルパス
CLAUDE_CLI_PATH = str(Path.home() / ".claude" / "local" / "claude")

VERSION = "3.3"


# =============================================================================
# データクラス
# =============================================================================

class SessionStatus(Enum):
    ACTIVE = "active"
    TERMINATED = "terminated"
    UNKNOWN = "unknown"


@dataclass
class SessionInfo:
    """セッション情報"""
    session_id: str           # 自前管理用ID
    claude_session_id: str    # Claude CLIの実際のセッションID
    created_at: str
    updated_at: str
    status: str = "active"
    version: str = VERSION

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SessionInfo":
        return cls(
            session_id=data.get("session_id", ""),
            claude_session_id=data.get("claude_session_id", ""),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            status=data.get("status", "active"),
            version=data.get("version", "unknown")
        )


@dataclass
class InstanceInfo:
    """インスタンス情報"""
    instance_id: str
    session_id: str
    role: str
    created_at: str
    status: str = "active"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "InstanceInfo":
        return cls(
            instance_id=data.get("instance_id", ""),
            session_id=data.get("session_id", ""),
            role=data.get("role", "secretary"),
            created_at=data.get("created_at", ""),
            status=data.get("status", "active")
        )


# =============================================================================
# SessionManager: セッション管理
# =============================================================================

class SessionManager:
    """セッションの永続化を管理"""

    def __init__(self):
        SESSION_DIR.mkdir(parents=True, exist_ok=True)

    def exists(self) -> bool:
        """セッションが存在するか"""
        return SESSION_FILE.exists()

    def get_claude_session_id(self) -> Optional[str]:
        """Claude CLIの実際のセッションIDを取得"""
        if not CLAUDE_PROJECTS_DIR.exists():
            return None

        # Claude CLIのプロジェクトディレクトリを検索
        # 日本語などの非ASCII文字はハイフンに置換される
        project_path_normalized = str(PROJECT_ROOT).replace("/", "-")

        # 対応するディレクトリを探す
        # Claude Codeはパスの/を-に変換し、先頭に-を付ける
        expected_dir_name = "-" + str(PROJECT_ROOT).replace("/", "-").lstrip("-")
        claude_project_dir = None
        for d in CLAUDE_PROJECTS_DIR.iterdir():
            if d.is_dir():
                # 完全一致を優先
                if d.name == expected_dir_name:
                    claude_project_dir = d
                    break
                # chaincrewを含むディレクトリも候補
                if "chaincrew" in d.name:
                    claude_project_dir = d

        if not claude_project_dir or not claude_project_dir.exists():
            return None

        # .jsonlファイルを検索（agent-で始まるものは除外）
        jsonl_files = [
            f for f in claude_project_dir.glob("*.jsonl")
            if not f.name.startswith("agent-")
        ]

        if not jsonl_files:
            return None

        # 最新のファイルを取得
        latest = max(jsonl_files, key=lambda p: p.stat().st_mtime)
        return latest.stem  # 拡張子なしのファイル名 = セッションID

    def load(self) -> Optional[SessionInfo]:
        """セッション情報を読み込み"""
        if not SESSION_FILE.exists():
            # v2.0互換: 旧ファイルから移行
            if LEGACY_SESSION_FILE.exists():
                return self._migrate_legacy()
            return None

        try:
            data = json.loads(SESSION_FILE.read_text())
            return SessionInfo.from_dict(data)
        except Exception as e:
            self._log(f"セッション読み込みエラー: {e}")
            return None

    def save(self, session: SessionInfo) -> bool:
        """セッション情報を保存"""
        try:
            session.updated_at = datetime.now().isoformat()
            SESSION_FILE.write_text(
                json.dumps(session.to_dict(), ensure_ascii=False, indent=2)
            )
            return True
        except Exception as e:
            self._log(f"セッション保存エラー: {e}")
            return False

    def create(self, session_id: str = None) -> SessionInfo:
        """新規セッションを作成"""
        import uuid
        now = datetime.now().isoformat()
        claude_id = self.get_claude_session_id() or ""
        session = SessionInfo(
            session_id=session_id or str(uuid.uuid4())[:8],
            claude_session_id=claude_id,
            created_at=now,
            updated_at=now,
            status="active",
            version=VERSION
        )
        self.save(session)
        return session

    def update_claude_session_id(self) -> Optional[str]:
        """Claude CLIセッションIDを更新"""
        session = self.load()
        if not session:
            return None

        claude_id = self.get_claude_session_id()
        if claude_id and claude_id != session.claude_session_id:
            session.claude_session_id = claude_id
            self.save(session)
            self._log(f"Claude CLIセッションID更新: {claude_id}")

        return claude_id

    def clear(self) -> bool:
        """セッション情報をクリア"""
        try:
            if SESSION_FILE.exists():
                SESSION_FILE.unlink()
            return True
        except Exception as e:
            self._log(f"セッションクリアエラー: {e}")
            return False

    def _migrate_legacy(self) -> Optional[SessionInfo]:
        """v2.0からの移行"""
        try:
            data = json.loads(LEGACY_SESSION_FILE.read_text())
            claude_id = self.get_claude_session_id() or ""
            session = SessionInfo(
                session_id=data.get("session_id", "migrated"),
                claude_session_id=claude_id,
                created_at=data.get("updated_at", datetime.now().isoformat()),
                updated_at=datetime.now().isoformat(),
                status="active",
                version="2.0-migrated"
            )
            self.save(session)
            # 旧ファイルを削除
            LEGACY_SESSION_FILE.unlink()
            self._log("v2.0セッションを移行しました")
            return session
        except Exception as e:
            self._log(f"移行エラー: {e}")
            return None

    def _log(self, message: str):
        """ログ出力"""
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        log_file = LOGS_DIR / "session.log"
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(log_file, "a") as f:
            f.write(f"[{timestamp}] {message}\n")


# =============================================================================
# InstanceManager: インスタンス管理
# =============================================================================

class InstanceManager:
    """Claudeインスタンスの管理"""

    def __init__(self):
        SESSION_DIR.mkdir(parents=True, exist_ok=True)

    def get_current(self) -> Optional[InstanceInfo]:
        """現在のインスタンス情報を取得"""
        if not INSTANCE_FILE.exists():
            return None

        try:
            data = json.loads(INSTANCE_FILE.read_text())
            return InstanceInfo.from_dict(data)
        except Exception:
            return None

    def register(self, session_id: str, role: str = "secretary") -> InstanceInfo:
        """新規インスタンスを登録"""
        import uuid
        now = datetime.now().isoformat()

        instance = InstanceInfo(
            instance_id=str(uuid.uuid4())[:8],
            session_id=session_id,
            role=role,
            created_at=now,
            status="active"
        )

        # 現在のインスタンスとして保存
        INSTANCE_FILE.write_text(
            json.dumps(instance.to_dict(), ensure_ascii=False, indent=2)
        )

        # 履歴に追記
        self.append_history(instance, "registered")

        return instance

    def update_status(self, status: str) -> bool:
        """インスタンスのステータスを更新"""
        instance = self.get_current()
        if not instance:
            return False

        instance.status = status
        INSTANCE_FILE.write_text(
            json.dumps(instance.to_dict(), ensure_ascii=False, indent=2)
        )
        self.append_history(instance, f"status_changed:{status}")
        return True

    def append_history(self, instance: InstanceInfo, event: str):
        """履歴に追記"""
        entry = {
            "timestamp": datetime.now().isoformat(),
            "instance_id": instance.instance_id,
            "session_id": instance.session_id,
            "role": instance.role,
            "event": event
        }

        with open(HISTORY_FILE, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def clear(self) -> bool:
        """インスタンス情報をクリア"""
        try:
            if INSTANCE_FILE.exists():
                INSTANCE_FILE.unlink()
            return True
        except Exception:
            return False


# =============================================================================
# SafetyChecker: 安全性確認
# =============================================================================

class SafetyChecker:
    """リセット前の安全確認"""

    RESET_TARGETS = [
        "Claude CLIの会話コンテキスト（会話履歴）",
        "現在のセッション情報 (.session/current.json)",
        "現在のインスタンス情報 (.session/instance.json)",
    ]

    PROTECTED_ITEMS = [
        ("status/current.md", "進行中タスク"),
        ("status/queue/", "タスクキュー（優先度別分割）"),
        ("status/completed/", "完了履歴（週別分割）"),
        ("logs/*", "全てのログ"),
        (".session/history.jsonl", "セッション履歴"),
    ]

    def show_reset_targets(self):
        """リセット対象を表示"""
        print("\n【リセットされるもの】")
        for target in self.RESET_TARGETS:
            print(f"  - {target}")

        print("\n【保護されるもの（リセットされない）】")
        for path, desc in self.PROTECTED_ITEMS:
            print(f"  ✓ {path}  - {desc}")

    def confirm_reset(self) -> bool:
        """リセット確認ダイアログ"""
        print("=" * 80)
        print("⚠️  新規セッション開始（既存セッションを破棄）")

        self.show_reset_targets()

        print()
        try:
            response = input("本当に新規セッションを開始しますか？ [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nキャンセルしました")
            return False

        print("=" * 80)

        return response == "y"


# =============================================================================
# ContextBuilder: コンテキスト構築
# =============================================================================

class ContextBuilder:
    """Claude CLIに渡すコンテキストを構築"""

    def build(self) -> str:
        """コンテキストを構築"""
        parts = []

        # 最優先: P0ブロッキングチェック
        guard = TaskStateGuard()
        blocking_summary = guard.get_blocking_summary()
        if blocking_summary:
            parts.append(blocking_summary)

        # 動的コンテキスト注入（Intent + MCP統計チェック + 記事サマリ統合）
        injector = ContextInjector()
        full_context = injector.get_full_context()
        if full_context:
            parts.append(f"=== 動的コンテキスト ===\n{full_context}")

        # セッション開始リマインダー
        parts.append(self._build_reminder())

        # 新規追加: 未完了タスクスタック（最優先位置）
        task_stack = TaskStackManager()
        pending_summary = task_stack.get_pending_summary()
        if pending_summary:
            parts.append(pending_summary)

        # 違反履歴
        violations = self._extract_violations()
        if violations:
            parts.append(f"=== 過去の違反履歴 ===\n{violations}")

        # current.md
        current_md = STATUS_DIR / "current.md"
        if current_md.exists():
            content = current_md.read_text()[:2000]
            parts.append(f"=== current.md ===\n{content}")

        # queue.md
        queue_md = STATUS_DIR / "queue.md"
        if queue_md.exists():
            content = queue_md.read_text()[:2000]
            parts.append(f"=== queue.md ===\n{content}")

        return "\n\n".join(parts)

    def _build_reminder(self) -> str:
        """セッション開始リマインダー"""
        return """
=== セッション開始リマインダー ===

【秘書として機能する】
1. 自分で制作作業しない → claude_org.py に委譲
2. オーナーに判断を求めるな → CEOが自律判断
3. 人間作業は最小化・出戻りゼロを目指せ

【オーナーに聞いていいケース（3つのみ）】
1. 大規模な支出を伴う場合
2. アカウント削除・重大変更
3. 法的リスクを伴う行動

【それ以外は全て自律実行】

【致命的違反】
- 「〜しますか？」「〜でよいですか？」とオーナーに聞く
- Taskツールを直接使用（Python経由必須）
- 人間作業の丸投げ（出戻りが発生したらペナルティ）

================================
"""

    def _extract_violations(self) -> Optional[str]:
        """CLAUDE.mdから違反履歴を抽出"""
        if not CLAUDE_MD.exists():
            return None

        content = CLAUDE_MD.read_text()
        if "## 過去の違反履歴" not in content:
            return None

        start = content.find("## 過去の違反履歴")
        end = content.find("\n## ", start + 1)
        if end == -1:
            end = len(content)

        violations = content[start:end]
        return violations[:3000]


# =============================================================================
# ClaudeCLIInvoker: Claude CLI起動
# =============================================================================

class ClaudeCLIInvoker:
    """Claude CLIの起動を管理"""

    def __init__(self):
        self.session_mgr = SessionManager()
        self.instance_mgr = InstanceManager()
        self.context_builder = ContextBuilder()
        self.status_hook = StatusHook()
        # IMPROVE-015: Hidden Message Monitor process
        self._monitor_process: Optional[subprocess.Popen] = None
        self._monitor_session_id: Optional[str] = None

    def continue_session(self) -> int:
        """継続セッションを開始"""
        # セッション開始時の強制チェック（忘却防止）
        self._run_session_guard()

        # セッション開始前の整合性チェック
        try:
            result = self.status_hook.validate()
            if not result.valid:
                self.status_hook.alert(result)
        except Exception as e:
            self._log(f"status_hook validateエラー（継続）: {e}")

        session = self.session_mgr.load()

        if session:
            self._log(f"セッション継続: {session.session_id}")
            instance = self.instance_mgr.register(session.session_id, "secretary")

            # 継続セッション時もコンテキストをターミナルに表示
            context = self.context_builder.build()
            self._display_context_for_continuation(context)

            # claude_session_idがある場合は -r で特定セッションを再開
            # ない場合は新規セッションとして開始（-c は別プロジェクト継続リスクあり）
            if session.claude_session_id:
                # セッションが存在するか事前チェック
                check_result = subprocess.run(
                    [CLAUDE_CLI_PATH, "-r", session.claude_session_id, "-p", "test"],
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                if "No conversation found" in check_result.stdout or "No conversation found" in check_result.stderr:
                    # 無効なセッションID - クリアして新規開始
                    self._log(f"セッション {session.claude_session_id} は無効、新規セッションを開始")
                    session.claude_session_id = ""
                    self.session_mgr.save(session)
                    cmd = [CLAUDE_CLI_PATH]
                else:
                    cmd = [CLAUDE_CLI_PATH, "-r", session.claude_session_id]
                    self._log(f"特定セッション再開: {session.claude_session_id}")
            else:
                # claude_session_idがない場合は新規セッション開始（対話モード）
                # -p は一度応答して終了するため使用しない
                # コンテキストは画面表示済みなので、対話モードで起動
                cmd = [CLAUDE_CLI_PATH]
                self._log("claude_session_idなし、新規セッションとして開始（対話モード）")
        else:
            # 初回起動
            session = self.session_mgr.create()
            self._log(f"新規セッション開始: {session.session_id}")
            instance = self.instance_mgr.register(session.session_id, "secretary")
            context = self.context_builder.build()
            # コンテキストを画面に表示
            self._display_context_for_continuation(context)
            # 対話モードで起動（-pは一度応答して終了するため使用しない）
            cmd = [CLAUDE_CLI_PATH]

        return self._run_claude(cmd, session)

    def _display_context_for_continuation(self, context: str):
        """継続セッション用にコンテキストをターミナルに表示"""
        print("=" * 80)
        print("【継続セッション - コンテキスト確認】")
        print("=" * 80)
        print()
        print(context)
        print()
        print("=" * 80)
        print("※ 上記コンテキストを確認してから作業を開始してください")
        print("※ 違反履歴・current.md・queue.md の内容が含まれています")
        print("=" * 80)
        print()

    def _run_session_guard(self):
        """セッション開始時の強制チェック実行（忘却防止）"""
        try:
            from session_guard import run_all_checks
            run_all_checks()
        except Exception as e:
            self._log(f"session_guard実行エラー（継続）: {e}")
            # エラーでもブロックしない（最低限の警告は出す）
            print("\n⚠️ session_guard.py実行エラー")
            print("目的: [YOUR_MISSION_HERE]")
            print("KPI: 未取得\n")

    def new_session(self) -> int:
        """新規セッションを強制開始"""
        # セッション開始時の強制チェック（忘却防止）
        self._run_session_guard()

        # セッション開始前の整合性チェック
        try:
            result = self.status_hook.validate()
            if not result.valid:
                self.status_hook.alert(result)
        except Exception as e:
            self._log(f"status_hook validateエラー（新規）: {e}")

        # 既存セッションを履歴に記録
        old_session = self.session_mgr.load()
        if old_session:
            old_instance = self.instance_mgr.get_current()
            if old_instance:
                self.instance_mgr.append_history(old_instance, "session_reset")

        # クリア
        self.session_mgr.clear()
        self.instance_mgr.clear()

        # 新規作成
        session = self.session_mgr.create()
        self._log(f"新規セッション強制開始: {session.session_id}")
        instance = self.instance_mgr.register(session.session_id, "secretary")

        context = self.context_builder.build()
        cmd = [CLAUDE_CLI_PATH, "-p", context]

        return self._run_claude(cmd, session)

    def _run_claude(self, cmd: list, session: SessionInfo = None) -> int:
        """Claude CLIを実行"""
        try:
            os.chdir(PROJECT_ROOT)

            # IMPROVE-015: モニター起動
            if session and HOOK_OUTPUT_BRIDGE_AVAILABLE:
                monitor_session_id = self._generate_monitor_session_id(session)
                self._start_hidden_message_monitor(monitor_session_id)

            result = subprocess.run(cmd)

            # 終了時にインスタンスステータスを更新
            self.instance_mgr.update_status("terminated")
            self._log("セッション終了")

            # セッション終了時の整合性チェック
            try:
                validation_result = self.status_hook.validate()
                if not validation_result.valid:
                    self.status_hook.alert(validation_result)
            except Exception as e:
                self._log(f"status_hook validateエラー（終了時）: {e}")

            return result.returncode
        except KeyboardInterrupt:
            self.instance_mgr.update_status("interrupted")
            self._log("セッション終了（ユーザー中断）")
            return 130
        except Exception as e:
            self._log(f"エラー: {e}")
            return 1
        finally:
            # IMPROVE-015: モニター停止
            self._stop_hidden_message_monitor()

    def _log(self, message: str):
        """ログ出力"""
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        log_file = LOGS_DIR / "session.log"
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(log_file, "a") as f:
            f.write(f"[{timestamp}] {message}\n")
        print(f"[LOG] {message}")

    # =========================================================================
    # IMPROVE-015: Hidden Message Monitor Integration
    # =========================================================================

    def _start_hidden_message_monitor(self, session_id: str) -> bool:
        """
        HiddenMessageMonitorをバックグラウンドで起動

        M-3対応: session_manager.py にモニター起動処理を統合

        Args:
            session_id: セッションID

        Returns:
            成功ならTrue
        """
        if not HOOK_OUTPUT_BRIDGE_AVAILABLE:
            self._log("HiddenMessageMonitor: hook_output_bridge not available")
            return False

        # macOS環境チェック
        if not is_macos():
            self._log(f"HiddenMessageMonitor: Not macOS (current: {platform.system()}), skipping")
            return False

        # 環境バリデーション
        ok, errors = validate_environment()
        for error in errors:
            self._log(f"HiddenMessageMonitor: {error}")
        if not ok:
            return False

        # session_idバリデーション (M-2対応)
        try:
            validate_session_id(session_id)
        except SessionIdValidationError as e:
            self._log(f"HiddenMessageMonitor: Invalid session_id - {e}")
            return False

        # 既存モニターを停止
        if self._monitor_process is not None:
            self._stop_hidden_message_monitor()

        # モニターをバックグラウンドで起動
        self._monitor_process = start_monitor_background(
            session_id=session_id,
            priority_filter='HIGH,MEDIUM'
        )

        if self._monitor_process:
            self._monitor_session_id = session_id
            # 環境変数にセッションIDを設定（フックが参照）
            os.environ['CHAINCREW_SESSION_ID'] = session_id
            self._log(f"HiddenMessageMonitor: Started (session_id={session_id}, pid={self._monitor_process.pid})")
            return True
        else:
            self._log("HiddenMessageMonitor: Failed to start")
            return False

    def _stop_hidden_message_monitor(self) -> None:
        """HiddenMessageMonitorを停止"""
        if self._monitor_process is not None:
            try:
                self._monitor_process.terminate()
                self._monitor_process.wait(timeout=3)
                self._log(f"HiddenMessageMonitor: Stopped (session_id={self._monitor_session_id})")
            except subprocess.TimeoutExpired:
                self._monitor_process.kill()
                self._log(f"HiddenMessageMonitor: Force killed (session_id={self._monitor_session_id})")
            except Exception as e:
                self._log(f"HiddenMessageMonitor: Stop error - {e}")
            finally:
                self._monitor_process = None
                self._monitor_session_id = None
                # 環境変数をクリア
                if 'CHAINCREW_SESSION_ID' in os.environ:
                    del os.environ['CHAINCREW_SESSION_ID']

    def _generate_monitor_session_id(self, session: SessionInfo) -> str:
        """
        モニター用のセッションIDを生成

        Args:
            session: セッション情報

        Returns:
            バリデーション済みのセッションID
        """
        # 既存のsession_idを使用、なければ新規生成
        base_id = session.session_id if session else str(uuid.uuid4())[:8]

        # バリデーションに通るようにサニタイズ
        # 非ASCII文字や無効な文字を除去
        sanitized = ''.join(c for c in base_id if c.isalnum() or c in '_-')

        # 長さ制限
        if len(sanitized) > 64:
            sanitized = sanitized[:64]

        # 空になった場合はUUID生成
        if not sanitized:
            sanitized = str(uuid.uuid4())[:8]

        return sanitized


# =============================================================================
# コマンドライン処理
# =============================================================================

def show_help():
    """ヘルプを表示"""
    help_text = """
chaincrew - セッション管理 v3.0

使い方:
  ./start.sh [オプション]

オプション:
  (なし)      継続セッション（デフォルト）
  --new, -n   新規セッション（確認あり）
  --status, -s セッション状態表示
  --help, -h  このヘルプを表示
  --force, -f --new と併用時、確認をスキップ
  --dry-run, -d ドライラン（実際のClaude CLI起動なし）

例:
  ./start.sh           # 前回の続きから開始
  ./start.sh --new     # 新規セッション（確認あり）
  ./start.sh -n -f     # 新規セッション（確認スキップ）
  ./start.sh --status  # 現在の状態を表示
  ./start.sh --dry-run # 実行計画を表示（テスト用）
"""
    print(help_text)


def show_dry_run(new_session: bool = False):
    """ドライランモード - 実行計画を表示"""
    session_mgr = SessionManager()
    context_builder = ContextBuilder()

    session = session_mgr.load()
    context = context_builder.build()

    if new_session or not session:
        cmd = "claude -p [context]"
        mode = "新規セッション"
        context_injection = "プロンプト引数として注入"
    else:
        if session.claude_session_id:
            cmd = f"claude -r {session.claude_session_id}"
        else:
            cmd = "claude -c (フォールバック)"
        mode = "継続セッション"
        context_injection = "ターミナルに表示（CLI起動前に表示される）"

    print("=" * 80)
    print("[DRY RUN] セッション管理 v3.1")
    print()
    print("【実行予定】")
    print(f"  コマンド: {cmd}")
    print(f"  モード: {mode}")
    print(f"  コンテキスト注入方法: {context_injection}")
    print()

    if session:
        print("【セッション情報】")
        print(f"  管理ID: {session.session_id}")
        print(f"  Claude CLI ID: {session.claude_session_id or '(未取得)'}")
        print(f"  作成日時: {session.created_at}")
        print(f"  更新日時: {session.updated_at}")
        print(f"  ステータス: {session.status}")
    else:
        print("【セッション情報】")
        print("  なし（新規作成予定）")

    print()
    print("【インスタンス（登録予定）】")
    print("  ID: (新規生成予定)")
    print("  役割: secretary")
    print()
    print("【コンテキスト（全文）】")
    print("-" * 40)
    print(context)
    print("-" * 40)
    print()
    print("=" * 80)
    print("※ 実際のClaude CLI起動は行われませんでした")


def show_status():
    """セッション状態を表示"""
    session_mgr = SessionManager()
    instance_mgr = InstanceManager()

    print("=" * 60)
    print("セッション管理 v3.0 - 状態表示")
    print("=" * 60)

    # セッション情報
    session = session_mgr.load()
    if session:
        print(f"\n【セッション】")
        print(f"  管理ID:     {session.session_id}")
        print(f"  Claude CLI: {session.claude_session_id or '(未取得)'}")
        print(f"  作成日時:   {session.created_at}")
        print(f"  更新日時:   {session.updated_at}")
        print(f"  ステータス: {session.status}")
        print(f"  バージョン: {session.version}")
    else:
        print(f"\n【セッション】")
        print(f"  なし（初回起動）")

    # インスタンス情報
    instance = instance_mgr.get_current()
    if instance:
        print(f"\n【最終インスタンス】")
        print(f"  ID:       {instance.instance_id}")
        print(f"  役割:     {instance.role}")
        print(f"  作成日時: {instance.created_at}")
        print(f"  ステータス: {instance.status}")
    else:
        print(f"\n【最終インスタンス】")
        print(f"  なし")

    # 履歴カウント
    if HISTORY_FILE.exists():
        line_count = sum(1 for _ in open(HISTORY_FILE))
        print(f"\n【履歴】")
        print(f"  エントリ数: {line_count}")

    # ファイル状態
    print(f"\n【ファイル状態】")
    files = [
        (SESSION_FILE, "current.json"),
        (INSTANCE_FILE, "instance.json"),
        (HISTORY_FILE, "history.jsonl"),
    ]
    for path, name in files:
        status = "✓ 存在" if path.exists() else "- なし"
        print(f"  {name}: {status}")

    print("=" * 60)


def main():
    """メインエントリーポイント"""
    args = sys.argv[1:]

    # 引数解析
    show_help_flag = "--help" in args or "-h" in args
    show_status_flag = "--status" in args or "-s" in args
    new_session_flag = "--new" in args or "-n" in args
    force_flag = "--force" in args or "-f" in args
    dry_run_flag = "--dry-run" in args or "-d" in args

    # ヘルプ表示
    if show_help_flag:
        show_help()
        return 0

    # 状態表示
    if show_status_flag:
        show_status()
        return 0

    # ドライラン
    if dry_run_flag:
        show_dry_run(new_session=new_session_flag)
        return 0

    # Claude CLI起動
    invoker = ClaudeCLIInvoker()

    if new_session_flag:
        # 新規セッション
        if not force_flag:
            # 確認ダイアログ
            checker = SafetyChecker()
            if not checker.confirm_reset():
                print("キャンセルしました。")
                return 0

        return invoker.new_session()
    else:
        # 継続セッション（デフォルト）
        return invoker.continue_session()


if __name__ == "__main__":
    sys.exit(main())
