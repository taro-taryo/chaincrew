"""
ChainCrew - 人間作業ハンドラー

人間作業が必要なタスクを検出し、CopyPilotを自動起動する。

v3.0（2026-01-15）:
- CopyPilot強制モード追加
- 手順書Markdown直接渡し検知・ブロック
- CopyPilotEnforcerとの統合

v2.0（2026-01-13）:
- HTTP版CopyPilot対応（copypilot_server.py）
- コピペディレクトリ自動検出
- 完了通知ファイル待機

v1.0（2026-01-13）:
- 人間作業検出（キーワード + パターン）
- 必須性3条件チェック
- CopyPilot自動起動
- タスクJSON生成
"""

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, field

from .constants import BASE_PATH
from .copypilot_enforcer import CopyPilotEnforcer, EnforcementResult


class CopyPilotEnforcementError(Exception):
    """CopyPilot強制違反エラー"""
    def __init__(self, violation_type: str, violation_detail: str, report: str):
        self.violation_type = violation_type
        self.violation_detail = violation_detail
        self.report = report
        super().__init__(f"CopyPilot強制違反: {violation_type}")


@dataclass
class HumanWorkTask:
    """人間作業タスク"""
    title: str
    steps: list[dict]
    approved: bool = False
    necessity_check: dict = field(default_factory=dict)


class HumanWorkHandler:
    """
    人間作業ハンドラー

    ChainCrewの出力から人間作業を検出し、
    必要に応じてCopyPilotを起動する。
    """

    # 人間作業を示すキーワード
    HUMAN_WORK_KEYWORDS = [
        "以下をコピペ",
        "コピーして貼り付け",
        "手動で",
        "人間作業",
        "オーナーに依頼",
        "プラットフォームに投稿",
        "プラットフォームに投稿",
        "公開作業",
        "アカウント作成",
        "ログインして",
        "CAPTCHAを解決",
        "規約に同意",
    ]

    # 人間作業が必須なパターン（必須性3条件を満たす）
    REQUIRED_PATTERNS = [
        r"外部サービス.*(アカウント|登録|ログイン)",
        r"CAPTCHA",
        r"規約.*(同意|確認)",
        r"決済.*(情報|登録)",
        r"本人確認",
        r"プラットフォーム.*(投稿|公開|更新)",
        r"プラットフォーム.*(投稿|公開)",
    ]

    def __init__(self, base_path: Path = None, enforce_copypilot: bool = True):
        """
        Args:
            base_path: ベースパス
            enforce_copypilot: CopyPilot強制モード（デフォルトTrue）
                              Trueの場合、手順書直接渡しを検知してブロック
        """
        self.base_path = base_path or BASE_PATH
        self.copypilot_path = self.base_path / "scripts" / "copypilot_ui.py"
        self.tasks_dir = self.base_path / "data" / "tasks"
        self.copypaste_base = self.base_path / "data" / "delivery" / "listings"
        self.log_path = self.base_path / "logs" / "human_work_handler.log"
        self.enforce_copypilot = enforce_copypilot
        self.enforcer = CopyPilotEnforcer(self.base_path) if enforce_copypilot else None

    def _log(self, message: str) -> None:
        """ログ出力"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_line = f"[{timestamp}] {message}"
        print(log_line)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(log_line + "\n")

    def detect_human_work(self, output: str, task: str) -> Optional[HumanWorkTask]:
        """
        出力から人間作業を検出

        Args:
            output: タスク出力
            task: 元のタスク

        Returns:
            HumanWorkTask: 人間作業タスク（検出された場合）
        """
        # キーワードチェック
        keyword_found = any(kw in output for kw in self.HUMAN_WORK_KEYWORDS)

        # パターンチェック
        pattern_found = any(
            re.search(pattern, output, re.IGNORECASE)
            for pattern in self.REQUIRED_PATTERNS
        )

        if not (keyword_found or pattern_found):
            return None

        self._log(f"人間作業を検出: keyword={keyword_found}, pattern={pattern_found}")

        # ステップを抽出
        steps = self._extract_steps(output)

        if not steps:
            self._log("ステップ抽出失敗 - スキップ")
            return None

        # 必須性3条件チェック
        necessity = self._check_necessity(output, task)

        return HumanWorkTask(
            title=self._extract_title(output, task),
            steps=steps,
            approved=necessity["all_met"],
            necessity_check=necessity
        )

    def _check_necessity(self, output: str, task: str) -> dict:
        """
        必須性3条件チェック

        1. 技術的不可能か？
        2. 代替不在か？
        3. 事業上不可欠か？

        Args:
            output: タスク出力
            task: 元のタスク

        Returns:
            dict: チェック結果
        """
        result = {
            "technically_impossible": False,
            "no_alternative": False,
            "business_essential": False,
            "all_met": False,
            "reasons": []
        }

        combined = f"{output} {task}".lower()

        # 1. 技術的不可能チェック
        tech_impossible_patterns = [
            r"captcha",
            r"本人確認",
            r"規約.*同意",
            r"アカウント.*作成",
            r"初回.*ログイン",
            r"決済.*登録",
        ]
        if any(re.search(p, combined) for p in tech_impossible_patterns):
            result["technically_impossible"] = True
            result["reasons"].append("API/RPA/スクリプトで自動化不可能な操作")

        # プラットフォーム投稿はMCPで可能だが、現状MCPが不安定なので人間作業として許可
        if re.search(r"プラットフォーム.*投稿", combined):
            result["technically_impossible"] = True
            result["reasons"].append("プラットフォーム投稿（MCPが不安定なため人間作業）")

        # 2. 代替不在チェック
        # これらの作業は代替手段がない
        no_alt_patterns = [
            r"プラットフォーム.*投稿",
            r"外部サービス",
            r"アカウント",
        ]
        if any(re.search(p, combined) for p in no_alt_patterns):
            result["no_alternative"] = True
            result["reasons"].append("代替手段が存在しない操作")

        # 3. 事業上不可欠チェック
        essential_patterns = [
            r"公開",
            r"投稿",
            r"デリバリー",
            r"プラットフォーム",
        ]
        if any(re.search(p, combined) for p in essential_patterns):
            result["business_essential"] = True
            result["reasons"].append("事業上不可欠な操作")

        result["all_met"] = all([
            result["technically_impossible"],
            result["no_alternative"],
            result["business_essential"]
        ])

        return result

    def _extract_title(self, output: str, task: str) -> str:
        """タイトルを抽出"""
        # 出力から【】で囲まれたタイトルを探す
        title_match = re.search(r'【(.+?)】', output)
        if title_match:
            return title_match.group(1)

        # ## で始まる見出しを探す
        heading_match = re.search(r'^##\s+(.+)$', output, re.MULTILINE)
        if heading_match:
            return heading_match.group(1)

        # タスクの最初の部分を使用
        return task[:50] + "..." if len(task) > 50 else task

    def _extract_steps(self, output: str) -> list[dict]:
        """
        出力からステップを抽出

        以下のパターンを認識:
        1. 番号付きリスト（1. 2. 3.）
        2. コードブロック内のコピー内容
        3. 「以下をコピペ」の後のテキスト
        """
        steps = []

        # 番号付きリストを探す
        list_pattern = r'^(\d+)\.\s+(.+?)(?=\n\d+\.|$)'

        # コードブロックを探す
        code_blocks = re.findall(r'```(?:\w+)?\n(.*?)```', output, re.DOTALL)

        # 番号付きリストからステップを抽出
        for match in re.finditer(list_pattern, output, re.MULTILINE | re.DOTALL):
            step_num = match.group(1)
            step_content = match.group(2).strip()

            # URLを検出
            url_match = re.search(r'(https?://[^\s]+)', step_content)

            # コピー内容を検出
            copy_content = ""
            if "コピペ" in step_content or "コピー" in step_content:
                # 次のコードブロックを探す
                remaining = output[match.end():]
                code_match = re.search(r'```(?:\w+)?\n(.*?)```', remaining, re.DOTALL)
                if code_match:
                    copy_content = code_match.group(1).strip()

            step = {
                "label": f"ステップ{step_num}",
                "content": copy_content or step_content,
                "destination": self._guess_destination(step_content),
                "type": "copy" if copy_content else "action"
            }

            if url_match:
                step["url"] = url_match.group(1)

            steps.append(step)

        # コードブロックのみの場合
        if not steps and code_blocks:
            for i, block in enumerate(code_blocks):
                steps.append({
                    "label": f"コピー{i+1}",
                    "content": block.strip(),
                    "destination": "適切な場所",
                    "type": "copy"
                })

        return steps

    def _guess_destination(self, content: str) -> str:
        """貼り付け先を推測"""
        content_lower = content.lower()

        destinations = {
            "タイトル": ["タイトル", "title", "件名"],
            "本文": ["本文", "内容", "body", "テキスト"],
            "タグ": ["タグ", "tag", "ハッシュタグ"],
            "URL": ["url", "リンク", "アドレス"],
            "説明": ["説明", "description", "概要"],
        }

        for dest, keywords in destinations.items():
            if any(kw in content_lower for kw in keywords):
                return f"{dest}欄"

        return "適切な場所"

    def create_task_json(self, human_task: HumanWorkTask, task_id: str) -> Path:
        """
        タスクJSONを作成

        Args:
            human_task: 人間作業タスク
            task_id: タスクID

        Returns:
            Path: 作成したJSONファイルのパス
        """
        self.tasks_dir.mkdir(parents=True, exist_ok=True)

        task_file = self.tasks_dir / f"{task_id}.json"

        task_data = {
            "title": human_task.title,
            "steps": human_task.steps,
            "created_at": datetime.now().isoformat(),
            "task_id": task_id,
            "necessity_check": human_task.necessity_check
        }

        with open(task_file, "w", encoding="utf-8") as f:
            json.dump(task_data, f, ensure_ascii=False, indent=2)

        self._log(f"タスクJSON作成: {task_file}")
        return task_file

    def _find_copypaste_dir(self, output: str, task: str) -> Optional[Path]:
        """
        出力からコピペディレクトリを検出

        Args:
            output: タスク出力
            task: 元のタスク

        Returns:
            Path: コピペディレクトリのパス（見つかった場合）
        """
        # 出力内のパスを検出
        path_patterns = [
            r'/data/delivery/listings/([^/\s]+)-copypaste',
            r'([^/\s]+)-copypaste',
            r'vol(\d+)',
        ]

        combined = f"{output} {task}"

        for pattern in path_patterns:
            match = re.search(pattern, combined, re.IGNORECASE)
            if match:
                if 'vol' in pattern.lower():
                    dir_name = f"vol{match.group(1)}-copypaste"
                else:
                    dir_name = f"{match.group(1)}-copypaste" if not match.group(1).endswith('-copypaste') else match.group(1)

                copypaste_dir = self.copypaste_base / dir_name
                if copypaste_dir.exists():
                    return copypaste_dir

        # 最新のコピペディレクトリを探す
        if self.copypaste_base.exists():
            copypaste_dirs = sorted(
                [d for d in self.copypaste_base.iterdir() if d.is_dir() and d.name.endswith('-copypaste')],
                key=lambda x: x.stat().st_mtime,
                reverse=True
            )
            if copypaste_dirs:
                return copypaste_dirs[0]

        return None

    def _create_temp_copypaste_dir(self, human_task: HumanWorkTask, task_id: str) -> Path:
        """
        一時コピペディレクトリを作成

        Args:
            human_task: 人間作業タスク
            task_id: タスクID

        Returns:
            Path: 作成したディレクトリのパス
        """
        temp_dir = self.tasks_dir / f"{task_id}-copypaste"
        temp_dir.mkdir(parents=True, exist_ok=True)

        # ステップをファイルとして保存
        for i, step in enumerate(human_task.steps):
            file_name = f"{i+1}_{step.get('label', f'step{i+1}')}.txt"
            file_path = temp_dir / file_name
            file_path.write_text(step.get('content', ''), encoding='utf-8')

        self._log(f"一時コピペディレクトリ作成: {temp_dir}")
        return temp_dir

    def _dir_to_task_json(self, copypaste_dir: Path) -> Path:
        """
        コピペディレクトリからtask.jsonを生成

        Args:
            copypaste_dir: コピペディレクトリのパス

        Returns:
            Path: 生成したtask.jsonのパス
        """
        label_mappings = {
            'canva_text1': ('Canvaテキスト1', 'Canvaの上部テキスト欄'),
            'canva_text2': ('Canvaテキスト2', 'Canvaの下部テキスト欄'),
            'canva': ('Canvaプロンプト', 'Canvaのテキスト生成欄'),
            'title': ('タイトル', 'タイトル欄'),
            'free': ('無料部分', '本文欄（無料エリア）'),
            'paid': ('有料部分', '本文欄（有料エリア）'),
            'body': ('本文', '本文欄'),
            'tags': ('タグ', 'タグ欄'),
        }

        def get_label_and_dest(filename: str) -> tuple[str, str]:
            name = filename.lower().replace('.txt', '')
            for key, value in label_mappings.items():
                if key in name:
                    return value
            return (name.replace('_', ' '), '適切な場所')

        title = copypaste_dir.name.replace('-copypaste', '')
        steps = []

        for file_path in sorted(copypaste_dir.glob('*.txt')):
            content = file_path.read_text(encoding='utf-8').strip()
            if content:
                label, dest = get_label_and_dest(file_path.name)
                steps.append({
                    'label': label,
                    'content': content,
                    'destination': dest,
                    'type': 'copy',
                })

        task_data = {'title': title, 'steps': steps}
        task_json_path = copypaste_dir / '_task.json'
        task_json_path.write_text(
            json.dumps(task_data, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )

        return task_json_path

    def launch_copypilot(self, copypaste_dir: Path, task_id: str) -> bool:
        """
        CopyPilotを起動（ネイティブUI版）

        Args:
            copypaste_dir: コピペディレクトリのパス
            task_id: タスクID

        Returns:
            bool: 起動成功かどうか
        """
        if not self.copypilot_path.exists():
            self._log(f"CopyPilotが見つかりません: {self.copypilot_path}")
            return False

        if not copypaste_dir.exists():
            self._log(f"コピペディレクトリが見つかりません: {copypaste_dir}")
            return False

        try:
            # ディレクトリからtask.jsonを生成
            task_json_path = self._dir_to_task_json(copypaste_dir)
            self._log(f"CopyPilot起動: {task_json_path}")

            # ネイティブUI版CopyPilotを起動
            subprocess.Popen(
                [
                    "python3",
                    str(self.copypilot_path),
                    str(task_json_path),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True
            )

            return True

        except Exception as e:
            self._log(f"CopyPilot起動エラー: {e}")
            return False

    def handle(
        self,
        output: str,
        task: str,
        task_id: str,
        auto_launch: bool = True,
        source_agent: str = "unknown"
    ) -> Optional[HumanWorkTask]:
        """
        人間作業を処理

        1. CopyPilot強制検証（手順書直接渡しをブロック）
        2. 人間作業を検出
        3. 必須性3条件チェック
        4. task.json自動生成
        5. CopyPilot自動起動

        Args:
            output: タスク出力
            task: 元のタスク
            task_id: タスクID
            auto_launch: CopyPilotを自動起動するか
            source_agent: 依頼元エージェント名

        Returns:
            HumanWorkTask: 人間作業タスク（検出された場合）

        Raises:
            CopyPilotEnforcementError: 手順書直接渡しを検知した場合
        """
        # CopyPilot強制検証（手順書直接渡しをブロック）
        if self.enforce_copypilot and self.enforcer:
            has_violation, violation_type, violation_detail = self.enforcer.detect_violation(output)
            if has_violation:
                # 違反レポート生成
                fake_result = EnforcementResult(
                    is_valid=False,
                    violation_type=violation_type,
                    violation_detail=violation_detail,
                    task_json_path=None,
                    copypilot_launched=False
                )
                report = self.enforcer.create_violation_report(
                    fake_result, source_agent, task
                )
                self._log(f"[BLOCK] 手順書直接渡し検知 - {violation_type}")
                raise CopyPilotEnforcementError(
                    violation_type=violation_type,
                    violation_detail=violation_detail,
                    report=report
                )

        human_task = self.detect_human_work(output, task)

        if not human_task:
            return None

        if not human_task.approved:
            self._log(f"人間作業は必須性3条件を満たしていません: {human_task.necessity_check}")
            # 必須性を満たさない場合は警告のみで続行しない
            return human_task

        # CopyPilot強制検証を通してtask.json生成 + CopyPilot起動
        if self.enforce_copypilot and self.enforcer:
            result = self.enforcer.validate_and_enforce(
                content=output,
                task_title=human_task.title,
                steps=human_task.steps,
                task_id=task_id,
                auto_launch=auto_launch
            )

            if not result.is_valid:
                report = self.enforcer.create_violation_report(
                    result, source_agent, task
                )
                raise CopyPilotEnforcementError(
                    violation_type=result.violation_type,
                    violation_detail=result.violation_detail,
                    report=report
                )

            self._log(f"CopyPilot強制検証通過 - task.json: {result.task_json_path}")
            return human_task

        # 強制モードOFFの場合は従来の処理
        # タスクJSON作成（記録用）
        self.create_task_json(human_task, task_id)

        # コピペディレクトリを検出
        copypaste_dir = self._find_copypaste_dir(output, task)

        # 見つからなければ一時ディレクトリを作成
        if not copypaste_dir:
            copypaste_dir = self._create_temp_copypaste_dir(human_task, task_id)

        # CopyPilot起動
        if auto_launch and copypaste_dir:
            self.launch_copypilot(copypaste_dir, task_id)

        return human_task

    def handle_safe(
        self,
        output: str,
        task: str,
        task_id: str,
        auto_launch: bool = True,
        source_agent: str = "unknown"
    ) -> tuple[Optional[HumanWorkTask], Optional[CopyPilotEnforcementError]]:
        """
        人間作業を処理（例外を投げない版）

        Args:
            output: タスク出力
            task: 元のタスク
            task_id: タスクID
            auto_launch: CopyPilotを自動起動するか
            source_agent: 依頼元エージェント名

        Returns:
            tuple[Optional[HumanWorkTask], Optional[CopyPilotEnforcementError]]:
                (人間作業タスク, エラー)
        """
        try:
            result = self.handle(output, task, task_id, auto_launch, source_agent)
            return result, None
        except CopyPilotEnforcementError as e:
            return None, e
