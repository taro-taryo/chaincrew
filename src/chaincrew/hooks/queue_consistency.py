#!/usr/bin/env python3
"""
キュー管理整合性チェックモジュール

セッション開始時にキュー管理システム（status/queue/p*.md）の整合性をチェックし、
不整合を自動修復する機構。

設計書: /docs/designs/BUG-014-queue-management-design.md
タスクID: BUG-014

役割分担:
- session_end.py: 完了タスクの closed/ 移動（正常終了時）
- 本モジュール: 残留不整合の検出・修復（セッション開始時）
"""

import json
import re
import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
QUEUE_DIR = BASE_PATH / "status" / "queue"
CLOSED_DIR = QUEUE_DIR / "closed"
STACK_FILE = BASE_PATH / "data" / "tasks" / "task_stack.json"
BACKUP_DIR = QUEUE_DIR / ".backup"
LOG_DIR = BASE_PATH / "logs" / "hooks" / "queue_consistency"

# 定数
TIMEOUT_SECONDS = 30
BACKUP_RETENTION_DAYS = 7
COMPLETED_MARK = "✅ DONE"
ABANDONED_MARK = "❌ ABANDONED"


@dataclass
class InconsistencyRecord:
    """不整合情報を格納するデータクラス"""

    pattern: str
    # 不整合パターン識別子: "P1" | "P2" | "P3" | "P4"

    task_id: str
    # タスクID（例: "TASK-20260205_140558", "BUG-003"）

    source_file: str
    # 検出元ファイル（例: "p1.md", "task_stack.json"）

    description: str
    # 不整合の説明

    auto_repairable: bool
    # 自動修復可能かどうか（P1, P2: True / P3, P4: False）

    section_content: Optional[str] = None
    # セクション全体の内容（修復用）

    detected_at: str = field(default_factory=lambda: datetime.now().isoformat())
    # 検出日時


@dataclass
class ConsistencyCheckResult:
    """整合性チェックの結果を格納するデータクラス"""

    checked_at: str = field(default_factory=lambda: datetime.now().isoformat())
    total_inconsistencies: int = 0
    repaired_count: int = 0
    warning_count: int = 0
    records: List[InconsistencyRecord] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    duration_ms: int = 0


@dataclass
class QueueSection:
    """キューファイルのセクション情報"""

    task_id: str
    header_line: str
    content: List[str]
    status: str  # "pending" | "completed" | "abandoned" | "monitoring"
    source_file: str


def log_to_file(message: str, level: str = "INFO") -> None:
    """ログをファイルに記録"""
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_file = LOG_DIR / f"{datetime.now().strftime('%Y%m%d')}.log"
        timestamp = datetime.now().isoformat()
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] [{level}] {message}\n")
    except Exception:
        pass  # ログ記録失敗は無視


def load_queue_files() -> Dict[str, str]:
    """
    p0.md, p1.md, p2.md を読み込む

    Returns:
        {ファイル名: 内容} の辞書
    """
    queue_files = {}

    for filename in ["p0.md", "p1.md", "p2.md"]:
        file_path = QUEUE_DIR / filename
        if file_path.exists():
            try:
                queue_files[filename] = file_path.read_text(encoding="utf-8")
            except Exception as e:
                log_to_file(f"Failed to read {filename}: {e}", "ERROR")

    return queue_files


def load_task_stack() -> Dict[str, Any]:
    """
    task_stack.json を読み込む

    Returns:
        task_stack.json の内容（辞書）
    """
    if not STACK_FILE.exists():
        return {"stack": []}

    try:
        content = STACK_FILE.read_text(encoding="utf-8")
        return json.loads(content)
    except json.JSONDecodeError as e:
        log_to_file(f"Failed to parse task_stack.json: {e}", "ERROR")
        raise
    except Exception as e:
        log_to_file(f"Failed to read task_stack.json: {e}", "ERROR")
        raise


def extract_task_id_from_header(header_line: str) -> Optional[str]:
    """
    セクションヘッダーからタスクIDを抽出

    Args:
        header_line: "### BUG-003: テスト修正 ✅ DONE (2026-02-05)"

    Returns:
        タスクID（例: "BUG-003", "TASK-20260205_140558"）
    """
    patterns = [
        r'(TASK-\d{8}_\d{6})',
        r'(BUG-\d{3})',
        r'(IMPROVE-\d{3})',
        r'(CRITICAL-\d{3})',
        r'(UX-\d{3})',
        r'(DEBT-\d{3})',
        r'(DESIGN-\d{3})',
        r'(TEST-\d{3})',
        r'(QA-\d{3})',
        r'(TASK-QA-\d{3})',
    ]

    for pattern in patterns:
        match = re.search(pattern, header_line)
        if match:
            return match.group(1)

    return None


def parse_queue_file(filename: str, content: str) -> List[QueueSection]:
    """
    キューファイルをパースしてセクションリストを返す

    Args:
        filename: ファイル名（例: "p1.md"）
        content: ファイル内容

    Returns:
        QueueSectionのリスト
    """
    sections = []
    lines = content.split("\n")
    current_section: Optional[QueueSection] = None

    for line in lines:
        if line.startswith("### "):
            # 前のセクションを保存
            if current_section:
                sections.append(current_section)

            # 新しいセクション開始
            task_id = extract_task_id_from_header(line)
            if task_id:
                # ステータス判定
                if COMPLETED_MARK in line:
                    status = "completed"
                elif ABANDONED_MARK in line:
                    status = "abandoned"
                elif "🟡" in line:
                    status = "monitoring"
                else:
                    status = "pending"

                current_section = QueueSection(
                    task_id=task_id,
                    header_line=line,
                    content=[line],
                    status=status,
                    source_file=filename,
                )
            else:
                # タスクIDが抽出できない場合はスキップ
                current_section = None
        elif current_section:
            current_section.content.append(line)

    # 最後のセクションを保存
    if current_section:
        sections.append(current_section)

    return sections


def detect_completed_residual(queue_files: Dict[str, str]) -> List[InconsistencyRecord]:
    """
    P1: 完了マーク残留を検出する

    Args:
        queue_files: {ファイル名: 内容} の辞書

    Returns:
        検出された不整合レコードのリスト
    """
    records = []

    for filename, content in queue_files.items():
        sections = parse_queue_file(filename, content)

        for section in sections:
            if section.status == "completed":
                # 完了マーク付きセクションを検出
                # 完了日を抽出
                date_match = re.search(r'\((\d{4}-\d{2}-\d{2})\)', section.header_line)
                completion_date = date_match.group(1) if date_match else "不明"

                records.append(InconsistencyRecord(
                    pattern="P1",
                    task_id=section.task_id,
                    source_file=filename,
                    description=f"完了マーク残留: {completion_date}",
                    auto_repairable=True,
                    section_content="\n".join(section.content),
                ))

    return records


def detect_stack_queue_mismatch(
    queue_files: Dict[str, str],
    task_stack: Dict[str, Any]
) -> List[InconsistencyRecord]:
    """
    P2: task_stack.json と p*.md の不整合を検出する

    task_stack で status="completed" だが、p*.md に完了マークがない場合を検出

    Args:
        queue_files: キューファイルの内容
        task_stack: task_stack.json の内容

    Returns:
        検出された不整合レコードのリスト
    """
    records = []
    stack = task_stack.get("stack", [])

    # キューファイル内の全セクションを収集
    all_sections: Dict[str, QueueSection] = {}
    for filename, content in queue_files.items():
        sections = parse_queue_file(filename, content)
        for section in sections:
            all_sections[section.task_id] = section

    # task_stack の completed タスクをチェック
    for entry in stack:
        if entry.get("status") != "completed":
            continue

        # タスクIDを取得（task_id または context_snapshot.id）
        task_id = entry.get("task_id")
        ctx = entry.get("context_snapshot", {}) or {}
        context_id = ctx.get("id")

        # キューファイル内のセクションを検索
        matched_section = None

        # task_id でマッチ
        if task_id and task_id in all_sections:
            matched_section = all_sections[task_id]
        # context_id でマッチ
        elif context_id and context_id in all_sections:
            matched_section = all_sections[context_id]
        else:
            # 部分マッチを試行
            for section_id, section in all_sections.items():
                if task_id and task_id in section_id:
                    matched_section = section
                    break
                if context_id and context_id in section_id:
                    matched_section = section
                    break

        if matched_section and matched_section.status != "completed":
            # p*.md に完了マークがない
            records.append(InconsistencyRecord(
                pattern="P2",
                task_id=matched_section.task_id,
                source_file=matched_section.source_file,
                description="task_stack不整合: stackでは完了だがキューに完了マークなし",
                auto_repairable=True,
            ))

    return records


def detect_orphan_tasks(
    queue_files: Dict[str, str],
    task_stack: Dict[str, Any]
) -> List[InconsistencyRecord]:
    """
    P3: 孤児タスク（p*.md にあるが task_stack にない）を検出する

    Args:
        queue_files: キューファイルの内容
        task_stack: task_stack.json の内容

    Returns:
        検出された不整合レコードのリスト
    """
    records = []
    stack = task_stack.get("stack", [])

    # task_stack 内の全タスクIDを収集
    stack_task_ids = set()
    for entry in stack:
        task_id = entry.get("task_id")
        if task_id:
            stack_task_ids.add(task_id)
        ctx = entry.get("context_snapshot", {}) or {}
        context_id = ctx.get("id")
        if context_id:
            stack_task_ids.add(context_id)

    # キューファイル内のタスクをチェック
    for filename, content in queue_files.items():
        sections = parse_queue_file(filename, content)

        for section in sections:
            # 完了済みセクションは除外（通常はclosed/に移動されるべき）
            if section.status == "completed":
                continue

            # task_stack に存在するかチェック
            task_id = section.task_id
            found = False

            for stack_id in stack_task_ids:
                if task_id == stack_id or task_id in stack_id or stack_id in task_id:
                    found = True
                    break

            if not found:
                records.append(InconsistencyRecord(
                    pattern="P3",
                    task_id=task_id,
                    source_file=filename,
                    description="孤児タスク: task_stack.jsonに未登録",
                    auto_repairable=False,
                ))

    return records


def detect_ghost_references(
    queue_files: Dict[str, str],
    task_stack: Dict[str, Any]
) -> List[InconsistencyRecord]:
    """
    P4: ゴースト参照（task_stack にあるが p*.md にない）を検出する

    Args:
        queue_files: キューファイルの内容
        task_stack: task_stack.json の内容

    Returns:
        検出された不整合レコードのリスト
    """
    records = []
    stack = task_stack.get("stack", [])

    # キューファイル内の全タスクIDを収集
    queue_task_ids = set()
    for filename, content in queue_files.items():
        sections = parse_queue_file(filename, content)
        for section in sections:
            queue_task_ids.add(section.task_id)

    # task_stack のアクティブタスク（completed 以外）をチェック
    for entry in stack:
        if entry.get("status") == "completed":
            # 完了済みはゴースト対象外（正常に closed/ に移動済みの場合がある）
            continue

        task_id = entry.get("task_id")
        ctx = entry.get("context_snapshot", {}) or {}
        context_id = ctx.get("id")

        # キューファイル内に存在するかチェック
        found = False
        search_ids = [task_id, context_id]

        for search_id in search_ids:
            if not search_id:
                continue
            for queue_id in queue_task_ids:
                if search_id == queue_id or search_id in queue_id or queue_id in search_id:
                    found = True
                    break
            if found:
                break

        if not found:
            display_id = context_id or task_id or "不明"
            records.append(InconsistencyRecord(
                pattern="P4",
                task_id=display_id,
                source_file="task_stack.json",
                description="ゴースト参照: p*.mdから消失",
                auto_repairable=False,
            ))

    return records


def create_backup(file_path: Path) -> Optional[Path]:
    """
    修復前のファイルバックアップを作成

    Args:
        file_path: バックアップ対象ファイル

    Returns:
        バックアップファイルのパス
    """
    try:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = BACKUP_DIR / f"{file_path.name}.{timestamp}.bak"
        shutil.copy2(file_path, backup_path)
        log_to_file(f"Created backup: {backup_path}")
        return backup_path
    except Exception as e:
        log_to_file(f"Failed to create backup: {e}", "ERROR")
        return None


def cleanup_old_backups() -> None:
    """古いバックアップを削除（7日以上前）"""
    if not BACKUP_DIR.exists():
        return

    try:
        cutoff = time.time() - (BACKUP_RETENTION_DAYS * 86400)
        for backup_file in BACKUP_DIR.glob("*.bak"):
            if backup_file.stat().st_mtime < cutoff:
                backup_file.unlink()
                log_to_file(f"Deleted old backup: {backup_file}")
    except Exception as e:
        log_to_file(f"Failed to cleanup backups: {e}", "ERROR")


def repair_completed_residual(
    records: List[InconsistencyRecord]
) -> Tuple[int, List[str]]:
    """
    P1: 完了マーク残留を修復する（closed/ への移動）

    Args:
        records: P1パターンの不整合レコードリスト

    Returns:
        (修復件数, エラーメッセージリスト)
    """
    repaired = 0
    errors = []

    if not records:
        return 0, []

    # ファイルごとにグループ化
    records_by_file: Dict[str, List[InconsistencyRecord]] = {}
    for record in records:
        if record.source_file not in records_by_file:
            records_by_file[record.source_file] = []
        records_by_file[record.source_file].append(record)

    # closed ディレクトリ作成
    CLOSED_DIR.mkdir(parents=True, exist_ok=True)

    # closed ファイルパス（現在月）
    closed_filename = f"{datetime.now().strftime('%Y-%m')}.md"
    closed_file = CLOSED_DIR / closed_filename

    # closed ファイルの内容を読み込み/初期化
    if closed_file.exists():
        closed_content = closed_file.read_text(encoding="utf-8")
    else:
        closed_content = f"""# 完了済みキュー項目

**アーカイブ日時:** {datetime.now().strftime('%Y-%m-%d %H:%M')}
**項目数:** 0

---
"""

    entries_to_add = []

    for filename, file_records in records_by_file.items():
        file_path = QUEUE_DIR / filename

        if not file_path.exists():
            errors.append(f"{filename} が存在しません")
            continue

        try:
            # バックアップ作成
            create_backup(file_path)

            # ファイル内容を読み込み
            content = file_path.read_text(encoding="utf-8")

            for record in file_records:
                if not record.section_content:
                    continue

                # セクションをファイルから削除
                # セクションの開始行から次のセクションまでを削除
                section_lines = record.section_content.split("\n")
                if not section_lines:
                    continue

                # ヘッダー行を検索して削除
                header_line = section_lines[0]
                if header_line in content:
                    # セクション全体を削除
                    lines = content.split("\n")
                    new_lines = []
                    skip = False

                    for line in lines:
                        if line == header_line:
                            skip = True
                            # closed に追加するエントリを準備
                            entries_to_add.append(record.section_content)
                        elif skip and line.startswith("### "):
                            skip = False
                            new_lines.append(line)
                        elif not skip:
                            new_lines.append(line)

                    content = "\n".join(new_lines)
                    repaired += 1

            # ファイルを保存
            file_path.write_text(content, encoding="utf-8")

        except Exception as e:
            errors.append(f"{filename} の修復に失敗: {e}")
            log_to_file(f"Failed to repair {filename}: {e}", "ERROR")

    # closed ファイルに追記
    if entries_to_add:
        for entry in entries_to_add:
            closed_content += f"\n---\n\n{entry}\n"

        # 項目数を更新
        match = re.search(r'\*\*項目数:\*\*\s*(\d+)', closed_content)
        if match:
            current_count = int(match.group(1))
            new_count = current_count + len(entries_to_add)
            closed_content = re.sub(
                r'\*\*項目数:\*\*\s*\d+',
                f'**項目数:** {new_count}',
                closed_content
            )

        try:
            closed_file.write_text(closed_content, encoding="utf-8")
        except Exception as e:
            errors.append(f"closed/{closed_filename} への書き込みに失敗: {e}")

    return repaired, errors


def repair_stack_queue_mismatch(
    records: List[InconsistencyRecord]
) -> Tuple[int, List[str]]:
    """
    P2: task_stack不整合を修復する（p*.md への完了マーク付与）

    Args:
        records: P2パターンの不整合レコードリスト

    Returns:
        (修復件数, エラーメッセージリスト)
    """
    repaired = 0
    errors = []

    if not records:
        return 0, []

    # ファイルごとにグループ化
    records_by_file: Dict[str, List[InconsistencyRecord]] = {}
    for record in records:
        if record.source_file not in records_by_file:
            records_by_file[record.source_file] = []
        records_by_file[record.source_file].append(record)

    today = datetime.now().strftime("%Y-%m-%d")

    for filename, file_records in records_by_file.items():
        file_path = QUEUE_DIR / filename

        if not file_path.exists():
            errors.append(f"{filename} が存在しません")
            continue

        try:
            # バックアップ作成
            create_backup(file_path)

            # ファイル内容を読み込み
            content = file_path.read_text(encoding="utf-8")

            for record in file_records:
                task_id = record.task_id

                # パターン: "### TASK-xxx: ..." または "### BUG-xxx: ..."
                # 既存の完了マークがない行にのみ追加
                pattern = rf'(### {re.escape(task_id)}[^\n]*?)(\n|$)'

                def add_done_mark(match):
                    header = match.group(1)
                    ending = match.group(2)
                    if COMPLETED_MARK in header:
                        return match.group(0)  # 既に完了マークあり
                    return f"{header} {COMPLETED_MARK} ({today}){ending}"

                new_content = re.sub(pattern, add_done_mark, content)

                if new_content != content:
                    content = new_content
                    repaired += 1

            # ファイルを保存
            file_path.write_text(content, encoding="utf-8")

        except Exception as e:
            errors.append(f"{filename} の修復に失敗: {e}")
            log_to_file(f"Failed to repair {filename}: {e}", "ERROR")

    return repaired, errors


def flag_orphan_tasks(records: List[InconsistencyRecord]) -> List[str]:
    """
    P3: 孤児タスクの警告メッセージを生成

    自動修復は行わず、警告メッセージのみ生成する。

    Returns:
        警告メッセージのリスト
    """
    warnings = []

    for record in records:
        warnings.append(
            f"[QUEUE_WARN] P3: 孤児タスク {record.task_id} ({record.source_file})"
        )
        warnings.append(f"  -> task_stack.json に存在しません。手動確認推奨。")

    return warnings


def flag_ghost_references(records: List[InconsistencyRecord]) -> List[str]:
    """
    P4: ゴースト参照の警告メッセージを生成

    自動修復は行わず、警告メッセージのみ生成する。

    Returns:
        警告メッセージのリスト
    """
    warnings = []

    for record in records:
        warnings.append(
            f"[QUEUE_WARN] P4: ゴースト参照 {record.task_id}"
        )
        warnings.append(f"  -> p*.md から消失しています。手動確認推奨。")

    return warnings


def check_queue_consistency() -> List[str]:
    """
    キュー管理システムの整合性をチェックし、自動修復を実行する。

    セッション開始時（session_start.py）から呼び出される。
    不整合を検出した場合は自動修復を試み、結果をstdoutに出力する。

    Returns:
        List[str]: Claudeコンテキストに注入する出力行のリスト

    出力フォーマット:
        [QUEUE_CONSISTENCY] 整合性チェック完了: 修復N件, 警告M件
        [QUEUE_REPAIR] P1: 完了マーク残留 3件を closed/ に移動
        [QUEUE_REPAIR] P2: task_stack不整合 1件を修復
        [QUEUE_WARN] P3: 孤児タスク 2件を検出 (手動確認推奨)
    """
    output = []
    start_time = time.time()

    try:
        # 1. キューファイル読み込み
        queue_files = load_queue_files()
        if not queue_files:
            # キューファイルがない場合はスキップ
            return []

        # 2. task_stack.json 読み込み
        try:
            task_stack = load_task_stack()
        except json.JSONDecodeError:
            output.append("[QUEUE_CONSISTENCY:ERROR] task_stack.json の読み込みに失敗: JSONDecodeError")
            output.append("  -> 手動で data/tasks/task_stack.json を確認してください")
            return output
        except Exception as e:
            output.append(f"[QUEUE_CONSISTENCY:ERROR] task_stack.json の読み込みに失敗: {str(e)[:50]}")
            return output

        # 3. 不整合検出
        p1_records = detect_completed_residual(queue_files)
        p2_records = detect_stack_queue_mismatch(queue_files, task_stack)
        p3_records = detect_orphan_tasks(queue_files, task_stack)
        p4_records = detect_ghost_references(queue_files, task_stack)

        all_records = p1_records + p2_records + p3_records + p4_records

        # 不整合がない場合
        if not all_records:
            duration_ms = int((time.time() - start_time) * 1000)
            output.append(f"[QUEUE_CONSISTENCY] 整合性チェック完了: 不整合なし ({duration_ms}ms)")
            return output

        # 4. 修復実行
        total_repaired = 0
        total_warnings = 0
        repair_errors = []

        # P1: 完了マーク残留を修復
        if p1_records:
            count, errors = repair_completed_residual(p1_records)
            total_repaired += count
            repair_errors.extend(errors)
            if count > 0:
                output.append(f"[QUEUE_REPAIR] P1: 完了マーク残留 {count}件を closed/ に移動")
                for record in p1_records[:5]:  # 最大5件表示
                    output.append(f"  - {record.task_id} ({record.source_file})")
                if len(p1_records) > 5:
                    output.append(f"  ... 他 {len(p1_records) - 5}件")

        # P2: task_stack不整合を修復
        if p2_records:
            count, errors = repair_stack_queue_mismatch(p2_records)
            total_repaired += count
            repair_errors.extend(errors)
            if count > 0:
                output.append(f"[QUEUE_REPAIR] P2: task_stack不整合 {count}件を修復")
                for record in p2_records[:5]:
                    output.append(f"  - {record.task_id} ({record.source_file})")

        # P3: 孤児タスク警告
        if p3_records:
            total_warnings += len(p3_records)
            output.append(f"[QUEUE_WARN] P3: 孤児タスク {len(p3_records)}件を検出")
            warnings = flag_orphan_tasks(p3_records[:3])  # 最大3件表示
            output.extend(warnings)
            if len(p3_records) > 3:
                output.append(f"  ... 他 {len(p3_records) - 3}件")

        # P4: ゴースト参照警告
        if p4_records:
            total_warnings += len(p4_records)
            output.append(f"[QUEUE_WARN] P4: ゴースト参照 {len(p4_records)}件を検出")
            warnings = flag_ghost_references(p4_records[:3])
            output.extend(warnings)
            if len(p4_records) > 3:
                output.append(f"  ... 他 {len(p4_records) - 3}件")

        # エラーがあれば出力
        if repair_errors:
            for error in repair_errors[:3]:
                output.append(f"[QUEUE_CONSISTENCY:ERROR] {error}")

        # 古いバックアップをクリーンアップ
        cleanup_old_backups()

        # 5. 結果サマリー
        duration_ms = int((time.time() - start_time) * 1000)
        output.append(
            f"[QUEUE_CONSISTENCY] 完了: 修復{total_repaired}件, "
            f"警告{total_warnings}件, 所要時間{duration_ms}ms"
        )

    except Exception as e:
        # フェールセーフ: エラーが発生してもセッション開始はブロックしない
        log_to_file(f"Queue consistency check failed: {e}", "ERROR")
        output.append(f"[QUEUE_CONSISTENCY:ERROR] {str(e)[:50]}")

    return output


# CLI対応（テスト・デバッグ用）
if __name__ == "__main__":
    import sys

    print("=== Queue Consistency Check ===")
    print()

    result = check_queue_consistency()

    for line in result:
        print(line)

    if any("ERROR" in line for line in result):
        sys.exit(1)
    else:
        sys.exit(0)
