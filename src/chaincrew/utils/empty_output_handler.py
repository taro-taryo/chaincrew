#!/usr/bin/env python3
"""
Empty Output Handler v1.0

ChainCrew成果物空検知→自動修正フロー

検知条件:
- result.output が空または None
- result.output が意味のない文字列のみ（「成功しました」等）
- result.success が False で output が空

対応:
1. 空検知ログを記録
2. chaincrew_fix.py を呼び出してバグ修正を試みる
3. 修正後、再実行を試みる（1回のみ）
"""

import json
import subprocess
import os
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple
from dataclasses import dataclass

from chaincrew.paths import get_project_root

# プロジェクトルート
PROJECT_ROOT = get_project_root()
LOGS_DIR = PROJECT_ROOT / "logs"
FIX_HISTORY_FILE = PROJECT_ROOT / "data" / "chaincrew" / "fix_history.json"


@dataclass
class EmptyOutputResult:
    """空検知結果"""
    is_empty: bool
    reason: str
    auto_fix_attempted: bool = False
    auto_fix_success: bool = False
    fix_message: str = ""


class EmptyOutputHandler:
    """成果物空検知→自動修正ハンドラー"""

    # 空とみなすパターン（実質的に成果物がない）
    EMPTY_PATTERNS = [
        "",
        "None",
        "null",
        "成功しました",
        "完了しました",
        "タスクが完了しました",
        "サブタスクの出力がありません",
    ]

    # 最小有効出力長（これより短いと空とみなす）
    MIN_OUTPUT_LENGTH = 50

    def __init__(self):
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        FIX_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)

    def check(self, output: Optional[str], success: bool, task_id: str) -> EmptyOutputResult:
        """
        出力が空かどうかチェック

        Args:
            output: タスク出力
            success: タスク成功フラグ
            task_id: タスクID

        Returns:
            EmptyOutputResult: 空検知結果
        """
        # None または空文字
        if output is None or output.strip() == "":
            return EmptyOutputResult(
                is_empty=True,
                reason="出力がNullまたは空"
            )

        # 空パターンに完全一致
        normalized = output.strip()
        for pattern in self.EMPTY_PATTERNS:
            if normalized == pattern:
                return EmptyOutputResult(
                    is_empty=True,
                    reason=f"空パターン検出: '{pattern}'"
                )

        # 短すぎる出力
        if len(normalized) < self.MIN_OUTPUT_LENGTH:
            # ただし、ファイルパスや数値結果のような短い有効出力もある
            # 成功フラグが立っていれば許容
            if not success:
                return EmptyOutputResult(
                    is_empty=True,
                    reason=f"出力が短すぎる（{len(normalized)}文字 < {self.MIN_OUTPUT_LENGTH}文字）"
                )

        # 成功フラグがFalseで、エラーメッセージ以外の出力がない
        if not success and not self._has_meaningful_content(normalized):
            return EmptyOutputResult(
                is_empty=True,
                reason="失敗タスクで意味のある出力がない"
            )

        return EmptyOutputResult(
            is_empty=False,
            reason="正常な出力"
        )

    def _has_meaningful_content(self, output: str) -> bool:
        """意味のあるコンテンツが含まれているかチェック"""
        # 設計書、コード、箇条書きなどの特徴を検出
        meaningful_indicators = [
            "##",  # Markdown見出し
            "def ",  # Python関数
            "class ",  # Pythonクラス
            "```",  # コードブロック
            "- ",  # 箇条書き
            "1. ",  # 番号付きリスト
            "【",  # 日本語の括弧見出し
            "===",  # 区切り線
            "ファイル:",  # ファイル情報
            "/",  # パス
        ]
        return any(indicator in output for indicator in meaningful_indicators)

    def handle_empty(
        self,
        task: str,
        task_id: str,
        flow_name: str,
        error_info: str = ""
    ) -> Tuple[bool, str]:
        """
        空検知時の自動修正フロー

        Args:
            task: 元のタスク
            task_id: タスクID
            flow_name: 使用したフロー
            error_info: エラー情報

        Returns:
            Tuple[bool, str]: (修正成功か, メッセージ)
        """
        # ログ記録
        self._log_empty_detection(task, task_id, flow_name, error_info)

        # 修正履歴チェック（同一問題への過剰修正防止）
        if self._is_fix_limit_reached(flow_name):
            return False, f"修正上限到達（{flow_name}フローへの修正は24時間で3回まで）"

        # chaincrew_fix.py を呼び出し
        fix_success, fix_message = self._call_chaincrew_fix(
            f"【自動検知】{flow_name}フローで成果物が空になった。\n"
            f"タスク: {task[:200]}\n"
            f"エラー情報: {error_info[:300] if error_info else 'なし'}\n"
            f"原因を調査し、修正する。"
        )

        # 修正履歴を記録
        self._record_fix_attempt(flow_name, fix_success, fix_message)

        return fix_success, fix_message

    def _log_empty_detection(
        self,
        task: str,
        task_id: str,
        flow_name: str,
        error_info: str
    ):
        """空検知ログを記録"""
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "event": "empty_output_detected",
            "task_id": task_id,
            "task": task[:200],
            "flow_name": flow_name,
            "error_info": error_info[:500] if error_info else ""
        }

        log_file = LOGS_DIR / "empty_output_detection.jsonl"
        try:
            with open(log_file, "a") as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        except Exception as e:
            print(f"[WARNING] 空検知ログ記録失敗: {e}")

    def _is_fix_limit_reached(self, flow_name: str) -> bool:
        """修正上限に達しているかチェック（24時間で3回まで）"""
        if not FIX_HISTORY_FILE.exists():
            return False

        try:
            data = json.loads(FIX_HISTORY_FILE.read_text())
            # 配列形式の場合は辞書形式に変換
            if isinstance(data, list):
                fixes = data
            else:
                fixes = data.get("fixes", [])
            recent_fixes = [
                h for h in fixes
                if h.get("flow_name") == flow_name
                and self._is_within_24h(h.get("timestamp", ""))
            ]
            return len(recent_fixes) >= 3
        except Exception:
            return False

    def _is_within_24h(self, timestamp_str: str) -> bool:
        """24時間以内かチェック"""
        try:
            timestamp = datetime.fromisoformat(timestamp_str)
            return (datetime.now() - timestamp).total_seconds() < 86400
        except Exception:
            return False

    def _call_chaincrew_fix(self, fix_request: str) -> Tuple[bool, str]:
        """chaincrew_fix.py を呼び出し"""
        fix_script = PROJECT_ROOT / "scripts" / "chaincrew_fix.py"

        if not fix_script.exists():
            return False, "chaincrew_fix.py が見つかりません"

        try:
            result = subprocess.run(
                ["python3", str(fix_script), fix_request],
                capture_output=True,
                text=True,
                timeout=300,  # 5分タイムアウト
                cwd=PROJECT_ROOT
            )

            if result.returncode == 0:
                return True, f"自動修正成功: {result.stdout[:200]}"
            else:
                return False, f"自動修正失敗: {result.stderr[:200] if result.stderr else result.stdout[:200]}"

        except subprocess.TimeoutExpired:
            return False, "自動修正タイムアウト（5分）"
        except Exception as e:
            return False, f"自動修正エラー: {e}"

    def _record_fix_attempt(self, flow_name: str, success: bool, message: str):
        """修正履歴を記録（chaincrew_fix.pyと互換性のある辞書形式で保存）"""
        fixes = []
        if FIX_HISTORY_FILE.exists():
            try:
                data = json.loads(FIX_HISTORY_FILE.read_text())
                # 配列形式の場合は辞書形式に変換
                if isinstance(data, list):
                    fixes = data
                else:
                    fixes = data.get("fixes", [])
            except Exception:
                fixes = []

        fixes.append({
            "timestamp": datetime.now().isoformat(),
            "flow_name": flow_name,
            "success": success,
            "message": message[:500],
            "trigger": "empty_output_auto_fix"
        })

        # 最新100件のみ保持
        fixes = fixes[-100:]

        try:
            # chaincrew_fix.pyと互換性のある辞書形式で保存
            FIX_HISTORY_FILE.write_text(
                json.dumps({"fixes": fixes}, ensure_ascii=False, indent=2)
            )
        except Exception as e:
            print(f"[WARNING] 修正履歴記録失敗: {e}")


# テスト用
def test_empty_handler():
    """テスト"""
    handler = EmptyOutputHandler()

    # テスト1: 空出力
    result1 = handler.check("", True, "test1")
    assert result1.is_empty, "空文字の検出失敗"
    print(f"✅ テスト1: {result1.reason}")

    # テスト2: Noneパターン
    result2 = handler.check("None", True, "test2")
    assert result2.is_empty, "Noneパターンの検出失敗"
    print(f"✅ テスト2: {result2.reason}")

    # テスト3: 空パターン
    result3 = handler.check("サブタスクの出力がありません", True, "test3")
    assert result3.is_empty, "空パターンの検出失敗"
    print(f"✅ テスト3: {result3.reason}")

    # テスト4: 短すぎる出力（失敗タスク）
    result4 = handler.check("エラー", False, "test4")
    assert result4.is_empty, "短すぎる出力の検出失敗"
    print(f"✅ テスト4: {result4.reason}")

    # テスト5: 正常出力
    result5 = handler.check("## 設計書\n\n### 概要\n\n- 項目1\n- 項目2\n- 項目3" * 10, True, "test5")
    assert not result5.is_empty, "正常出力を誤検出"
    print(f"✅ テスト5: {result5.reason}")

    # テスト6: 短いが成功（許容）
    result6 = handler.check("/path/to/file.txt", True, "test6")
    assert not result6.is_empty, "短い成功出力を誤検出"
    print(f"✅ テスト6: {result6.reason}")

    print("\n✅ 全テスト成功")


if __name__ == "__main__":
    test_empty_handler()
