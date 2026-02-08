#!/usr/bin/env python3
"""
Alert Manager Module - macOS専用アラート管理

隠しメッセージの重要度に応じた通知を管理するモジュール。
音声アラート、視覚アラート、デスクトップ通知をサポート。

使用例:
    from chaincrew.utils.alert_manager import AlertManager

    manager = AlertManager()
    manager.trigger_sound_alert('[BLOCKED]', 'タスク分解が必要です')
    manager.trigger_visual_alert('[VIOLATION]', 'ルール違反を検出')

macOS専用機能:
    - afplay: システムサウンド再生
    - osascript: AppleScript による視覚効果
    - osascript: デスクトップ通知
"""

import os
import subprocess
import sys
import threading
import queue
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Any, Optional, Callable


@dataclass
class AlertConfig:
    """アラート設定"""
    sound_enabled: bool = True
    sound_type: str = 'Ping'  # macOSシステムサウンド名
    flash_enabled: bool = True
    notification_enabled: bool = False
    high_priority_sound: str = 'Sosumi'
    medium_priority_sound: str = 'Ping'
    repeat_count: Dict[str, int] = field(default_factory=lambda: {
        'HIGH': 3,
        'MEDIUM': 1,
        'LOW': 0,
    })


class EnvironmentValidator:
    """環境バリデーションユーティリティ"""

    @staticmethod
    def check_macos() -> tuple:
        """macOSかどうかチェック"""
        if sys.platform != 'darwin':
            return False, f"macOS required, current: {sys.platform}"
        return True, "OK"

    @staticmethod
    def check_osascript() -> tuple:
        """osascriptの可用性チェック"""
        try:
            result = subprocess.run(
                ['osascript', '-e', 'return "test"'],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0 and result.stdout.strip() == "test":
                return True, "OK"
            return False, f"osascript returned unexpected output: {result.stdout}"
        except FileNotFoundError:
            return False, "osascript not found in PATH"
        except subprocess.TimeoutExpired:
            return False, "osascript timed out"
        except Exception as e:
            return False, f"osascript check failed: {e}"

    @staticmethod
    def check_afplay() -> tuple:
        """afplayの可用性チェック（オプション）"""
        try:
            result = subprocess.run(
                ['which', 'afplay'],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                return True, "OK"
            return False, "afplay not found"
        except Exception as e:
            return False, f"afplay check failed: {e}"

    @staticmethod
    def validate_full() -> tuple:
        """完全バリデーション（起動時に使用）"""
        errors = []

        ok, msg = EnvironmentValidator.check_macos()
        if not ok:
            errors.append(f"[FATAL] {msg}")

        ok, msg = EnvironmentValidator.check_osascript()
        if not ok:
            errors.append(f"[FATAL] {msg}")

        ok, msg = EnvironmentValidator.check_afplay()
        if not ok:
            errors.append(f"[WARN] {msg} - sound alerts disabled")

        fatal_errors = [e for e in errors if "[FATAL]" in e]
        return len(fatal_errors) == 0, errors


class AlertManager:
    """
    macOS専用アラート管理

    音声、視覚、通知の3種類のアラートを非同期で処理する。
    スレッドセーフなキューベースの実装。
    """

    # macOSシステムサウンドディレクトリ
    SYSTEM_SOUNDS_PATH = Path('/System/Library/Sounds')

    def __init__(self, config: Optional[AlertConfig] = None, config_path: Optional[str] = None):
        """
        AlertManagerを初期化

        Args:
            config: アラート設定（指定しない場合はデフォルト）
            config_path: YAML設定ファイルパス
        """
        # 環境チェック
        self._macos_ok, _ = EnvironmentValidator.check_macos()
        self._osascript_ok, _ = EnvironmentValidator.check_osascript()
        self._afplay_ok, _ = EnvironmentValidator.check_afplay()

        # 設定読み込み
        if config:
            self._config = config
        elif config_path:
            self._config = self._load_config(config_path)
        else:
            self._config = AlertConfig()

        # afplayが使えない場合は音声無効化
        if not self._afplay_ok:
            self._config.sound_enabled = False

        # アラートキュー（非ブロッキング処理用）
        self._alert_queue: queue.Queue = queue.Queue()
        self._worker_thread: Optional[threading.Thread] = None
        self._running = False

    def _load_config(self, config_path: str) -> AlertConfig:
        """設定ファイルから読み込み"""
        try:
            import yaml
            path = Path(config_path)
            if not path.exists():
                return AlertConfig()

            with open(path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)
                if not data:
                    return AlertConfig()

                alerts = data.get('alerts', {})
                return AlertConfig(
                    sound_enabled=alerts.get('sound_enabled', True),
                    sound_type=alerts.get('sound_type', 'Ping'),
                    flash_enabled=alerts.get('flash_enabled', True),
                    notification_enabled=alerts.get('notification_enabled', False),
                    high_priority_sound=alerts.get('high_priority_sound', 'Sosumi'),
                    medium_priority_sound=alerts.get('medium_priority_sound', 'Ping'),
                )
        except Exception:
            return AlertConfig()

    def start(self) -> None:
        """アラートワーカーを開始"""
        if self._running:
            return

        self._running = True
        self._worker_thread = threading.Thread(target=self._alert_worker, daemon=True)
        self._worker_thread.start()

    def stop(self) -> None:
        """アラートワーカーを停止"""
        self._running = False
        # ダミーアイテムでキューをunblock
        self._alert_queue.put(None)
        if self._worker_thread:
            self._worker_thread.join(timeout=2)

    def _alert_worker(self) -> None:
        """バックグラウンドでアラートを処理"""
        while self._running:
            try:
                item = self._alert_queue.get(timeout=1)
                if item is None:
                    continue

                alert_type, tag, message, priority = item
                if alert_type == 'sound':
                    self._play_sound_sync(tag, priority)
                elif alert_type == 'visual':
                    self._flash_window_sync()
                elif alert_type == 'notification':
                    self._send_notification_sync(tag, message)

            except queue.Empty:
                continue
            except Exception:
                # エラーがあっても継続
                pass

    def trigger_sound_alert(self, tag: str, message: str, priority: str = 'MEDIUM') -> bool:
        """
        音声アラートをトリガー

        Args:
            tag: タグ（音声選択に使用）
            message: メッセージ（ログ用）
            priority: 優先度

        Returns:
            キューに追加されたか
        """
        if not self._config.sound_enabled:
            return False

        if not self._running:
            self.start()

        self._alert_queue.put(('sound', tag, message, priority))
        return True

    def trigger_visual_alert(self, tag: str, message: str) -> bool:
        """
        視覚アラートをトリガー（ウィンドウフラッシュ）

        Args:
            tag: タグ
            message: メッセージ

        Returns:
            キューに追加されたか
        """
        if not self._config.flash_enabled:
            return False

        if not self._osascript_ok:
            return False

        if not self._running:
            self.start()

        self._alert_queue.put(('visual', tag, message, 'MEDIUM'))
        return True

    def trigger_notification(self, tag: str, message: str) -> bool:
        """
        デスクトップ通知をトリガー

        Args:
            tag: タグ
            message: 通知メッセージ

        Returns:
            キューに追加されたか
        """
        if not self._config.notification_enabled:
            return False

        if not self._osascript_ok:
            return False

        if not self._running:
            self.start()

        self._alert_queue.put(('notification', tag, message, 'MEDIUM'))
        return True

    def trigger_alert(self, tag: str, message: str, priority: str = 'MEDIUM') -> None:
        """
        優先度に応じた全アラートをトリガー

        Args:
            tag: タグ
            message: メッセージ
            priority: 優先度
        """
        # 音声
        if priority in ('HIGH', 'MEDIUM'):
            self.trigger_sound_alert(tag, message, priority)

        # 視覚（HIGHのみ）
        if priority == 'HIGH':
            self.trigger_visual_alert(tag, message)

        # 通知（HIGHのみ、有効時）
        if priority == 'HIGH' and self._config.notification_enabled:
            self.trigger_notification(tag, message)

    def _play_sound_sync(self, tag: str, priority: str) -> bool:
        """音声を同期的に再生"""
        if not self._afplay_ok:
            return False

        # 優先度に応じたサウンド選択
        if priority == 'HIGH':
            sound_name = self._config.high_priority_sound
        else:
            sound_name = self._config.medium_priority_sound

        # リピート回数
        repeat = self._config.repeat_count.get(priority, 1)

        sound_path = self.SYSTEM_SOUNDS_PATH / f"{sound_name}.aiff"
        if not sound_path.exists():
            # フォールバック
            sound_path = self.SYSTEM_SOUNDS_PATH / "Ping.aiff"

        if not sound_path.exists():
            return False

        try:
            for _ in range(repeat):
                subprocess.run(
                    ['afplay', str(sound_path)],
                    capture_output=True,
                    timeout=5
                )
            return True
        except Exception:
            return False

    def _flash_window_sync(self) -> bool:
        """ウィンドウをフラッシュ（同期的）"""
        if not self._osascript_ok:
            return False

        # Terminal.appのDockアイコンをバウンス
        script = '''
        tell application "System Events"
            tell application "Terminal" to activate
        end tell
        '''
        try:
            subprocess.run(
                ['osascript', '-e', script],
                capture_output=True,
                timeout=5
            )
            return True
        except Exception:
            return False

    def _escape_applescript_string(self, s: str) -> str:
        """AppleScript文字列のエスケープ（セキュリティ対策）"""
        # バックスラッシュを先にエスケープ
        s = s.replace('\\', '\\\\')
        # ダブルクォートをエスケープ
        s = s.replace('"', '\\"')
        # 改行をエスケープ
        s = s.replace('\n', '\\n')
        s = s.replace('\r', '\\r')
        # 制御文字を除去
        s = ''.join(c for c in s if ord(c) >= 32 or c in '\t')
        return s

    def _send_notification_sync(self, tag: str, message: str) -> bool:
        """デスクトップ通知を送信（同期的）"""
        if not self._osascript_ok:
            return False

        # メッセージのエスケープ（セキュリティ強化）
        safe_message = self._escape_applescript_string(message)[:100]
        safe_tag = self._escape_applescript_string(tag)

        script = f'''
        display notification "{safe_message}" with title "ChainCrew" subtitle "{safe_tag}"
        '''
        try:
            subprocess.run(
                ['osascript', '-e', script],
                capture_output=True,
                timeout=5
            )
            return True
        except Exception:
            return False

    @property
    def is_available(self) -> bool:
        """アラート機能が利用可能か"""
        return self._macos_ok and (self._afplay_ok or self._osascript_ok)

    @property
    def sound_available(self) -> bool:
        """音声アラートが利用可能か"""
        return self._afplay_ok

    @property
    def visual_available(self) -> bool:
        """視覚アラートが利用可能か"""
        return self._osascript_ok


# シングルトンインスタンス
_default_manager: Optional[AlertManager] = None


def get_alert_manager(config_path: Optional[str] = None) -> AlertManager:
    """
    デフォルトのAlertManagerを取得

    Args:
        config_path: 設定ファイルパス（初回のみ有効）

    Returns:
        AlertManagerインスタンス
    """
    global _default_manager
    if _default_manager is None:
        _default_manager = AlertManager(config_path=config_path)
    return _default_manager


# モジュール公開API
__all__ = [
    'AlertManager',
    'AlertConfig',
    'EnvironmentValidator',
    'get_alert_manager',
]
