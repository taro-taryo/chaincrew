#!/usr/bin/env python3
"""
Hook Output Bridge Module - IMPROVE-015 Hook Integration

Claude CLI内部で実行されるフックの出力をモニタープロセスに伝達する
ログファイル + tail -f 方式のブリッジ実装。

設計: Design Critic必須修正項目M-1〜M-4対応

M-1: フック出力キャプチャ方法
    - フックはログファイルに追記: ~/.chaincrew/logs/hooks/{session_id}.log
    - モニターはtail -fで監視

M-2: session_idバリデーション
    - ^[a-zA-Z0-9_-]{1,64}$ の正規表現でバリデート

M-3: start.shとの整合性
    - infinite_chaincrew_workers.pyとの統合対応

M-4: エラー出力のJSONエスケープ
    - json.dumps(ensure_ascii=False)でエラーを安全にシリアライズ

使用例:
    # フック側（書き込み）
    from chaincrew.utils.hook_output_bridge import HookOutputWriter
    writer = HookOutputWriter(session_id='abc123')
    writer.write_message('[BLOCKED]', 'Task too complex', priority='HIGH')

    # モニター側（読み取り）
    from chaincrew.utils.hook_output_bridge import HiddenMessageMonitor
    config = HiddenMessageConfig(session_id='abc123')
    monitor = HiddenMessageMonitor(config)
    monitor.start()
"""

import json
import os
import platform
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional, TextIO, List, Dict, Any


# =============================================================================
# 定数
# =============================================================================

# session_idバリデーション正規表現（M-2対応）
SESSION_ID_PATTERN = re.compile(r'^[a-zA-Z0-9_-]{1,64}$')

# デフォルトログディレクトリ
DEFAULT_LOG_DIR = Path.home() / '.chaincrew' / 'logs' / 'hooks'

# Exit codes
EXIT_SUCCESS = 0
EXIT_VALIDATION_ERROR = 1
EXIT_ENVIRONMENT_ERROR = 2
EXIT_IO_ERROR = 3


# =============================================================================
# 例外クラス
# =============================================================================

class SessionIdValidationError(ValueError):
    """session_idバリデーションエラー"""
    pass


class HookEnvironmentError(RuntimeError):
    """環境エラー（macOS以外など）"""
    pass


# =============================================================================
# バリデーション関数
# =============================================================================

def validate_session_id(session_id: str) -> None:
    """
    session_idをバリデート（M-2対応）

    Args:
        session_id: 検証するセッションID

    Raises:
        SessionIdValidationError: バリデーション失敗時
    """
    if not session_id:
        raise SessionIdValidationError("session_id is required")

    if not SESSION_ID_PATTERN.match(session_id):
        raise SessionIdValidationError(
            f"Invalid session_id: {session_id}. "
            "Must match ^[a-zA-Z0-9_-]{1,64}$"
        )


def resolve_session_id(base_path: Optional[Path] = None) -> Optional[str]:
    """
    セッションIDを3段フォールバックで解決する。

    解決順序（BUG-036: .session/current.json をSingle Source of Truthに変更）:
        1. {base_path}/.session/current.json の session_id フィールド（最優先）
        2. CHAINCREW_SESSION_ID 環境変数（フォールバック）
        3. SESSION_ID 環境変数（レガシー互換）

    Args:
        base_path: プロジェクトルートパス。Noneの場合は
                   環境変数のみで解決を試みる。

    Returns:
        セッションID文字列。解決できない場合はNone。
        返り値はvalidate_session_id()を通過済み。
    """
    sid = ''

    # 1. ファイル最優先（BUG-036）
    if base_path:
        try:
            session_file = Path(base_path) / '.session' / 'current.json'
            if session_file.exists():
                sid = json.loads(session_file.read_text()).get('session_id', '')
        except Exception:
            pass

    # 2. 環境変数フォールバック
    if not sid:
        sid = os.environ.get('CHAINCREW_SESSION_ID') or os.environ.get('SESSION_ID', '')

    if not sid:
        return None

    # バリデーション
    try:
        validate_session_id(sid)
    except SessionIdValidationError:
        return None

    return sid


def is_macos() -> bool:
    """macOS環境かどうかをチェック"""
    return platform.system() == 'Darwin'


def validate_environment() -> tuple[bool, list[str]]:
    """
    実行環境をバリデート

    Returns:
        (成功フラグ, エラーメッセージリスト)
    """
    errors = []

    if not is_macos():
        errors.append(f"[WARN] Not macOS (current: {platform.system()}). Some features may not work.")

    # tail コマンドの存在確認
    try:
        subprocess.run(['which', 'tail'], capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        errors.append("[ERROR] 'tail' command not found")

    # ログディレクトリの書き込み権限確認
    log_dir = DEFAULT_LOG_DIR
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        test_file = log_dir / '.write_test'
        test_file.touch()
        test_file.unlink()
    except (PermissionError, OSError) as e:
        errors.append(f"[ERROR] Cannot write to log directory: {log_dir} - {e}")

    return len([e for e in errors if '[ERROR]' in e]) == 0, errors


# =============================================================================
# 設定クラス
# =============================================================================

@dataclass
class HiddenMessageConfig:
    """HiddenMessageMonitor設定"""
    session_id: str
    log_dir: Path = field(default_factory=lambda: DEFAULT_LOG_DIR)
    priority_filter: str = 'HIGH,MEDIUM'
    poll_interval: float = 0.1  # 秒
    source: str = 'hook_output_bridge'

    def __post_init__(self):
        """バリデーション実行"""
        validate_session_id(self.session_id)
        if isinstance(self.log_dir, str):
            self.log_dir = Path(self.log_dir)

    @property
    def log_file_path(self) -> Path:
        """ログファイルパスを取得"""
        return self.log_dir / f'{self.session_id}.log'


# =============================================================================
# HookOutputWriter: フック側の書き込みクラス
# =============================================================================

class HookOutputWriter:
    """
    フック出力を書き込むクラス

    フック側で使用し、ログファイルにJSONLines形式で書き込む。
    """

    def __init__(
        self,
        session_id: str,
        log_dir: Optional[Path] = None,
        source: str = 'hook'
    ):
        """
        HookOutputWriterを初期化

        Args:
            session_id: セッションID
            log_dir: ログディレクトリ
            source: ソース識別子
        """
        validate_session_id(session_id)
        self.session_id = session_id
        self.log_dir = log_dir or DEFAULT_LOG_DIR
        self.source = source
        self._output: Optional[TextIO] = None

    def _ensure_log_dir(self) -> None:
        """ログディレクトリを作成"""
        self.log_dir.mkdir(parents=True, exist_ok=True)

    @property
    def log_file_path(self) -> Path:
        """ログファイルパスを取得"""
        return self.log_dir / f'{self.session_id}.log'

    def write_message(
        self,
        tag: str,
        message: str,
        priority: str = 'MEDIUM',
        metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        """
        メッセージを書き込み

        Args:
            tag: タグ（例: '[BLOCKED]'）
            message: メッセージ本文
            priority: 優先度（HIGH, MEDIUM, LOW）
            metadata: 追加メタデータ

        Returns:
            成功ならTrue
        """
        try:
            self._ensure_log_dir()

            record = {
                'timestamp': datetime.now().isoformat(),
                'tag': tag,
                'message': message,
                'priority': priority.upper(),
                'source': self.source,
                'session_id': self.session_id,
            }

            if metadata:
                record['metadata'] = metadata

            with open(self.log_file_path, 'a', encoding='utf-8') as f:
                f.write(json.dumps(record, ensure_ascii=False) + '\n')
                f.flush()

            return True

        except Exception as e:
            # M-4対応: エラーをJSON形式で安全に出力
            self._write_error(e)
            return False

    def _write_error(self, error: Exception) -> None:
        """
        エラーをJSON形式で安全に出力（M-4対応）

        Args:
            error: 例外オブジェクト
        """
        error_record = {
            'error': str(error),
            'error_type': type(error).__name__,
            'source': self.source,
            'session_id': self.session_id,
            'timestamp': datetime.now().isoformat(),
        }
        print(json.dumps(error_record, ensure_ascii=False), file=sys.stderr)


# =============================================================================
# HiddenMessageMonitor: モニター側の読み取りクラス
# =============================================================================

class HiddenMessageMonitor:
    """
    隠しメッセージモニター

    tail -f でログファイルを監視し、フィルタリングされたメッセージを
    コールバック経由で通知する。
    """

    def __init__(
        self,
        config: HiddenMessageConfig,
        output: Optional[TextIO] = None,
        on_message: Optional[Callable[[Dict[str, Any]], None]] = None
    ):
        """
        HiddenMessageMonitorを初期化

        Args:
            config: モニター設定
            output: 出力先（デフォルト: sys.stdout）
            on_message: メッセージ受信時のコールバック
        """
        self.config = config
        self._output = output or sys.stdout
        self._on_message = on_message
        self._running = False
        self._process: Optional[subprocess.Popen] = None
        self._priority_set = set(
            p.strip().upper()
            for p in config.priority_filter.split(',')
        )

    def start(self) -> int:
        """
        モニタリングを開始

        Returns:
            終了コード
        """
        # 環境チェック
        ok, errors = validate_environment()
        for error in errors:
            print(error, file=sys.stderr)

        if not ok:
            return EXIT_ENVIRONMENT_ERROR

        # ログファイル作成（存在しない場合）
        log_path = self.config.log_file_path
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if not log_path.exists():
            log_path.touch()

        self._running = True

        # シグナルハンドラ登録
        signal.signal(signal.SIGTERM, self._signal_handler)
        signal.signal(signal.SIGINT, self._signal_handler)

        try:
            return self._run_tail_loop(log_path)
        except Exception as e:
            self._write_error(e)
            return EXIT_IO_ERROR

    def _run_tail_loop(self, log_path: Path) -> int:
        """
        tail -f ループを実行

        Args:
            log_path: 監視するログファイルパス

        Returns:
            終了コード
        """
        # tail -f プロセスを起動
        self._process = subprocess.Popen(
            ['tail', '-f', str(log_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1  # 行バッファリング
        )

        try:
            while self._running and self._process.poll() is None:
                line = self._process.stdout.readline()
                if line:
                    self._process_line(line.strip())
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

        return EXIT_SUCCESS

    def _process_line(self, line: str) -> None:
        """
        1行を処理

        Args:
            line: JSON行
        """
        if not line:
            return

        try:
            record = json.loads(line)

            # 優先度フィルタ
            priority = record.get('priority', 'MEDIUM').upper()
            if priority not in self._priority_set:
                return

            # 表示
            self._display_message(record)

            # コールバック
            if self._on_message:
                self._on_message(record)

        except json.JSONDecodeError:
            # JSON以外の行は無視
            pass
        except Exception as e:
            self._write_error(e)

    def _display_message(self, record: Dict[str, Any]) -> None:
        """
        メッセージを表示

        Args:
            record: メッセージレコード
        """
        timestamp = record.get('timestamp', '')
        if timestamp:
            # ISOフォーマットから時刻部分を抽出
            try:
                dt = datetime.fromisoformat(timestamp)
                timestamp = dt.strftime('%H:%M:%S')
            except (ValueError, AttributeError):
                timestamp = timestamp[:8] if len(timestamp) > 8 else timestamp

        tag = record.get('tag', '')
        message = record.get('message', '')
        priority = record.get('priority', 'MEDIUM')

        # 優先度に応じたマーク
        priority_mark = {
            'HIGH': '!!!',
            'MEDIUM': '>>',
            'LOW': '--'
        }.get(priority, '--')

        # UX-004v3: task_id suffix from metadata
        metadata = record.get('metadata', {})
        task_id = metadata.get('task_id', '') if isinstance(metadata, dict) else ''
        task_suffix = f' [{task_id}]' if task_id else ''

        output_line = f"[{timestamp}] {priority_mark} {tag} {message}{task_suffix}"
        print(output_line, file=self._output)
        self._output.flush()

    def _write_error(self, error: Exception) -> None:
        """
        エラーをJSON形式で安全に出力（M-4対応）

        Args:
            error: 例外オブジェクト
        """
        error_record = {
            'error': str(error),
            'error_type': type(error).__name__,
            'source': self.config.source,
            'session_id': self.config.session_id,
            'timestamp': datetime.now().isoformat(),
        }
        print(json.dumps(error_record, ensure_ascii=False), file=sys.stderr)

    def _signal_handler(self, signum: int, _frame: Any) -> None:
        """シグナルハンドラ"""
        self._running = False

    def stop(self) -> None:
        """モニタリングを停止"""
        self._running = False
        if self._process:
            try:
                self._process.terminate()
                self._process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._process.kill()
            except Exception:
                pass
            self._process = None

    @property
    def is_running(self) -> bool:
        """実行中かどうか"""
        return self._running


# =============================================================================
# ユーティリティ関数
# =============================================================================

def start_monitor_background(
    session_id: str,
    priority_filter: str = 'HIGH,MEDIUM',
    log_dir: Optional[Path] = None
) -> Optional[subprocess.Popen]:
    """
    モニターをバックグラウンドで起動

    Args:
        session_id: セッションID
        priority_filter: 優先度フィルタ
        log_dir: ログディレクトリ

    Returns:
        起動したプロセス、失敗時はNone
    """
    try:
        validate_session_id(session_id)
    except SessionIdValidationError as e:
        print(json.dumps({'error': str(e)}, ensure_ascii=False), file=sys.stderr)
        return None

    # このモジュールをサブプロセスとして起動
    cmd = [
        sys.executable,
        '-m', 'chaincrew.utils.hook_output_bridge',
        '--session-id', session_id,
        '--priority', priority_filter,
    ]

    if log_dir:
        cmd.extend(['--log-dir', str(log_dir)])

    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True
        )
        return process
    except Exception as e:
        print(json.dumps({'error': str(e)}, ensure_ascii=False), file=sys.stderr)
        return None


def stop_monitor(session_id: str, log_dir: Optional[Path] = None) -> bool:
    """
    モニターを停止

    注: 現在の実装ではPIDファイル管理を行っていないため、
    プロセス終了はシグナル送信で行う必要がある。

    Args:
        session_id: セッションID
        log_dir: ログディレクトリ（将来の拡張用、現在未使用）

    Returns:
        成功ならTrue
    """
    # セキュリティ: session_idをバリデート（コマンドインジェクション防止）
    try:
        validate_session_id(session_id)
    except SessionIdValidationError:
        return False

    # 現在の実装ではpkillを使用
    try:
        subprocess.run(
            ['pkill', '-f', f'hook_output_bridge.*{session_id}'],
            capture_output=True,
            check=False
        )
        return True
    except Exception:
        return False


# =============================================================================
# CLI エントリーポイント
# =============================================================================

def main():
    """コマンドラインエントリーポイント"""
    import argparse

    parser = argparse.ArgumentParser(
        description='Hook Output Bridge Monitor - フック出力の監視'
    )
    parser.add_argument(
        '--session-id', '-s',
        required=True,
        help='セッションID（^[a-zA-Z0-9_-]{1,64}$）'
    )
    parser.add_argument(
        '--priority', '-p',
        default='HIGH,MEDIUM',
        help='表示優先度（カンマ区切り、デフォルト: HIGH,MEDIUM）'
    )
    parser.add_argument(
        '--log-dir', '-d',
        help='ログディレクトリ'
    )

    args = parser.parse_args()

    try:
        config = HiddenMessageConfig(
            session_id=args.session_id,
            log_dir=Path(args.log_dir) if args.log_dir else DEFAULT_LOG_DIR,
            priority_filter=args.priority
        )
    except SessionIdValidationError as e:
        print(json.dumps({'error': str(e)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(EXIT_VALIDATION_ERROR)

    monitor = HiddenMessageMonitor(config)
    sys.exit(monitor.start())


if __name__ == '__main__':
    main()


# =============================================================================
# モジュール公開API
# =============================================================================

__all__ = [
    # Config
    'HiddenMessageConfig',
    # Writer (hook side)
    'HookOutputWriter',
    # Monitor (session manager side)
    'HiddenMessageMonitor',
    # Utilities
    'start_monitor_background',
    'stop_monitor',
    'validate_session_id',
    'resolve_session_id',
    'validate_environment',
    'is_macos',
    # Exceptions
    'SessionIdValidationError',
    'HookEnvironmentError',
    # Constants
    'DEFAULT_LOG_DIR',
    'SESSION_ID_PATTERN',
    'EXIT_SUCCESS',
    'EXIT_VALIDATION_ERROR',
    'EXIT_ENVIRONMENT_ERROR',
    'EXIT_IO_ERROR',
]
