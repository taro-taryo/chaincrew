"""
ChainCrew v3.3 - current.md/completed.md自動更新

Phase 4: status_hook連携追加
"""

import re
import sys
from datetime import datetime
from pathlib import Path

from .constants import STATUS_PATH
from .models import TaskConfig

# status_hookをインポート（scriptsディレクトリに存在）
# src/chaincrew/utils/ から scripts/ へのパス: ../../../../scripts
_scripts_path = str(Path(__file__).resolve().parent.parent.parent.parent / "scripts")
if _scripts_path not in sys.path:
    sys.path.insert(0, _scripts_path)
from status_hook import StatusHook


class StatusUpdater:
    """current.md/completed.md自動更新"""

    def __init__(self, base_path: Path = None):
        self.status_path = base_path / "status" if base_path else STATUS_PATH
        self.current_md = self.status_path / "current.md"
        self.completed_md = self.status_path / "completed.md"
        self.status_path.mkdir(parents=True, exist_ok=True)

    def start_task(self, config: TaskConfig) -> None:
        """
        タスク開始時にcurrent.mdを更新

        追記内容:
        - タスクID
        - タスク内容
        - フロー名
        - 開始時刻
        """
        entry = f"""
## 🟡 実行中: {config.task[:50]}...

- **タスクID:** {config.task_id}
- **フロー:** {config.flow_name}
- **開始:** {datetime.now().strftime("%Y-%m-%d %H:%M")}
- **担当:** ChainCrew自動実行

"""
        # current.mdの既存内容を取得
        current_content = ""
        if self.current_md.exists():
            current_content = self.current_md.read_text()

        # 既存の「現在進行中のタスク」ヘッダーを探す
        if "# 現在進行中のタスク" in current_content:
            # ヘッダーの後に追記
            header_end = current_content.find("\n", current_content.find("# 現在進行中のタスク"))
            if header_end != -1:
                # 最初の---の後に挿入
                separator_pos = current_content.find("---", header_end)
                if separator_pos != -1:
                    separator_end = current_content.find("\n", separator_pos)
                    if separator_end != -1:
                        new_content = (
                            current_content[:separator_end + 1] +
                            entry +
                            current_content[separator_end + 1:]
                        )
                        self.current_md.write_text(new_content)
                        return

        # ヘッダーがない場合は先頭に追記
        self.current_md.write_text(entry + current_content)

    def complete_task(self, config: TaskConfig, output: str) -> None:
        """
        タスク完了時にcompleted.mdに記録、current.mdから削除
        """
        # completed.mdに追記
        entry = f"""
### {config.task[:50]}...

- **タスクID:** {config.task_id}
- **フロー:** {config.flow_name}
- **完了:** {datetime.now().strftime("%Y-%m-%d %H:%M")}
- **成果物:** 中間ファイル参照 `/outputs/tasks/{config.task_id}/`

"""
        completed_content = ""
        if self.completed_md.exists():
            completed_content = self.completed_md.read_text()

        # 今日の日付セクション
        today = datetime.now().strftime("%Y-%m-%d")
        if f"## {today}" not in completed_content:
            # 今日のセクションがなければ先頭に作成
            new_content = f"## {today}\n{entry}" + completed_content
        else:
            # 今日のセクションの下に追記
            section_start = completed_content.find(f"## {today}")
            section_end = completed_content.find("\n## ", section_start + 1)
            if section_end == -1:
                section_end = len(completed_content)

            # セクションヘッダーの直後に挿入
            header_end = completed_content.find("\n", section_start)
            new_content = (
                completed_content[:header_end + 1] +
                entry +
                completed_content[header_end + 1:]
            )

        self.completed_md.write_text(new_content)

        # current.mdから該当エントリを削除
        self._remove_from_current(config.task_id)

        # Phase 4: status_hookでステータス同期
        # エラー時もタスク完了処理をブロックしない
        try:
            hook = StatusHook()
            hook.sync_status(
                task_id=config.task_id,
                task_name=config.task[:50],
                result="success"
            )
        except Exception as e:
            # sync_statusのエラーはログ出力のみ、処理は継続
            print(f"[WARN] status_hook sync_status failed: {e}")

    def fail_task(self, config: TaskConfig, reason: str) -> None:
        """
        タスク失敗時の処理
        """
        if not self.current_md.exists():
            return

        current_content = self.current_md.read_text()

        # 該当エントリを失敗マークに更新
        new_content = current_content.replace(
            f"🟡 実行中: {config.task[:50]}",
            f"🔴 失敗: {config.task[:50]} (理由: {reason})"
        )
        self.current_md.write_text(new_content)

    def _remove_from_current(self, task_id: str) -> None:
        """current.mdから指定タスクを削除"""
        if not self.current_md.exists():
            return

        content = self.current_md.read_text()

        # task_idを含むセクションを検出して削除
        # パターン: "## 🟡 実行中:" から次の "## " または "---" まで
        pattern = rf"## 🟡 実行中:.*?{task_id}.*?(?=## |---|\Z)"
        content = re.sub(pattern, "", content, flags=re.DOTALL)

        # 連続する空行を1つにまとめる
        content = re.sub(r'\n{3,}', '\n\n', content)

        self.current_md.write_text(content)
