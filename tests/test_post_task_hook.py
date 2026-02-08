#!/usr/bin/env python3
"""
post_task.py フックの単体テスト

タスクID: TASK-023
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

BASE_PATH = Path(__file__).resolve().parent.parent
POST_TASK_SCRIPT = BASE_PATH / "scripts" / "hooks" / "post_task.py"
AGENT_RULES_FILE = BASE_PATH / "config" / "rules" / "agent-rules.json"


def run_hook(tool_input: dict, tool_result: dict) -> tuple[str, int]:
    """
    post_task.pyを実行して結果を取得

    Returns:
        (stdout, exit_code)
    """
    input_data = {
        "tool_name": "Task",
        "tool_input": tool_input,
        "tool_result": tool_result
    }

    result = subprocess.run(
        [sys.executable, str(POST_TASK_SCRIPT)],
        input=json.dumps(input_data),
        capture_output=True,
        text=True,
        cwd=str(BASE_PATH)
    )

    return result.stdout.strip(), result.returncode


def test_clean_output():
    """Clean output passes"""
    stdout, exit_code = run_hook(
        {"prompt": "あなたはCopywriterです。記事を書いてください。"},
        {"output": "Today is a great day. I tried using AI and it was convenient."}
    )
    assert exit_code == 0, f"Expected exit 0, got {exit_code}"
    assert "HOOK-SUCCESS" in stdout or "Rule check PASS" in stdout or "ルールチェックPASS" in stdout, f"Expected PASS/HOOK-SUCCESS message, got: {stdout}"
    print("  [PASS] test_clean_output")


def test_ai_smell_detection():
    """Detect AI-sounding expressions"""
    stdout, exit_code = run_hook(
        {"prompt": "あなたはCopywriterです。記事を書いてください。"},
        {"output": "You can try this. Feel free to explore. I hope this helps."}
    )
    assert exit_code == 0, f"AI smell is warning (exit 0): got {exit_code}"
    assert "ai_smell_detection" in stdout, f"Expected ai_smell_detection, got: {stdout}"
    assert "WARNING" in stdout, f"Expected WARNING, got: {stdout}"
    print("  [PASS] test_ai_smell_detection")


def test_forbidden_endings():
    """Detect forbidden endings"""
    stdout, exit_code = run_hook(
        {"prompt": "あなたはCopywriterです。記事を書いてください。"},
        {"output": "This is a great product, don't you think"}
    )
    assert exit_code == 0
    assert "forbidden_endings" in stdout, f"Expected forbidden_endings, got: {stdout}"
    print("  [PASS] test_forbidden_endings")


def test_pkill_f_block():
    """pkill -f はcriticalでブロック"""
    stdout, exit_code = run_hook(
        {"prompt": "あなたはcode-reviewerです。レビューしてください。"},
        {"output": "pkill -f process_name"}
    )
    assert exit_code == 2, f"Expected exit 2 (block), got {exit_code}"
    assert "HOOK-FAILED" in stdout or "CRITICAL" in stdout, f"Expected HOOK-FAILED or CRITICAL, got: {stdout}"
    assert "no_pkill_f" in stdout or "BLOCKED" in stdout, f"Expected no_pkill_f or BLOCKED, got: {stdout}"
    print("  [PASS] test_pkill_f_block")


def test_secrets_block():
    """機密情報はcriticalでブロック"""
    stdout, exit_code = run_hook(
        {"prompt": "あなたはcomponent-developerです。コードを書いてください。"},
        {"output": 'api_key = "sk-1234567890abcdef"'}
    )
    assert exit_code == 2, f"Expected exit 2 (block), got {exit_code}"
    assert "no_secrets_in_output" in stdout, f"Expected no_secrets_in_output, got: {stdout}"
    print("  [PASS] test_secrets_block")


def test_eval_warning():
    """eval使用はwarning（ブロックしない）"""
    stdout, exit_code = run_hook(
        {"prompt": "あなたはcode-reviewerです。レビューしてください。"},
        {"output": "eval(user_input)"}
    )
    assert exit_code == 0, f"eval is warning (exit 0), got {exit_code}"
    assert "no_eval" in stdout, f"Expected no_eval, got: {stdout}"
    print("  [PASS] test_eval_warning")


def test_qa_explicit_judgment():
    """QAエージェントは明示的判定が必要（invert_match）"""
    stdout, exit_code = run_hook(
        {"prompt": "あなたはqa-leadです。品質チェックしてください。"},
        {"output": "問題なさそうです。"}  # PASS/FAILがない
    )
    assert exit_code == 0  # warningなのでブロックしない
    assert "explicit_pass_fail" in stdout, f"Expected explicit_pass_fail, got: {stdout}"
    print("  [PASS] test_qa_explicit_judgment")


def test_qa_with_judgment():
    """QAエージェントでPASS/FAILがある場合はOK"""
    stdout, exit_code = run_hook(
        {"prompt": "あなたはqa-leadです。品質チェックしてください。"},
        {"output": "確認完了。判定: PASS\n根拠: 全項目クリア"}
    )
    assert exit_code == 0
    # explicit_pass_failは検出されない（PASSがある）
    assert "explicit_pass_fail" not in stdout, f"Should not detect explicit_pass_fail: {stdout}"
    print("  [PASS] test_qa_with_judgment")


def test_unknown_agent():
    """未知のエージェントはデフォルトルールを適用"""
    stdout, exit_code = run_hook(
        {"prompt": "あなたはunknown-agentです。何かしてください。"},
        {"output": "完了しました。"}
    )
    assert exit_code == 0
    assert "unknown-agent" in stdout or "ルールチェックPASS" in stdout or "HOOK-SUCCESS" in stdout
    print("  [PASS] test_unknown_agent")


def test_non_task_tool():
    """Task以外のツールはスキップ"""
    input_data = {
        "tool_name": "Edit",
        "tool_input": {"file_path": "/test.py"},
        "tool_result": {"output": "pkill -f test"}  # 危険だがTaskじゃないのでスキップ
    }
    result = subprocess.run(
        [sys.executable, str(POST_TASK_SCRIPT)],
        input=json.dumps(input_data),
        capture_output=True,
        text=True,
        cwd=str(BASE_PATH)
    )
    assert result.returncode == 0, f"Non-Task should be skipped: {result.returncode}"
    assert result.stdout.strip() == "", f"No output expected: {result.stdout}"
    print("  [PASS] test_non_task_tool")


def test_agent_id_extraction_english():
    """英語形式のエージェント識別"""
    stdout, exit_code = run_hook(
        {"prompt": "You are a Copywriter. Write an article."},
        {"output": "Here is the article content."}
    )
    assert exit_code == 0
    # post_task.pyのformat_output()は[HOOK-SUCCESS]形式で出力し、agent_idを含めない
    # エージェント識別が正常に動作し、ルールチェックが通ることを確認
    assert "HOOK-SUCCESS" in stdout or "copywriter" in stdout.lower()
    print("  [PASS] test_agent_id_extraction_english")


def test_empty_output():
    """空出力を検出（output_not_empty）"""
    stdout, exit_code = run_hook(
        {"prompt": "あなたはCopywriterです。記事を書いてください。"},
        {"output": "   "}  # 空白のみ
    )
    assert exit_code == 0  # warningなのでブロックしない
    assert "output_not_empty" in stdout, f"Expected output_not_empty, got: {stdout}"
    print("  [PASS] test_empty_output")


def main():
    print("=" * 60)
    print("post_task.py Hook Unit Tests")
    print("=" * 60)

    tests = [
        test_clean_output,
        test_ai_smell_detection,
        test_forbidden_endings,
        test_pkill_f_block,
        test_secrets_block,
        test_eval_warning,
        test_qa_explicit_judgment,
        test_qa_with_judgment,
        test_unknown_agent,
        test_non_task_tool,
        test_agent_id_extraction_english,
        test_empty_output,
    ]

    passed = 0
    failed = 0

    for test in tests:
        try:
            test()
            passed += 1
        except AssertionError as e:
            print(f"  [FAIL] {test.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"  [ERROR] {test.__name__}: {e}")
            failed += 1

    print("=" * 60)
    print(f"Results: {passed} passed, {failed} failed")
    print("=" * 60)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
