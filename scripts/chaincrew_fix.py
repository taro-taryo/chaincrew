#!/usr/bin/env python3
"""
ChainCrew障害時の直接修正スクリプト v2.0

ChainCrewが壊れた時に、ChainCrewを経由せずに直接Claude CLIを呼び出してバグ修正を行う。

v2.0更新（2026-01-13）:
- 診断結果との連携（--diagnosis オプション）
- 修正後の自動検証（--verify オプション）
- 修正履歴の記録（fix_history.json）
- 修正カウンター制限（同一対象3回まで）

使用方法:
    # 直接修正
    python3 chaincrew_fix.py 'quickフローのバグ修正'

    # 診断結果から修正
    python3 chaincrew_fix.py --diagnosis /data/chaincrew/diagnosis_result.json

    # 修正後に検証
    python3 chaincrew_fix.py 'バグ修正' --verify
"""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

# 定数
BASE_PATH = get_project_root()
AGENT_DEFINITION_PATH = BASE_PATH / "agents/emergency-responder.md"
FIX_HISTORY_PATH = BASE_PATH / "data/chaincrew/fix_history.json"
VERIFY_SCRIPT_PATH = BASE_PATH / "scripts/chaincrew_verify.py"
TIMEOUT_SECONDS = 300  # 5分
ALLOWED_TOOLS = ["Read", "Edit", "Glob", "Grep"]
MAX_FIX_ATTEMPTS = 3


def load_agent_definition() -> str:
    """Emergency Responder定義を読み込む"""
    if not AGENT_DEFINITION_PATH.exists():
        print(f"エラー: エージェント定義が見つかりません: {AGENT_DEFINITION_PATH}")
        sys.exit(1)

    return AGENT_DEFINITION_PATH.read_text(encoding="utf-8")


def build_prompt(task: str, agent_definition: str) -> str:
    """Claude CLIに渡すプロンプトを構築"""
    tool_restriction = f"使用可能ツール: {', '.join(ALLOWED_TOOLS)} のみ。Bash/Write/Taskは使用禁止。"

    prompt = f"""あなたはEmergency Responderです。以下の定義に従って行動してください。

=== エージェント定義 ===
{agent_definition}
=== 定義終了 ===

【ツール制限】
{tool_restriction}

【対応タスク】
{task}

【作業ディレクトリ】
{BASE_PATH}/scripts/chaincrew/

【対象ファイル】
- claude_org.py（メインオーケストレーター）
- /scripts/chaincrew/ 配下のPythonコード

障害原因を特定し、必要な修正を実施する。修正後は報告形式に従って結果を報告する。"""

    return prompt


def execute_claude_cli(prompt: str) -> tuple[int, str, str]:
    """Claude CLIを実行"""
    try:
        result = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            cwd=str(BASE_PATH)
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return -1, "", f"タイムアウト: {TIMEOUT_SECONDS}秒を超過"
    except FileNotFoundError:
        return -1, "", "エラー: Claude CLIが見つかりません。インストールを確認してください。"
    except Exception as e:
        return -1, "", f"予期せぬエラー: {e}"


def load_fix_history() -> dict:
    """修正履歴を読み込む"""
    if FIX_HISTORY_PATH.exists():
        return json.loads(FIX_HISTORY_PATH.read_text(encoding="utf-8"))
    return {"fixes": []}


def save_fix_history(history: dict):
    """修正履歴を保存"""
    FIX_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    FIX_HISTORY_PATH.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")


def record_fix(task: str, success: bool, target_id: str = None):
    """修正を記録"""
    history = load_fix_history()
    history["fixes"].append({
        "timestamp": datetime.now().isoformat(),
        "task": task,
        "target_id": target_id or task[:50],
        "success": success
    })
    # 直近100件のみ保持
    history["fixes"] = history["fixes"][-100:]
    save_fix_history(history)


def check_fix_limit(target_id: str) -> bool:
    """同一対象への修正回数をチェック（24時間以内）"""
    history = load_fix_history()
    cutoff = datetime.now().timestamp() - 86400  # 24時間前
    count = 0
    for fix in history["fixes"]:
        try:
            fix_time = datetime.fromisoformat(fix["timestamp"]).timestamp()
            if fix_time > cutoff and fix.get("target_id") == target_id:
                count += 1
        except (ValueError, KeyError):
            continue
    return count < MAX_FIX_ATTEMPTS


def load_diagnosis_result(path: str) -> dict:
    """診断結果を読み込む"""
    diagnosis_path = Path(path)
    if not diagnosis_path.is_absolute():
        diagnosis_path = BASE_PATH / path
    if not diagnosis_path.exists():
        print(f"エラー: 診断結果ファイルが見つかりません: {diagnosis_path}")
        sys.exit(1)
    return json.loads(diagnosis_path.read_text(encoding="utf-8"))


def run_verify() -> bool:
    """検証スクリプトを実行"""
    print()
    print("=" * 60)
    print("修正後検証を実行中...")
    print("=" * 60)
    try:
        result = subprocess.run(
            ["python3", str(VERIFY_SCRIPT_PATH)],
            capture_output=True,
            text=True,
            timeout=120
        )
        if result.returncode == 0:
            print("✅ 検証成功")
            return True
        else:
            print("❌ 検証失敗")
            print(result.stdout)
            if result.stderr:
                print(result.stderr)
            return False
    except Exception as e:
        print(f"検証エラー: {e}")
        return False


def main():
    import argparse
    parser = argparse.ArgumentParser(description="ChainCrew緊急修正スクリプト v2.0")
    parser.add_argument("task", nargs="?", help="修正タスク内容")
    parser.add_argument("--diagnosis", help="診断結果JSONファイルパス")
    parser.add_argument("--verify", action="store_true", help="修正後に検証を実行")
    args = parser.parse_args()

    # タスク決定
    if args.diagnosis:
        diagnosis = load_diagnosis_result(args.diagnosis)
        task = f"診断結果に基づく修正: {diagnosis.get('summary', '不明')}"
        target_id = diagnosis.get("anomaly_type", "unknown")
    elif args.task:
        task = args.task
        target_id = task[:50]
    else:
        parser.print_help()
        sys.exit(1)

    # 修正回数チェック
    if not check_fix_limit(target_id):
        print(f"エラー: 同一対象への修正回数上限({MAX_FIX_ATTEMPTS}回/24時間)に達しました")
        print("エスカレーションが必要です。人間の介入を待ってください。")
        sys.exit(2)

    print("=" * 60)
    print("ChainCrew緊急修正スクリプト v2.0")
    print("=" * 60)
    print(f"タスク: {task}")
    print(f"タイムアウト: {TIMEOUT_SECONDS}秒")
    print(f"使用ツール: {', '.join(ALLOWED_TOOLS)}")
    print("=" * 60)
    print()

    # エージェント定義読み込み
    print("エージェント定義を読み込み中...")
    agent_definition = load_agent_definition()
    print("読み込み完了")
    print()

    # プロンプト構築
    prompt = build_prompt(task, agent_definition)

    # Claude CLI実行
    print("Claude CLIを実行中...")
    print("-" * 60)

    returncode, stdout, stderr = execute_claude_cli(prompt)

    # 結果出力
    print("-" * 60)
    print()

    success = returncode == 0
    if success:
        print("【実行成功】")
        print()
        print(stdout)

        # 修正後検証
        if args.verify:
            verify_success = run_verify()
            if not verify_success:
                success = False
    else:
        print("【実行失敗】")
        print(f"終了コード: {returncode}")
        if stderr:
            print(f"エラー: {stderr}")
        if stdout:
            print(f"出力: {stdout}")

    # 修正履歴記録
    record_fix(task, success, target_id)

    if not success:
        sys.exit(1)


if __name__ == "__main__":
    main()
