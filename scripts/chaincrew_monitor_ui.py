#!/usr/bin/env python3
"""
ChainCrew Monitor - ネイティブUIアプリケーション

ブラウザを使わない純粋なtkinterベースのモニター。
WebSocketクライアントとしてwebsocket_server.py（claude_org.py側）に接続し、
リアルタイムにタスク進捗を可視化。

使用方法:
    python scripts/chaincrew_monitor_ui.py [--port PORT]

v3.1 (WebSocket Client):
- WebSocketサーバーからクライアントに変更
- websocket_server.py（claude_org.py側）に接続
- 自動再接続（指数バックオフ）

v3.0 (KAMUI Edition):
- KAMUI 4D Editor風デザインにフルリニューアル
- カラーパレット更新（Indigo/Violet基調）
- Glassmorphism効果（半透明パネル）
- 強化されたパルスグローアニメーション
- データフローパーティクル
- リップルエフェクト
- 状態遷移アニメーション強化

v2.7 (Feedback Fix 2):
- macOSマウスホイールスクロール修正
- ログフィルターON/OFF状態明確化（✓/✕表示）
- ロゴパルスアニメーション追加（常時生命感）
- 待機中プログレスアニメーション追加（フリーズ防止）
- スキャンラインオーバーレイ無効化（マウスイベントブロック回避）
"""

import subprocess
import atexit
import os
import signal
import asyncio
import json
import math
import random
import threading
import tkinter as tk
import fcntl  # ファイルロック用
from tkinter import ttk
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from enum import Enum

# WebSocket接続用
try:
    import websockets
    WEBSOCKETS_AVAILABLE = True
except ImportError:
    WEBSOCKETS_AVAILABLE = False


class AgentStatus(Enum):
    WAITING = "waiting"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class AgentInfo:
    name: str
    status: AgentStatus
    retry_count: int = 0
    qa_passed: Optional[bool] = None
    qa_feedback: Optional[str] = None


class KAMUIColors:
    """KAMUI 4D Editor inspired color palette"""

    # Base
    VOID_BLACK = "#0a0a0c"
    OBSIDIAN = "#131316"
    GRAPHITE = "#1c1c1f"
    ZINC = "#27272a"
    ZINC_DIM = "#71717a"
    SILVER = "#e2e8f0"

    # Accent
    INDIGO = "#6366f1"
    VIOLET = "#8b5cf6"
    LAVENDER = "#a78bfa"
    INDIGO_GLOW = "#818cf8"
    INDIGO_DIM = "#4338ca"
    INDIGO_BRIGHT = "#a5b4fc"

    # Semantic
    SUCCESS = "#22c55e"
    SUCCESS_BRIGHT = "#4ade80"
    WARNING = "#f59e0b"
    ERROR = "#ef4444"
    INPUT = "#a855f7"

    # Transparency variants (tkinter doesn't support alpha, use darker shades)
    INDIGO_50 = "#3a3c78"   # Darker indigo simulating 50% opacity on dark bg
    INDIGO_30 = "#2d2f5e"   # Even darker indigo simulating 30% opacity
    OBSIDIAN_80 = "#131316" # Same as OBSIDIAN (no transparency in tkinter)


class ChainCrewMonitorUI:
    """
    ChainCrewモニター - ネイティブUI

    KAMUI 4D Editor テーマでタスク進捗をリアルタイム表示。
    """

    # KAMUI Color Palette (Class-level reference)
    COLORS = {
        "bg_base": KAMUIColors.VOID_BLACK,
        "bg_card": KAMUIColors.OBSIDIAN,
        "bg_node": KAMUIColors.GRAPHITE,
        "border": KAMUIColors.ZINC,
        "text": KAMUIColors.SILVER,
        "text_dim": KAMUIColors.ZINC_DIM,
        "accent": KAMUIColors.INDIGO,
        "accent_bright": KAMUIColors.INDIGO_BRIGHT,
        "accent_dim": KAMUIColors.INDIGO_DIM,
        "accent_glow": KAMUIColors.INDIGO_GLOW,
        "violet": KAMUIColors.VIOLET,
        "lavender": KAMUIColors.LAVENDER,
        "success": KAMUIColors.SUCCESS,
        "success_bright": KAMUIColors.SUCCESS_BRIGHT,
        "warning": KAMUIColors.WARNING,
        "error": KAMUIColors.ERROR,
        "input": KAMUIColors.INPUT,
    }

    # KAMUI Icons (Hexagonal neural network theme)
    ICONS = {
        "logo": "⬡",              # Hexagon (neural network)
        "input": "◈",             # Diamond with dot
        "output": "◉",            # Target
        "agent": "◇",             # Diamond
        "check": "✓",
        "cross": "✕",
        "dot_active": "●",
        "dot_inactive": "○",
        "processing": "◐",
        "connected": "⬢",         # Filled hexagon
        "disconnected": "⬡",      # Empty hexagon
        "reconnect": "⟲",
        "arrow_right": "→",
        "arrow_down": "↓"
    }

    # ブートシーケンス (KAMUI Edition)
    BOOT_SEQUENCE = [
        ("INITIALIZING NEURAL INTERFACE...", 150),
        ("[████████████░░░░░░░░] 65%", 120),
        ("ESTABLISHING QUANTUM LINK...", 150),
        ("SYNCHRONIZING AGENT NETWORK...", 150),
        (">>> CHAINCREW v3.0 KAMUI ONLINE <<<", 300),
    ]

    # シングルトン用PIDファイルパス（スクリプト位置から自動検出）
    _PROJECT_ROOT = Path(__file__).parent.parent
    PID_FILE = str(_PROJECT_ROOT / "tmp" / "chaincrew_monitor.pid")
    LOCK_FILE = str(_PROJECT_ROOT / "tmp" / "chaincrew_monitor.lock")

    def __init__(self, port: int = 8765):
        # シングルトンチェック（重複起動防止）
        self._lock_fd = None  # ロックファイルのファイルディスクリプタ
        self._ensure_singleton()

        self.port = port
        self.root: Optional[tk.Tk] = None
        self.ws = None
        self.ws_thread: Optional[threading.Thread] = None
        self.ws_loop: Optional[asyncio.AbstractEventLoop] = None  # WebSocketスレッドのイベントループ参照
        self.running = False

        # 状態管理
        self.agents: Dict[str, AgentInfo] = {}
        self.task_name: str = ""
        self.task_status: str = "waiting"
        self.logs: List[Dict[str, Any]] = []
        self.connected = False
        self.processed_event_ids: set = set()

        # ログフィルター
        self.log_filters = {
            "info": True,
            "success": True,
            "warn": True,
            "error": True
        }
        self.filter_buttons: Dict[str, tk.Button] = {}

        # UI要素
        self.status_dot: Optional[tk.Label] = None
        self.status_text: Optional[tk.Label] = None
        self.reconnect_btn: Optional[tk.Button] = None
        self.task_name_label: Optional[tk.Label] = None
        self.task_status_label: Optional[tk.Label] = None
        self.progress_bar: Optional[tk.Canvas] = None
        self.progress_text: Optional[tk.Label] = None
        self.flow_frame: Optional[tk.Frame] = None
        self.flow_canvas: Optional[tk.Canvas] = None
        self.log_frame: Optional[tk.Frame] = None
        self.log_count_label: Optional[tk.Label] = None
        self.logo_icon: Optional[tk.Label] = None
        self.header_frame: Optional[tk.Frame] = None

        # アニメーション
        self._pulse_jobs: Dict[str, str] = {}
        self._typing_job: Optional[str] = None
        self._shine_job: Optional[str] = None
        self._shine_position: float = 0.0
        self._logo_pulse_phase: int = 0
        self._data_flow_particles: List[dict] = []
        self._data_flow_job: Optional[str] = None

        # イテレーション3: 新エフェクト
        self._pulse_ring_jobs: Dict[str, str] = {}
        self._scanline_canvas: Optional[tk.Canvas] = None
        self._scanline_y: float = 0.0
        self._scanline_job: Optional[str] = None
        self._tooltip: Optional[tk.Toplevel] = None
        self._ripple_jobs: List[str] = []

        # Motion UI Designer追加: 強化アニメーション
        self._connector_canvases: List[tk.Canvas] = []
        self._connector_flow_job: Optional[str] = None
        self._node_completion_particles: List[dict] = []
        self._completion_particle_canvases: List[tk.Canvas] = []
        self._agent_node_widgets: Dict[str, tk.Frame] = {}  # agent_id -> nodeウィジェット

        # サブプロセス検証用
        self._subprocess_log_func = None
        self._enable_subprocess_verification = False
        self._animation_samples: Dict[str, list] = {"logo": [], "progress": []}

    def _ensure_singleton(self):
        """シングルトンを保証する。既に起動中なら終了する。ファイルロックを使用。

        改善点（v3.1）:
        - ファイルオープン失敗時の即座終了
        - ロック取得のタイムアウト保護
        - 全ての例外を捕捉してハングアップを防止
        """
        import sys

        lock_path_str = self.LOCK_FILE
        pid_path = Path(self.PID_FILE)

        # ディレクトリ作成（これがブロックすることは稀だが念のためtry-except）
        try:
            Path(lock_path_str).parent.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            print(f"ChainCrewモニター起動エラー: ディレクトリ作成失敗 - {e}")
            sys.exit(1)

        # ファイルロックを取得（排他的・非ブロッキング）
        fd = None
        try:
            # O_CREATで存在しなければ作成、O_WRONLYで書き込みモード
            fd = os.open(lock_path_str, os.O_WRONLY | os.O_CREAT, 0o644)
            # LOCK_EX: 排他ロック, LOCK_NB: 非ブロッキング（即座に失敗を返す）
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # 成功: ファイルオブジェクトとして保持
            self._lock_fd = os.fdopen(fd, 'w')
            fd = None  # fdopenに渡したのでクローズ不要
        except BlockingIOError:
            # LOCK_NBでロック取得失敗時は即座にBlockingIOErrorが発生
            if fd is not None:
                os.close(fd)
            existing_pid = self._read_pid_file_safe(pid_path)
            if existing_pid:
                print(f"ChainCrewモニターは既に起動中です (PID: {existing_pid})")
            else:
                print("ChainCrewモニターは既に起動中です")
            sys.exit(0)
        except (IOError, OSError) as e:
            # その他のI/Oエラー（ファイルオープン失敗など）
            if fd is not None:
                try:
                    os.close(fd)
                except Exception:
                    pass
            print(f"ChainCrewモニター起動エラー: ロック取得失敗 - {e}")
            sys.exit(1)
        except Exception as e:
            # 予期せぬ例外も捕捉（ハングアップ防止）
            if fd is not None:
                try:
                    os.close(fd)
                except Exception:
                    pass
            print(f"ChainCrewモニター起動エラー: 予期せぬエラー - {e}")
            sys.exit(1)

        # PIDファイルをクリア（古いPIDが残っている場合の対策）
        existing_pid = self._read_pid_file_safe(pid_path)
        if existing_pid:
            try:
                pid_int = int(existing_pid)
                # プロセス生存確認
                if self._is_process_running(pid_int):
                    # ロックは取得できたがプロセスが生きている（異常状態）
                    print(f"警告: 古いプロセス (PID: {pid_int}) が残っています")
            except (ValueError, TypeError):
                pass

        # 自身のPIDを書き込む（安全な方法）
        self._write_pid_file_safe(pid_path, str(os.getpid()))

        # 終了時にクリーンアップ
        atexit.register(self._cleanup_pid_file)

        # SIGTERMでも確実にクリーンアップ
        def sigterm_handler(signum, frame):
            self._cleanup_pid_file()
            sys.exit(0)
        signal.signal(signal.SIGTERM, sigterm_handler)

    def _read_pid_file_safe(self, pid_path: Path, timeout_sec: float = 1.0) -> Optional[str]:
        """PIDファイルを安全に読み込む。タイムアウト付き・非ブロッキング。

        Args:
            pid_path: PIDファイルのパス
            timeout_sec: タイムアウト秒数（デフォルト1秒）

        Returns:
            PID文字列、読み取り失敗時はNone
        """
        import signal

        # タイムアウトハンドラ
        def timeout_handler(signum, frame):
            raise TimeoutError("PID file read timeout")

        fd = None
        try:
            # タイムアウト設定（SIGALRM使用）
            old_handler = signal.signal(signal.SIGALRM, timeout_handler)
            signal.setitimer(signal.ITIMER_REAL, timeout_sec)

            try:
                # exists()もブロックする可能性があるのでtry内で実行
                if not pid_path.exists():
                    return None

                # os.open + os.read で低レベルI/O
                fd = os.open(str(pid_path), os.O_RDONLY | os.O_NONBLOCK)
                data = os.read(fd, 32)  # PIDは最大32文字で十分
                return data.decode('utf-8').strip() if data else None
            finally:
                # タイムアウトを解除
                signal.setitimer(signal.ITIMER_REAL, 0)
                signal.signal(signal.SIGALRM, old_handler)
        except (OSError, IOError, UnicodeDecodeError, TimeoutError):
            return None
        except Exception:
            # 予期せぬ例外も安全に処理
            return None
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except Exception:
                    pass

    def _write_pid_file_safe(self, pid_path: Path, pid: str, timeout_sec: float = 2.0) -> bool:
        """PIDファイルを安全に書き込む。アトミック書き込み・タイムアウト付き。

        Args:
            pid_path: PIDファイルのパス
            pid: 書き込むPID文字列
            timeout_sec: タイムアウト秒数（デフォルト2秒）

        Returns:
            成功時True、失敗時False
        """
        import signal

        # タイムアウトハンドラ
        def timeout_handler(signum, frame):
            raise TimeoutError("PID file write timeout")

        fd = None
        tmp_path = None
        try:
            # タイムアウト設定（SIGALRM使用）
            old_handler = signal.signal(signal.SIGALRM, timeout_handler)
            signal.setitimer(signal.ITIMER_REAL, timeout_sec)

            try:
                # 一時ファイルに書き込んでからリネーム（アトミック操作）
                tmp_path = pid_path.with_suffix('.tmp')
                fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
                os.write(fd, pid.encode('utf-8'))
                os.fsync(fd)  # ディスクに確実に書き込む
                os.close(fd)
                fd = None  # クローズ済み
                os.rename(str(tmp_path), str(pid_path))
                return True
            finally:
                # タイムアウトを解除
                signal.setitimer(signal.ITIMER_REAL, 0)
                signal.signal(signal.SIGALRM, old_handler)
        except (OSError, IOError, TimeoutError):
            return False
        except Exception:
            # 予期せぬ例外も安全に処理
            return False
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except Exception:
                    pass
            # 一時ファイルが残っていたら削除
            if tmp_path is not None:
                try:
                    if tmp_path.exists():
                        tmp_path.unlink()
                except Exception:
                    pass

    def _is_process_running(self, pid: int) -> bool:
        """指定PIDのプロセスが生存しているか確認する。"""
        try:
            os.kill(pid, 0)  # シグナル0: 生存確認のみ
            return True
        except OSError:
            return False

    def _cleanup_pid_file(self):
        """PIDファイルとロックを解放する（終了時に呼ばれる）。

        堅牢化（v3.1）: 全ての例外を捕捉してハングアップを防止
        """
        # PIDファイルを削除
        try:
            pid_path = Path(self.PID_FILE)
            if pid_path.exists():
                pid_path.unlink()
        except Exception:
            pass

        # ロックファイルを解放
        try:
            if self._lock_fd is not None:
                try:
                    fcntl.flock(self._lock_fd.fileno(), fcntl.LOCK_UN)
                except Exception:
                    pass
                try:
                    self._lock_fd.close()
                except Exception:
                    pass
                self._lock_fd = None
        except Exception:
            self._lock_fd = None

        # ロックファイル自体を削除
        try:
            lock_path = Path(self.LOCK_FILE)
            if lock_path.exists():
                lock_path.unlink()
        except Exception:
            pass

    def run(self):
        """アプリケーション起動"""
        print(f"[Monitor] Starting ChainCrew Monitor v3.0 KAMUI on port {self.port}")
        self.root = tk.Tk()
        self.root.title("ChainCrew Monitor - KAMUI Edition")
        self.root.geometry("1200x800")
        self.root.minsize(900, 600)
        self.root.configure(bg=self.COLORS["bg_base"])

        # ブートシーケンス開始
        self._show_boot_sequence()

        # メインループ
        self.root.mainloop()

    def _show_boot_sequence(self):
        """KAMUI風ブートシーケンス（タイピングエフェクト版）"""
        splash = tk.Toplevel(self.root)
        splash.overrideredirect(True)
        splash.configure(bg=self.COLORS["bg_base"])

        # 中央配置
        width, height = 550, 350
        x = (splash.winfo_screenwidth() - width) // 2
        y = (splash.winfo_screenheight() - height) // 2
        splash.geometry(f"{width}x{height}+{x}+{y}")

        # ロゴ (Hexagon with glow pulse)
        logo_label = tk.Label(
            splash,
            text=self.ICONS["logo"],
            font=("Menlo", 72),
            fg=self.COLORS["accent"],
            bg=self.COLORS["bg_base"]
        )
        logo_label.pack(pady=(50, 20))

        # ロゴのグローパルス
        def pulse_boot_logo(phase=0):
            if not splash.winfo_exists():
                return

            t = (math.sin(phase * math.pi / 30) + 1) / 2
            dim = (0x43, 0x38, 0xca)    # Indigo 700
            bright = (0xa5, 0xb4, 0xfc)  # Indigo 300

            r = int(dim[0] + (bright[0] - dim[0]) * t)
            g = int(dim[1] + (bright[1] - dim[1]) * t)
            b = int(dim[2] + (bright[2] - dim[2]) * t)

            color = f"#{r:02x}{g:02x}{b:02x}"
            logo_label.configure(fg=color)

            splash.after(50, lambda: pulse_boot_logo((phase + 1) % 60))

        pulse_boot_logo()

        # ブートメッセージ
        boot_label = tk.Label(
            splash,
            text="",
            font=("SF Mono", 13),
            fg=self.COLORS["accent"],
            bg=self.COLORS["bg_base"]
        )
        boot_label.pack(pady=20)

        # カーソル
        cursor_label = tk.Label(
            splash,
            text="_",
            font=("SF Mono", 13),
            fg=self.COLORS["accent"],
            bg=self.COLORS["bg_base"]
        )
        cursor_label.pack()

        # カーソル点滅
        def blink_cursor(visible=True):
            if not splash.winfo_exists():
                return
            cursor_label.configure(fg=self.COLORS["accent"] if visible else self.COLORS["bg_base"])
            splash.after(400, lambda: blink_cursor(not visible))

        blink_cursor()

        def type_message(msg_index=0, char_index=0):
            """1文字ずつタイプ"""
            if msg_index >= len(self.BOOT_SEQUENCE):
                cursor_label.pack_forget()

                def blink_finish(colors=[KAMUIColors.INDIGO_BRIGHT, self.COLORS["accent"]] * 2, i=0):
                    if i >= len(colors):
                        splash.after(200, splash.destroy)
                        self._build_ui()
                        self._start_websocket()
                        return
                    boot_label.configure(fg=colors[i])
                    splash.after(60, lambda: blink_finish(colors, i + 1))

                blink_finish()
                return

            text, base_delay = self.BOOT_SEQUENCE[msg_index]

            if char_index == 0:
                boot_label.configure(text="")

            if char_index < len(text):
                current = boot_label.cget("text")
                boot_label.configure(text=current + text[char_index])

                char = text[char_index]
                delay = 25
                if char in ".:":
                    delay = 80
                elif char == " ":
                    delay = 15
                elif char in "▓█░":
                    delay = 10

                splash.after(delay, lambda: type_message(msg_index, char_index + 1))
            else:
                splash.after(base_delay, lambda: type_message(msg_index + 1, 0))

        splash.after(300, type_message)
        self.root.withdraw()

    def _build_ui(self):
        """メインUI構築（KAMUI Edition）"""
        self.root.deiconify()

        # ヘッダー（Glassmorphism効果）
        self._build_header()

        # メインレイアウト
        main = tk.Frame(self.root, bg=self.COLORS["bg_base"])
        main.pack(fill=tk.BOTH, expand=True, padx=30, pady=(0, 30))

        # 左側: フローコンテナ
        self._build_flow_container(main)

        # 右側: サイドパネル
        self._build_side_panel(main)

        # キーボードショートカット設定
        self._setup_keybindings()

        # runningフラグ
        self.running = True

        # 常時パルスアニメーション開始（KAMUI Enhanced Glow）
        self._start_logo_pulse()

        # 待機中アニメーション開始
        self._start_waiting_animation()

        # サブプロセス検証モード
        if self._enable_subprocess_verification:
            self._schedule_subprocess_verification()

        # 自動キャプチャ開始（5秒後に最初のキャプチャ）
        self.root.after(5000, self._start_auto_capture)

    def _build_header(self):
        """KAMUI風ヘッダー（Glassmorphism効果）"""
        # ヘッダーフレーム（半透明背景をシミュレート）
        self.header_frame = tk.Frame(
            self.root,
            bg=KAMUIColors.OBSIDIAN,
            highlightbackground=KAMUIColors.INDIGO_30,
            highlightthickness=1
        )
        self.header_frame.pack(fill=tk.X, padx=30, pady=(30, 20))

        # 内部パディング用フレーム
        header_inner = tk.Frame(self.header_frame, bg=KAMUIColors.OBSIDIAN)
        header_inner.pack(fill=tk.X, padx=16, pady=12)

        # ロゴ
        logo_frame = tk.Frame(header_inner, bg=KAMUIColors.OBSIDIAN)
        logo_frame.pack(side=tk.LEFT)

        self.logo_icon = tk.Label(
            logo_frame,
            text=self.ICONS["logo"],
            font=("Menlo", 32),
            fg=self.COLORS["accent"],
            bg=KAMUIColors.OBSIDIAN
        )
        self.logo_icon.pack(side=tk.LEFT, padx=(0, 12))

        logo_text = tk.Label(
            logo_frame,
            text="ChainCrew Monitor",
            font=("SF Pro Display", 22, "bold"),
            fg=self.COLORS["accent"],
            bg=KAMUIColors.OBSIDIAN
        )
        logo_text.pack(side=tk.LEFT)

        # ステータスバッジ + 再接続ボタン
        status_frame = tk.Frame(
            header_inner,
            bg=KAMUIColors.GRAPHITE,
            highlightbackground=KAMUIColors.ZINC,
            highlightthickness=1
        )
        status_frame.pack(side=tk.RIGHT, padx=10, pady=5)

        self.status_dot = tk.Label(
            status_frame,
            text=self.ICONS["disconnected"],
            font=("Menlo", 14),
            fg=self.COLORS["error"],
            bg=KAMUIColors.GRAPHITE
        )
        self.status_dot.pack(side=tk.LEFT, padx=(12, 6), pady=8)

        self.status_text = tk.Label(
            status_frame,
            text="LINK OFFLINE",
            font=("SF Pro Display", 11),
            fg=self.COLORS["text_dim"],
            bg=KAMUIColors.GRAPHITE
        )
        self.status_text.pack(side=tk.LEFT, padx=(0, 8), pady=8)

        # 再接続ボタン（KAMUI風）
        self.reconnect_btn = tk.Button(
            status_frame,
            text=f"{self.ICONS['reconnect']} SYNC",
            font=("SF Pro Display", 10, "bold"),
            fg=KAMUIColors.VOID_BLACK,
            bg=self.COLORS["accent"],
            activebackground=self.COLORS["accent_bright"],
            activeforeground=KAMUIColors.VOID_BLACK,
            relief=tk.FLAT,
            padx=12,
            pady=4,
            cursor="hand2",
            command=self._reconnect
        )
        self.reconnect_btn.pack(side=tk.LEFT, padx=(0, 12), pady=6)
        self._setup_button_hover(self.reconnect_btn)

    def _setup_button_hover(self, button):
        """KAMUI風ボタンホバー効果（グロー付き）"""
        original_bg = button.cget("bg")
        glow_color = self.COLORS["accent_bright"]

        def on_enter(e):
            button.configure(bg=glow_color)
            button.configure(highlightbackground=self.COLORS["accent_glow"], highlightthickness=2)

        def on_leave(e):
            button.configure(bg=original_bg)
            button.configure(highlightthickness=0)

        button.bind("<Enter>", on_enter)
        button.bind("<Leave>", on_leave)
        button.bind("<Button-1>", lambda e: self._create_button_ripple(button, e))

    def _create_button_ripple(self, button, event):
        """ボタンクリック時のリップルエフェクト"""
        # tkinterではCanvas上でのみリップルが可能なため、簡易的なフラッシュで代替
        original_bg = button.cget("bg")
        button.configure(bg=KAMUIColors.INDIGO_BRIGHT)
        self.root.after(50, lambda: button.configure(bg=original_bg))

    def _reconnect(self):
        """再接続処理"""
        self._add_log("サーバーへ再接続を開始...", "info")
        self.status_text.configure(text="RECONNECTING...")

        # 既存接続を停止
        if self.ws_loop and self.ws_loop.is_running():
            self.ws_loop.call_soon_threadsafe(self.ws_loop.stop)

        # 少し待ってから再接続
        self.root.after(500, lambda: self._start_websocket())

    def _setup_keybindings(self):
        """キーボードショートカット設定"""
        self.root.bind("<Command-r>", lambda e: self._reconnect())
        self.root.bind("<Control-r>", lambda e: self._reconnect())
        self.root.bind("<Command-l>", lambda e: self._clear_logs())
        self.root.bind("<Control-l>", lambda e: self._clear_logs())

        filter_levels = ["info", "success", "warn", "error"]
        for i, level in enumerate(filter_levels, 1):
            self.root.bind(str(i), lambda e, l=level: self._toggle_log_filter(l))

        self.root.bind("<Escape>", lambda e: self._hide_tooltip(e))

        self._add_log("キーボードショートカット有効化: ⌘R=再接続, ⌘L=クリア, 1-4=フィルター", "info")

    def _clear_logs(self):
        """ログをクリア"""
        self.logs.clear()
        if self.log_frame:
            for widget in self.log_frame.winfo_children():
                widget.destroy()
        if self.log_count_label:
            self.log_count_label.configure(text="0/0")
        self._add_log("ログをクリアしました", "info")

    def _send_notification(self, title: str, message: str, success: bool = True):
        """macOSシステム通知を送信"""
        try:
            sound = "Glass" if success else "Basso"
            script = f'''
            display notification "{message}" with title "{title}" sound name "{sound}"
            '''
            subprocess.run(["osascript", "-e", script], capture_output=True, timeout=5)
        except Exception:
            pass

    def _start_logo_pulse(self):
        """KAMUI風ロゴパルスアニメーション（Enhanced Glow）"""
        if not hasattr(self, 'logo_icon') or not self.logo_icon:
            return

        # KAMUI仕様: dim(#4338ca) ⇔ bright(#a5b4fc) を2秒サイクルで遷移
        dim = (0x43, 0x38, 0xca)       # Indigo 700
        bright = (0xa5, 0xb4, 0xfc)    # Indigo 300
        cycle_frames = 60              # 2秒サイクル (33ms * 60 = 2000ms)

        def pulse(phase=0):
            if not self.running:
                return
            try:
                if not self.logo_icon.winfo_exists():
                    return
            except tk.TclError:
                return

            # サイン波でスムーズな遷移
            t = (math.sin(phase * math.pi / 30) + 1) / 2

            r = int(dim[0] + (bright[0] - dim[0]) * t)
            g = int(dim[1] + (bright[1] - dim[1]) * t)
            b = int(dim[2] + (bright[2] - dim[2]) * t)

            color = f"#{r:02x}{g:02x}{b:02x}"
            try:
                self.logo_icon.configure(fg=color)
            except tk.TclError:
                return

            self._logo_pulse_phase = phase
            self.root.after(33, lambda: pulse((phase + 1) % cycle_frames))

        self.root.after(100, pulse)

    def _start_waiting_animation(self):
        """待機中のプログレスバーアニメーション（KAMUI Particle Flow）"""
        if not self.progress_bar:
            return

        def start_animation():
            try:
                actual_width = self.progress_bar.winfo_width()
                if actual_width < 10:
                    actual_width = 320
            except tk.TclError:
                return

            bar_height = 10
            particle_size = 4
            speed = 4

            def animate(pos=0, pulse_phase=0):
                if not self.running:
                    return
                try:
                    if not self.progress_bar.winfo_exists():
                        return
                except tk.TclError:
                    return

                try:
                    self.progress_bar.delete("waiting")
                except tk.TclError:
                    return

                if self.task_status == "completed":
                    # 完了時: 緑のパルス
                    pulse_alphas = [0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5]
                    alpha = pulse_alphas[pulse_phase % len(pulse_alphas)]

                    base_color = (0x22, 0xc5, 0x5e)  # Success
                    r = int(base_color[0] * alpha)
                    g = int(base_color[1] * alpha)
                    b = int(base_color[2] * alpha)
                    color = f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"

                    center_y = bar_height // 2
                    try:
                        for i in range(5):
                            dot_x = actual_width // 6 * (i + 1)
                            self.progress_bar.create_oval(
                                dot_x - particle_size, center_y - particle_size,
                                dot_x + particle_size, center_y + particle_size,
                                fill=color, outline="",
                                tags="waiting"
                            )
                    except tk.TclError:
                        return
                    self.root.after(100, lambda: animate(pos, (pulse_phase + 1) % len(pulse_alphas)))

                elif self.task_status == "running":
                    # 実行中: KAMUI Indigo/Violetグラデーションパーティクル
                    cycle_length = actual_width * 2
                    current_pos = pos % cycle_length
                    if current_pos > actual_width:
                        x_pos = actual_width - (current_pos - actual_width)
                    else:
                        x_pos = current_pos

                    # Indigo → Violet グラデーション
                    progress_t = x_pos / actual_width
                    indigo = (0x63, 0x66, 0xf1)
                    violet = (0x8b, 0x5c, 0xf6)

                    r = int(indigo[0] + (violet[0] - indigo[0]) * progress_t)
                    g = int(indigo[1] + (violet[1] - indigo[1]) * progress_t)
                    b = int(indigo[2] + (violet[2] - indigo[2]) * progress_t)
                    color = f"#{r:02x}{g:02x}{b:02x}"

                    center_y = bar_height // 2
                    try:
                        # メインパーティクル（グロー効果）
                        glow_radius = particle_size + 4
                        self.progress_bar.create_oval(
                            x_pos - glow_radius, center_y - glow_radius,
                            x_pos + glow_radius, center_y + glow_radius,
                            fill=KAMUIColors.INDIGO_30, outline="",
                            tags="waiting"
                        )
                        self.progress_bar.create_oval(
                            x_pos - particle_size, center_y - particle_size,
                            x_pos + particle_size, center_y + particle_size,
                            fill=color, outline="",
                            tags="waiting"
                        )

                        # トレイル
                        for i in range(1, 4):
                            trail_offset = 10 * i
                            if current_pos <= actual_width:
                                trail_x = x_pos - trail_offset
                            else:
                                trail_x = x_pos + trail_offset

                            if 0 <= trail_x <= actual_width:
                                trail_alpha = 1 - i * 0.25
                                trail_size = max(1, particle_size - i)

                                tr = int(r * trail_alpha)
                                tg = int(g * trail_alpha)
                                tb = int(b * trail_alpha)
                                trail_color = f"#{max(0, min(255, tr)):02x}{max(0, min(255, tg)):02x}{max(0, min(255, tb)):02x}"

                                self.progress_bar.create_oval(
                                    trail_x - trail_size, center_y - trail_size,
                                    trail_x + trail_size, center_y + trail_size,
                                    fill=trail_color, outline="",
                                    tags="waiting"
                                )
                    except tk.TclError:
                        return

                    self.root.after(25, lambda: animate(pos + 6, pulse_phase))

                else:
                    # 待機中: KAMUI Lavenderドットフロー
                    cycle_width = actual_width + 60
                    x = pos % cycle_width

                    for i in range(3):
                        dot_x = x - i * 18
                        if 0 <= dot_x <= actual_width:
                            alpha = 1.0 - (i * 0.3)
                            base = (0xa7, 0x8b, 0xfa)  # Lavender
                            r = int(base[0] * alpha)
                            g = int(base[1] * alpha)
                            b = int(base[2] * alpha)
                            color = f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"

                            center_y = bar_height // 2
                            try:
                                self.progress_bar.create_oval(
                                    dot_x - particle_size, center_y - particle_size,
                                    dot_x + particle_size, center_y + particle_size,
                                    fill=color, outline="",
                                    tags="waiting"
                                )
                            except tk.TclError:
                                return

                    self.root.after(40, lambda: animate(pos + speed, pulse_phase))

            animate()

        self.root.after(200, start_animation)

    def _start_auto_capture(self):
        """30秒ごとに自動キャプチャを開始"""
        self._auto_capture()

    def _auto_capture(self):
        """キャンバスをキャプチャして保存"""
        try:
            from PIL import ImageGrab
            output_path = self._PROJECT_ROOT / 'outputs' / 'tasks' / 'monitor_auto_capture.png'
            output_path.parent.mkdir(parents=True, exist_ok=True)

            # ウィンドウ座標を取得してキャプチャ
            x = self.root.winfo_rootx()
            y = self.root.winfo_rooty()
            w = self.root.winfo_width()
            h = self.root.winfo_height()
            ImageGrab.grab(bbox=(x, y, x+w, y+h)).save(str(output_path))
        except Exception as e:
            print(f'[Capture] Error: {e}')
        finally:
            # 30秒後に再実行
            self.root.after(30000, self._auto_capture)

    def _start_status_breathing(self):
        """接続時のステータスドット呼吸アニメーション（KAMUI版）"""
        if not self.status_dot:
            return

        alphas = [1.0, 0.85, 0.7, 0.6, 0.55, 0.6, 0.7, 0.85]

        def breathe(step=0):
            if not self.status_dot or not self.status_dot.winfo_exists():
                return
            if not self.connected:
                return

            base = (0x22, 0xc5, 0x5e)  # Success green
            alpha = alphas[step % len(alphas)]

            r = int(base[0] * alpha)
            g = int(base[1] * alpha)
            b = int(base[2] * alpha)
            color = f"#{r:02x}{g:02x}{b:02x}"

            self.status_dot.configure(fg=color)
            self.root.after(200, lambda: breathe((step + 1) % len(alphas)))

        breathe()

    def _spawn_success_particles(self):
        """タスク完了時のパーティクル演出（KAMUI版）"""
        if not self.root or not self.progress_bar:
            return

        try:
            bar_x = self.progress_bar.winfo_rootx() - self.root.winfo_rootx()
            bar_y = self.progress_bar.winfo_rooty() - self.root.winfo_rooty()
            bar_width = self.progress_bar.winfo_width()
        except:
            return

        particle_canvas = tk.Canvas(
            self.root,
            bg=KAMUIColors.VOID_BLACK,
            highlightthickness=0,
            width=400,
            height=150
        )
        particle_canvas.place(x=bar_x - 40, y=bar_y - 120)
        particle_canvas.tkraise()

        particles = []
        colors = [
            KAMUIColors.SUCCESS,
            KAMUIColors.SUCCESS_BRIGHT,
            KAMUIColors.INDIGO,
            KAMUIColors.LAVENDER,
            "#ffffff"
        ]

        for _ in range(15):
            x = random.randint(40, bar_width + 40)
            y = 120
            vx = random.uniform(-2, 2)
            vy = random.uniform(-5, -2)
            size = random.randint(3, 8)
            color = random.choice(colors)
            lifetime = random.randint(30, 50)

            particle_id = particle_canvas.create_oval(
                x - size, y - size, x + size, y + size,
                fill=color, outline=""
            )
            particles.append({
                "id": particle_id,
                "x": x, "y": y,
                "vx": vx, "vy": vy,
                "size": size,
                "lifetime": lifetime,
                "age": 0
            })

        def animate():
            if not particle_canvas.winfo_exists():
                return

            alive = False
            for p in particles:
                if p["age"] >= p["lifetime"]:
                    continue

                alive = True
                p["age"] += 1
                p["x"] += p["vx"]
                p["y"] += p["vy"]
                p["vy"] += 0.15

                alpha = 1 - (p["age"] / p["lifetime"])
                current_size = p["size"] * alpha

                try:
                    particle_canvas.coords(
                        p["id"],
                        p["x"] - current_size, p["y"] - current_size,
                        p["x"] + current_size, p["y"] + current_size
                    )
                except:
                    pass

            if alive:
                particle_canvas.after(30, animate)
            else:
                particle_canvas.destroy()

        animate()

    def _build_flow_container(self, parent):
        """フローコンテナ構築（KAMUI Edition - 背景グリッド付き）"""
        flow_container = tk.Frame(
            parent,
            bg=KAMUIColors.OBSIDIAN,
            highlightbackground=KAMUIColors.ZINC,
            highlightthickness=1
        )
        flow_container.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 20))

        # 上部アクセントライン（Indigo → Violet グラデーション風）
        accent_frame = tk.Frame(flow_container, bg=self.COLORS["accent"], height=3)
        accent_frame.pack(fill=tk.X)

        # Violet部分（グラデーション模倣）
        accent_frame2 = tk.Frame(flow_container, bg=KAMUIColors.VIOLET, height=1)
        accent_frame2.pack(fill=tk.X)

        # タイトル
        title_frame = tk.Frame(flow_container, bg=KAMUIColors.OBSIDIAN)
        title_frame.pack(fill=tk.X, padx=24, pady=(20, 10))

        tk.Label(
            title_frame,
            text="AGENT FLOW NETWORK",
            font=("SF Pro Display", 11, "bold"),
            fg=self.COLORS["text_dim"],
            bg=KAMUIColors.OBSIDIAN
        ).pack(side=tk.LEFT)

        # 背景グリッドCanvas（フロー表示エリアの背面）
        flow_area = tk.Frame(flow_container, bg=KAMUIColors.OBSIDIAN)
        flow_area.pack(fill=tk.BOTH, expand=True, padx=24, pady=20)

        # 背景グリッド（静的）
        self._grid_canvas = tk.Canvas(
            flow_area,
            bg=KAMUIColors.OBSIDIAN,
            highlightthickness=0
        )
        self._grid_canvas.place(relx=0, rely=0, relwidth=1, relheight=1)

        # グリッド描画（遅延実行）
        self.root.after(100, lambda: self._draw_background_grid())

        # フロー表示エリア（グリッドの上）
        self.flow_frame = tk.Frame(flow_area, bg=KAMUIColors.OBSIDIAN)
        self.flow_frame.place(relx=0, rely=0, relwidth=1, relheight=1)

        self._render_empty_state()

    def _draw_background_grid(self):
        """背景グリッド描画（薄い紫/青のグリッドライン）"""
        if not hasattr(self, '_grid_canvas') or not self._grid_canvas:
            return

        try:
            if not self._grid_canvas.winfo_exists():
                return

            self._grid_canvas.delete("grid")

            width = self._grid_canvas.winfo_width()
            height = self._grid_canvas.winfo_height()

            if width < 10 or height < 10:
                # まだサイズが確定していない場合は再試行
                self.root.after(200, self._draw_background_grid)
                return

            # グリッド間隔
            grid_spacing = 40
            grid_color = "#1a1a2e"  # 非常に薄い紫/青

            # 縦線
            for x in range(0, width, grid_spacing):
                self._grid_canvas.create_line(
                    x, 0, x, height,
                    fill=grid_color, width=1,
                    tags="grid"
                )

            # 横線
            for y in range(0, height, grid_spacing):
                self._grid_canvas.create_line(
                    0, y, width, y,
                    fill=grid_color, width=1,
                    tags="grid"
                )

            # 中央に強調線（Indigo系）
            center_x = width // 2
            center_y = height // 2
            accent_grid_color = "#2d2f5e"  # 少し明るい紫

            self._grid_canvas.create_line(
                center_x, 0, center_x, height,
                fill=accent_grid_color, width=1,
                tags="grid"
            )
            self._grid_canvas.create_line(
                0, center_y, width, center_y,
                fill=accent_grid_color, width=1,
                tags="grid"
            )

        except tk.TclError:
            pass

    def _build_side_panel(self, parent):
        """サイドパネル構築（KAMUI Edition）"""
        side_panel = tk.Frame(parent, bg=self.COLORS["bg_base"], width=380)
        side_panel.pack(side=tk.RIGHT, fill=tk.Y)
        side_panel.pack_propagate(False)

        # タスク情報パネル
        self._build_task_panel(side_panel)

        # アクティビティログパネル
        self._build_log_panel(side_panel)

    def _build_task_panel(self, parent):
        """タスク情報パネル（KAMUI Edition - CURRENT OPERATION）"""
        panel = tk.Frame(
            parent,
            bg=KAMUIColors.OBSIDIAN,
            highlightbackground=KAMUIColors.ZINC,
            highlightthickness=1
        )
        panel.pack(fill=tk.X, pady=(0, 16))

        # ヘッダー（グラスモーフィズム風）
        header = tk.Frame(panel, bg=KAMUIColors.GRAPHITE)
        header.pack(fill=tk.X)

        tk.Label(
            header,
            text="CURRENT OPERATION",
            font=("SF Pro Display", 10, "bold"),
            fg=self.COLORS["accent"],
            bg=KAMUIColors.GRAPHITE
        ).pack(side=tk.LEFT, padx=16, pady=12)

        # ボディ
        body = tk.Frame(panel, bg=KAMUIColors.OBSIDIAN)
        body.pack(fill=tk.X, padx=16, pady=12)

        # Task Name
        row1 = tk.Frame(body, bg=KAMUIColors.OBSIDIAN)
        row1.pack(fill=tk.X, pady=6)
        tk.Label(row1, text="Task", font=("SF Pro Display", 11), fg=self.COLORS["text_dim"], bg=KAMUIColors.OBSIDIAN).pack(side=tk.LEFT)
        self.task_name_label = tk.Label(row1, text="-", font=("SF Pro Display", 11, "bold"), fg=self.COLORS["accent"], bg=KAMUIColors.OBSIDIAN)
        self.task_name_label.pack(side=tk.RIGHT)

        # セパレータ
        tk.Frame(body, bg=KAMUIColors.ZINC, height=1).pack(fill=tk.X, pady=8)

        # Status
        row2 = tk.Frame(body, bg=KAMUIColors.OBSIDIAN)
        row2.pack(fill=tk.X, pady=6)
        tk.Label(row2, text="Status", font=("SF Pro Display", 11), fg=self.COLORS["text_dim"], bg=KAMUIColors.OBSIDIAN).pack(side=tk.LEFT)
        self.task_status_label = tk.Label(row2, text="● STANDBY", font=("SF Pro Display", 11, "bold"), fg=self.COLORS["text_dim"], bg=KAMUIColors.OBSIDIAN)
        self.task_status_label.pack(side=tk.RIGHT)

        # Progress
        row3 = tk.Frame(body, bg=KAMUIColors.OBSIDIAN)
        row3.pack(fill=tk.X, pady=6)
        tk.Label(row3, text="Progress", font=("SF Pro Display", 11), fg=self.COLORS["text_dim"], bg=KAMUIColors.OBSIDIAN).pack(side=tk.LEFT)
        self.progress_text = tk.Label(row3, text="0%", font=("SF Pro Display", 11, "bold"), fg=self.COLORS["accent"], bg=KAMUIColors.OBSIDIAN)
        self.progress_text.pack(side=tk.RIGHT)

        # プログレスバー（KAMUI版 - グラデーション + グロー）
        progress_frame = tk.Frame(body, bg=KAMUIColors.OBSIDIAN)
        progress_frame.pack(fill=tk.X, pady=(10, 0))

        self.progress_bar = tk.Canvas(
            progress_frame,
            width=340,
            height=10,
            bg=KAMUIColors.GRAPHITE,
            highlightthickness=0
        )
        self.progress_bar.pack(fill=tk.X)

    def _build_log_panel(self, parent):
        """アクティビティログパネル（KAMUI Edition - ACTIVITY STREAM）"""
        panel = tk.Frame(
            parent,
            bg=KAMUIColors.OBSIDIAN,
            highlightbackground=KAMUIColors.ZINC,
            highlightthickness=1
        )
        panel.pack(fill=tk.BOTH, expand=True)

        # ヘッダー
        header = tk.Frame(panel, bg=KAMUIColors.GRAPHITE)
        header.pack(fill=tk.X)

        tk.Label(
            header,
            text="ACTIVITY STREAM",
            font=("SF Pro Display", 10, "bold"),
            fg=self.COLORS["accent"],
            bg=KAMUIColors.GRAPHITE
        ).pack(side=tk.LEFT, padx=16, pady=12)

        self.log_count_label = tk.Label(
            header,
            text="0/0",
            font=("SF Mono", 10),
            fg=self.COLORS["text_dim"],
            bg=KAMUIColors.GRAPHITE
        )
        self.log_count_label.pack(side=tk.RIGHT, padx=16, pady=12)

        # フィルターボタン行（KAMUI風ピル）
        filter_frame = tk.Frame(panel, bg=KAMUIColors.OBSIDIAN)
        filter_frame.pack(fill=tk.X, padx=8, pady=(8, 4))

        filter_config = [
            ("INFO", "info", self.COLORS["accent"]),
            ("SUCCESS", "success", self.COLORS["success"]),
            ("WARN", "warn", self.COLORS["warning"]),
            ("ERROR", "error", self.COLORS["error"]),
        ]

        for label, level, color in filter_config:
            btn = tk.Button(
                filter_frame,
                text=f"✓ {label}",
                font=("SF Mono", 8, "bold"),
                fg=KAMUIColors.VOID_BLACK,
                bg=color,
                activebackground=color,
                activeforeground=KAMUIColors.VOID_BLACK,
                relief=tk.FLAT,
                padx=8,
                pady=2,
                cursor="hand2",
                command=lambda l=level: self._toggle_log_filter(l)
            )
            btn.pack(side=tk.LEFT, padx=2)
            self.filter_buttons[level] = btn

        # ログエリア
        log_canvas = tk.Canvas(panel, bg=KAMUIColors.OBSIDIAN, highlightthickness=0)
        scrollbar = ttk.Scrollbar(panel, orient=tk.VERTICAL, command=log_canvas.yview)

        self.log_frame = tk.Frame(log_canvas, bg=KAMUIColors.OBSIDIAN)
        self.log_frame.bind("<Configure>", lambda e: log_canvas.configure(scrollregion=log_canvas.bbox("all")))

        log_canvas.create_window((0, 0), window=self.log_frame, anchor=tk.NW)
        log_canvas.configure(yscrollcommand=scrollbar.set)

        # マウスホイールスクロール対応
        import platform
        is_macos = platform.system() == "Darwin"

        def _on_mousewheel_global(event):
            try:
                mouse_x = self.root.winfo_pointerx() - log_canvas.winfo_rootx()
                mouse_y = self.root.winfo_pointery() - log_canvas.winfo_rooty()
                canvas_width = log_canvas.winfo_width()
                canvas_height = log_canvas.winfo_height()

                if 0 <= mouse_x <= canvas_width and 0 <= mouse_y <= canvas_height:
                    if is_macos:
                        scroll_amount = -1 if event.delta > 0 else 1
                    else:
                        scroll_amount = int(-1 * (event.delta / 120))
                    log_canvas.yview_scroll(scroll_amount, "units")
            except Exception:
                pass

        self.root.bind_all("<MouseWheel>", _on_mousewheel_global)

        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        log_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=8, pady=8)

        self._log_canvas = log_canvas

    def _toggle_log_filter(self, level: str):
        """ログフィルターのトグル（KAMUI版）"""
        self.log_filters[level] = not self.log_filters[level]
        is_active = self.log_filters[level]
        btn = self.filter_buttons[level]

        # レベルに応じた色を取得
        level_colors = {
            "info": self.COLORS["accent"],
            "success": self.COLORS["success"],
            "warn": self.COLORS["warning"],
            "error": self.COLORS["error"],
        }
        color = level_colors.get(level, self.COLORS["accent"])

        if is_active:
            btn.configure(
                bg=color,
                fg=KAMUIColors.VOID_BLACK,
                text=f"✓ {level.upper()}",
                relief=tk.FLAT,
                font=("SF Mono", 8, "bold")
            )
        else:
            btn.configure(
                bg=KAMUIColors.GRAPHITE,
                fg=KAMUIColors.ZINC_DIM,
                text=f"✕ {level.upper()}",
                relief=tk.FLAT,
                font=("SF Mono", 8)
            )

        self._refresh_log_display()

    def _refresh_log_display(self):
        """フィルターに基づいてログ表示を更新"""
        if not self.log_frame:
            return

        for widget in self.log_frame.winfo_children():
            widget.destroy()

        visible_count = 0
        for log_entry in self.logs:
            if self.log_filters.get(log_entry["level"], True):
                self._render_log_entry(log_entry, animate=False)
                visible_count += 1

        if self.log_count_label:
            self.log_count_label.configure(text=f"{visible_count}/{len(self.logs)}")

    def _render_log_entry(self, log_entry: dict, animate: bool = True):
        """個別ログエントリの描画（KAMUI版 - スライドフェードイン）"""
        level = log_entry["level"]
        message = log_entry["message"]
        time_obj = log_entry["time"]

        level_colors = {
            "info": self.COLORS["accent"],
            "success": self.COLORS["success"],
            "warn": self.COLORS["warning"],
            "error": self.COLORS["error"],
        }
        color = level_colors.get(level, self.COLORS["text"])

        entry = tk.Frame(self.log_frame, bg=KAMUIColors.OBSIDIAN)
        entry.pack(fill=tk.X, anchor=tk.N)

        time_str = time_obj.strftime("%H:%M:%S")

        init_dim = KAMUIColors.OBSIDIAN if animate else self.COLORS["text_dim"]
        init_level = KAMUIColors.OBSIDIAN if animate else color
        init_text = KAMUIColors.OBSIDIAN if animate else self.COLORS["text"]

        time_label = tk.Label(
            entry,
            text=time_str,
            font=("SF Mono", 9),
            fg=init_dim,
            bg=KAMUIColors.OBSIDIAN
        )
        time_label.pack(side=tk.LEFT, padx=(8, 4))

        level_label = tk.Label(
            entry,
            text=level.upper(),
            font=("SF Mono", 8, "bold"),
            fg=init_level,
            bg=KAMUIColors.OBSIDIAN
        )
        level_label.pack(side=tk.LEFT, padx=(0, 8))

        msg_label = tk.Label(
            entry,
            text=message,
            font=("SF Pro Display", 10),
            fg=init_text,
            bg=KAMUIColors.OBSIDIAN,
            anchor=tk.W
        )
        msg_label.pack(side=tk.LEFT, fill=tk.X)

        if animate:
            def fade_in(step=0):
                if step > 5 or not entry.winfo_exists():
                    return

                t = (step + 1) / 6

                # Obsidian → text_dim
                obs = (0x13, 0x13, 0x16)
                dim = (0x71, 0x71, 0x7a)
                dr = int(obs[0] + (dim[0] - obs[0]) * t)
                dg = int(obs[1] + (dim[1] - obs[1]) * t)
                db = int(obs[2] + (dim[2] - obs[2]) * t)
                dim_color = f"#{dr:02x}{dg:02x}{db:02x}"

                # Obsidian → level color
                level_r = int(color[1:3], 16)
                level_g = int(color[3:5], 16)
                level_b = int(color[5:7], 16)
                lr = int(obs[0] + (level_r - obs[0]) * t)
                lg = int(obs[1] + (level_g - obs[1]) * t)
                lb = int(obs[2] + (level_b - obs[2]) * t)
                level_color = f"#{lr:02x}{lg:02x}{lb:02x}"

                # Obsidian → Silver
                silver = (0xe2, 0xe8, 0xf0)
                tr = int(obs[0] + (silver[0] - obs[0]) * t)
                tg = int(obs[1] + (silver[1] - obs[1]) * t)
                tb = int(obs[2] + (silver[2] - obs[2]) * t)
                text_color = f"#{tr:02x}{tg:02x}{tb:02x}"

                time_label.configure(fg=dim_color)
                level_label.configure(fg=level_color)
                msg_label.configure(fg=text_color)

                entry.after(40, lambda: fade_in(step + 1))

            entry.after(10, fade_in)

    def _render_empty_state(self):
        """空状態の表示（KAMUI版）"""
        for widget in self.flow_frame.winfo_children():
            widget.destroy()

        empty = tk.Frame(self.flow_frame, bg=KAMUIColors.OBSIDIAN)
        empty.pack(expand=True)

        # Hexagonアイコン
        tk.Label(
            empty,
            text=self.ICONS["logo"],
            font=("Menlo", 56),
            fg=KAMUIColors.ZINC_DIM,
            bg=KAMUIColors.OBSIDIAN
        ).pack(pady=(40, 20))

        tk.Label(
            empty,
            text="AWAITING NEURAL LINK...",
            font=("SF Pro Display", 13),
            fg=self.COLORS["text_dim"],
            bg=KAMUIColors.OBSIDIAN
        ).pack()

        tk.Label(
            empty,
            text="タスクを実行するとフローが表示されます",
            font=("SF Pro Display", 11),
            fg=KAMUIColors.ZINC_DIM,
            bg=KAMUIColors.OBSIDIAN
        ).pack(pady=(8, 0))

    def _render_flow(self):
        """フローツリーの描画（KAMUI版 - データフローアニメーション対応）"""
        # 前のアニメーション停止とコネクターリストクリア
        self._stop_connector_flow_animation()
        self._connector_canvases.clear()
        self._agent_node_widgets.clear()

        for widget in self.flow_frame.winfo_children():
            widget.destroy()

        # INPUT ノード
        self._create_node(self.flow_frame, "INPUT", self.task_name[:25], self.ICONS["input"], "input")
        self._create_connector(self.flow_frame, active=True)

        # エージェントノード
        if self.agents:
            agents_frame = tk.Frame(self.flow_frame, bg=KAMUIColors.OBSIDIAN)
            agents_frame.pack()

            for agent_id, agent in self.agents.items():
                agent_frame = tk.Frame(agents_frame, bg=KAMUIColors.OBSIDIAN)
                agent_frame.pack(side=tk.LEFT, padx=12)

                self._create_connector(agent_frame, active=agent.status == AgentStatus.COMPLETED, height=20)
                node_widget = self._create_node(
                    agent_frame,
                    agent.name,
                    "Agent",
                    self.ICONS["agent"],
                    agent.status.value,
                    agent.retry_count,
                    agent.qa_passed,
                    agent_id=agent_id,
                    agent_info=agent
                )
                # ノードウィジェットを保存（完了時パーティクル用）
                self._agent_node_widgets[agent_id] = node_widget

            self._create_connector(self.flow_frame, active=self.task_status == "completed")

        # OUTPUT ノード
        output_status = "output" if self.task_status == "completed" else "waiting"
        if self.task_status == "failed":
            output_status = "failed"
        self._create_node(self.flow_frame, "OUTPUT", "成果物", self.ICONS["output"], output_status)

        # データフローアニメーション開始（タスク実行中のみ）
        if self.task_status == "running":
            self._start_connector_flow_animation()

    def _create_node(self, parent, name: str, role: str, icon: str, status: str, retry: int = 0, qa_passed: Optional[bool] = None, agent_id: Optional[str] = None, agent_info: Optional['AgentInfo'] = None):
        """KAMUI風ノード作成（角丸 + グロー）"""
        # ステータスに応じたボーダー色
        border_colors = {
            "processing": self.COLORS["accent"],
            "completed": self.COLORS["success"],
            "output": self.COLORS["success"],
            "failed": self.COLORS["error"],
            "input": self.COLORS["input"],
            "waiting": KAMUIColors.ZINC,
        }
        border_color = border_colors.get(status, KAMUIColors.ZINC)

        # グロー効果のためのフレーム（処理中のみ）
        glow_frame = tk.Frame(parent, bg=KAMUIColors.OBSIDIAN)
        glow_frame.pack(pady=8)

        node = tk.Frame(
            glow_frame,
            bg=KAMUIColors.GRAPHITE,
            highlightbackground=border_color,
            highlightthickness=2
        )
        node.pack(padx=4, pady=4)

        # ステータスアイコン
        status_icons = {
            "processing": self.ICONS["processing"],
            "completed": self.ICONS["check"],
            "output": self.ICONS["check"],
            "failed": self.ICONS["cross"],
            "input": self.ICONS["check"],
            "waiting": self.ICONS["dot_inactive"],
        }
        status_icon = status_icons.get(status, self.ICONS["dot_inactive"])

        status_colors = {
            "processing": self.COLORS["accent"],
            "completed": self.COLORS["success"],
            "output": self.COLORS["success"],
            "failed": self.COLORS["error"],
            "input": self.COLORS["input"],
            "waiting": self.COLORS["text_dim"],
        }
        status_color = status_colors.get(status, self.COLORS["text_dim"])

        # アイコン
        tk.Label(
            node,
            text=icon,
            font=("Menlo", 26),
            fg=status_color,
            bg=KAMUIColors.GRAPHITE
        ).pack(pady=(14, 4))

        # 名前
        name_frame = tk.Frame(node, bg=KAMUIColors.GRAPHITE)
        name_frame.pack()

        tk.Label(
            name_frame,
            text=name,
            font=("SF Pro Display", 12, "bold"),
            fg=self.COLORS["text"],
            bg=KAMUIColors.GRAPHITE
        ).pack(side=tk.LEFT)

        if retry > 0:
            tk.Label(
                name_frame,
                text=f" retry:{retry}",
                font=("SF Mono", 9),
                fg=self.COLORS["warning"],
                bg=KAMUIColors.GRAPHITE
            ).pack(side=tk.LEFT)

        # ロール
        tk.Label(
            node,
            text=role,
            font=("SF Pro Display", 9),
            fg=self.COLORS["text_dim"],
            bg=KAMUIColors.GRAPHITE
        ).pack()

        # QAバッジ
        if qa_passed is not None:
            badge_color = self.COLORS["success"] if qa_passed else self.COLORS["error"]
            badge_text = "QA PASS" if qa_passed else "QA FAIL"
            tk.Label(
                node,
                text=badge_text,
                font=("SF Mono", 8, "bold"),
                fg=badge_color,
                bg=KAMUIColors.GRAPHITE
            ).pack(pady=(6, 0))

        tk.Frame(node, bg=KAMUIColors.GRAPHITE, height=14).pack()

        # 処理中アニメーション
        if status == "processing":
            self._start_node_pulse(node, border_color)

        # ツールチップ
        if agent_id and agent_info:
            node.bind("<Enter>", lambda e, aid=agent_id, ainfo=agent_info: self._show_tooltip(e, aid, ainfo))
            node.bind("<Leave>", self._hide_tooltip)
            node.configure(cursor="hand2")

            for child in node.winfo_children():
                child.bind("<Enter>", lambda e, aid=agent_id, ainfo=agent_info: self._show_tooltip(e, aid, ainfo))
                child.bind("<Leave>", self._hide_tooltip)

        return node

    def _create_connector(self, parent, active: bool = False, height: int = 30):
        """KAMUI風コネクター（データフローアニメーション付き）"""
        # Canvasで描画し、アニメーション対応
        connector_canvas = tk.Canvas(
            parent,
            width=20,
            height=height,
            bg=KAMUIColors.OBSIDIAN,
            highlightthickness=0
        )
        connector_canvas.pack()

        # 中央X座標
        cx = 10

        if active:
            # アクティブ: Indigo → Violet グラデーション線 + データフロードット
            # ベースライン（グラデーション）
            half = height // 2
            connector_canvas.create_line(cx, 0, cx, half, fill=self.COLORS["accent"], width=3, tags="line")
            connector_canvas.create_line(cx, half, cx, height, fill=KAMUIColors.VIOLET, width=3, tags="line")

            # データフローアニメーション用に保存
            self._connector_canvases.append({
                "canvas": connector_canvas,
                "height": height,
                "active": True
            })
        else:
            # 非アクティブ: グレーライン
            connector_canvas.create_line(cx, 0, cx, height, fill=KAMUIColors.ZINC, width=3, tags="line")
            self._connector_canvases.append({
                "canvas": connector_canvas,
                "height": height,
                "active": False
            })

    def _start_connector_flow_animation(self):
        """接続線上のデータフローアニメーション開始"""
        if self._connector_flow_job:
            return

        dot_positions = {}  # canvas_id -> current_y

        def animate():
            if not self.running:
                return

            for i, conn_info in enumerate(self._connector_canvases):
                canvas = conn_info["canvas"]
                height = conn_info["height"]
                active = conn_info["active"]

                if not active:
                    continue

                try:
                    if not canvas.winfo_exists():
                        continue
                except tk.TclError:
                    continue

                # ドット位置初期化または更新
                if i not in dot_positions:
                    dot_positions[i] = 0

                # 前のドットを削除
                canvas.delete("flow_dot")

                # 新しいドット位置
                y = dot_positions[i]
                cx = 10
                dot_size = 4

                # メインドット（紫）
                canvas.create_oval(
                    cx - dot_size, y - dot_size,
                    cx + dot_size, y + dot_size,
                    fill="#9D4EDD", outline="",
                    tags="flow_dot"
                )

                # グロー効果
                glow_size = dot_size + 2
                canvas.create_oval(
                    cx - glow_size, y - glow_size,
                    cx + glow_size, y + glow_size,
                    fill="", outline="#9D4EDD", width=1,
                    tags="flow_dot"
                )

                # トレイル（残像）
                for t in range(1, 4):
                    trail_y = y - t * 6
                    if trail_y >= 0:
                        alpha = 1 - t * 0.3
                        trail_size = max(1, dot_size - t)
                        # 色を薄く
                        tr = int(0x9D * alpha)
                        tg = int(0x4E * alpha)
                        tb = int(0xDD * alpha)
                        trail_color = f"#{tr:02x}{tg:02x}{tb:02x}"
                        canvas.create_oval(
                            cx - trail_size, trail_y - trail_size,
                            cx + trail_size, trail_y + trail_size,
                            fill=trail_color, outline="",
                            tags="flow_dot"
                        )

                # 位置更新（上から下へ）
                dot_positions[i] = (y + 3) % (height + 10)

            self._connector_flow_job = self.root.after(40, animate)

        animate()

    def _stop_connector_flow_animation(self):
        """接続線アニメーション停止"""
        if self._connector_flow_job:
            try:
                self.root.after_cancel(self._connector_flow_job)
            except:
                pass
            self._connector_flow_job = None

        # ドットを削除
        for conn_info in self._connector_canvases:
            try:
                conn_info["canvas"].delete("flow_dot")
            except:
                pass

    def _start_node_pulse(self, node, base_color):
        """KAMUI風ノードパルスアニメーション（強化版 - 白と紫で派手に明滅）"""
        # テスト用：パルス中のノードを保存
        self._pulse_node = node

        # ノードパルスジョブリストを初期化
        if not hasattr(self, '_node_pulse_jobs'):
            self._node_pulse_jobs = []

        # 白(#FFFFFF) ⇔ 紫(#9D4EDD) で派手に明滅
        white = (0xFF, 0xFF, 0xFF)
        violet = (0x9D, 0x4E, 0xDD)

        # 約400msサイクル (20フレーム * 20ms = 400ms)
        total_frames = 20

        def pulse(frame=0):
            if not self.running or not node.winfo_exists():
                return

            # サイン波で滑らかに遷移 (0→1→0)
            t = (math.sin(frame * math.pi / (total_frames / 2)) + 1) / 2

            # 白 → 紫 の補間
            r = int(violet[0] + (white[0] - violet[0]) * t)
            g = int(violet[1] + (white[1] - violet[1]) * t)
            b = int(violet[2] + (white[2] - violet[2]) * t)

            current_color = f"#{r:02x}{g:02x}{b:02x}"

            # ボーダー太さも変化させて更に目立つ (2 ⇔ 6)
            thickness = int(2 + 4 * t)

            node.configure(highlightbackground=current_color, highlightthickness=thickness)
            self._pulse_current_color = current_color  # テスト用

            job_id = node.after(20, lambda: pulse((frame + 1) % total_frames))
            self._node_pulse_jobs.append((node, job_id))

        pulse()

    def _generate_pulse_gradient(self, base_color: str, steps: int = 8) -> list:
        """パルス用グラデーション色リスト（KAMUI版）- 互換性のため残す"""
        r = int(base_color[1:3], 16)
        g = int(base_color[3:5], 16)
        b = int(base_color[5:7], 16)

        # 白方向へグロー（より明るく）
        target_r, target_g, target_b = 0xFF, 0xFF, 0xFF

        colors = []
        for i in range(steps):
            if i < steps // 2:
                t = i / (steps // 2)
            else:
                t = (steps - i) / (steps // 2)

            cr = int(r + (target_r - r) * t)
            cg = int(g + (target_g - g) * t)
            cb = int(b + (target_b - b) * t)

            colors.append(f"#{cr:02x}{cg:02x}{cb:02x}")

        return colors

    def _spawn_node_completion_particles(self, node):
        """ノード完了時のパーティクルエフェクト（緑系の光の粒子）"""
        if not self.root or not node:
            return

        try:
            # ノードの位置を取得
            node_x = node.winfo_rootx() - self.root.winfo_rootx()
            node_y = node.winfo_rooty() - self.root.winfo_rooty()
            node_width = node.winfo_width()
            node_height = node.winfo_height()
        except:
            return

        # パーティクル用Canvas（ノードの中心を基準に）
        canvas_size = 200
        particle_canvas = tk.Canvas(
            self.root,
            bg=KAMUIColors.OBSIDIAN,
            highlightthickness=0,
            width=canvas_size,
            height=canvas_size
        )

        # ノード中心にCanvas配置
        center_x = node_x + node_width // 2 - canvas_size // 2
        center_y = node_y + node_height // 2 - canvas_size // 2
        particle_canvas.place(x=center_x, y=center_y)
        particle_canvas.tkraise()

        # パーティクル生成
        particles = []
        colors = [
            "#00FF88",  # 明るい緑
            "#22c55e",  # Success
            "#4ade80",  # Success Bright
            "#86efac",  # ライトグリーン
            "#ffffff",  # 白
        ]

        center = canvas_size // 2

        for _ in range(12):
            # 中心から放射状に
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(3, 7)
            vx = math.cos(angle) * speed
            vy = math.sin(angle) * speed

            size = random.randint(2, 5)
            color = random.choice(colors)
            lifetime = random.randint(15, 30)  # 0.5〜1秒

            particle_id = particle_canvas.create_oval(
                center - size, center - size,
                center + size, center + size,
                fill=color, outline=""
            )

            particles.append({
                "id": particle_id,
                "x": center,
                "y": center,
                "vx": vx,
                "vy": vy,
                "size": size,
                "lifetime": lifetime,
                "age": 0
            })

        self._completion_particle_canvases.append(particle_canvas)

        def animate():
            if not particle_canvas.winfo_exists():
                return

            alive = False
            for p in particles:
                if p["age"] >= p["lifetime"]:
                    continue

                alive = True
                p["age"] += 1
                p["x"] += p["vx"]
                p["y"] += p["vy"]
                p["vy"] += 0.2  # 軽い重力

                # フェードアウト
                alpha = 1 - (p["age"] / p["lifetime"])
                current_size = max(1, p["size"] * alpha)

                try:
                    particle_canvas.coords(
                        p["id"],
                        p["x"] - current_size, p["y"] - current_size,
                        p["x"] + current_size, p["y"] + current_size
                    )
                except:
                    pass

            if alive:
                particle_canvas.after(33, animate)
            else:
                try:
                    particle_canvas.destroy()
                    if particle_canvas in self._completion_particle_canvases:
                        self._completion_particle_canvases.remove(particle_canvas)
                except:
                    pass

        animate()

    def _add_log(self, message: str, level: str = "info"):
        """ログエントリ追加"""
        if not self.log_frame:
            return

        log_entry = {"message": message, "level": level, "time": datetime.now()}
        self.logs.append(log_entry)

        if self.log_filters.get(level, True):
            self._render_log_entry(log_entry)

        if self.log_count_label:
            visible = sum(1 for log in self.logs if self.log_filters.get(log["level"], True))
            self.log_count_label.configure(text=f"{visible}/{len(self.logs)}")

        if len(self.logs) > 100:
            self.logs = self.logs[-100:]
            self._refresh_log_display()

    def _update_progress(self, percent: int):
        """プログレスバー更新（KAMUI版 - グラデーション + グロー）"""
        if not self.progress_bar:
            return

        self.progress_bar.delete("all")
        width = self.progress_bar.winfo_width()
        height = 10
        fill_width = int(width * percent / 100)

        if fill_width > 0:
            # グラデーション描画（Indigo → Violet）
            gradient_steps = max(1, fill_width // 5)
            for i in range(gradient_steps):
                x1 = fill_width * i / gradient_steps
                x2 = fill_width * (i + 1) / gradient_steps

                t = i / gradient_steps
                indigo = (0x63, 0x66, 0xf1)
                violet = (0x8b, 0x5c, 0xf6)

                r = int(indigo[0] + (violet[0] - indigo[0]) * t)
                g = int(indigo[1] + (violet[1] - indigo[1]) * t)
                b = int(indigo[2] + (violet[2] - indigo[2]) * t)

                color = f"#{r:02x}{g:02x}{b:02x}"

                self.progress_bar.create_rectangle(
                    x1, 0, x2, height,
                    fill=color, outline=""
                )

            if 0 < percent < 100:
                self._start_shine_animation(fill_width, height)
            else:
                self._stop_shine_animation()

        if self.progress_text:
            self.progress_text.configure(text=f"{percent}%")

        if percent == 100:
            self._draw_completion_gradient(fill_width, height)

    def _start_shine_animation(self, fill_width: int, bar_height: int):
        """KAMUI風シャインアニメーション"""
        if self._shine_job:
            return

        shine_width = 50
        speed = 4

        def animate_shine():
            if not self.progress_bar or not self.progress_bar.winfo_exists():
                self._shine_job = None
                return

            self.progress_bar.delete("shine")

            try:
                current_percent = int(self.progress_text.cget("text").rstrip("%")) if self.progress_text else 0
            except:
                current_percent = 0

            current_fill = int(self.progress_bar.winfo_width() * current_percent / 100)

            if current_fill <= 0 or current_percent >= 100:
                self._shine_job = None
                return

            self._shine_position += speed
            if self._shine_position > current_fill + shine_width:
                self._shine_position = -shine_width

            shine_x = self._shine_position
            if shine_x < current_fill:
                x1 = max(0, shine_x - shine_width)
                x2 = min(current_fill, shine_x)

                gradient_steps = 10
                for i in range(gradient_steps):
                    step_x1 = x1 + (x2 - x1) * i / gradient_steps
                    step_x2 = x1 + (x2 - x1) * (i + 1) / gradient_steps

                    center_dist = abs(i - gradient_steps / 2) / (gradient_steps / 2)
                    alpha = 1.0 - center_dist

                    # Lavender グロー
                    base = (0xa7, 0x8b, 0xfa)
                    target = (255, 255, 255)

                    r = int(base[0] + (target[0] - base[0]) * alpha * 0.5)
                    g = int(base[1] + (target[1] - base[1]) * alpha * 0.5)
                    b = int(base[2] + (target[2] - base[2]) * alpha * 0.5)

                    color = f"#{r:02x}{g:02x}{b:02x}"

                    self.progress_bar.create_rectangle(
                        step_x1, 0, step_x2, bar_height,
                        fill=color, outline="",
                        tags="shine"
                    )

            self._shine_job = self.progress_bar.after(25, animate_shine)

        animate_shine()

    def _stop_shine_animation(self):
        """シャインアニメーション停止"""
        if self._shine_job and self.progress_bar:
            try:
                self.progress_bar.after_cancel(self._shine_job)
            except:
                pass
        self._shine_job = None
        self._shine_position = 0.0

    def _draw_completion_gradient(self, width: int, height: int):
        """完了時のグラデーション描画（KAMUI Success）"""
        if not self.progress_bar:
            return

        self.progress_bar.delete("all")

        gradient_steps = 20
        for i in range(gradient_steps):
            x1 = width * i / gradient_steps
            x2 = width * (i + 1) / gradient_steps

            success = (0x22, 0xc5, 0x5e)
            bright = (0x4a, 0xde, 0x80)

            t = i / gradient_steps
            r = int(success[0] + (bright[0] - success[0]) * t)
            g = int(success[1] + (bright[1] - success[1]) * t)
            b = int(success[2] + (bright[2] - success[2]) * t)

            color = f"#{r:02x}{g:02x}{b:02x}"

            self.progress_bar.create_rectangle(
                x1, 0, x2, height,
                fill=color, outline=""
            )

    def _show_tooltip(self, event, agent_id: str, agent: 'AgentInfo'):
        """KAMUI風ツールチップ表示"""
        if self._tooltip:
            self._tooltip.destroy()

        self._tooltip = tk.Toplevel(self.root)
        self._tooltip.overrideredirect(True)
        self._tooltip.attributes("-alpha", 0.95)

        x = event.x_root + 15
        y = event.y_root + 10

        frame = tk.Frame(
            self._tooltip,
            bg=KAMUIColors.OBSIDIAN,
            highlightbackground=self.COLORS["accent"],
            highlightthickness=1
        )
        frame.pack()

        # ヘッダー
        header = tk.Frame(frame, bg=KAMUIColors.GRAPHITE)
        header.pack(fill=tk.X)

        tk.Label(
            header,
            text=f"  {agent.name}",
            font=("SF Pro Display", 11, "bold"),
            fg=self.COLORS["accent"],
            bg=KAMUIColors.GRAPHITE
        ).pack(side=tk.LEFT, padx=8, pady=6)

        status_color = {
            AgentStatus.WAITING: self.COLORS["text_dim"],
            AgentStatus.PROCESSING: self.COLORS["warning"],
            AgentStatus.COMPLETED: self.COLORS["success"],
            AgentStatus.FAILED: self.COLORS["error"],
        }.get(agent.status, self.COLORS["text_dim"])

        tk.Label(
            header,
            text=agent.status.value.upper(),
            font=("SF Mono", 9, "bold"),
            fg=status_color,
            bg=KAMUIColors.GRAPHITE
        ).pack(side=tk.RIGHT, padx=8, pady=6)

        # 詳細情報
        body = tk.Frame(frame, bg=KAMUIColors.OBSIDIAN)
        body.pack(fill=tk.X, padx=10, pady=8)

        if agent.retry_count > 0:
            tk.Label(
                body,
                text=f"リトライ: {agent.retry_count}回",
                font=("SF Pro Display", 10),
                fg=self.COLORS["warning"],
                bg=KAMUIColors.OBSIDIAN
            ).pack(anchor=tk.W)

        if agent.qa_passed is not None:
            qa_color = self.COLORS["success"] if agent.qa_passed else self.COLORS["error"]
            qa_text = "QA: PASS" if agent.qa_passed else "QA: FAIL"
            tk.Label(
                body,
                text=qa_text,
                font=("SF Pro Display", 10),
                fg=qa_color,
                bg=KAMUIColors.OBSIDIAN
            ).pack(anchor=tk.W)

        if agent.qa_feedback:
            feedback_text = agent.qa_feedback[:50] + "..." if len(agent.qa_feedback) > 50 else agent.qa_feedback
            tk.Label(
                body,
                text=f"フィードバック: {feedback_text}",
                font=("SF Pro Display", 9),
                fg=self.COLORS["text_dim"],
                bg=KAMUIColors.OBSIDIAN,
                wraplength=200
            ).pack(anchor=tk.W, pady=(4, 0))

        self._tooltip.geometry(f"+{x}+{y}")

    def _hide_tooltip(self, event):
        """ツールチップ非表示"""
        if self._tooltip:
            self._tooltip.destroy()
            self._tooltip = None

    def _trigger_glitch_effect(self, intensity: str = "medium"):
        """KAMUI風グリッチエフェクト"""
        if not self.root:
            return

        params = {
            "light": {"flashes": 2, "duration": 50, "color": self.COLORS["warning"]},
            "medium": {"flashes": 4, "duration": 40, "color": self.COLORS["error"]},
            "heavy": {"flashes": 6, "duration": 30, "color": "#ff0000"},
        }
        config = params.get(intensity, params["medium"])

        glitch = tk.Toplevel(self.root)
        glitch.overrideredirect(True)
        glitch.attributes("-alpha", 0.0)
        glitch.configure(bg=config["color"])

        x = self.root.winfo_x()
        y = self.root.winfo_y()
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        glitch.geometry(f"{w}x{h}+{x}+{y}")

        noise_canvas = tk.Canvas(glitch, bg=config["color"], highlightthickness=0)
        noise_canvas.pack(fill=tk.BOTH, expand=True)

        def draw_noise():
            noise_canvas.delete("all")
            for _ in range(random.randint(5, 15)):
                y_pos = random.randint(0, h)
                line_height = random.randint(2, 8)
                alpha_variation = random.choice([KAMUIColors.VOID_BLACK, "#ffffff", config["color"]])
                noise_canvas.create_rectangle(
                    0, y_pos, w, y_pos + line_height,
                    fill=alpha_variation, outline=""
                )

        def glitch_flash(count=0):
            if count >= config["flashes"] * 2:
                glitch.destroy()
                return

            if count % 2 == 0:
                glitch.attributes("-alpha", random.uniform(0.1, 0.4))
                draw_noise()
                offset_x = random.randint(-5, 5)
                offset_y = random.randint(-3, 3)
                glitch.geometry(f"{w}x{h}+{x + offset_x}+{y + offset_y}")
            else:
                glitch.attributes("-alpha", 0.0)

            self.root.after(config["duration"], lambda: glitch_flash(count + 1))

        glitch_flash()

    def _update_connection_status(self, connected: bool):
        """接続状態更新（KAMUI版）"""
        self.connected = connected
        status_str = "CONNECTED" if connected else "DISCONNECTED"
        print(f"[Monitor] Connection status: {status_str}")

        if self.status_dot and self.status_text:
            if connected:
                self.status_dot.configure(fg=self.COLORS["success"], text=self.ICONS["connected"])
                self.status_text.configure(text="NEURAL LINK ACTIVE")
                self._start_status_breathing()
            else:
                self.status_dot.configure(fg=self.COLORS["error"], text=self.ICONS["disconnected"])
                self.status_text.configure(text="LINK OFFLINE")

    # WebSocket イベントハンドラ
    def _handle_event(self, data: dict):
        """イベント処理"""
        event = data.get("event")
        payload = data.get("payload", {})
        print(f"[Monitor] Event received: {event}")

        event_id = data.get("id", json.dumps(data))
        if event_id in self.processed_event_ids:
            return
        self.processed_event_ids.add(event_id)

        if event == "state_replay":
            events = payload.get("events", [])
            for e in events:
                self._handle_event(e)
            return

        if event == "task_started":
            self._on_task_started(payload)
        elif event == "agent_started":
            self._on_agent_started(payload)
        elif event == "agent_completed":
            self._on_agent_completed(payload)
        elif event == "qa_result":
            self._on_qa_result(payload)
        elif event == "retry":
            self._on_retry(payload)
        elif event == "task_completed":
            self._on_task_completed(payload)
        elif event == "task_failed":
            self._on_task_failed(payload)
        elif event == "screenshot_request":
            self._on_screenshot_request(payload)

    def _on_screenshot_request(self, payload):
        """スクリーンショットリクエスト処理"""
        default_output = str(self._PROJECT_ROOT / 'outputs' / 'tasks' / 'monitor_snapshot.png')
        output_path = payload.get("output_path", default_output)
        request_id = payload.get("request_id", "unknown")

        try:
            # PILでウィンドウキャプチャ
            from PIL import ImageGrab
            from pathlib import Path

            # ウィンドウの位置とサイズを取得
            x = self.root.winfo_rootx()
            y = self.root.winfo_rooty()
            w = self.root.winfo_width()
            h = self.root.winfo_height()

            # スクリーンショット取得
            screenshot = ImageGrab.grab(bbox=(x, y, x + w, y + h))

            # 保存
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            screenshot.save(output_path)

            self._add_log(f"スクリーンショット保存: {output_path}", "success")
            print(f"[Monitor] Screenshot saved: {output_path}")

            # 完了通知を送信
            self._send_screenshot_response(request_id, True, output_path)

        except Exception as e:
            error_msg = str(e)
            self._add_log(f"スクリーンショット失敗: {error_msg}", "error")
            print(f"[Monitor] Screenshot failed: {error_msg}")
            self._send_screenshot_response(request_id, False, output_path, error_msg)

    def _send_screenshot_response(self, request_id: str, success: bool, output_path: str, error: str = None):
        """スクリーンショット完了レスポンスを送信"""
        if not self.ws:
            return

        response = {
            "event": "screenshot_completed",
            "payload": {
                "request_id": request_id,
                "success": success,
                "output_path": output_path,
                "timestamp": datetime.now().isoformat()
            }
        }
        if error:
            response["payload"]["error"] = error

        # WebSocketで送信（非同期なのでスレッドセーフに）
        try:
            if self.ws_loop and self.ws_loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    self.ws.send(json.dumps(response, ensure_ascii=False)),
                    self.ws_loop
                )
            else:
                print(f"[Monitor] WebSocket event loop not available")
        except Exception as e:
            print(f"[Monitor] Failed to send screenshot response: {e}")

    def _on_task_started(self, payload):
        """タスク開始"""
        self.processed_event_ids.clear()
        self.task_name = payload.get("task_name", "タスク実行中")
        self.task_status = "running"
        self.agents.clear()

        # フロー情報からエージェントを初期化（WAITING状態で）
        flow = payload.get("flow", [])
        for agent_id in flow:
            agent_name = agent_id.replace("_", " ").title()
            self.agents[agent_id] = AgentInfo(name=agent_name, status=AgentStatus.WAITING)

        if self.task_name_label:
            display_name = self.task_name[:20] + "..." if len(self.task_name) > 20 else self.task_name
            self.task_name_label.configure(text=display_name)
        if self.task_status_label:
            self.task_status_label.configure(text="● PROCESSING", fg=self.COLORS["warning"])

        self._add_log(f"タスク開始: {self.task_name}", "info")
        self._render_flow()

    def _on_agent_started(self, payload):
        """エージェント開始"""
        agent_id = payload.get("agent_id", payload.get("agent_name"))
        agent_name = payload.get("agent_name")

        self.agents[agent_id] = AgentInfo(name=agent_name, status=AgentStatus.PROCESSING)
        self._add_log(f"{agent_name} 処理開始", "info")
        self._render_flow()
        self._update_progress(self._calc_progress())

    def _on_agent_completed(self, payload):
        """エージェント完了"""
        agent_id = payload.get("agent_id", payload.get("agent_name"))

        if agent_id in self.agents:
            self.agents[agent_id].status = AgentStatus.COMPLETED

        self._add_log(f"{payload.get('agent_name')} 完了", "success")
        self._render_flow()
        self._update_progress(self._calc_progress())

        # 完了時パーティクルエフェクト（少し遅延させてノード描画後に実行）
        if agent_id in self._agent_node_widgets:
            self.root.after(100, lambda: self._spawn_node_completion_particles(
                self._agent_node_widgets.get(agent_id)
            ))

    def _on_qa_result(self, payload):
        """QA結果"""
        agent_id = payload.get("agent_id", payload.get("agent_name"))
        passed = payload.get("passed", False)
        feedback = payload.get("feedback", "")

        if agent_id in self.agents:
            self.agents[agent_id].qa_passed = passed
            self.agents[agent_id].qa_feedback = feedback
            if not passed:
                self.agents[agent_id].status = AgentStatus.FAILED

        level = "success" if passed else "error"
        msg = f"QA: {payload.get('agent_name')} - {'PASS' if passed else 'FAIL'}"
        if feedback:
            msg += f" ({feedback})"
        self._add_log(msg, level)
        self._render_flow()

        if not passed:
            self._trigger_glitch_effect("medium")

    def _on_retry(self, payload):
        """リトライ"""
        agent_id = payload.get("agent_id", payload.get("agent_name"))

        if agent_id in self.agents:
            self.agents[agent_id].retry_count += 1
            self.agents[agent_id].status = AgentStatus.PROCESSING

        attempt = payload.get("attempt", self.agents[agent_id].retry_count if agent_id in self.agents else 1)
        self._add_log(f"リトライ: {payload.get('agent_name')} ({attempt}回目)", "warn")
        self._render_flow()

    def _on_task_completed(self, payload):
        """タスク完了"""
        self.task_status = "completed"

        if self.task_status_label:
            self.task_status_label.configure(text="● COMPLETED", fg=self.COLORS["success"])

        self._add_log("タスク完了", "success")
        self._update_progress(100)
        self._render_flow()
        self._completion_flash()
        self._spawn_success_particles()

        self._send_notification(
            "ChainCrew タスク完了",
            f"✅ {self.task_name[:30]}",
            success=True
        )

    def _on_task_failed(self, payload):
        """タスク失敗"""
        self.task_status = "failed"
        error = payload.get("error", "unknown")

        if self.task_status_label:
            self.task_status_label.configure(text="● FAILED", fg=self.COLORS["error"])

        self._add_log(f"タスク失敗: {error}", "error")
        self._render_flow()
        self._trigger_glitch_effect("heavy")

        self._send_notification(
            "ChainCrew タスク失敗",
            f"❌ {self.task_name[:30]}: {error[:20]}",
            success=False
        )

    def _calc_progress(self) -> int:
        """進捗計算"""
        if not self.agents:
            return 0
        completed = sum(1 for a in self.agents.values() if a.status == AgentStatus.COMPLETED)
        return int((completed / len(self.agents)) * 100)

    def _completion_flash(self):
        """KAMUI風完了時フラッシュ"""
        if not self.root:
            return

        flash = tk.Toplevel(self.root)
        flash.overrideredirect(True)
        flash.attributes("-alpha", 0.25)
        flash.configure(bg=KAMUIColors.INDIGO_BRIGHT)

        x = self.root.winfo_x()
        y = self.root.winfo_y()
        w = self.root.winfo_width()
        h = self.root.winfo_height()
        flash.geometry(f"{w}x{h}+{x}+{y}")

        def fade(alpha=0.25):
            if alpha <= 0:
                flash.destroy()
                return
            flash.attributes("-alpha", alpha)
            self.root.after(40, lambda: fade(alpha - 0.04))

        self.root.after(100, fade)

    # WebSocketクライアント
    def _start_websocket(self):
        """WebSocketクライアント接続開始"""
        if not WEBSOCKETS_AVAILABLE:
            self._add_log("websockets未インストール: pip install websockets", "error")
            return

        def ws_client_thread():
            # 新しいイベントループを作成して保持
            self.ws_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.ws_loop)
            try:
                # クライアント接続を開始
                self.ws_loop.run_until_complete(self._ws_client_connect())
            except Exception as e:
                print(f"[Monitor] WebSocket client thread error: {e}")
            finally:
                # 保留中のタスクをキャンセル
                try:
                    pending = asyncio.all_tasks(self.ws_loop)
                    for task in pending:
                        task.cancel()
                    self.ws_loop.close()
                except:
                    pass
                self.ws_loop = None

        self.ws_thread = threading.Thread(target=ws_client_thread, daemon=True)
        self.ws_thread.start()

    async def _ws_client_connect(self):
        """WebSocketクライアントとして接続"""
        # websockets 14.0+ の新しいAPI
        try:
            from websockets.asyncio.client import connect
        except ImportError:
            # 古いバージョン向けフォールバック
            from websockets import connect

        uri = f"ws://localhost:{self.port}"
        retry_count = 0

        while self.running:
            try:
                print(f"[Monitor] Connecting to {uri}...")
                self.root.after(0, lambda: self._add_log(f"サーバーに接続中: {uri}", "info"))

                async with connect(uri, ping_interval=30, ping_timeout=10) as ws:
                    retry_count = 0  # 接続成功でリセット
                    print(f"[Monitor] Connected to {uri}")
                    self.root.after(0, lambda: self._update_connection_status(True))
                    self.root.after(0, lambda: self._add_log(f"サーバー接続成功: {uri}", "success"))

                    async for message in ws:
                        if not self.running:
                            break
                        try:
                            data = json.loads(message)
                            self.root.after(0, lambda d=data: self._handle_event(d))
                        except json.JSONDecodeError:
                            pass

            except Exception as e:
                retry_count += 1
                wait_time = min(3 * retry_count, 30)  # 最大30秒まで指数バックオフ
                print(f"[Monitor] Connection failed: {e}, retrying in {wait_time}s... (attempt {retry_count})")
                self.root.after(0, lambda: self._update_connection_status(False))
                if retry_count == 1:
                    self.root.after(0, lambda: self._add_log(f"接続失敗、再接続中...", "warning"))
                await asyncio.sleep(wait_time)

    def stop(self):
        """アプリケーション停止"""
        self.running = False
        self._stop_shine_animation()
        self._stop_connector_flow_animation()

        # WebSocketイベントループを停止（クライアント接続終了）
        if self.ws_loop and self.ws_loop.is_running():
            self.ws_loop.call_soon_threadsafe(self.ws_loop.stop)

        # ノードパルスジョブをキャンセル
        if hasattr(self, '_node_pulse_jobs'):
            for node, job_id in self._node_pulse_jobs:
                try:
                    node.after_cancel(job_id)
                except:
                    pass
            self._node_pulse_jobs.clear()
        if self._tooltip:
            self._tooltip.destroy()
        if self.root:
            self.root.quit()

    # ========== アニメーション自己検証機能 ==========

    def _schedule_subprocess_verification(self):
        """サブプロセス起動時のアニメーション検証をスケジュール"""
        if not self._subprocess_log_func:
            return

        log = self._subprocess_log_func
        log("Scheduling subprocess animation verification...")

        sample_interval_ms = 300
        test_duration_ms = 8000
        samples_collected = {"logo": [], "progress": []}

        def collect_sample():
            if not self.running:
                return

            try:
                if self.logo_icon and self.logo_icon.winfo_exists():
                    color = self.logo_icon.cget("fg")
                    samples_collected["logo"].append(color)
            except tk.TclError:
                pass

            try:
                if self.progress_bar and self.progress_bar.winfo_exists():
                    items = self.progress_bar.find_withtag("waiting")
                    count = len(items)
                    samples_collected["progress"].append(count)
            except tk.TclError:
                pass

        def run_sampling(elapsed_ms=0):
            if elapsed_ms >= test_duration_ms:
                self.root.after(100, lambda: evaluate_and_log())
                return

            collect_sample()
            self.root.after(sample_interval_ms, lambda: run_sampling(elapsed_ms + sample_interval_ms))

        def evaluate_and_log():
            log("\n" + "=" * 50)
            log("SUBPROCESS ANIMATION VERIFICATION RESULTS")
            log("=" * 50)

            logo_samples = samples_collected["logo"]
            log(f"\n[1] Logo Pulse Animation")
            log(f"    Samples collected: {len(logo_samples)}")

            if len(logo_samples) < 3:
                log(f"    Status: FAIL - Not enough samples")
            else:
                unique_colors = set(logo_samples)
                log(f"    Unique colors: {len(unique_colors)}")
                log(f"    Sample values: {logo_samples[:8]}{'...' if len(logo_samples) > 8 else ''}")

                if len(unique_colors) >= 3:
                    log(f"    Status: PASS - Animation working correctly")
                elif len(unique_colors) == 1:
                    log(f"    Status: FAIL - Color not changing (stuck at {logo_samples[0]})")
                else:
                    log(f"    Status: PARTIAL - Limited color variation ({len(unique_colors)} colors)")

            progress_samples = samples_collected["progress"]
            log(f"\n[2] Progress Bar Animation")
            log(f"    Samples collected: {len(progress_samples)}")

            if len(progress_samples) < 3:
                log(f"    Status: FAIL - Not enough samples")
            else:
                has_dots = any(count > 0 for count in progress_samples)
                unique_counts = set(progress_samples)
                max_dots = max(progress_samples) if progress_samples else 0
                log(f"    Dots present: {has_dots}")
                log(f"    Max dots: {max_dots}")
                log(f"    Sample values: {progress_samples}")

                if has_dots and len(unique_counts) >= 2:
                    log(f"    Status: PASS - Dots animating correctly")
                elif has_dots:
                    log(f"    Status: PARTIAL - Dots present but not moving")
                else:
                    log(f"    Status: FAIL - No dots detected")

            logo_ok = len(set(samples_collected["logo"])) >= 3
            progress_ok = any(c > 0 for c in samples_collected["progress"]) and len(set(samples_collected["progress"])) >= 2

            log("\n" + "=" * 50)
            if logo_ok and progress_ok:
                log("OVERALL: ALL PASS - Animations working in subprocess!")
            elif logo_ok or progress_ok:
                log("OVERALL: PARTIAL - Some animations working")
            else:
                log("OVERALL: FAIL - Animations not working in subprocess")
            log("=" * 50)

            log(f"\nDebug Info:")
            log(f"  self.running: {self.running}")
            log(f"  logo_icon exists: {self.logo_icon is not None}")
            log(f"  progress_bar exists: {self.progress_bar is not None}")
            try:
                if self.logo_icon:
                    log(f"  logo_icon.winfo_exists(): {self.logo_icon.winfo_exists()}")
                if self.progress_bar:
                    log(f"  progress_bar.winfo_exists(): {self.progress_bar.winfo_exists()}")
                    log(f"  progress_bar.winfo_width(): {self.progress_bar.winfo_width()}")
            except Exception as e:
                log(f"  Error checking widget state: {e}")

        log(f"Waiting 1 second for UI to stabilize...")
        self.root.after(1000, run_sampling)

    def run_animation_test(self):
        """アニメーション動作検証モード（待機中 + タスク実行中）"""
        log_path = "/tmp/animation_verification.log"
        results = {
            "logo_pulse": {"status": "UNTESTED", "samples": [], "verdict": ""},
            "progress_animation": {"status": "UNTESTED", "samples": [], "verdict": ""},
            "node_pulse": {"status": "UNTESTED", "samples": [], "verdict": ""},
            "shine_animation": {"status": "UNTESTED", "samples": [], "verdict": ""},
            "overall": "UNTESTED"
        }

        def write_log(message: str):
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(log_path, "a") as f:
                f.write(f"[{timestamp}] {message}\n")
            print(f"[AnimTest] {message}")

        with open(log_path, "w") as f:
            f.write("=" * 60 + "\n")
            f.write("ChainCrew Monitor Animation Verification Report\n")
            f.write(f"Test started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write("=" * 60 + "\n\n")

        write_log("Starting animation verification test...")

        self.root = tk.Tk()
        self.root.title("ChainCrew Monitor - Animation Test")
        self.root.geometry("1200x800")
        self.root.configure(bg=self.COLORS["bg_base"])

        self._build_ui_for_test()

        # Phase 1: 待機中アニメーションテスト (3秒)
        # Phase 2: タスク実行中アニメーションテスト (5秒)
        phase1_duration_ms = 3000
        phase2_duration_ms = 5000
        sample_interval_ms = 150
        samples_collected = {"logo": [], "progress": [], "node_colors": [], "shine_positions": []}

        def collect_logo_sample():
            if not self.running:
                return
            try:
                if self.logo_icon and self.logo_icon.winfo_exists():
                    color = self.logo_icon.cget("fg")
                    samples_collected["logo"].append(color)
                    write_log(f"Logo sample: {color}")
            except tk.TclError:
                pass

        def collect_progress_sample():
            if not self.running:
                return
            try:
                if self.progress_bar and self.progress_bar.winfo_exists():
                    items = self.progress_bar.find_withtag("waiting")
                    count = len(items)
                    samples_collected["progress"].append(count)
                    write_log(f"Progress dots sample: {count} items")
            except tk.TclError:
                pass

        def collect_node_sample():
            """処理中ノードの色をサンプリング"""
            if not self.running:
                return
            try:
                # _pulse_current_colorから直接取得（最も信頼性が高い）
                if hasattr(self, '_pulse_current_color') and self._pulse_current_color:
                    samples_collected["node_colors"].append(self._pulse_current_color)
                    write_log(f"Node pulse sample: {self._pulse_current_color}")
                    return

                # フォールバック: _pulse_nodeから取得
                if hasattr(self, '_pulse_node') and self._pulse_node.winfo_exists():
                    color = self._pulse_node.cget("highlightbackground")
                    samples_collected["node_colors"].append(color)
                    write_log(f"Node pulse sample (fallback): {color}")
            except (tk.TclError, AttributeError) as e:
                write_log(f"Node sample error: {e}")

        def collect_shine_sample():
            """シャインアニメーションの位置をサンプリング"""
            if not self.running:
                return
            try:
                if self.progress_bar and self.progress_bar.winfo_exists():
                    shine_items = self.progress_bar.find_withtag("shine")
                    if shine_items:
                        coords = self.progress_bar.coords(shine_items[0])
                        if coords:
                            samples_collected["shine_positions"].append(coords[0])
                            write_log(f"Shine position sample: {coords[0]:.1f}")
            except tk.TclError:
                pass

        def capture_screenshot(name):
            """スクリーンショットを撮影"""
            import subprocess
            from pathlib import Path
            # UI更新を強制
            self.root.update_idletasks()
            output_dir = Path("outputs/tasks")
            output_dir.mkdir(parents=True, exist_ok=True)
            filepath = output_dir / f"anim_test_{name}.png"
            subprocess.run(["screencapture", "-x", str(filepath)], capture_output=True)
            write_log(f"[Screenshot] {filepath}")

        def start_task_simulation():
            """タスク実行中状態をシミュレート"""
            write_log("\n--- Starting Phase 2: Task Running Animation Test ---")
            # Phase 1終了時のスクリーンショット（待機中アニメーション）
            capture_screenshot("01_idle")

            # タスク開始
            self._on_task_started({
                "task_name": "アニメーションテストタスク",
                "flow": ["research", "copywriter", "editor", "qa"]
            })
            self.root.after(200, lambda: capture_screenshot("02_task_started"))

            # エージェント処理中（ノードパルスアニメーション）
            def start_agent():
                self._on_agent_started({"agent_id": "copywriter", "agent_name": "Copywriter"})
                self.root.after(300, lambda: capture_screenshot("03_node_pulse_1"))
                self.root.after(600, lambda: capture_screenshot("04_node_pulse_2"))
            self.root.after(300, start_agent)

            # プログレス更新（シャインアニメーショントリガー）
            def update_progress_30():
                self._update_progress(30)
                self.root.after(200, lambda: capture_screenshot("05_shine_30"))
            def update_progress_50():
                self._update_progress(50)
                self.root.after(200, lambda: capture_screenshot("06_shine_50"))
            def complete_agent():
                self._on_agent_completed({"agent_id": "copywriter", "agent_name": "Copywriter"})
                self.root.after(300, lambda: capture_screenshot("07_completed_particles"))

            self.root.after(1000, update_progress_30)
            self.root.after(1500, update_progress_50)
            self.root.after(2000, complete_agent)

        def schedule_phase1(elapsed_ms=0):
            """Phase 1: 待機中アニメーション"""
            if elapsed_ms >= phase1_duration_ms:
                self.root.after(100, start_task_simulation)
                self.root.after(800, schedule_phase2)  # agent_started後に開始
                return

            collect_logo_sample()
            collect_progress_sample()
            self.root.after(sample_interval_ms, lambda: schedule_phase1(elapsed_ms + sample_interval_ms))

        def schedule_phase2(elapsed_ms=0):
            """Phase 2: タスク実行中アニメーション"""
            if elapsed_ms >= phase2_duration_ms:
                self.root.after(100, evaluate_results)
                return

            collect_node_sample()
            collect_shine_sample()
            self.root.after(sample_interval_ms, lambda: schedule_phase2(elapsed_ms + sample_interval_ms))

        def evaluate_results():
            write_log("\n" + "=" * 40)
            write_log("EVALUATION RESULTS")
            write_log("=" * 40)

            logo_samples = samples_collected["logo"]
            if len(logo_samples) < 3:
                results["logo_pulse"]["status"] = "FAIL"
                results["logo_pulse"]["verdict"] = "Not enough samples collected"
            else:
                unique_colors = set(logo_samples)
                if len(unique_colors) >= 3:
                    results["logo_pulse"]["status"] = "PASS"
                    results["logo_pulse"]["verdict"] = f"Color changed {len(unique_colors)} times across {len(logo_samples)} samples"
                else:
                    results["logo_pulse"]["status"] = "FAIL"
                    results["logo_pulse"]["verdict"] = f"Color did not change sufficiently. Only {len(unique_colors)} unique colors in {len(logo_samples)} samples"

            results["logo_pulse"]["samples"] = logo_samples

            progress_samples = samples_collected["progress"]
            if len(progress_samples) < 3:
                results["progress_animation"]["status"] = "FAIL"
                results["progress_animation"]["verdict"] = "Not enough samples collected"
            else:
                has_dots = any(count > 0 for count in progress_samples)
                unique_counts = set(progress_samples)

                if has_dots and len(unique_counts) >= 2:
                    results["progress_animation"]["status"] = "PASS"
                    results["progress_animation"]["verdict"] = f"Dots animated: max={max(progress_samples)}, variations={len(unique_counts)}"
                elif has_dots:
                    results["progress_animation"]["status"] = "PARTIAL"
                    results["progress_animation"]["verdict"] = f"Dots present but not animating. Count always: {progress_samples[0] if progress_samples else 'N/A'}"
                else:
                    results["progress_animation"]["status"] = "FAIL"
                    results["progress_animation"]["verdict"] = "No dots detected on progress bar"

            results["progress_animation"]["samples"] = progress_samples

            # Node Pulse評価
            node_samples = samples_collected["node_colors"]
            if len(node_samples) < 3:
                results["node_pulse"]["status"] = "FAIL"
                results["node_pulse"]["verdict"] = f"Not enough samples ({len(node_samples)})"
            else:
                unique_colors = set(node_samples)
                if len(unique_colors) >= 3:
                    results["node_pulse"]["status"] = "PASS"
                    results["node_pulse"]["verdict"] = f"Color changed {len(unique_colors)} times across {len(node_samples)} samples"
                elif len(unique_colors) >= 2:
                    results["node_pulse"]["status"] = "PARTIAL"
                    results["node_pulse"]["verdict"] = f"Some color change detected ({len(unique_colors)} colors)"
                else:
                    results["node_pulse"]["status"] = "FAIL"
                    results["node_pulse"]["verdict"] = f"No color change detected"
            results["node_pulse"]["samples"] = node_samples

            # Shine Animation評価
            shine_samples = samples_collected["shine_positions"]
            if len(shine_samples) < 3:
                results["shine_animation"]["status"] = "FAIL"
                results["shine_animation"]["verdict"] = f"Not enough samples ({len(shine_samples)})"
            else:
                unique_positions = len(set(shine_samples))
                if unique_positions >= 3:
                    results["shine_animation"]["status"] = "PASS"
                    results["shine_animation"]["verdict"] = f"Position changed {unique_positions} times, range: {min(shine_samples):.0f}-{max(shine_samples):.0f}"
                elif unique_positions >= 2:
                    results["shine_animation"]["status"] = "PARTIAL"
                    results["shine_animation"]["verdict"] = f"Some movement detected"
                else:
                    results["shine_animation"]["status"] = "FAIL"
                    results["shine_animation"]["verdict"] = "No movement detected"
            results["shine_animation"]["samples"] = shine_samples

            # Overall判定
            all_statuses = [
                results["logo_pulse"]["status"],
                results["progress_animation"]["status"],
                results["node_pulse"]["status"],
                results["shine_animation"]["status"]
            ]
            pass_count = sum(1 for s in all_statuses if s == "PASS")
            fail_count = sum(1 for s in all_statuses if s == "FAIL")

            if pass_count == 4:
                results["overall"] = "ALL PASS"
            elif fail_count == 0:
                results["overall"] = "PARTIAL (no failures)"
            elif pass_count >= 2:
                results["overall"] = f"PARTIAL ({pass_count}/4 passed)"
            else:
                results["overall"] = "MOSTLY FAILED"

            write_log(f"\n[1] Logo Pulse Animation: {results['logo_pulse']['status']}")
            write_log(f"    Verdict: {results['logo_pulse']['verdict']}")
            write_log(f"    Samples: {results['logo_pulse']['samples'][:10]}{'...' if len(results['logo_pulse']['samples']) > 10 else ''}")

            write_log(f"\n[2] Progress Bar Animation: {results['progress_animation']['status']}")
            write_log(f"    Verdict: {results['progress_animation']['verdict']}")
            write_log(f"    Samples: {results['progress_animation']['samples']}")

            write_log(f"\n[3] Node Pulse Animation: {results['node_pulse']['status']}")
            write_log(f"    Verdict: {results['node_pulse']['verdict']}")
            write_log(f"    Samples: {results['node_pulse']['samples'][:10]}{'...' if len(results['node_pulse']['samples']) > 10 else ''}")

            write_log(f"\n[4] Shine Animation: {results['shine_animation']['status']}")
            write_log(f"    Verdict: {results['shine_animation']['verdict']}")
            write_log(f"    Samples: {[f'{x:.0f}' for x in results['shine_animation']['samples'][:10]]}{'...' if len(results['shine_animation']['samples']) > 10 else ''}")

            write_log(f"\n{'=' * 40}")
            write_log(f"OVERALL RESULT: {results['overall']}")
            write_log(f"{'=' * 40}")

            self.root.after(500, self.stop)

        self.root.after(500, schedule_phase1)

        self.root.mainloop()

        with open(log_path, "a") as f:
            f.write(f"\nTest completed: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

        return results

    def _build_ui_for_test(self):
        """テスト用UI構築（ブートシーケンスなし）"""
        self._build_header()

        main = tk.Frame(self.root, bg=self.COLORS["bg_base"])
        main.pack(fill=tk.BOTH, expand=True, padx=30, pady=(0, 30))

        self._build_flow_container(main)
        self._build_side_panel(main)

        self.running = True

        self._start_logo_pulse()
        self._start_waiting_animation()


def main():
    """メイン関数"""
    import argparse
    import os

    parser = argparse.ArgumentParser(description="ChainCrew Monitor - KAMUI Edition")
    parser.add_argument("--port", type=int, default=8765, help="WebSocketポート（デフォルト: 8765）")
    parser.add_argument("--test-animations", action="store_true", help="アニメーション動作検証モード")
    args = parser.parse_args()

    subprocess_log = "/tmp/monitor_subprocess_verification.log"
    is_subprocess = os.getppid() != 1 and os.environ.get("TERM") is None

    def log_subprocess(message: str):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(subprocess_log, "a") as f:
            f.write(f"[{timestamp}] {message}\n")

    if is_subprocess or True:
        with open(subprocess_log, "w") as f:
            f.write("=" * 60 + "\n")
            f.write("ChainCrew Monitor v3.0 KAMUI Subprocess Verification\n")
            f.write(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"PID: {os.getpid()}, PPID: {os.getppid()}\n")
            f.write(f"Is subprocess (heuristic): {is_subprocess}\n")
            f.write(f"TERM: {os.environ.get('TERM', 'NOT SET')}\n")
            f.write(f"DISPLAY: {os.environ.get('DISPLAY', 'NOT SET')}\n")
            f.write("=" * 60 + "\n\n")

        log_subprocess("Starting main()...")

    port = args.port
    port_file = Path(__file__).parent.parent / "demo" / ".chaincrew-port"
    if port_file.exists():
        try:
            port = int(port_file.read_text().strip())
            if is_subprocess:
                log_subprocess(f"Port loaded from file: {port}")
        except (ValueError, OSError):
            pass

    app = ChainCrewMonitorUI(port=port)

    if is_subprocess or True:
        log_subprocess("Creating app instance...")
        app._subprocess_log_func = log_subprocess
        app._enable_subprocess_verification = True

    if args.test_animations:
        app.run_animation_test()
    else:
        app.run()


if __name__ == "__main__":
    main()
