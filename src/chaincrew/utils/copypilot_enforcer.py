"""
ChainCrew - CopyPilot検証モジュール

人間作業依頼時にCopyPilot経由を実行する。
手順書（Markdown）を直接渡す形式を検知・ブロック。

v1.0（2026-01-15）:
- 手順書直接渡し検知
- CopyPilot自動検証
- task.json自動生成
- CopyPilot自動起動
"""

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass
from typing import Optional


@dataclass
class EnforcementResult:
    """自動検証結果"""
    is_valid: bool
    violation_type: Optional[str]
    violation_detail: Optional[str]
    task_json_path: Optional[Path]
    copypilot_launched: bool


class CopyPilotEnforcer:
    """
    CopyPilot自動検証クラス

    人間作業依頼が以下のルールに従っているか検証:
    1. 手順書Markdown直接渡し禁止
    2. 必ずCopyPilot経由で実行
    3. task.jsonを必ず生成
    """

    # 違反パターン: 手順書を直接渡している兆候
    VIOLATION_PATTERNS = [
        # 手順書Markdownの直接渡し
        r"以下の手順.*:\s*\n",
        r"手順:\s*\n",
        r"## 手順\s*\n",
        r"### 作業手順",
        r"1\.\s+.+\n2\.\s+.+\n3\.\s+",  # 番号リストで手順説明
        r"以下を確認して.*(実行|作業)",
        r"以下のMarkdown",
        r"手順書を参照",
        r"ドキュメントを読んで",
        r"以下を読んで",
        r"README.*参照",
        # 手動作業の直接指示
        r"以下を(手動で|人間が)",
        r"オーナーに.*手順.*渡",
        r"オーナーに.*Markdown.*渡",
    ]

    # 許可パターン: CopyPilot経由であることを示す
    ALLOWED_PATTERNS = [
        r"CopyPilot.*起動",
        r"copypilot.*launch",
        r"task\.json.*生成",
        r"CopyPilot.*GUI",
        r"コピーボタン.*押す",
    ]

    def __init__(self, base_path: Path):
        self.base_path = base_path
        self.tasks_dir = base_path / "data" / "tasks"
        self.copypilot_ui_path = base_path / "scripts" / "copypilot_ui.py"
        self.log_path = base_path / "logs" / "copypilot_enforcer.log"

    def _log(self, message: str) -> None:
        """ログ出力"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_line = f"[{timestamp}] [ENFORCER] {message}"
        print(log_line)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(log_line + "\n")

    def detect_violation(self, content: str) -> tuple[bool, Optional[str], Optional[str]]:
        """
        違反検知

        Args:
            content: 検証対象の出力内容

        Returns:
            tuple[bool, Optional[str], Optional[str]]:
                (違反あり, 違反タイプ, 違反詳細)
        """
        # 許可パターンが含まれているかチェック
        has_allowed = any(
            re.search(pattern, content, re.IGNORECASE)
            for pattern in self.ALLOWED_PATTERNS
        )

        # 違反パターンチェック
        for pattern in self.VIOLATION_PATTERNS:
            match = re.search(pattern, content, re.IGNORECASE | re.MULTILINE)
            if match:
                # 許可パターンがあれば違反としない
                if has_allowed:
                    self._log(f"許可パターン検出のため違反免除: {match.group()[:50]}")
                    continue

                violation_type = "MARKDOWN_DIRECT_DELIVERY"
                violation_detail = f"検出パターン: {pattern}, マッチ: {match.group()[:100]}"
                self._log(f"違反検出: {violation_type} - {violation_detail}")
                return True, violation_type, violation_detail

        return False, None, None

    def validate_and_enforce(
        self,
        content: str,
        task_title: str,
        steps: list[dict],
        task_id: str,
        auto_launch: bool = True
    ) -> EnforcementResult:
        """
        CopyPilot自動検証と自動起動

        Args:
            content: 出力内容（違反チェック用）
            task_title: タスクタイトル
            steps: CopyPilot用ステップ
            task_id: タスクID
            auto_launch: CopyPilot自動起動するか

        Returns:
            EnforcementResult: 検証結果
        """
        # 違反検知
        has_violation, violation_type, violation_detail = self.detect_violation(content)

        if has_violation:
            self._log(f"[BLOCK] 手順書直接渡し検知 - task_id={task_id}")
            return EnforcementResult(
                is_valid=False,
                violation_type=violation_type,
                violation_detail=violation_detail,
                task_json_path=None,
                copypilot_launched=False
            )

        # stepsが空の場合はエラー
        if not steps:
            self._log(f"[BLOCK] ステップが空 - task_id={task_id}")
            return EnforcementResult(
                is_valid=False,
                violation_type="EMPTY_STEPS",
                violation_detail="CopyPilot用のstepsが定義されていません",
                task_json_path=None,
                copypilot_launched=False
            )

        # task.json生成
        task_json_path = self._create_task_json(task_title, steps, task_id)

        # CopyPilot起動
        copypilot_launched = False
        if auto_launch:
            copypilot_launched = self._launch_copypilot(task_json_path)

        return EnforcementResult(
            is_valid=True,
            violation_type=None,
            violation_detail=None,
            task_json_path=task_json_path,
            copypilot_launched=copypilot_launched
        )

    def _create_task_json(
        self,
        task_title: str,
        steps: list[dict],
        task_id: str
    ) -> Path:
        """
        task.json生成

        Args:
            task_title: タスクタイトル
            steps: CopyPilot用ステップ
            task_id: タスクID

        Returns:
            Path: 生成したJSONファイルのパス
        """
        self.tasks_dir.mkdir(parents=True, exist_ok=True)

        task_file = self.tasks_dir / f"{task_id}.json"

        # CopyPilot形式に変換
        copypilot_steps = []
        for i, step in enumerate(steps):
            copypilot_step = {
                "label": step.get("label", f"ステップ{i+1}"),
                "content": step.get("content", ""),
                "destination": step.get("destination", "適切な場所"),
                "type": step.get("type", "copy")
            }
            copypilot_steps.append(copypilot_step)

        task_data = {
            "title": task_title,
            "steps": copypilot_steps,
            "created_at": datetime.now().isoformat(),
            "task_id": task_id,
            "enforced": True  # 自動検証を通過したことを示すフラグ
        }

        with open(task_file, "w", encoding="utf-8") as f:
            json.dump(task_data, f, ensure_ascii=False, indent=2)

        self._log(f"task.json生成完了: {task_file}")
        return task_file

    def _launch_copypilot(self, task_json_path: Path) -> bool:
        """
        CopyPilot起動

        Args:
            task_json_path: task.jsonのパス

        Returns:
            bool: 起動成功かどうか
        """
        if not self.copypilot_ui_path.exists():
            self._log(f"[ERROR] CopyPilotが見つかりません: {self.copypilot_ui_path}")
            return False

        try:
            self._log(f"CopyPilot起動: {task_json_path}")

            subprocess.Popen(
                [
                    "python3",
                    str(self.copypilot_ui_path),
                    str(task_json_path),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True
            )

            return True

        except Exception as e:
            self._log(f"[ERROR] CopyPilot起動失敗: {e}")
            return False

    def create_violation_report(
        self,
        result: EnforcementResult,
        source_agent: str,
        task_description: str
    ) -> str:
        """
        違反レポート生成

        Args:
            result: 自動検証結果
            source_agent: 依頼元エージェント
            task_description: タスク説明

        Returns:
            str: 違反レポート
        """
        if result.is_valid:
            return ""

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        report = f"""
【CopyPilot強制違反レポート】

- 検出日時: {timestamp}
- 依頼元: {source_agent}
- タスク: {task_description[:100]}
- 違反タイプ: {result.violation_type}
- 違反詳細: {result.violation_detail}

【対処方法】
手順書（Markdown）を直接人間に渡すことは禁止されています。
以下の形式でCopyPilotを使用してください:

1. steps配列にコピー内容を定義
2. HumanWorkHandler.handleを呼び出し
3. CopyPilotが自動起動
4. 人間はGUIでコピーボタンを押すだけ

【禁止例】
```
以下の手順を実行してください:
1. プラットフォームにログイン
2. 以下をコピペ
...
```

【正しい例】
```python
handler = HumanWorkHandler()
handler.handle(
    output=output,
    task=task,
    task_id=task_id,
    auto_launch=True  # CopyPilot自動起動
)
```
"""
        return report.strip()


# グローバルインスタンス（シングルトン的に使用）
_enforcer: Optional[CopyPilotEnforcer] = None


def get_enforcer(base_path: Optional[Path] = None) -> CopyPilotEnforcer:
    """
    CopyPilotEnforcerのシングルトンインスタンス取得

    Args:
        base_path: ベースパス（初回のみ必要）

    Returns:
        CopyPilotEnforcer: インスタンス
    """
    global _enforcer

    if _enforcer is None:
        if base_path is None:
            raise ValueError("初回呼び出し時はbase_pathが必要です")
        _enforcer = CopyPilotEnforcer(base_path)

    return _enforcer
