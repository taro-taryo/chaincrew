#!/usr/bin/env python3
"""
monitor_reader.py - Hook Output Log Reader for /monitor command

UX-004v4: モニターログUX再設計 - 発話者ラベル・反復抑制・表示モード

Usage:
    ./monitor.sh                # リアルタイム監視 (デフォルト)
    ./monitor.sh -v             # 詳細表示 (AI指示・ノイズ含む)
    ./monitor.sh --debug        # 全エントリ (抑制なし)
    ./monitor.sh -q             # エラーとステータスのみ
    ./monitor.sh --list         # セッション一覧
    ./monitor.sh --count 20     # 最新20件

Verbosity levels:
    -q       quiet   : エラー・ステータス変更のみ
    (none)   default : 通常操作 + ブロック + アラート
    -v       verbose : + AI指示・詳細情報・テスト結果
    --debug  debug   : 全エントリ (フック内部状態含む、抑制なし)
"""

import argparse
import json
import os
import re
import select
import subprocess
import sys
import signal
import time
from datetime import datetime
from pathlib import Path


def get_project_root() -> Path:
    """プロジェクトルートを取得"""
    return Path(__file__).resolve().parent.parent


# hook_output_bridgeの共通関数をインポート
try:
    sys.path.insert(0, str(get_project_root() / "src"))
    from chaincrew.utils.hook_output_bridge import resolve_session_id as _resolve_sid
    _BRIDGE_AVAILABLE = True
except ImportError:
    _BRIDGE_AVAILABLE = False


def resolve_session_id(args_session_id: str | None) -> str | None:
    """
    セッションIDを解決（引数優先、なければbridge共通関数に委譲）

    BUG-036: bridge側がファイル優先に変更済みのため、
    重複ロジックを削除してbridge に委譲する。
    """
    if args_session_id:
        return args_session_id

    # bridge経由（BUG-036: ファイル→環境変数の順で解決）
    if _BRIDGE_AVAILABLE:
        sid = _resolve_sid(get_project_root())
        if sid:
            return sid

    # bridgeが使えない場合のフォールバック
    env_session = os.environ.get('CHAINCREW_SESSION_ID') or os.environ.get('SESSION_ID', '')
    if env_session:
        return env_session

    return None


def get_log_dir() -> Path:
    """ログディレクトリのパスを返す"""
    return Path.home() / '.chaincrew' / 'logs' / 'hooks'


def list_sessions() -> None:
    """利用可能なセッション一覧を表示"""
    log_dir = get_log_dir()

    if not log_dir.exists():
        print("Log directory not found:", log_dir)
        return

    log_files = sorted(log_dir.glob('*.log'), key=lambda p: p.stat().st_mtime, reverse=True)

    if not log_files:
        print("No log files found.")
        print(f"Directory: {log_dir}")
        return

    current_session = resolve_session_id(None)

    print("=" * 60)
    print("Available Sessions")
    print("=" * 60)
    print()
    print(f"{'#':<3} {'Session ID':<38} {'Size':>8}  {'Last Modified'}")
    print("-" * 70)

    for i, log_file in enumerate(log_files[:20], 1):
        session_id = log_file.stem
        size = log_file.stat().st_size
        mtime = datetime.fromtimestamp(log_file.stat().st_mtime)

        if size < 1024:
            size_str = f"{size}B"
        elif size < 1024 * 1024:
            size_str = f"{size // 1024}KB"
        else:
            size_str = f"{size // (1024 * 1024)}MB"

        marker = " *" if session_id == current_session else ""
        print(f"{i:<3} {session_id:<38} {size_str:>8}  {mtime.strftime('%Y-%m-%d %H:%M:%S')}{marker}")

    print()
    if current_session:
        print(f"* = Current session ({current_session})")
    print()


# =============================================================================
# Tag Classification (UX-004v4 Section 4.3)
# =============================================================================

# デフォルト非表示 → --verbose で表示 (詳細情報)
NOISE_TAGS = {
    "[STRATEGY_WARN]", "[CONTEXT-INJECTION]",
    "[FILE-CHANGE]",
    "[BYPASS]", "[EMERGENCY BYPASS]",
    "[SUGGESTED ACTION]", "[RECOMMENDED ACTION]",
    "[POST-TASK]", "[TASK-VALIDATION-PASS]", "[BUG_DUPLICATE]",
    "[TEST-PASSED]",
    "[COMPLY]", "[DO-NOT-PROCEED]",
}

# デフォルト非表示 → --show-system で表示 (AI向け指示 + システム状態)
SYSTEM_TAGS = {
    "[PROHIBITED]", "[PENDING-TASK]", "[REASON]",
    "[DIRECTIVE]",
    "[HIGH-COMPLEXITY]", "[PHASE]",
    "[INTEGRITY-VIOLATION]",
}

# デフォルト非表示 → --debug で表示 (フック内部状態)
DEBUG_TAGS = {
    "[HOOK-FIRED]", "[HOOK-SUCCESS]", "[CTX]",
    "[CUMULATIVE-BLOCK]",
    "[DECOMPOSITION_HINT]",
}

# --quiet モードで表示するタグ
QUIET_TAGS = {
    "[OWNER-ALERT]", "[ESCALATION]",
    "[BASH-ERROR]", "[BASH-ERROR-LOGGED]",
    "[ENFORCEMENT_WARNING]", "[TEST-FAILED]",
    "[TASK-BLOCKED]",
    "[SESSION-SWITCH]",
    "[FLOW]",
    "[COMPLETION-BLOCKED]",
    "[QUALITY_AUDIT:BLOCK]", "[TASK-VALIDATION-BLOCKED]",
}

# 内容ログタグ（デフォルトでは先頭N文字表示、--verbose で全文表示）
CONTENT_TAGS = {
    "[TASK-PROMPT]", "[TASK-RESULT]",
    "[BASH-OUTPUT]", "[BASH-ERROR]",
    "[EDIT-DIFF]", "[EDIT-CONTENT]",
}

# デフォルト表示時の内容切り詰め文字数
CONTENT_PREVIEW_LEN = 300

# 発話者カラム幅
SPEAKER_WIDTH = 8

# サブエージェント名の短縮マップ
NAME_SHORTENING = {
    "review": "reviewer",
    "execution": "tester",
}

# COMPLY連続グルーピング対象 (--show-system時)
GROUPABLE_TAGS = {"[COMPLY]", "[PROHIBITED]", "[REASON]", "[PENDING-TASK]"}

# 後方互換: 旧DEDUP_TAGS (SuppressionStateに統合済みだが参照用に残す)
DEDUP_TAGS = {
    "[PHASE]",
    "[EDIT]",
}


# =============================================================================
# Speaker Detection (UX-004v4 Section 3)
# =============================================================================

def _extract_agent_name(msg: str) -> str | None:
    """task-notificationメッセージからサブエージェント名を抽出"""
    m = re.search(r'<summary>([^<]+)</summary>', msg)
    if not m:
        return None
    summary = m.group(1).strip()
    m2 = re.search(r'Agent\s+"([^"]+)"', summary)
    if not m2:
        return None
    return _shorten_name(m2.group(1))


def _shorten_name(name: str) -> str:
    """サブエージェント名を短縮"""
    tokens = name.strip().split()
    if not tokens:
        return "agent"
    short = tokens[-1].lower()
    short = NAME_SHORTENING.get(short, short)
    if len(short) > 12:
        short = short[:12]
    return short


def _detect_speaker(entry: dict) -> str:
    """エントリから発話者を判定 (UX-004v4 Section 3.2)"""
    tag = entry.get('tag', '')
    msg = entry.get('message', '')
    metadata = entry.get('metadata', {})

    if tag == '[USER]':
        if '<task-notification>' in msg:
            name = _extract_agent_name(msg)
            return name or 'agent'
        return 'YOU'

    if tag in ('[BASH]', '[EDIT]'):
        return 'AI'

    if tag == '[TASK]':
        actor = metadata.get('actor_display') or metadata.get('actor', '')
        if actor in ('main', 'agent', ''):
            return 'AI'
        return _shorten_name(actor)

    if tag in CONTENT_TAGS:
        return '---'

    if tag in ('[FLOW]', '[SESSION-SWITCH]'):
        return '---'

    return 'SYS'


# =============================================================================
# Message Formatting Helpers
# =============================================================================

def _extract_user_summary(msg: str) -> str:
    """[USER]エントリのメッセージを人間向けに要約"""
    m = re.search(r'<summary>([^<]+)</summary>', msg)
    if m:
        return m.group(1).strip()
    cleaned = re.sub(r'<[^>]+>', '', msg).strip()
    if len(cleaned) > 200:
        cleaned = cleaned[:200] + "..."
    return cleaned if cleaned else msg[:100]


def _extract_task_notification_summary(msg: str) -> tuple:
    """task-notificationから状態とサマリを抽出"""
    status_m = re.search(r'<status>([^<]+)</status>', msg)
    status = status_m.group(1).strip() if status_m else 'completed'
    summary_m = re.search(r'<summary>([^<]+)</summary>', msg)
    if summary_m:
        return status, summary_m.group(1).strip()
    return status, msg[:80]


def _extract_bash_summary(msg: str) -> str:
    """[BASH]エントリのメッセージを簡潔にする"""
    if ': ' in msg:
        parts = msg.split(': ', 1)
        purpose = parts[0]
        if len(purpose) > 5 and not purpose.startswith('/'):
            return purpose
    return msg[:120]


def _truncate(text: str, max_len: int) -> str:
    """テキストを指定文字数で切り詰め"""
    if len(text) <= max_len:
        return text
    return text[:max_len] + f"... ({len(text)}chars)"


def _fmt(time_display: str, speaker: str, content: str) -> str:
    """統一フォーマット: '  HH:MM:SS  SPEAKER  content'"""
    return f"  {time_display}  {speaker:<{SPEAKER_WIDTH}}{content}"


# =============================================================================
# Suppression State (UX-004v4 Section 6)
# =============================================================================

class SuppressionState:
    """反復抑制状態の管理"""

    def __init__(self):
        self.window_60s: dict = {}
        self.seen_strategy_warns: set = set()
        self.seen_phases: set = set()
        self.last_owner_alert_msg: str | None = None

    def reset(self):
        """セッション境界での状態リセット"""
        self.window_60s.clear()
        self.seen_strategy_warns.clear()
        self.seen_phases.clear()
        self.last_owner_alert_msg = None

    def should_suppress(self, entry: dict, mode: str) -> bool:
        """
        反復抑制判定 (Section 6.8の適用順序)
        Returns True if entry should be suppressed.
        """
        tag = entry.get('tag', '')
        msg = entry.get('message', '')

        # Debug mode: no suppression
        if mode == 'debug':
            return False

        # Session boundary reset
        if tag == '[SESSION-SWITCH]':
            self.reset()
            return False

        # DECOMPOSITION_HINT empty message filter
        if tag == '[DECOMPOSITION_HINT]' and not msg.strip():
            return True

        # OWNER-ALERT: state change detection (not 60-sec)
        if tag == '[OWNER-ALERT]':
            if msg == self.last_owner_alert_msg:
                return True
            self.last_owner_alert_msg = msg
            return False

        # PHASE: first-time only
        if tag == '[PHASE]':
            if msg in self.seen_phases:
                return True
            self.seen_phases.add(msg)
            return False

        # STRATEGY_WARN: first-time only
        if tag == '[STRATEGY_WARN]':
            match = re.search(r'\((\w+),', msg)
            rule_id = match.group(1) if match else msg
            if rule_id in self.seen_strategy_warns:
                return True
            self.seen_strategy_warns.add(rule_id)
            return False

        # 60-second window suppression for everything else
        ts = self._parse_timestamp(entry.get('timestamp', ''))
        source = entry.get('source', '')
        key = f"{source}:{tag}:{msg}"

        if key in self.window_60s:
            last_ts = self.window_60s[key]
            if ts and last_ts and (ts - last_ts).total_seconds() < 60:
                return True

        if ts:
            self.window_60s[key] = ts
        return False

    @staticmethod
    def _parse_timestamp(ts_str: str) -> datetime | None:
        if not ts_str:
            return None
        try:
            return datetime.fromisoformat(ts_str)
        except (ValueError, AttributeError):
            return None


# =============================================================================
# Legacy compatibility: should_show (wraps SuppressionState)
# =============================================================================

def should_show(entry: dict, seen_state: dict, verbose: bool) -> bool:
    """重複抑制: 後方互換ラッパー"""
    if verbose:
        return True
    tag = entry.get('tag', '')
    msg = entry.get('message', '')
    if tag in DEDUP_TAGS:
        key = f"{tag}:{msg}"
        if key in seen_state:
            return False
        seen_state[key] = True
    return True


# =============================================================================
# Main Formatting (UX-004v4 Section 5)
# =============================================================================

def _resolve_mode(mode: str, verbose: bool, quiet: bool) -> str:
    """modeが明示されていない場合、verbose/quietフラグから決定"""
    if mode != 'default':
        return mode
    if verbose:
        return 'verbose'
    if quiet:
        return 'quiet'
    return 'default'


def format_entry(entry: dict, verbose: bool = False, quiet: bool = False,
                 *, mode: str = 'default') -> str | None:
    """
    ログエントリを人間が読みやすい形式にフォーマット。
    非表示にすべきエントリはNoneを返す。

    UX-004v4: 発話者ラベル付き表示
    mode: 'default', 'verbose', 'show-system', 'debug', 'quiet'
    """
    mode = _resolve_mode(mode, verbose, quiet)

    tag = entry.get('tag', '?')
    msg = entry.get('message', '')
    pri = entry.get('priority', 'MEDIUM').upper()

    # === Tag visibility based on mode (Section 9.2) ===
    if mode == 'debug':
        pass  # Show everything
    elif mode == 'quiet':
        if tag not in QUIET_TAGS:
            return None
    else:
        # DEBUG_TAGS: always hidden except --debug
        if tag in DEBUG_TAGS:
            return None

        # SYSTEM_TAGS + NOISE_TAGS: hidden except --verbose
        if tag in SYSTEM_TAGS or tag in NOISE_TAGS:
            if mode != 'verbose':
                return None

        # Non-content LOW priority: hidden in default mode
        if tag in CONTENT_TAGS:
            pass
        elif pri == 'LOW' and mode == 'default':
            return None

    # === Timestamp ===
    ts = entry.get('timestamp', '')
    time_display = ''
    if ts:
        try:
            dt = datetime.fromisoformat(ts)
            time_display = dt.strftime('%H:%M:%S')
        except (ValueError, AttributeError):
            time_display = ts[:8] if len(ts) >= 8 else ts

    # === Speaker ===
    speaker = _detect_speaker(entry)
    is_verbose = mode in ('verbose', 'debug')

    # === Content tags (multi-line) ===
    if tag == '[TASK-PROMPT]':
        content = msg if is_verbose else _truncate(msg, CONTENT_PREVIEW_LEN)
        lines = content.split('\n')
        header = _fmt(time_display, speaker, "[AI -> Agent]")
        body = '\n'.join(f"    | {line}" for line in lines)
        return f"{header}\n{body}"

    if tag == '[TASK-RESULT]':
        content = msg if is_verbose else _truncate(msg, CONTENT_PREVIEW_LEN)
        lines = content.split('\n')
        header = _fmt(time_display, speaker, "[Agent -> AI]")
        body = '\n'.join(f"    | {line}" for line in lines)
        return f"{header}\n{body}"

    if tag == '[BASH-OUTPUT]':
        content = msg if is_verbose else _truncate(msg, CONTENT_PREVIEW_LEN)
        lines = content.split('\n')
        body = '\n'.join(f"    | {line}" for line in lines[:20])
        if len(lines) > 20 and not is_verbose:
            body += f"\n    | ... ({len(lines)} lines total)"
        return f"{_fmt(time_display, speaker, '[output]')}\n{body}"

    if tag == '[BASH-ERROR]':
        content = msg if is_verbose else _truncate(msg, CONTENT_PREVIEW_LEN)
        lines = content.split('\n')
        body = '\n'.join(f"    ! {line}" for line in lines[:10])
        return f"{_fmt(time_display, speaker, '[stderr]')}\n{body}"

    if tag == '[EDIT-DIFF]':
        content = msg if is_verbose else _truncate(msg, CONTENT_PREVIEW_LEN)
        lines = content.split('\n')
        body = '\n'.join(f"    | {line}" for line in lines[:30])
        if len(lines) > 30 and not is_verbose:
            body += f"\n    | ... ({len(lines)} lines total)"
        return f"{_fmt(time_display, speaker, '[diff]')}\n{body}"

    if tag == '[EDIT-CONTENT]':
        metadata = entry.get('metadata', {})
        filename = metadata.get('file', '?')
        line_count = msg.count('\n') + 1
        if is_verbose:
            lines = msg.split('\n')
            body = '\n'.join(f"    | {line}" for line in lines)
            return f"{_fmt(time_display, speaker, f'[write {filename}]')}\n{body}"
        return _fmt(time_display, speaker, f"[write {filename}] ({line_count} lines)")

    # === Action tags ===
    if tag == '[USER]':
        if '<task-notification>' in msg:
            status, summary = _extract_task_notification_summary(msg)
            status_label = '\u5b8c\u4e86' if status == 'completed' else '\u5931\u6557'
            return _fmt(time_display, speaker, f"{status_label}: {summary}")
        summary = _extract_user_summary(msg)
        return _fmt(time_display, speaker, f">> {summary}")

    if tag == '[BASH]':
        summary = _extract_bash_summary(msg)
        return _fmt(time_display, speaker, f"$ {summary}")

    if tag == '[EDIT]':
        return _fmt(time_display, speaker, f"+ {msg}")

    if tag == '[TASK]':
        return _fmt(time_display, speaker, f"@ {msg}")

    # === System notification tags ===
    if tag == '[TASK-BLOCKED]':
        # Parse action from message for human-friendly display
        action_m = re.search(r'action=(/\w+)', msg)
        reason_m = re.search(r'reason=([\w-]+)', msg)
        task_m = re.search(r'task_id=([\w-]+)', msg)
        action = action_m.group(1) if action_m else ''
        reason = reason_m.group(1) if reason_m else ''
        task_id = task_m.group(1) if task_m else ''
        if action:
            hint = f"## BLOCKED: {reason} -> {action} {task_id}".strip()
            return _fmt(time_display, speaker, hint)
        return _fmt(time_display, speaker, f"## {msg}")

    if tag == '[GRANULARITY]':
        return _fmt(time_display, speaker, f"## granularity: {msg}")

    if tag == '[TASK-REGISTERED]':
        return _fmt(time_display, speaker, f"++ registered: {msg}")

    if tag == '[OWNER-ALERT]':
        return _fmt(time_display, speaker, f"!! {msg}")

    if tag == '[ESCALATION]':
        return _fmt(time_display, speaker, f"!! ESCALATION: {msg}")

    if tag == '[AUTO-COMMIT]':
        return _fmt(time_display, speaker, f"* {msg}")

    if tag == '[ENFORCEMENT_WARNING]':
        return _fmt(time_display, speaker, f"!! ROLE VIOLATION: {msg}")

    if tag == '[TEST-REQUIRED]':
        return _fmt(time_display, speaker, f"!! {msg}")

    if tag == '[TEST-FAILED]':
        return _fmt(time_display, speaker, f"!! {msg}")

    if tag == '[DIRECTORY-RULE]':
        return _fmt(time_display, speaker, f"!! {msg}")

    if tag == '[BASH-BUG-REPORTED]':
        return _fmt(time_display, speaker, f"!! BUG: {msg}")

    if tag == '[BASH-ERROR-LOGGED]':
        return _fmt(time_display, speaker, f"!! {msg}")

    # === Separator tags ===
    if tag == '[FLOW]':
        return _fmt(time_display, speaker, f"=> {msg}")

    if tag == '[PHASE]':
        return _fmt(time_display, speaker, f"--- {msg} ---")

    if tag == '[SESSION-SWITCH]':
        return f"\n{_fmt(time_display, speaker, '** SESSION SWITCHED **')}\n"

    # === Verbose/show-system mode tags ===
    if tag == '[COMPLY]':
        return _fmt(time_display, speaker, f"!! {msg}")

    if tag == '[CONTEXT-INJECTION]':
        m = re.match(r'intent=(\w[\w-]*)', msg)
        if m:
            return _fmt(time_display, speaker, f".. context: {m.group(1)}")
        return None

    if tag == '[STRATEGY_WARN]':
        m = re.match(r'(.+?) \((\w+),', msg)
        if m:
            return _fmt(time_display, speaker, f"~ warn: {m.group(1).strip()}")
        return _fmt(time_display, speaker, f"~ {msg}")

    if tag == '[TEST-PASSED]':
        return _fmt(time_display, speaker, f"OK: {msg}")

    # === Fallback ===
    display_msg = msg[:150] + "..." if len(msg) > 150 else msg
    return _fmt(time_display, speaker, f"{tag} {display_msg}")


# =============================================================================
# Display Functions
# =============================================================================

def follow_log(session_id: str, priority_filter: list[str] | None,
               verbose: bool = False, quiet: bool = False,
               *, mode: str = 'default') -> None:
    """tail -f でリアルタイム監視（BUG-034対応: セッション切り替え自動追跡）"""
    log_dir = get_log_dir()
    filter_set = {p.upper() for p in priority_filter} if priority_filter else None
    mode = _resolve_mode(mode, verbose, quiet)

    current_session_id = session_id
    current_proc = None
    last_check_time = time.time()
    CHECK_INTERVAL = 2.0

    suppression = SuppressionState()

    # ヘッダー表示
    short_id = current_session_id.replace('session_', '')
    print(f"  Monitoring: {short_id}")
    if filter_set:
        print(f"  Filter: {','.join(filter_set)}")
    mode_labels = {
        'verbose': 'verbose (detailed + AI directives)',
        'debug': 'debug (all entries, no suppression)',
        'quiet': 'quiet (status and errors only)',
    }
    if mode in mode_labels:
        print(f"  Mode: {mode_labels[mode]}")
    print(f"  {'─' * 46}")
    sys.stdout.flush()

    def cleanup(sig, frame):
        if current_proc:
            current_proc.terminate()
        sys.exit(0)

    signal.signal(signal.SIGINT, cleanup)
    signal.signal(signal.SIGTERM, cleanup)

    try:
        while True:
            # セッションID変更チェック（定期的に）
            if time.time() - last_check_time > CHECK_INTERVAL:
                new_session_id = resolve_session_id(None)
                if new_session_id and new_session_id != current_session_id:
                    print()
                    new_short = new_session_id.replace('session_', '')
                    print(f"  ** Session changed: {new_short}")
                    print(f"  {'─' * 46}")
                    sys.stdout.flush()

                    if current_proc:
                        current_proc.terminate()
                        try:
                            current_proc.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            current_proc.kill()

                    current_session_id = new_session_id
                    current_proc = None
                    suppression.reset()

                last_check_time = time.time()

            # tailプロセスが起動していない場合は起動
            if current_proc is None or current_proc.poll() is not None:
                log_file = log_dir / f"{current_session_id}.log"
                if not log_file.exists():
                    log_file.parent.mkdir(parents=True, exist_ok=True)
                    log_file.touch()

                current_proc = subprocess.Popen(
                    ['tail', '-f', str(log_file)],
                    stdout=subprocess.PIPE,
                    text=True,
                    bufsize=1
                )

            # 出力を非ブロッキングで読み取り
            if current_proc.stdout:
                ready, _, _ = select.select([current_proc.stdout], [], [], 0.1)
                if ready:
                    line = current_proc.stdout.readline()
                    if line:
                        line = line.strip()
                        if line:
                            try:
                                entry = json.loads(line)
                                if filter_set and entry.get('priority', 'MEDIUM').upper() not in filter_set:
                                    continue
                                if suppression.should_suppress(entry, mode):
                                    continue
                                formatted = format_entry(entry, mode=mode)
                                if formatted is not None:
                                    print(formatted)
                                    sys.stdout.flush()
                            except json.JSONDecodeError:
                                if mode == 'debug':
                                    print(f"  ?  {line[:120]}")
                                    sys.stdout.flush()

    except KeyboardInterrupt:
        if current_proc:
            current_proc.terminate()
        sys.exit(0)


def read_log(session_id: str, priority_filter: list[str] | None, count: int | None,
             verbose: bool = False, quiet: bool = False,
             *, mode: str = 'default') -> None:
    """ログファイルを読み取り、フォーマットして出力"""
    log_dir = get_log_dir()
    log_file = log_dir / f"{session_id}.log"
    mode = _resolve_mode(mode, verbose, quiet)

    if not log_file.exists():
        print(f"Log file not found for session: {session_id}")
        print(f"Path: {log_file}")
        print()
        print("Use --list to see available sessions.")
        return

    if log_file.stat().st_size == 0:
        print(f"No log entries for session: {session_id}")
        return

    entries = []
    with open(log_file, 'r') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                entries.append(entry)
            except json.JSONDecodeError:
                continue

    if not entries:
        print(f"No valid log entries for session: {session_id}")
        return

    # 優先度フィルタ
    if priority_filter:
        filter_set = {p.upper() for p in priority_filter}
        entries = [e for e in entries if e.get('priority', 'MEDIUM').upper() in filter_set]

    if not entries:
        print(f"No entries matching priority filter: {','.join(priority_filter or [])}")
        return

    # --count: 最新N件
    if count is not None and count > 0:
        entries = entries[-count:]

    # ヘッダー
    short_id = session_id.replace('session_', '')
    print(f"  Session: {short_id}")
    print(f"  Entries: {len(entries)}")
    if priority_filter:
        print(f"  Filter:  {','.join(priority_filter)}")
    print(f"  {'─' * 46}")

    # 各エントリを表示
    suppression = SuppressionState()
    for entry in entries:
        if suppression.should_suppress(entry, mode):
            continue
        formatted = format_entry(entry, mode=mode)
        if formatted is not None:
            print(formatted)


def main() -> None:
    parser = argparse.ArgumentParser(description='Hook Output Log Reader')
    parser.add_argument('--follow', '-f', action='store_true', help='Real-time monitoring (tail -f)')
    parser.add_argument('--list', action='store_true', help='List available sessions')
    parser.add_argument('--session-id', type=str, default=None, help='Session ID to read')
    parser.add_argument('--priority', type=str, default=None,
                        help='Priority filter (comma-separated: HIGH,MEDIUM)')
    parser.add_argument('--count', type=int, default=None, help='Show latest N entries')
    parser.add_argument('--verbose', '-v', action='store_true',
                        help='Detailed view (includes AI directives and noise)')
    parser.add_argument('--quiet', '-q', action='store_true',
                        help='Errors and status changes only')
    parser.add_argument('--debug', action='store_true',
                        help='All entries, no suppression (hook internals)')

    args = parser.parse_args()

    # --list モード
    if args.list:
        list_sessions()
        return

    # セッションID解決
    session_id = resolve_session_id(args.session_id)

    if not session_id:
        print("No session ID found.")
        print()
        print("Tried:")
        print("  1. --session-id argument")
        print("  2. CHAINCREW_SESSION_ID environment variable")
        print("  3. .session/current.json")
        print()
        print("Use --list to see available sessions, or specify --session-id.")
        return

    # 優先度フィルタをパース
    priority_filter = None
    if args.priority:
        priority_filter = [p.strip() for p in args.priority.split(',') if p.strip()]

    # モード決定
    mode = 'default'
    if args.debug:
        mode = 'debug'
    elif args.verbose:
        mode = 'verbose'
    elif args.quiet:
        mode = 'quiet'

    # --follow モード
    if args.follow:
        follow_log(session_id, priority_filter, mode=mode)
        return

    # スナップショット読み取り
    read_log(session_id, priority_filter, args.count, mode=mode)


if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        pass  # argparse等のsys.exit()をキャッチ（exit code 2防止）
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
    # exit codeは常に0（セッション中断防止）
    sys.exit(0)
