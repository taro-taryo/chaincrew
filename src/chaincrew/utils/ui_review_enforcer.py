"""
ChainCrew - UI/UXレビュー自動チェッカー

UI/UX成果物（GUIアプリ等）を自動検知し、
UI Designer → UX Designer → Usability Tester のレビューフローを実行する。

v1.0（2026-01-15）:
- 初期実装
- UI成果物検知
- スクリーンショット取得
- 3段階レビュー（UI → UX → Usability）
"""

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple
from dataclasses import dataclass, field

from .constants import BASE_PATH
from .models import QAValidationResult


# UI成果物と判断するファイル拡張子
UI_FILE_EXTENSIONS = [
    ".html", ".htm",
    ".py",    # GUI系（Tkinter, PyQt, etc.）
    ".swift", ".xib", ".storyboard",  # iOS
    ".kt", ".xml",   # Android
    ".js", ".jsx", ".tsx",  # React/Vue/etc.
    ".vue",
    ".svelte",
]

# UI成果物と判断するキーワード
UI_KEYWORDS = [
    # 一般
    "GUI", "UI", "画面", "ウィンドウ", "ダイアログ",
    "フォーム", "ボタン", "インターフェース",
    "HTTPサーバー", "localhost", "Webサーバー",
    # Python GUI
    "tkinter", "Tkinter", "PyQt", "PySide",
    "wxPython", "Kivy", "PyGTK",
    # JavaScript
    "React", "Vue", "Angular", "Svelte",
    "Electron", "Tauri", "NW.js",
    # その他
    "SwiftUI", "UIKit", "Jetpack Compose",
    "Flutter", "Qt", "GTK",
]

# レビュー不要と判断するキーワード（除外条件）
NON_UI_KEYWORDS = [
    "CLI", "コマンドライン", "スクリプト",
    "バッチ処理", "cron", "デーモン",
    "API", "REST", "GraphQL",  # バックエンドのみ
]


@dataclass
class UIReviewResult:
    """UIレビュー結果"""
    all_passed: bool
    ui_design_result: dict = field(default_factory=dict)
    ux_design_result: dict = field(default_factory=dict)
    usability_result: dict = field(default_factory=dict)
    screenshot_path: Optional[str] = None
    failed_checks: List[str] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)

    def to_qa_result(self) -> QAValidationResult:
        """QAValidationResultに変換（リトライハンドラー用）"""
        feedback_parts = []

        if not self.ui_design_result.get("passed", True):
            feedback_parts.append(f"【UIデザイン】\n{self.ui_design_result.get('feedback', '')}")

        if not self.ux_design_result.get("passed", True):
            feedback_parts.append(f"【UXデザイン】\n{self.ux_design_result.get('feedback', '')}")

        if not self.usability_result.get("passed", True):
            feedback_parts.append(f"【使用感テスト】\n{self.usability_result.get('feedback', '')}")

        return QAValidationResult(
            passed=self.all_passed,
            feedback="\n\n".join(feedback_parts) if feedback_parts else "UIレビュー通過",
            violations=self.failed_checks,
            suggestions=self.suggestions
        )


@dataclass
class ScreenshotResult:
    """スクリーンショット取得結果"""
    success: bool
    path: Optional[Path] = None
    error: Optional[str] = None


class UIReviewEnforcer:
    """
    UI/UXレビュー自動チェッカー

    UI成果物を検知し、以下のレビューフローを実行:
    1. UI Designer: 視覚デザインチェック
    2. UX Designer: ユーザー体験チェック
    3. Usability Tester: 操作性テスト
    """

    def __init__(self, base_path: Path = None):
        self.base_path = base_path or BASE_PATH
        self.screenshots_dir = self.base_path / "outputs" / "screenshots"
        self.logs_dir = self.base_path / "logs" / "ui_review"
        self.config_path = self.base_path / "config" / "ui_review_config.json"

        # ディレクトリ作成
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

        # 設定読み込み
        self.config = self._load_config()

    def _load_config(self) -> dict:
        """設定ファイルを読み込む"""
        if self.config_path.exists():
            with open(self.config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {
            "enabled": True,
            "skip_patterns": [],  # レビューをスキップするパターン
            "auto_screenshot": True,
            "require_all_pass": True,  # 全レビュー通過を要求
        }

    def is_ui_deliverable(
        self,
        task: str,
        output: str,
        files_created: List[str] = None
    ) -> bool:
        """
        UI成果物かどうかを判定

        Args:
            task: タスク内容
            output: タスク出力
            files_created: 作成されたファイルのリスト

        Returns:
            bool: UI成果物ならTrue
        """
        if not self.config.get("enabled", True):
            return False

        combined_text = f"{task} {output}".lower()

        # 除外条件チェック
        for keyword in NON_UI_KEYWORDS:
            if keyword.lower() in combined_text:
                # 除外キーワードがあってもUIキーワードがあれば判定継続
                pass

        # 1. ファイル拡張子チェック
        if files_created:
            for file_path in files_created:
                ext = Path(file_path).suffix.lower()
                if ext in UI_FILE_EXTENSIONS:
                    # ただし.pyは追加チェックが必要
                    if ext == ".py":
                        # Pythonファイルの内容にGUIキーワードがあるか
                        if any(kw.lower() in combined_text for kw in ["tkinter", "pyqt", "pyside", "wxpython", "kivy"]):
                            return True
                    else:
                        return True

        # 2. キーワードチェック
        for keyword in UI_KEYWORDS:
            if keyword.lower() in combined_text:
                return True

        # 3. スキップパターンチェック
        for pattern in self.config.get("skip_patterns", []):
            if re.search(pattern, combined_text, re.IGNORECASE):
                return False

        return False

    def capture_screenshot(
        self,
        task_id: str,
        window_title: Optional[str] = None,
        interactive: bool = False
    ) -> ScreenshotResult:
        """
        スクリーンショットを取得

        macOSの screencapture コマンドを使用。

        Args:
            task_id: タスクID
            window_title: ウィンドウタイトル（指定なしはインタラクティブ or 全画面）
            interactive: インタラクティブモード（範囲選択）

        Returns:
            ScreenshotResult: 取得結果
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = self.screenshots_dir / f"ui_{task_id}_{timestamp}.png"

        try:
            if interactive:
                # インタラクティブモード（範囲選択）
                cmd = ["screencapture", "-i", str(output_path)]
            elif window_title:
                # 特定ウィンドウをキャプチャ
                # まずウィンドウIDを取得
                window_id = self._get_window_id(window_title)
                if window_id:
                    cmd = ["screencapture", "-l", str(window_id), str(output_path)]
                else:
                    # ウィンドウが見つからない場合はインタラクティブ
                    cmd = ["screencapture", "-i", str(output_path)]
            else:
                # 全画面
                cmd = ["screencapture", str(output_path)]

            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

            if output_path.exists():
                return ScreenshotResult(success=True, path=output_path)
            else:
                return ScreenshotResult(
                    success=False,
                    error="スクリーンショットファイルが作成されませんでした"
                )

        except subprocess.TimeoutExpired:
            return ScreenshotResult(success=False, error="スクリーンショット取得がタイムアウト")
        except Exception as e:
            return ScreenshotResult(success=False, error=str(e))

    def _get_window_id(self, title: str) -> Optional[int]:
        """
        ウィンドウタイトルからウィンドウIDを取得

        Args:
            title: ウィンドウタイトル

        Returns:
            Optional[int]: ウィンドウID
        """
        try:
            # AppleScript でウィンドウIDを取得
            script = f'''
            tell application "System Events"
                set windowList to every window of every process
                repeat with proc in every process
                    repeat with win in every window of proc
                        if name of win contains "{title}" then
                            return id of win
                        end if
                    end repeat
                end repeat
            end tell
            return ""
            '''
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                timeout=5
            )
            if result.stdout.strip():
                return int(result.stdout.strip())
        except Exception:
            pass
        return None

    async def enforce(
        self,
        task: str,
        output: str,
        created_files: List[str],
        task_id: str,
        screenshot_path: Optional[Path] = None
    ) -> UIReviewResult:
        """
        UIレビューを実行実行

        Args:
            task: タスク内容
            output: タスク出力
            created_files: 作成されたファイルリスト
            task_id: タスクID
            screenshot_path: スクリーンショットパス（指定なしは自動取得）

        Returns:
            UIReviewResult: レビュー結果
        """
        # スクリーンショット取得
        if screenshot_path is None and self.config.get("auto_screenshot", True):
            # 自動取得を試みる
            # NOTE: アプリ起動→キャプチャの自動化は将来対応
            # 現状は手動またはインタラクティブモードで運用
            pass

        # レビュー結果を初期化
        result = UIReviewResult(
            all_passed=True,
            screenshot_path=str(screenshot_path) if screenshot_path else None
        )

        # 1. UI Designerレビュー
        ui_result = await self._run_ui_design_review(
            task=task,
            output=output,
            screenshot_path=screenshot_path
        )
        result.ui_design_result = ui_result
        if not ui_result.get("passed", False):
            result.all_passed = False
            result.failed_checks.append("UIデザインレビュー")
            result.suggestions.extend(ui_result.get("suggestions", []))

        # 2. UX Designerレビュー
        ux_result = await self._run_ux_design_review(
            task=task,
            output=output,
            screenshot_path=screenshot_path,
            ui_result=ui_result
        )
        result.ux_design_result = ux_result
        if not ux_result.get("passed", False):
            result.all_passed = False
            result.failed_checks.append("UXデザインレビュー")
            result.suggestions.extend(ux_result.get("suggestions", []))

        # 3. Usability Testerテスト
        usability_result = await self._run_usability_test(
            task=task,
            output=output,
            created_files=created_files,
            ux_result=ux_result
        )
        result.usability_result = usability_result
        if not usability_result.get("passed", False):
            result.all_passed = False
            result.failed_checks.append("使用感テスト")
            result.suggestions.extend(usability_result.get("suggestions", []))

        # ログに記録
        self._log_review(task_id, result)

        return result

    async def _run_ui_design_review(
        self,
        task: str,
        output: str,
        screenshot_path: Optional[Path]
    ) -> dict:
        """
        UI Designerによるレビュー実行

        Args:
            task: タスク内容
            output: タスク出力
            screenshot_path: スクリーンショットパス

        Returns:
            dict: レビュー結果
        """
        # AgentRunnerを遅延インポート（循環参照回避）
        from chaincrew.agents.agent_runner import AgentRunner

        runner = AgentRunner(self.base_path)

        # レビュー依頼を構築
        review_request = f"""
【UIデザイン審査依頼】

■ 対象アプリ
{task}

■ 実装概要
{output[:2000]}

■ スクリーンショット
{"あり: " + str(screenshot_path) if screenshot_path else "なし（コード/説明から判断してください）"}

以下の観点でレビューしてください:
1. レイアウト整合性
2. 色彩設計
3. フォント可読性
4. 要素配置バランス
5. 内部ツール原則準拠
6. 視覚的階層

最後に【判定: PASS】または【判定: NG】を明記してください。
"""

        try:
            result = await runner.run(
                agent_name="ui-designer",
                task=task,
                context=review_request,
                max_turns=15
            )

            passed = "【判定: PASS】" in result or "判定: PASS" in result
            return {
                "passed": passed,
                "feedback": result,
                "suggestions": self._extract_suggestions(result)
            }
        except Exception as e:
            return {
                "passed": False,
                "feedback": f"UIデザインレビュー実行エラー: {e}",
                "suggestions": []
            }

    async def _run_ux_design_review(
        self,
        task: str,
        output: str,
        screenshot_path: Optional[Path],
        ui_result: dict
    ) -> dict:
        """
        UX Designerによるレビュー実行

        Args:
            task: タスク内容
            output: タスク出力
            screenshot_path: スクリーンショットパス
            ui_result: UIデザインレビュー結果

        Returns:
            dict: レビュー結果
        """
        from chaincrew.agents.agent_runner import AgentRunner

        runner = AgentRunner(self.base_path)

        review_request = f"""
【UXデザイン審査依頼】

■ 対象アプリ
{task}

■ 実装概要
{output[:2000]}

■ UIデザインレビュー結果
{ui_result.get('feedback', 'なし')[:500]}

以下の観点でレビューしてください:
1. 操作の直感性
2. フィードバック明確さ
3. エラー導線
4. 認知負荷
5. タスク完了ステップ数
6. 情報設計

最後に【判定: PASS】または【判定: NG】を明記してください。
"""

        try:
            result = await runner.run(
                agent_name="ux-designer",
                task=task,
                context=review_request,
                max_turns=15
            )

            passed = "【判定: PASS】" in result or "判定: PASS" in result
            return {
                "passed": passed,
                "feedback": result,
                "suggestions": self._extract_suggestions(result)
            }
        except Exception as e:
            return {
                "passed": False,
                "feedback": f"UXデザインレビュー実行エラー: {e}",
                "suggestions": []
            }

    async def _run_usability_test(
        self,
        task: str,
        output: str,
        created_files: List[str],
        ux_result: dict
    ) -> dict:
        """
        Usability Testerによるテスト実行

        Args:
            task: タスク内容
            output: タスク出力
            created_files: 作成されたファイルリスト
            ux_result: UXデザインレビュー結果

        Returns:
            dict: テスト結果
        """
        from chaincrew.agents.agent_runner import AgentRunner

        runner = AgentRunner(self.base_path)

        # 起動方法を推測
        launch_method = self._guess_launch_method(created_files, output)

        test_request = f"""
【使用感テスト依頼】

■ 対象アプリ
{task}

■ 実装概要
{output[:2000]}

■ 起動方法（推測）
{launch_method}

■ 作成ファイル
{', '.join(created_files) if created_files else 'なし'}

■ UXデザインレビュー結果
{ux_result.get('feedback', 'なし')[:500]}

以下の観点でテストしてください:
1. 基本操作テスト
2. エッジケーステスト
3. エラーハンドリングテスト
4. パフォーマンステスト

最後に【判定: PASS】または【判定: NG】を明記してください。
"""

        try:
            result = await runner.run(
                agent_name="usability-tester",
                task=task,
                context=test_request,
                max_turns=20
            )

            passed = "【判定: PASS】" in result or "判定: PASS" in result
            return {
                "passed": passed,
                "feedback": result,
                "suggestions": self._extract_suggestions(result)
            }
        except Exception as e:
            return {
                "passed": False,
                "feedback": f"使用感テスト実行エラー: {e}",
                "suggestions": []
            }

    def _guess_launch_method(self, files: List[str], output: str) -> str:
        """起動方法を推測"""
        if not files:
            return "不明"

        for f in files:
            if f.endswith(".html"):
                return f"ブラウザで {f} を開く"
            elif f.endswith(".py"):
                return f"python3 {f}"
            elif "server" in f.lower():
                return f"python3 {f} でサーバー起動後、localhost にアクセス"

        # 出力からポート番号を探す
        port_match = re.search(r'localhost:(\d+)', output)
        if port_match:
            return f"サーバー起動後、http://localhost:{port_match.group(1)} にアクセス"

        return "不明（実装内容から判断してください）"

    def _extract_suggestions(self, text: str) -> List[str]:
        """テキストから改善提案を抽出"""
        suggestions = []

        # 「改善案」「提案」などのセクションを探す
        patterns = [
            r"改善案[:：](.+?)(?=\n\n|\n#|$)",
            r"提案[:：](.+?)(?=\n\n|\n#|$)",
            r"- 改善案[:：](.+)",
            r"- 提案[:：](.+)",
        ]

        for pattern in patterns:
            matches = re.findall(pattern, text, re.DOTALL)
            for match in matches:
                suggestions.append(match.strip()[:200])

        return suggestions[:5]  # 最大5件

    def _log_review(self, task_id: str, result: UIReviewResult) -> None:
        """レビュー結果をログに記録"""
        log_file = self.logs_dir / f"{task_id}.json"

        log_data = {
            "task_id": task_id,
            "timestamp": datetime.now().isoformat(),
            "all_passed": result.all_passed,
            "screenshot_path": result.screenshot_path,
            "failed_checks": result.failed_checks,
            "ui_design": {
                "passed": result.ui_design_result.get("passed"),
                "feedback_preview": result.ui_design_result.get("feedback", "")[:500]
            },
            "ux_design": {
                "passed": result.ux_design_result.get("passed"),
                "feedback_preview": result.ux_design_result.get("feedback", "")[:500]
            },
            "usability": {
                "passed": result.usability_result.get("passed"),
                "feedback_preview": result.usability_result.get("feedback", "")[:500]
            },
            "suggestions": result.suggestions
        }

        with open(log_file, "w", encoding="utf-8") as f:
            json.dump(log_data, f, ensure_ascii=False, indent=2)

    def get_review_history(self, limit: int = 10) -> List[dict]:
        """
        過去のレビュー履歴を取得

        Args:
            limit: 取得件数上限

        Returns:
            List[dict]: レビュー履歴
        """
        history = []

        log_files = sorted(
            self.logs_dir.glob("*.json"),
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )

        for log_file in log_files[:limit]:
            with open(log_file, "r", encoding="utf-8") as f:
                history.append(json.load(f))

        return history
