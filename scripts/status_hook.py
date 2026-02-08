"""
status_hook.py - current.md/queue.md 整合性管理フック

Phase 1 実装内容:
- StatusHookクラス
- validate() - current.md/queue.md整合性チェック
- alert() - 不整合検知時の警告出力
- _find_stale_tasks() - 24時間以上前のタスク検出
- _find_duplicates() - 重複タスク検出
- _find_completed_chaincrew_tasks() - 完了済みChainCrewタスク検出
- ValidationResult dataclass

Phase 3 実装内容:
- auto_fix() - 自動修正実行
- _mark_as_stale() - 古いタスクを❌マークに変更
- _move_to_completed() - 完了タスクをcompleted.mdに移動
- _remove_duplicate() - 重複タスクを削除

Version: 1.1.0
Created: 2026-01-15
Updated: 2026-01-15
"""

import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
import sys

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

# パス定義
BASE_PATH = get_project_root()
STATUS_PATH = BASE_PATH / "status"
OUTPUTS_PATH = BASE_PATH / "outputs" / "tasks"

# 定数
STALE_THRESHOLD_HOURS = 24


@dataclass
class StaleTask:
    """古いタスク情報"""
    task_id: str
    title: str
    started_at: datetime
    hours_elapsed: float


@dataclass
class DuplicateTask:
    """重複タスク情報"""
    task_id: str
    title: str
    found_in: list[str] = field(default_factory=list)  # current.md, queue.md


@dataclass
class CompletedChainCrewTask:
    """完了済みChainCrewタスク情報"""
    task_id: str
    title: str
    output_path: Path


@dataclass
class ValidationResult:
    """検証結果"""
    valid: bool
    issues: list[str] = field(default_factory=list)
    stale_tasks: list[StaleTask] = field(default_factory=list)
    duplicate_tasks: list[DuplicateTask] = field(default_factory=list)
    completed_tasks: list[CompletedChainCrewTask] = field(default_factory=list)
    auto_fixable: bool = True


class StatusHook:
    """current.md/queue.md 整合性管理フック"""

    def __init__(self, base_path: Optional[Path] = None):
        self.base_path = base_path or BASE_PATH
        self.status_path = self.base_path / "status"
        self.current_md = self.status_path / "current.md"
        self.queue_md = self.status_path / "queue.md"
        self.completed_md = self.status_path / "completed.md"
        self.outputs_path = self.base_path / "outputs" / "tasks"

    def validate(self) -> ValidationResult:
        """
        整合性チェック

        チェック項目:
        1. current.mdに24時間以上前の「実行中」タスクがある
        2. queue.mdとcurrent.mdに同一タスクが存在
        3. current.mdのChainCrewタスクIDが完了済み（outputs/tasks/に存在）
        """
        issues = []
        result = ValidationResult(valid=True)

        # ファイル存在チェック
        if not self.current_md.exists():
            return ValidationResult(
                valid=True,
                issues=["current.md が存在しない（正常）"],
                auto_fixable=False
            )

        # 1. 古いタスク検出
        stale_tasks = self._find_stale_tasks()
        if stale_tasks:
            issues.append(f"古いタスク（{STALE_THRESHOLD_HOURS}時間以上前）: {len(stale_tasks)}件")
            result.stale_tasks = stale_tasks

        # 2. 重複チェック
        duplicate_tasks = self._find_duplicates()
        if duplicate_tasks:
            issues.append(f"重複タスク: {len(duplicate_tasks)}件")
            result.duplicate_tasks = duplicate_tasks

        # 3. ChainCrew完了タスク
        completed_tasks = self._find_completed_chaincrew_tasks()
        if completed_tasks:
            issues.append(f"未移動の完了タスク: {len(completed_tasks)}件")
            result.completed_tasks = completed_tasks

        result.valid = len(issues) == 0
        result.issues = issues
        return result

    def alert(self, result: ValidationResult) -> None:
        """
        不整合検知時の警告出力（print）

        設計書のフォーマットに従って出力
        """
        if result.valid:
            print("✅ ステータスファイル整合性チェック: OK")
            return

        print("=" * 60)
        print("⚠️  ステータスファイル整合性チェック")
        print("=" * 60)
        print()
        print("【検出された問題】")

        issue_num = 1

        # 古いタスク
        if result.stale_tasks:
            print(f"{issue_num}. 古いタスク（{STALE_THRESHOLD_HOURS}時間以上前）: {len(result.stale_tasks)}件")
            for task in result.stale_tasks[:5]:  # 最大5件表示
                started_str = task.started_at.strftime("%Y-%m-%d %H:%M")
                print(f"   - 🟡 実行中: {task.title[:40]}... ({started_str}, {task.hours_elapsed:.1f}h経過)")
            if len(result.stale_tasks) > 5:
                print(f"   ... 他 {len(result.stale_tasks) - 5}件")
            print()
            issue_num += 1

        # 重複タスク
        if result.duplicate_tasks:
            print(f"{issue_num}. 重複タスク: {len(result.duplicate_tasks)}件")
            for task in result.duplicate_tasks[:5]:
                locations = ", ".join(task.found_in)
                print(f"   - タスクID: {task.task_id} ({locations})")
            if len(result.duplicate_tasks) > 5:
                print(f"   ... 他 {len(result.duplicate_tasks) - 5}件")
            print()
            issue_num += 1

        # 完了済みタスク
        if result.completed_tasks:
            print(f"{issue_num}. 完了済みだがcurrent.mdに残存: {len(result.completed_tasks)}件")
            for task in result.completed_tasks[:5]:
                print(f"   - タスクID: {task.task_id} (出力: {task.output_path.name})")
            if len(result.completed_tasks) > 5:
                print(f"   ... 他 {len(result.completed_tasks) - 5}件")
            print()

        # 自動修正可否
        if result.auto_fixable:
            print("【自動修正】")
            if result.stale_tasks:
                print(f"- {len(result.stale_tasks)}件を「失敗/古い」マークに変更予定")
            if result.completed_tasks:
                print(f"- {len(result.completed_tasks)}件をcompleted.mdに移動予定")
            if result.duplicate_tasks:
                print(f"- {len(result.duplicate_tasks)}件の重複を解消予定")
        else:
            print("【手動修正が必要】")
            print("自動修正不可の問題が含まれています。")

        print()
        print("=" * 60)

    def _find_stale_tasks(self) -> list[StaleTask]:
        """
        24時間以上前のタスク検出

        current.md から「🟡 実行中」タスクを抽出し、
        開始時刻が24時間以上前のものを返す
        """
        stale_tasks = []

        if not self.current_md.exists():
            return stale_tasks

        content = self.current_md.read_text()
        now = datetime.now()
        threshold = now - timedelta(hours=STALE_THRESHOLD_HOURS)

        # 実行中タスクのセクションを抽出
        # パターン: ## 🟡 実行中: XXXXX
        #          ...
        #          **タスクID:** XXXXXXXX
        #          **開始:** YYYY-MM-DD HH:MM
        pattern = r'## 🟡 実行中:\s*(.+?)\n.*?\*\*タスクID:\*\*\s*(\w+).*?\*\*開始:\*\*\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})'

        matches = re.findall(pattern, content, re.DOTALL)

        for title, task_id, started_str in matches:
            try:
                started_at = datetime.strptime(started_str.strip(), "%Y-%m-%d %H:%M")
                if started_at < threshold:
                    hours_elapsed = (now - started_at).total_seconds() / 3600
                    stale_tasks.append(StaleTask(
                        task_id=task_id.strip(),
                        title=title.strip()[:50],
                        started_at=started_at,
                        hours_elapsed=hours_elapsed
                    ))
            except ValueError:
                # 日時パースエラーは無視
                continue

        return stale_tasks

    def _find_duplicates(self) -> list[DuplicateTask]:
        """
        重複タスク検出

        current.md と queue.md の両方に同一タスクIDが存在するケースを検出
        """
        duplicates = []

        current_task_ids = self._extract_task_ids_from_file(self.current_md)
        queue_task_ids = self._extract_task_ids_from_file(self.queue_md)

        # 両方に存在するIDを検出
        common_ids = current_task_ids.keys() & queue_task_ids.keys()

        for task_id in common_ids:
            found_in = []
            if task_id in current_task_ids:
                found_in.append("current.md")
            if task_id in queue_task_ids:
                found_in.append("queue.md")

            title = current_task_ids.get(task_id, queue_task_ids.get(task_id, "不明"))
            duplicates.append(DuplicateTask(
                task_id=task_id,
                title=title[:50],
                found_in=found_in
            ))

        return duplicates

    def _extract_task_ids_from_file(self, file_path: Path) -> dict[str, str]:
        """
        ファイルからタスクIDとタイトルを抽出

        Returns:
            dict[task_id, title]
        """
        task_ids = {}

        if not file_path.exists():
            return task_ids

        content = file_path.read_text()

        # パターン1: **タスクID:** XXXXXXXX
        pattern1 = r'\*\*タスクID:\*\*\s*(\w+)'
        matches1 = re.findall(pattern1, content)

        # パターン2: ## から始まるタイトルとタスクIDの組み合わせ
        pattern2 = r'##\s*[🟡🔴✅❌]\s*(?:実行中|失敗|完了|次のタスク):\s*(.+?)\n.*?\*\*タスクID:\*\*\s*(\w+)'
        matches2 = re.findall(pattern2, content, re.DOTALL)

        # タイトル付きで追加
        for title, task_id in matches2:
            task_ids[task_id.strip()] = title.strip()

        # タイトルなしで追加（上書きしない）
        for task_id in matches1:
            if task_id.strip() not in task_ids:
                task_ids[task_id.strip()] = "タイトル不明"

        return task_ids

    def _find_completed_chaincrew_tasks(self) -> list[CompletedChainCrewTask]:
        """
        完了済みChainCrewタスク検出

        current.md に「🟡 実行中」として残っているが、
        outputs/tasks/{task_id}/ に出力が存在するタスクを検出
        """
        completed = []

        if not self.current_md.exists():
            return completed

        if not self.outputs_path.exists():
            return completed

        content = self.current_md.read_text()

        # 実行中タスクのIDを抽出
        pattern = r'## 🟡 実行中:\s*(.+?)\n.*?\*\*タスクID:\*\*\s*(\w+)'
        matches = re.findall(pattern, content, re.DOTALL)

        # outputs/tasks/ のディレクトリ一覧
        existing_outputs = {d.name for d in self.outputs_path.iterdir() if d.is_dir()}

        for title, task_id in matches:
            task_id = task_id.strip()
            if task_id in existing_outputs:
                output_path = self.outputs_path / task_id
                # 成功マーカーが存在するか確認
                success_marker = output_path / ".success"
                if success_marker.exists():
                    completed.append(CompletedChainCrewTask(
                        task_id=task_id,
                        title=title.strip()[:50],
                        output_path=output_path
                    ))

        return completed

    # ========================================
    # Phase 3: 自動修正メソッド
    # ========================================

    def auto_fix(self, result: ValidationResult) -> None:
        """
        自動修正実行

        - 古いタスクを「❌ 古い/タイムアウト」マークに変更
        - 完了済みタスクをcurrent.mdから削除しcompleted.mdに追記
        - 重複タスクをcurrent.mdから削除
        """
        if not result.auto_fixable:
            print("❌ 自動修正不可能な問題が含まれています")
            return

        if result.valid:
            print("✅ 修正対象なし")
            return

        # バックアップ作成
        if self.current_md.exists():
            backup_path = self.current_md.with_suffix(".md.bak")
            shutil.copy2(self.current_md, backup_path)
            print(f"📁 バックアップ作成: {backup_path.name}")

        fixed_count = 0

        # 1. 古いタスクを❌マークに変更
        for task in result.stale_tasks:
            self._mark_as_stale(task)
            fixed_count += 1
            print(f"  ❌ マーク変更: {task.task_id} ({task.title[:30]}...)")

        # 2. 完了済みタスクをcompleted.mdに移動
        for task in result.completed_tasks:
            self._move_to_completed(task)
            fixed_count += 1
            print(f"  📤 completed.mdに移動: {task.task_id}")

        # 3. 重複タスクを削除
        for task in result.duplicate_tasks:
            self._remove_duplicate(task)
            fixed_count += 1
            print(f"  🗑️ 重複削除: {task.task_id}")

        print(f"\n✅ 自動修正完了: {fixed_count}件")

    def _mark_as_stale(self, task: StaleTask) -> None:
        """
        古いタスクを「🟡 実行中」→「❌ 古い/タイムアウト」に変更
        """
        if not self.current_md.exists():
            return

        content = self.current_md.read_text()

        # 該当タスクのセクションを検出して置換
        # パターン: ## 🟡 実行中: タイトル
        pattern = rf'(## )🟡 実行中:(\s*{re.escape(task.title[:30])})'
        replacement = r'\1❌ 古い/タイムアウト:\2'

        new_content = re.sub(pattern, replacement, content)

        # タスクIDベースでも置換（タイトルマッチしない場合のフォールバック）
        if new_content == content:
            # タスクIDを含むセクション全体を対象
            pattern2 = rf'(## 🟡 実行中:[^\n]+\n(?:[^\n]*\n)*?\*\*タスクID:\*\*\s*{task.task_id})'
            if re.search(pattern2, content):
                # セクション見出しのみ置換
                content_lines = content.split('\n')
                new_lines = []
                in_target_section = False

                for line in content_lines:
                    if f'**タスクID:** {task.task_id}' in line:
                        in_target_section = True

                    if in_target_section and line.startswith('## 🟡 実行中:'):
                        # 前の行に戻って見出しを修正（実際には見出しは前に出現するため再処理）
                        pass

                    new_lines.append(line)

                # 別アプローチ：セクション単位で処理
                sections = re.split(r'(## [^\n]+)', content)
                new_sections = []
                i = 0
                while i < len(sections):
                    section = sections[i]
                    if i + 1 < len(sections) and f'**タスクID:** {task.task_id}' in sections[i + 1]:
                        # この見出しを変更
                        if section.startswith('## 🟡 実行中:'):
                            section = section.replace('## 🟡 実行中:', '## ❌ 古い/タイムアウト:')
                    new_sections.append(section)
                    i += 1

                new_content = ''.join(new_sections)

        self.current_md.write_text(new_content)

    def _move_to_completed(self, task: CompletedChainCrewTask) -> None:
        """
        完了済みタスクをcurrent.mdから削除しcompleted.mdに追記
        """
        if not self.current_md.exists():
            return

        content = self.current_md.read_text()

        # 該当タスクのセクション全体を抽出
        # ## 🟡 実行中: タイトル から次の ## または EOF まで
        pattern = rf'## 🟡 実行中:\s*{re.escape(task.title[:30])}[^\n]*\n(?:(?!## ).+\n)*'
        match = re.search(pattern, content)

        if not match:
            # タスクIDベースで検索
            pattern2 = rf'## 🟡 実行中:[^\n]+\n(?:(?!## ).+\n)*?\*\*タスクID:\*\*\s*{task.task_id}[^\n]*\n(?:(?!## ).+\n)*'
            match = re.search(pattern2, content)

        if match:
            # current.mdから削除
            new_content = content[:match.start()] + content[match.end():]
            # 空行の重複を整理
            new_content = re.sub(r'\n{3,}', '\n\n', new_content)
            self.current_md.write_text(new_content)

        # completed.mdに追記
        self._append_to_completed(task)

    def _append_to_completed(self, task: CompletedChainCrewTask) -> None:
        """
        completed.mdに完了タスクを追記
        """
        today = datetime.now().strftime("%Y-%m-%d")
        now_time = datetime.now().strftime("%H:%M")

        # 追記する内容
        entry = f"""### {task.title}
- タスクID: {task.task_id}
- 完了時刻: {now_time}
- 出力: /outputs/tasks/{task.task_id}/
"""

        if not self.completed_md.exists():
            # 新規作成
            content = f"""# 完了タスク一覧

## {today}
{entry}
"""
            self.completed_md.write_text(content)
            return

        content = self.completed_md.read_text()

        # 今日の日付セクションが存在するか確認
        date_pattern = rf'## {today}'
        if re.search(date_pattern, content):
            # 既存の日付セクションに追記
            # ## YYYY-MM-DD の直後に追記
            new_content = re.sub(
                rf'(## {today}\n)',
                rf'\1{entry}\n',
                content
            )
            self.completed_md.write_text(new_content)
        else:
            # 新しい日付セクションを先頭に追加
            # # 完了タスク一覧 の直後に追加
            header_pattern = r'(# 完了タスク一覧\n+)'
            if re.search(header_pattern, content):
                new_content = re.sub(
                    header_pattern,
                    rf'\1## {today}\n{entry}\n',
                    content
                )
            else:
                # ヘッダーがない場合は先頭に追加
                new_content = f"# 完了タスク一覧\n\n## {today}\n{entry}\n{content}"

            self.completed_md.write_text(new_content)

    def _remove_duplicate(self, task: DuplicateTask) -> None:
        """
        重複タスクをcurrent.mdから削除（queue.mdの方を残す）
        """
        if not self.current_md.exists():
            return

        content = self.current_md.read_text()

        # current.mdから該当タスクのセクションを削除
        # タスクIDを含むセクション全体を削除
        # ## ステータス: タイトル から次の ## まで

        # まずタスクIDを含むセクションを特定
        sections = re.split(r'(## [^\n]+\n)', content)
        new_sections = []
        i = 0

        while i < len(sections):
            section = sections[i]

            # セクション見出しの場合
            if section.startswith('## '):
                # 次のセクション本文を確認
                if i + 1 < len(sections):
                    body = sections[i + 1]
                    if f'**タスクID:** {task.task_id}' in body:
                        # このセクション（見出し＋本文）をスキップ
                        i += 2
                        continue

                new_sections.append(section)
                i += 1
            else:
                new_sections.append(section)
                i += 1

        new_content = ''.join(new_sections)
        # 空行の重複を整理
        new_content = re.sub(r'\n{3,}', '\n\n', new_content)

        self.current_md.write_text(new_content)


    # ========================================
    # Phase 4: ChainCrew連携メソッド
    # ========================================

    def sync_status(self, task_id: str, task_name: str, result: str) -> None:
        """
        ChainCrewタスク完了時のステータス同期

        Args:
            task_id: タスクID
            task_name: タスク名
            result: 実行結果（success/failure等）

        処理内容:
        1. current.mdから該当タスクを削除
        2. completed.mdに追記
        3. queue.mdの関連タスクにチェックマーク
        """
        today = datetime.now().strftime("%Y-%m-%d")
        now_time = datetime.now().strftime("%H:%M")

        # 1. current.mdから削除
        self._remove_task_from_current(task_id)

        # 2. completed.mdに追記
        self._append_task_to_completed(task_id, task_name, now_time, result)

        # 3. queue.mdの関連タスクにチェックマーク
        self._mark_queue_task_completed(task_id, task_name)

    def _remove_task_from_current(self, task_id: str) -> None:
        """current.mdから指定タスクを削除"""
        if not self.current_md.exists():
            return

        content = self.current_md.read_text()

        # タスクIDを含むセクション全体を削除
        # ## 🟡 実行中: から次の ## または EOF まで
        pattern = rf'## 🟡 実行中:[^\n]+\n(?:(?!##).+\n)*?\*\*タスクID:\*\*\s*{task_id}[^\n]*\n(?:(?!##).+\n)*'
        new_content = re.sub(pattern, '', content)

        # 空行の重複を整理
        new_content = re.sub(r'\n{3,}', '\n\n', new_content)

        self.current_md.write_text(new_content)

    def _append_task_to_completed(self, task_id: str, task_name: str, completed_time: str, result: str) -> None:
        """completed.mdに完了タスクを追記"""
        today = datetime.now().strftime("%Y-%m-%d")

        # 結果に応じたマーク
        status_mark = "✅" if result == "success" else "⚠️"

        entry = f"""
### {status_mark} {task_name[:50]}

- **タスクID:** {task_id}
- **完了:** {today} {completed_time}
- **結果:** {result}
- **成果物:** /outputs/tasks/{task_id}/

"""

        if not self.completed_md.exists():
            content = f"""# 完了タスク一覧

## {today}
{entry}"""
            self.completed_md.write_text(content)
            return

        content = self.completed_md.read_text()

        # 今日の日付セクションが存在するか確認
        if f"## {today}" in content:
            # 既存の日付セクションに追記
            section_start = content.find(f"## {today}")
            header_end = content.find("\n", section_start)
            if header_end != -1:
                new_content = (
                    content[:header_end + 1] +
                    entry +
                    content[header_end + 1:]
                )
                self.completed_md.write_text(new_content)
        else:
            # 新しい日付セクションを先頭に追加
            if "# 完了タスク一覧" in content:
                header_end = content.find("\n", content.find("# 完了タスク一覧"))
                new_content = (
                    content[:header_end + 1] +
                    f"\n## {today}\n{entry}" +
                    content[header_end + 1:]
                )
            else:
                new_content = f"# 完了タスク一覧\n\n## {today}\n{entry}\n{content}"
            self.completed_md.write_text(new_content)

    def _mark_queue_task_completed(self, task_id: str, task_name: str) -> None:
        """queue.mdの関連タスクにチェックマークを追加"""
        if not self.queue_md.exists():
            return

        content = self.queue_md.read_text()

        # タスクIDまたはタスク名にマッチする行を検索してチェックマーク追加
        # パターン: - [ ] タスク名 → - [x] タスク名
        lines = content.split('\n')
        new_lines = []
        modified = False

        for line in lines:
            # タスクIDのみでマッチ（厳格なマッチ）
            if task_id in line and '- [ ]' in line:
                new_line = line.replace('- [ ]', '- [x]')
                new_lines.append(new_line)
                modified = True
            else:
                new_lines.append(line)

        if modified:
            self.queue_md.write_text('\n'.join(new_lines))


def main():
    """
    CLIエントリーポイント

    使用方法:
        python3 status_hook.py validate
        python3 status_hook.py fix
    """
    import sys

    hook = StatusHook()

    if len(sys.argv) < 2:
        print("使用方法:")
        print("  python3 status_hook.py validate  - 整合性チェック")
        print("  python3 status_hook.py fix       - 自動修正実行")
        sys.exit(1)

    command = sys.argv[1]

    if command == "validate":
        result = hook.validate()
        hook.alert(result)

        if not result.valid:
            sys.exit(1)
        sys.exit(0)

    elif command == "fix":
        # まず検証してから自動修正
        result = hook.validate()
        hook.alert(result)

        if result.valid:
            print("\n✅ 修正対象なし")
            sys.exit(0)

        print("\n" + "=" * 60)
        print("🔧 自動修正を実行します")
        print("=" * 60 + "\n")

        hook.auto_fix(result)
        sys.exit(0)

    else:
        print(f"不明なコマンド: {command}")
        print("使用方法:")
        print("  python3 status_hook.py validate  - 整合性チェック")
        print("  python3 status_hook.py fix       - 自動修正実行")
        sys.exit(1)


if __name__ == "__main__":
    main()
