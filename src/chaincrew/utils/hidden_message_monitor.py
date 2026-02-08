#!/usr/bin/env python3
"""
Hidden Message Monitor Module - Fail-Safe対応モニター

フック出力からの隠しメッセージをリアルタイム監視し、
優先度に応じた表示・アラートを行うモジュール。

使用例:
    # コマンドラインから起動
    python -m chaincrew.utils.hidden_message_monitor --session-id abc123

    # Pythonから起動
    from chaincrew.utils.hidden_message_monitor import FailSafeMonitor
    monitor = FailSafeMonitor(session_id='abc123', priority='HIGH,MEDIUM')
    monitor.run()

Fail-Safe設計:
    - 3レベルのエラーハンドリング
    - Degraded Mode対応
    - 自動リカバリ機能
"""

import atexit
import fcntl
import json
import os
import signal
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any, TextIO

from .tag_parser import HiddenMessageFilter, ParsedHiddenMessage
from .alert_manager import AlertManager, EnvironmentValidator, get_alert_manager


# Exit codes
EXIT_SUCCESS = 0
EXIT_GENERAL_ERROR = 1
EXIT_ENVIRONMENT_ERROR = 2
EXIT_PID_LOCK_ERROR = 3
EXIT_CONFIG_ERROR = 4


@dataclass
class MonitorConfig:
    """モニター設定"""
    priority: str = 'HIGH,MEDIUM'
    log_dir: Path = Path.home() / '.chaincrew' / 'logs' / 'hidden_messages'
    pid_dir: Path = Path.home() / '.chaincrew' / 'monitors'
    config_path: Optional[Path] = None
    sound_enabled: bool = True
    flash_enabled: bool = True


class PidFileManager:
    """PIDファイル管理（ファイルロック付き）"""

    def __init__(self, session_id: str, pid_dir: Optional[Path] = None):
        """
        PidFileManagerを初期化

        Args:
            session_id: セッションID
            pid_dir: PIDファイルディレクトリ
        """
        self.session_id = session_id
        self.pid_dir = pid_dir or Path.home() / '.chaincrew' / 'monitors'
        self.pid_path = self.pid_dir / f"{session_id}.pid"
        self.lock_file: Optional[TextIO] = None

    def acquire(self) -> bool:
        """
        PIDファイルを作成し、排他ロックを取得

        Returns:
            成功すればTrue
        """
        try:
            self.pid_dir.mkdir(parents=True, exist_ok=True)
            self.lock_file = open(self.pid_path, 'w')
            fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.lock_file.write(str(os.getpid()))
            self.lock_file.flush()
            return True
        except (IOError, OSError):
            # 別プロセスがロック中
            if self.lock_file:
                self.lock_file.close()
                self.lock_file = None
            return False

    def release(self) -> None:
        """ロック解除とPIDファイル削除（競合状態を回避する順序で実行）"""
        import logging
        try:
            # 先にファイルを削除（競合状態回避のため）
            if self.pid_path.exists():
                self.pid_path.unlink()
        except Exception as e:
            logging.debug(f"PID file deletion failed: {e}")

        try:
            # その後にロック解除
            if self.lock_file:
                fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_UN)
                self.lock_file.close()
                self.lock_file = None
        except Exception as e:
            logging.debug(f"Lock release failed: {e}")

    @staticmethod
    def read_pid(session_id: str, pid_dir: Optional[Path] = None) -> Optional[int]:
        """
        PIDを読み取り

        Args:
            session_id: セッションID
            pid_dir: PIDファイルディレクトリ

        Returns:
            PID、見つからない場合はNone
        """
        pid_dir = pid_dir or Path.home() / '.chaincrew' / 'monitors'
        pid_path = pid_dir / f"{session_id}.pid"

        if not pid_path.exists():
            return None

        try:
            with open(pid_path, 'r') as f:
                return int(f.read().strip())
        except (ValueError, IOError):
            return None

    @staticmethod
    def is_process_running(pid: int) -> bool:
        """
        プロセスが実行中かチェック

        Args:
            pid: プロセスID

        Returns:
            実行中ならTrue
        """
        try:
            os.kill(pid, 0)  # シグナル0で存在確認
            return True
        except OSError:
            return False

    @staticmethod
    def cleanup_stale(session_id: str, pid_dir: Optional[Path] = None) -> None:
        """古いPIDファイルをクリーンアップ"""
        pid_dir = pid_dir or Path.home() / '.chaincrew' / 'monitors'
        pid_path = pid_dir / f"{session_id}.pid"
        try:
            if pid_path.exists():
                pid_path.unlink()
        except Exception:
            pass


class FailSafeMonitor:
    """
    Fail-Safe対応隠しメッセージモニター

    3レベルのエラーハンドリングで堅牢な監視を実現。
    """

    def __init__(
        self,
        session_id: str,
        priority: str = 'HIGH,MEDIUM',
        config_path: Optional[str] = None
    ):
        """
        FailSafeMonitorを初期化

        Args:
            session_id: セッションID（PIDファイル名に使用）
            priority: 表示優先度（カンマ区切り）
            config_path: 設定ファイルパス
        """
        self.session_id = session_id
        self.priority = priority
        self.config_path = Path(config_path) if config_path else None

        # 設定読み込み
        self.config = self._load_config()

        # コンポーネント
        self.filter: Optional[HiddenMessageFilter] = None
        self.alert_manager: Optional[AlertManager] = None
        self.pid_manager: Optional[PidFileManager] = None

        # 状態
        self.degraded_mode = False
        self._running = False
        self._log_file: Optional[TextIO] = None
        self._init_error_code: Optional[int] = None  # 初期化エラーコード

    def _load_config(self) -> MonitorConfig:
        """設定を読み込み"""
        config = MonitorConfig(priority=self.priority)

        if self.config_path and self.config_path.exists():
            try:
                import yaml
                with open(self.config_path, 'r') as f:
                    data = yaml.safe_load(f)

                if data:
                    # 優先度
                    prio = data.get('priority', {})
                    display = prio.get('display', [])
                    if display:
                        config.priority = ','.join(display)

                    # ログディレクトリ（expanduser使用でセキュアなパス展開）
                    logging_config = data.get('logging', {})
                    log_dir = logging_config.get('log_dir', '')
                    if log_dir:
                        config.log_dir = Path(log_dir).expanduser()

                    # PIDディレクトリ（expanduser使用でセキュアなパス展開）
                    pid = data.get('pid_file', {})
                    pid_dir = pid.get('directory', '')
                    if pid_dir:
                        config.pid_dir = Path(pid_dir).expanduser()

                    # アラート設定
                    alerts = data.get('alerts', {})
                    config.sound_enabled = alerts.get('sound_enabled', True)
                    config.flash_enabled = alerts.get('flash_enabled', True)

                    config.config_path = self.config_path

            except Exception:
                # 設定読み込み失敗はデフォルトで継続
                pass

        return config

    def run(self) -> int:
        """
        モニターを実行

        Returns:
            終了コード
        """
        try:
            # Level 1: 環境バリデーション
            if not self._validate_environment():
                return EXIT_ENVIRONMENT_ERROR

            # Level 2: 初期化
            if not self._initialize_monitor():
                if self.degraded_mode:
                    print(f"[WARN] Degraded mode - some features disabled", file=sys.stderr)
                else:
                    # 特定のエラーコードが設定されていればそれを使用
                    return self._init_error_code or EXIT_GENERAL_ERROR

            # Level 3: モニタリングループ
            return self._start_monitoring_loop()

        except Exception as e:
            self._handle_critical_error(e)
            return EXIT_GENERAL_ERROR

    def _validate_environment(self) -> bool:
        """
        環境バリデーション

        Returns:
            環境が有効ならTrue
        """
        ok, errors = EnvironmentValidator.validate_full()

        for error in errors:
            print(error, file=sys.stderr)

        if not ok:
            return False

        return True

    def _initialize_monitor(self) -> bool:
        """
        モニターを初期化

        Returns:
            成功すればTrue、degraded modeでも続行可能ならTrue
        """
        # ディレクトリ作成
        self.config.log_dir.mkdir(parents=True, exist_ok=True)
        self.config.pid_dir.mkdir(parents=True, exist_ok=True)

        # PIDファイル取得
        self.pid_manager = PidFileManager(self.session_id, self.config.pid_dir)
        if not self.pid_manager.acquire():
            existing_pid = PidFileManager.read_pid(self.session_id, self.config.pid_dir)
            if existing_pid and PidFileManager.is_process_running(existing_pid):
                print(f"[ERROR] Monitor already running (PID: {existing_pid})", file=sys.stderr)
                self._init_error_code = EXIT_PID_LOCK_ERROR
                return False
            # 古いPIDファイルを削除して再取得
            PidFileManager.cleanup_stale(self.session_id, self.config.pid_dir)
            if not self.pid_manager.acquire():
                print("[ERROR] Failed to acquire PID lock", file=sys.stderr)
                self._init_error_code = EXIT_PID_LOCK_ERROR
                return False

        # atexitでクリーンアップ登録
        atexit.register(self._cleanup)

        # シグナルハンドラ登録
        signal.signal(signal.SIGTERM, self._signal_handler)
        signal.signal(signal.SIGINT, self._signal_handler)

        # フィルター初期化
        try:
            self.filter = HiddenMessageFilter(
                priority=self.config.priority,
                config_path=str(self.config.config_path) if self.config.config_path else None
            )
        except Exception as e:
            print(f"[WARN] Filter init failed: {e} - using defaults", file=sys.stderr)
            self.filter = HiddenMessageFilter(priority=self.config.priority)

        # アラートマネージャ初期化
        try:
            self.alert_manager = get_alert_manager(
                str(self.config.config_path) if self.config.config_path else None
            )
            self.alert_manager.start()
        except Exception as e:
            print(f"[WARN] Alert manager init failed: {e} - alerts disabled", file=sys.stderr)
            self.degraded_mode = True

        # ログファイル初期化
        try:
            log_file_path = self.config.log_dir / f"{self.session_id}.log"
            self._log_file = open(log_file_path, 'a', encoding='utf-8')
        except Exception as e:
            print(f"[WARN] Log file init failed: {e} - logging disabled", file=sys.stderr)
            self.degraded_mode = True

        return True

    def _start_monitoring_loop(self) -> int:
        """
        モニタリングループを開始

        Returns:
            終了コード
        """
        self._running = True
        print(f"[INFO] Hidden Message Monitor started (session: {self.session_id})", file=sys.stderr)

        # 標準入力からJSON linesを読み取り
        try:
            for line in sys.stdin:
                if not self._running:
                    break

                self._process_line(line)

        except KeyboardInterrupt:
            pass
        except Exception as e:
            self._handle_critical_error(e)
            return EXIT_GENERAL_ERROR

        return EXIT_SUCCESS

    def _process_line(self, line: str) -> None:
        """
        1行を処理

        Args:
            line: 入力行
        """
        if not line.strip():
            return

        try:
            # フィルタリング
            parsed = self.filter.filter_line(line) if self.filter else None

            if parsed:
                # 表示
                self._display_message(parsed)

                # アラート
                if self.alert_manager and not self.degraded_mode:
                    self.alert_manager.trigger_alert(
                        parsed.tag,
                        parsed.message,
                        parsed.priority
                    )

                # ログ記録
                self._log_message(parsed, line)

        except json.JSONDecodeError:
            # JSON以外の行は無視
            pass
        except Exception as e:
            # 個別の行処理エラーは継続
            print(f"[WARN] Line processing error: {e}", file=sys.stderr)

    def _display_message(self, msg: ParsedHiddenMessage) -> None:
        """メッセージを表示"""
        timestamp = msg.timestamp or datetime.now().strftime("%H:%M:%S")
        priority_mark = {
            'HIGH': '!!!',
            'MEDIUM': '>>',
            'LOW': '--'
        }.get(msg.priority, '--')

        output = f"[{timestamp}] {priority_mark} {msg.tag} {msg.message}"
        print(output)
        sys.stdout.flush()

    def _log_message(self, msg: ParsedHiddenMessage, raw_line: str) -> None:
        """メッセージをログファイルに記録"""
        if not self._log_file:
            return

        try:
            log_entry = {
                'timestamp': datetime.now().isoformat(),
                'tag': msg.tag,
                'priority': msg.priority,
                'message': msg.message,
                'source': msg.source,
            }
            self._log_file.write(json.dumps(log_entry, ensure_ascii=False) + '\n')
            self._log_file.flush()
        except Exception:
            pass

    def _handle_critical_error(self, error: Exception) -> None:
        """致命的エラーをハンドル"""
        print(f"[CRITICAL] Monitor error: {error}", file=sys.stderr)

        # ログに記録
        if self._log_file:
            try:
                log_entry = {
                    'timestamp': datetime.now().isoformat(),
                    'tag': '[MONITOR-ERROR]',
                    'priority': 'HIGH',
                    'message': str(error),
                    'error_type': type(error).__name__,
                }
                self._log_file.write(json.dumps(log_entry, ensure_ascii=False) + '\n')
                self._log_file.flush()
            except Exception:
                pass

    def _signal_handler(self, signum: int, frame: Any) -> None:
        """シグナルハンドラ"""
        self._running = False
        print(f"\n[INFO] Received signal {signum}, shutting down...", file=sys.stderr)

    def _cleanup(self) -> None:
        """クリーンアップ処理"""
        self._running = False

        # アラートマネージャ停止
        if self.alert_manager:
            try:
                self.alert_manager.stop()
            except Exception:
                pass

        # ログファイルクローズ
        if self._log_file:
            try:
                self._log_file.close()
            except Exception:
                pass

        # PIDファイル解放
        if self.pid_manager:
            self.pid_manager.release()

    def stop(self) -> None:
        """モニターを停止"""
        self._running = False
        self._cleanup()


def cleanup_hidden_message_monitor(session_id: str, pid_dir: Optional[Path] = None) -> int:
    """
    モニタープロセスをクリーンアップ

    Args:
        session_id: セッションID
        pid_dir: PIDファイルディレクトリ

    Returns:
        0: 正常終了（またはプロセスなし）
        1: SIGTERM成功
        2: SIGKILLで強制終了
        3: 終了失敗
    """
    pid = PidFileManager.read_pid(session_id, pid_dir)

    if pid is None:
        return 0  # プロセスなし

    if not PidFileManager.is_process_running(pid):
        # PIDファイルはあるがプロセスなし
        PidFileManager.cleanup_stale(session_id, pid_dir)
        return 0

    # SIGTERM送信
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return 0  # プロセス既に終了

    # 3秒待機
    for _ in range(30):  # 100ms × 30 = 3秒
        time.sleep(0.1)
        if not PidFileManager.is_process_running(pid):
            PidFileManager.cleanup_stale(session_id, pid_dir)
            return 1  # SIGTERM成功

    # SIGKILL送信
    try:
        os.kill(pid, signal.SIGKILL)
        time.sleep(0.5)
        PidFileManager.cleanup_stale(session_id, pid_dir)
        return 2  # SIGKILLで強制終了
    except OSError:
        return 3  # 終了失敗


def main():
    """コマンドラインエントリーポイント"""
    import argparse

    parser = argparse.ArgumentParser(
        description='Hidden Message Monitor - フック出力の隠しメッセージを監視'
    )
    parser.add_argument(
        '--session-id', '-s',
        required=True,
        help='セッションID（PIDファイル名に使用）'
    )
    parser.add_argument(
        '--priority', '-p',
        default='HIGH,MEDIUM',
        help='表示優先度（カンマ区切り、デフォルト: HIGH,MEDIUM）'
    )
    parser.add_argument(
        '--config', '-c',
        help='設定ファイルパス（YAML）'
    )

    args = parser.parse_args()

    monitor = FailSafeMonitor(
        session_id=args.session_id,
        priority=args.priority,
        config_path=args.config
    )

    sys.exit(monitor.run())


if __name__ == '__main__':
    main()


# モジュール公開API
__all__ = [
    'FailSafeMonitor',
    'PidFileManager',
    'MonitorConfig',
    'cleanup_hidden_message_monitor',
    # Exit codes
    'EXIT_SUCCESS',
    'EXIT_GENERAL_ERROR',
    'EXIT_ENVIRONMENT_ERROR',
    'EXIT_PID_LOCK_ERROR',
    'EXIT_CONFIG_ERROR',
]
