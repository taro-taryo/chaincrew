#!/usr/bin/env python3
"""
BUG-034 テスト: モニターのセッション切り替え追跡

セッションIDが変更された場合に、monitor_reader.pyが自動的に
新しいログファイルに切り替わることを検証する。
"""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# プロジェクトルート
BASE_PATH = Path(__file__).resolve().parent.parent.parent


def test_session_tracking():
    """
    セッション切り替え追跡のテスト

    シナリオ:
    1. 初期セッションIDでログファイルを作成
    2. monitor_reader.py --follow を起動
    3. セッションIDを変更
    4. 新しいセッションIDのログファイルに書き込み
    5. モニターが新しいログを表示することを確認
    """
    print("=" * 60)
    print("BUG-034 Test: Session Tracking")
    print("=" * 60)

    # テスト用のログディレクトリを作成
    log_dir = Path.home() / '.chaincrew' / 'logs' / 'hooks'
    log_dir.mkdir(parents=True, exist_ok=True)

    # 初期セッションID
    session_id_1 = "test_session_20260207_001122_aaaa1111"
    session_id_2 = "test_session_20260207_003344_bbbb2222"

    log_file_1 = log_dir / f"{session_id_1}.log"
    log_file_2 = log_dir / f"{session_id_2}.log"

    # .session/current.json のバックアップ
    session_dir = BASE_PATH / '.session'
    session_dir.mkdir(parents=True, exist_ok=True)
    session_file = session_dir / 'current.json'
    original_session_data = None
    if session_file.exists():
        original_session_data = json.loads(session_file.read_text())

    try:
        # ステップ1: 初期セッションIDを設定
        print(f"\n[1] Setting initial session ID: {session_id_1}")
        session_data = {
            "session_id": session_id_1,
            "created_at": "2026-02-07T00:00:00",
            "status": "active"
        }
        session_file.write_text(json.dumps(session_data, indent=2))

        # 初期ログファイルを作成
        log_file_1.touch()
        print(f"    Created log file: {log_file_1.name}")

        # ステップ2: 初期ログを書き込み
        print("\n[2] Writing initial log entries")
        log_entry_1 = {
            "timestamp": "2026-02-07T00:11:22.000000",
            "tag": "[TEST]",
            "message": "Initial session log",
            "priority": "HIGH",
            "session_id": session_id_1
        }
        with open(log_file_1, 'a') as f:
            f.write(json.dumps(log_entry_1, ensure_ascii=False) + '\n')
            f.flush()
        print(f"    Wrote to {session_id_1}")

        # ステップ3: セッションIDを変更
        print(f"\n[3] Switching session ID to: {session_id_2}")
        time.sleep(1)  # セッション切り替えのシミュレート
        session_data["session_id"] = session_id_2
        session_file.write_text(json.dumps(session_data, indent=2))

        # 新しいログファイルを作成
        log_file_2.touch()
        print(f"    Created log file: {log_file_2.name}")

        # ステップ4: 新しいセッションにログを書き込み
        print("\n[4] Writing log to new session")
        time.sleep(1)
        log_entry_2 = {
            "timestamp": "2026-02-07T00:33:44.000000",
            "tag": "[TEST]",
            "message": "New session log after switch",
            "priority": "HIGH",
            "session_id": session_id_2
        }
        with open(log_file_2, 'a') as f:
            f.write(json.dumps(log_entry_2, ensure_ascii=False) + '\n')
            f.flush()
        print(f"    Wrote to {session_id_2}")

        # ステップ5: resolve_session_id() が新しいセッションを返すことを確認
        print("\n[5] Verifying session ID resolution")
        sys.path.insert(0, str(BASE_PATH / 'scripts'))
        from monitor_reader import resolve_session_id

        resolved_id = resolve_session_id(None)
        print(f"    Resolved session ID: {resolved_id}")
        print(f"    Expected: {session_id_2}")

        if resolved_id == session_id_2:
            print("    ✓ PASS: Session ID correctly resolved to new session")
        else:
            print(f"    ✗ FAIL: Expected {session_id_2}, got {resolved_id}")
            return False

        print("\n" + "=" * 60)
        print("Test PASSED")
        print("=" * 60)
        print("\nNote: Full end-to-end test requires manual verification:")
        print(f"  1. Run: ./monitor.sh")
        print(f"  2. Restart Claude Code session")
        print(f"  3. Verify monitor automatically switches to new session")
        print("=" * 60)
        return True

    finally:
        # クリーンアップ
        print("\n[Cleanup] Removing test files")
        if log_file_1.exists():
            log_file_1.unlink()
            print(f"    Removed {log_file_1.name}")
        if log_file_2.exists():
            log_file_2.unlink()
            print(f"    Removed {log_file_2.name}")

        # .session/current.json を復元
        if original_session_data:
            session_file.write_text(json.dumps(original_session_data, indent=2))
            print(f"    Restored .session/current.json")


if __name__ == '__main__':
    success = test_session_tracking()
    sys.exit(0 if success else 1)
