#!/usr/bin/env python3
"""
Claude Code フック機能の統合テスト
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

BASE_PATH = Path(__file__).parent.parent
HOOKS_PATH = BASE_PATH / "scripts" / "hooks"


@pytest.mark.slow
def test_session_start():
    """SessionStartフックテスト"""
    print("=" * 60)
    print("SessionStart フックテスト")
    print("=" * 60)

    # session_start.py has many checks and subprocess calls
    result = subprocess.run(
        ["python3", str(HOOKS_PATH / "session_start.py")],
        capture_output=True,
        text=True,
        timeout=90
    )

    assert result.returncode == 0, f"終了コード異常: {result.returncode}"
    assert "[HOOK-FIRED]" in result.stdout, "ヘッダーなし"

    print("✅ PASS: SessionStartフック正常動作")
    print(f"  出力行数: {len(result.stdout.split(chr(10)))}")
    return True


def test_inject_context():
    """UserPromptSubmitフックテスト"""
    print("=" * 60)
    print("UserPromptSubmit フックテスト")
    print("=" * 60)

    result = subprocess.run(
        ["python3", str(HOOKS_PATH / "inject_context.py")],
        capture_output=True,
        text=True,
        timeout=10
    )

    assert result.returncode == 0, f"終了コード異常: {result.returncode}"
    # 何らかの出力があること（状況による）
    print("✅ PASS: UserPromptSubmitフック正常動作")
    print(f"  出力: {result.stdout.strip() or '(状況に応じた出力)'}")
    return True


def test_post_edit():
    """PostToolUseフックテスト"""
    print("=" * 60)
    print("PostToolUse フックテスト")
    print("=" * 60)

    # テスト用のJSON入力
    test_input = json.dumps({
        "tool_input": {
            "file_path": str(HOOKS_PATH / "session_start.py")
        }
    })

    result = subprocess.run(
        ["python3", str(HOOKS_PATH / "post_edit.py")],
        input=test_input,
        capture_output=True,
        text=True,
        timeout=30
    )

    assert result.returncode == 0, f"終了コード異常: {result.returncode}"
    print("✅ PASS: PostToolUseフック正常動作")
    if result.stdout:
        print(f"  出力: {result.stdout.strip()}")
    return True


def test_session_end():
    """Stopフックテスト"""
    print("=" * 60)
    print("Stop フックテスト（session_end.py）")
    print("=" * 60)

    result = subprocess.run(
        ["python3", str(HOOKS_PATH / "session_end.py")],
        capture_output=True,
        text=True,
        timeout=30
    )

    assert result.returncode == 0, f"終了コード異常: {result.returncode}"
    assert "[HOOK-FIRED]" in result.stdout, "ヘッダーなし"

    print("✅ PASS: Stopフック正常動作")
    print(f"  出力行数: {len(result.stdout.split(chr(10)))}")
    return True


def test_settings_json():
    """settings.local.json(.example)にフック設定があるか"""
    print("=" * 60)
    print("settings.local.json フック設定テスト")
    print("=" * 60)

    # テスト対象はリポジトリ同梱の.exampleファイル
    settings_path = BASE_PATH / ".claude" / "settings.local.json.example"
    assert settings_path.exists(), "settings.local.json.exampleが存在しない"

    settings = json.loads(settings_path.read_text())
    assert "hooks" in settings, "hooks設定がない"

    hooks = settings["hooks"]
    assert "SessionStart" in hooks, "SessionStartフックがない"
    assert "UserPromptSubmit" in hooks, "UserPromptSubmitフックがない"
    assert "PostToolUse" in hooks, "PostToolUseフックがない"
    assert "Stop" in hooks, "Stopフックがない"

    print("✅ PASS: フック設定が正しく構成されている")
    print(f"  設定済みフック: {list(hooks.keys())}")


def test_hook_timeout_compliance():
    """各フックがタイムアウト制約内で完了することを検証"""
    import time

    print("=" * 60)
    print("フックタイムアウト制約テスト")
    print("=" * 60)

    # テスト対象はリポジトリ同梱の.exampleファイル
    settings_path = BASE_PATH / ".claude" / "settings.local.json.example"
    settings = json.loads(settings_path.read_text())
    hooks = settings["hooks"]

    test_cases = [
        ("SessionStart", "session_start.py", hooks.get("SessionStart", [{}])[0].get("hooks", [{}])[0].get("timeout", 30)),
        ("UserPromptSubmit", "inject_context.py", hooks.get("UserPromptSubmit", [{}])[0].get("hooks", [{}])[0].get("timeout", 10)),
        ("Stop", "session_end.py", hooks.get("Stop", [{}])[0].get("hooks", [{}])[0].get("timeout", 30)),
    ]

    all_passed = True
    for hook_name, script_name, timeout_limit in test_cases:
        start_time = time.time()
        try:
            result = subprocess.run(
                ["python3", str(HOOKS_PATH / script_name)],
                capture_output=True,
                text=True,
                timeout=timeout_limit
            )
            elapsed = time.time() - start_time

            if elapsed < timeout_limit:
                print(f"  ✅ {hook_name}: {elapsed:.2f}s (制限: {timeout_limit}s)")
            else:
                print(f"  ⚠️ {hook_name}: {elapsed:.2f}s - 制限超過 (制限: {timeout_limit}s)")
                all_passed = False
        except subprocess.TimeoutExpired:
            print(f"  ❌ {hook_name}: タイムアウト超過 (制限: {timeout_limit}s)")
            all_passed = False

    if all_passed:
        print("✅ PASS: 全フックがタイムアウト制約内で完了")
    else:
        print("⚠️ 一部フックがタイムアウト制約を超過")

    return all_passed


def run_all_tests():
    """全テスト実行"""
    print()
    print("=" * 60)
    print("Claude Code フック統合テスト")
    print("=" * 60)
    print()

    results = []

    try:
        results.append(("settings.json", test_settings_json()))
    except Exception as e:
        print(f"❌ settings.json テスト例外: {e}")
        results.append(("settings.json", False))

    try:
        results.append(("SessionStart", test_session_start()))
    except Exception as e:
        print(f"❌ SessionStart テスト例外: {e}")
        results.append(("SessionStart", False))

    try:
        results.append(("UserPromptSubmit", test_inject_context()))
    except Exception as e:
        print(f"❌ UserPromptSubmit テスト例外: {e}")
        results.append(("UserPromptSubmit", False))

    try:
        results.append(("PostToolUse", test_post_edit()))
    except Exception as e:
        print(f"❌ PostToolUse テスト例外: {e}")
        results.append(("PostToolUse", False))

    try:
        results.append(("Stop", test_session_end()))
    except Exception as e:
        print(f"❌ Stop テスト例外: {e}")
        results.append(("Stop", False))

    try:
        results.append(("Timeout Compliance", test_hook_timeout_compliance()))
    except Exception as e:
        print(f"❌ Timeout Compliance テスト例外: {e}")
        results.append(("Timeout Compliance", False))

    # サマリ
    print()
    print("=" * 60)
    print("テスト結果サマリ")
    print("=" * 60)

    all_passed = True
    for name, passed in results:
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{status}: {name}")
        if not passed:
            all_passed = False

    print()
    if all_passed:
        print("🎉 全テスト合格 - フック機能が正しく設定されています")
        return 0
    else:
        print("⚠️ 一部テスト失敗")
        return 1


if __name__ == "__main__":
    exit_code = run_all_tests()
    sys.exit(exit_code)
