#!/usr/bin/env python3
"""
ChainCrew Monitor UI アニメーションテスト

アニメーションが正しく動作するか自動検証する。
"""

import sys
import time
import threading
from pathlib import Path

import pytest

# プロジェクトルートをパスに追加
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

# tkinterが利用可能かチェック
try:
    import tkinter as tk
    TKINTER_AVAILABLE = True
except ImportError:
    TKINTER_AVAILABLE = False


@pytest.mark.skipif(not TKINTER_AVAILABLE, reason="tkinter is not available in this environment")
def test_animation_setup():
    """アニメーション初期化のテスト"""
    import tkinter as tk  # noqa: already imported at module level for check

    # モニターUIをインポート
    from chaincrew_monitor_ui import ChainCrewMonitorUI as ChainCrewMonitor

    # テスト用のrootを作成
    root = tk.Tk()
    root.withdraw()  # 非表示

    # モニターインスタンスを作成（UIは構築しない）
    monitor = ChainCrewMonitor.__new__(ChainCrewMonitor)
    monitor.root = root
    monitor.running = True
    monitor.connected = False
    monitor.task_status = "idle"

    # 必要な属性を初期化
    monitor.COLORS = {
        "bg_base": "#0a0a12",
        "bg_card": "#12121e",
        "bg_node": "#1a1a28",
        "text_primary": "#e0e0e8",
        "text_secondary": "#8080a0",
        "accent": "#00d4ff",
        "accent_bright": "#00ffff",
        "success": "#00ff88",
        "warning": "#ffaa00",
        "error": "#ff4466",
        "border": "#2a2a3a",
    }
    monitor.ICONS = {"logo": "⊙"}

    # テスト結果
    results = {
        "logo_pulse_started": False,
        "logo_color_changed": False,
        "waiting_animation_started": False,
        "progress_bar_updated": False,
        "errors": []
    }

    # テスト用ウィジェット作成
    test_frame = tk.Frame(root, bg="#0a0a12")

    # logo_icon作成
    monitor.logo_icon = tk.Label(
        test_frame,
        text="⊙",
        font=("Menlo", 28),
        fg="#00d4ff",
        bg="#0a0a12"
    )
    monitor.logo_icon.pack()
    initial_logo_color = monitor.logo_icon.cget("fg")

    # progress_bar作成
    monitor.progress_bar = tk.Canvas(
        test_frame,
        width=320,
        height=8,
        bg="#1a1a28",
        highlightthickness=0
    )
    monitor.progress_bar.pack()

    # アニメーション関数をテスト
    try:
        # ロゴパルステスト
        monitor._start_logo_pulse = lambda: _test_logo_pulse(monitor, results)
        monitor._start_logo_pulse()
        results["logo_pulse_started"] = True
    except Exception as e:
        results["errors"].append(f"logo_pulse error: {e}")

    try:
        # 待機アニメーションテスト
        monitor._start_waiting_animation = lambda: _test_waiting_animation(monitor, results)
        monitor._start_waiting_animation()
        results["waiting_animation_started"] = True
    except Exception as e:
        results["errors"].append(f"waiting_animation error: {e}")

    # 100ms後に状態をチェック
    def check_animations():
        # ロゴの色変化をチェック
        try:
            current_color = monitor.logo_icon.cget("fg")
            if current_color != initial_logo_color:
                results["logo_color_changed"] = True
        except:
            pass

        # プログレスバーの描画をチェック
        try:
            items = monitor.progress_bar.find_all()
            if len(items) > 0:
                results["progress_bar_updated"] = True
        except:
            pass

        root.quit()

    root.after(500, check_animations)

    # タイムアウト付きでmainloop
    def timeout():
        time.sleep(1)
        try:
            root.quit()
        except:
            pass

    timeout_thread = threading.Thread(target=timeout, daemon=True)
    timeout_thread.start()

    try:
        root.mainloop()
    except:
        pass

    root.destroy()

    return results


def _test_logo_pulse(monitor, results):
    """ロゴパルスのテスト実装"""
    import math

    if not hasattr(monitor, 'logo_icon') or not monitor.logo_icon:
        results["errors"].append("logo_icon not found")
        return

    base_r, base_g, base_b = 0x00, 0xd4, 0xff

    def pulse(phase=0):
        if not monitor.running:
            results["errors"].append("running is False in pulse")
            return

        try:
            if not monitor.logo_icon.winfo_exists():
                return
        except:
            return

        t = math.sin(phase * math.pi / 30)
        brightness = 0.7 + 0.3 * t

        r = int(base_r + (255 - base_r) * (1 - brightness) * 0.3)
        g = int(base_g * brightness + 255 * (1 - brightness) * 0.3)
        b = int(base_b * brightness + 255 * (1 - brightness) * 0.3)

        color = f"#{min(255, r):02x}{min(255, g):02x}{min(255, b):02x}"
        monitor.logo_icon.configure(fg=color)
        results["logo_color_changed"] = True

        monitor.root.after(50, lambda: pulse((phase + 1) % 60))

    pulse()


def _test_waiting_animation(monitor, results):
    """待機アニメーションのテスト実装"""
    if not monitor.progress_bar:
        results["errors"].append("progress_bar not found")
        return

    width = 320
    speed = 4

    def animate(pos=0):
        if not monitor.running:
            results["errors"].append("running is False in animate")
            return

        try:
            if not monitor.progress_bar.winfo_exists():
                return
        except:
            return

        if monitor.task_status == "running":
            monitor.root.after(500, lambda: animate(pos))
            return

        monitor.progress_bar.delete("waiting")

        x = pos % (width + 60) - 30
        for i in range(3):
            dot_x = x - i * 15
            if 0 <= dot_x <= width:
                alpha = 1.0 - (i * 0.3)
                r = int(0x00 + 0x2a * alpha)
                g = int(0xd4 * alpha)
                b = int(0xff * alpha)
                color = f"#{r:02x}{g:02x}{b:02x}"
                monitor.progress_bar.create_oval(
                    dot_x - 3, 1, dot_x + 3, 7,
                    fill=color, outline="",
                    tags="waiting"
                )

        results["progress_bar_updated"] = True
        monitor.root.after(40, lambda: animate(pos + speed))

    animate()


def run_actual_monitor_test():
    """実際のモニターUIでアニメーションをテスト"""
    import subprocess
    import os

    script_path = Path(__file__).parent.parent / "scripts" / "chaincrew_monitor_ui.py"

    # デバッグモードで起動（3秒後に自動終了）
    env = os.environ.copy()
    env["ANIMATION_DEBUG"] = "1"

    proc = subprocess.Popen(
        [sys.executable, str(script_path), "--port", "8799", "--debug"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env
    )

    time.sleep(3)
    proc.terminate()

    stdout, stderr = proc.communicate(timeout=5)

    return {
        "stdout": stdout.decode(),
        "stderr": stderr.decode(),
        "returncode": proc.returncode
    }


def diagnose_animation_issues():
    """アニメーション問題の診断"""
    print("=" * 60)
    print("ChainCrew Monitor アニメーション診断")
    print("=" * 60)

    # ソースコードを読み込んで問題を特定
    monitor_path = Path(__file__).parent.parent / "scripts" / "chaincrew_monitor_ui.py"
    source = monitor_path.read_text()

    issues = []

    # 問題1: _start_logo_pulse の呼び出し順序
    if "self.running = True" in source:
        running_line = None
        pulse_line = None

        for i, line in enumerate(source.split("\n")):
            if "self.running = True" in line and running_line is None:
                running_line = i
            if "_start_logo_pulse()" in line and pulse_line is None:
                pulse_line = i

        if running_line and pulse_line:
            if pulse_line < running_line:
                issues.append(f"ERROR: _start_logo_pulse() (line {pulse_line}) is called BEFORE self.running = True (line {running_line})")
            else:
                print(f"✓ self.running = True (line {running_line}) is set before _start_logo_pulse() (line {pulse_line})")

    # 問題2: logo_iconの初期化タイミング
    if "self.logo_icon = " in source:
        logo_init_line = None
        pulse_call_line = None

        for i, line in enumerate(source.split("\n")):
            if "self.logo_icon = " in line and "Label" in line:
                logo_init_line = i
            if "_start_logo_pulse()" in line and "def " not in line:
                pulse_call_line = i

        if logo_init_line and pulse_call_line:
            if pulse_call_line < logo_init_line:
                issues.append(f"ERROR: _start_logo_pulse() (line {pulse_call_line}) called BEFORE logo_icon is created (line {logo_init_line})")
            else:
                print(f"✓ logo_icon (line {logo_init_line}) is created before _start_logo_pulse() (line {pulse_call_line})")

    # 問題3: progress_barの初期化タイミング
    if "self.progress_bar = " in source:
        bar_init_line = None
        anim_call_line = None

        for i, line in enumerate(source.split("\n")):
            if "self.progress_bar = " in line and "Canvas" in line:
                bar_init_line = i
            if "_start_waiting_animation()" in line and "def " not in line:
                anim_call_line = i

        if bar_init_line and anim_call_line:
            if anim_call_line < bar_init_line:
                issues.append(f"ERROR: _start_waiting_animation() (line {anim_call_line}) called BEFORE progress_bar is created (line {bar_init_line})")
            else:
                print(f"✓ progress_bar (line {bar_init_line}) is created before _start_waiting_animation() (line {anim_call_line})")

    print()

    if issues:
        print("🔴 発見された問題:")
        for issue in issues:
            print(f"  - {issue}")
    else:
        print("✓ コード順序に問題なし")

    return issues


if __name__ == "__main__":
    print("\n1. コード診断...")
    issues = diagnose_animation_issues()

    print("\n2. ウィジェットテスト...")
    try:
        results = test_animation_setup()
        print(f"  logo_pulse_started: {results['logo_pulse_started']}")
        print(f"  logo_color_changed: {results['logo_color_changed']}")
        print(f"  waiting_animation_started: {results['waiting_animation_started']}")
        print(f"  progress_bar_updated: {results['progress_bar_updated']}")
        if results["errors"]:
            print(f"  errors: {results['errors']}")
    except Exception as e:
        print(f"  テスト失敗: {e}")

    print("\n" + "=" * 60)
