#!/usr/bin/env python3
"""
Stop フック - セッション終了時の自動チェック

Claude Codeのフック機能により自動実行される。
セッション終了時に:
- 未コミットの変更がないか確認
- 完了タスクを自動検出しstatus/completed.mdに記録
- 未プッシュのコミット確認

出力: stdoutに出力した内容がClaudeのコンテキストに追加される
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import List, Dict, Any


def format_time() -> str:
    """現在時刻をHH:MM:SS形式で返す"""
    return datetime.now().strftime("%H:%M:%S")

# フェールセーフモジュール（絶対パスでインポート）
HOOK_SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOK_SCRIPT_DIR))
try:
    from hook_failsafe import log_hook_error
    FAILSAFE_AVAILABLE = True
except ImportError:
    FAILSAFE_AVAILABLE = False

# TestMode インポート（E2E テスト環境対応）
try:
    from chaincrew.test_mode import TestMode
    TESTMODE_AVAILABLE = True
except ImportError:
    TESTMODE_AVAILABLE = False

# Checkpoint Manager インポート（CRITICAL-005対応）
try:
    from checkpoint import get_checkpoint_manager
    CHECKPOINT_AVAILABLE = True
except ImportError:
    CHECKPOINT_AVAILABLE = False

# Hidden Message Monitor インポート（IMPROVE-015対応）
try:
    from chaincrew.utils.hidden_message_monitor import cleanup_hidden_message_monitor
    HIDDEN_MESSAGE_MONITOR_AVAILABLE = True
except ImportError:
    HIDDEN_MESSAGE_MONITOR_AVAILABLE = False

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
DATA_PATH = BASE_PATH / "data"
STATUS_PATH = BASE_PATH / "status"
TASK_STACK_FILE = DATA_PATH / "tasks" / "task_stack.json"
COMPLETED_DIR = STATUS_PATH / "completed"
COMPLETED_INDEX = COMPLETED_DIR / "_index.md"
QUEUE_DIR = STATUS_PATH / "queue"
DECISIONS_PATH = DATA_PATH / "decisions"
QUEUE_STUB_GENERATOR = BASE_PATH / "scripts" / "status_manager" / "queue_stub_generator.py"
MOVE_COMPLETED_SCRIPT = BASE_PATH / "scripts" / "status_manager" / "move_completed_items.py"
UNTESTED_FILES_TRACKER = DATA_PATH / "session" / "untested_files.json"

# トークン制限
MAX_TOKENS = 18000
CHARS_PER_TOKEN = 4

# HookLogger インポート（オプション）
try:
    from hook_logger import get_logger, HookLogger
    HOOK_LOGGER_AVAILABLE = True
except ImportError:
    HOOK_LOGGER_AVAILABLE = False


def check_uncommitted_changes() -> list:
    """
    git statusで未コミット変更をチェック

    Returns:
        アラート行のリスト（変更がない場合は[OK]を含むリスト）
    """
    lines = []

    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=str(BASE_PATH)
        )

        if result.returncode == 0:
            if result.stdout.strip():
                # 変更があるファイルをカウント
                changed_files = [line for line in result.stdout.strip().split('\n') if line]
                count = len(changed_files)

                if count > 0:
                    lines.append(f"[UNCOMMITTED] {count}ファイル未コミット")

                    # 詳細表示（最大5件）
                    for file_line in changed_files[:5]:
                        status = file_line[:2].strip()
                        filepath = file_line[3:]
                        lines.append(f"  {status}: {filepath}")

                    if count > 5:
                        lines.append(f"  ... 他 {count - 5}ファイル")
            else:
                # 未コミット変更なし
                lines.append("[OK] 未コミット変更なし")

    except subprocess.TimeoutExpired:
        lines.append("[GIT] git status タイムアウト")
    except FileNotFoundError:
        lines.append("[GIT] gitコマンドが見つからない")
    except Exception as e:
        lines.append(f"[GIT] エラー: {str(e)[:50]}")

    return lines


def auto_commit_changes() -> List[str]:
    """
    未コミット変更を自動コミット

    セッション終了時に未コミットの変更がある場合、自動的にコミットする。
    pre-commitフックはスキップ（--no-verify）して確実にコミット。

    Returns:
        処理結果のログ行
    """
    lines = []

    try:
        # まず未コミット変更があるか確認
        status_result = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=str(BASE_PATH)
        )

        if status_result.returncode != 0 or not status_result.stdout.strip():
            # 変更なし
            return lines

        changed_files = [line for line in status_result.stdout.strip().split('\n') if line]
        count = len(changed_files)

        if count == 0:
            return lines

        # git add -A
        add_result = subprocess.run(
            ["git", "add", "-A"],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(BASE_PATH)
        )

        if add_result.returncode != 0:
            lines.append(f"[AUTO_COMMIT] git add 失敗: {add_result.stderr[:50]}")
            return lines

        # コミットメッセージ生成
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        commit_message = f"auto: {count} file(s) changed at {timestamp}"

        # git commit --no-verify
        commit_result = subprocess.run(
            ["git", "commit", "--no-verify", "-m", commit_message],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=str(BASE_PATH)
        )

        if commit_result.returncode == 0:
            # 仕様書準拠: [AUTO-COMMIT] hash=..., files=..., at=...
            # コミットハッシュを取得
            try:
                hash_result = subprocess.run(
                    ["git", "rev-parse", "--short", "HEAD"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    cwd=str(BASE_PATH)
                )
                commit_hash = hash_result.stdout.strip() if hash_result.returncode == 0 else "unknown"
            except Exception:
                commit_hash = "unknown"
            lines.append(f"[AUTO-COMMIT] hash={commit_hash}, files={count}, at={format_time()}")
        else:
            # コミット失敗（変更なしの場合も含む）
            if "nothing to commit" in commit_result.stdout or "nothing to commit" in commit_result.stderr:
                pass  # 変更なしは無視
            else:
                # 仕様書準拠: [AUTO-COMMIT:FAILED] reason=..., at=...
                error_reason = commit_result.stderr[:30].replace('\n', ' ') if commit_result.stderr else "unknown"
                lines.append(f"[AUTO-COMMIT:FAILED] reason={error_reason}, at={format_time()}")
                lines.append(f"  エラー: git commit に失敗しました")
                lines.append(f"  → recovery: git status で状態を確認してください")

    except subprocess.TimeoutExpired:
        lines.append("[AUTO_COMMIT] タイムアウト")
    except FileNotFoundError:
        lines.append("[AUTO_COMMIT] gitコマンドが見つからない")
    except Exception as e:
        lines.append(f"[AUTO_COMMIT] エラー: {str(e)[:50]}")

    return lines


def check_unpushed_commits() -> list:
    """
    未プッシュのコミットをチェック

    Returns:
        アラート行のリスト
    """
    lines = []

    try:
        # 現在のブランチを取得
        branch_result = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            cwd=str(BASE_PATH)
        )

        if branch_result.returncode != 0:
            return lines

        current_branch = branch_result.stdout.strip()

        # リモートとの差分を確認
        result = subprocess.run(
            ["git", "log", f"origin/{current_branch}..HEAD", "--oneline"],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=str(BASE_PATH)
        )

        if result.returncode == 0 and result.stdout.strip():
            commits = result.stdout.strip().split('\n')
            count = len(commits)
            if count > 0:
                lines.append(f"[UNPUSHED] {count}コミット未プッシュ")

    except Exception:
        # リモートが設定されていない場合などはスキップ
        pass

    return lines


def detect_completed_tasks() -> List[Dict[str, Any]]:
    """
    task_stack.json から完了タスクを検出

    Returns:
        完了タスクのリスト
    """
    if not TASK_STACK_FILE.exists():
        return []

    try:
        data = json.loads(TASK_STACK_FILE.read_text())
    except (json.JSONDecodeError, IOError):
        return []

    stack = data.get("stack", [])
    completed = []

    for task in stack:
        if task.get("status") == "completed":
            completed.append({
                "task_id": task.get("task_id", "unknown"),
                "task": task.get("task", "")[:80],  # 80文字まで
                "flow_name": task.get("flow_name", "unknown"),
                "started_at": task.get("started_at", ""),
            })

    return completed


def get_current_week_file() -> Path:
    """現在の週に対応するcompleted/ファイルパスを取得"""
    now = datetime.now()
    year_month = now.strftime("%Y-%m")
    week_num = (now.day - 1) // 7 + 1
    return COMPLETED_DIR / f"{year_month}-w{week_num}.md"


def record_completed_tasks(completed_tasks: List[Dict[str, Any]]) -> List[str]:
    """
    完了タスクをstatus/completed/に記録（新ディレクトリ構造対応）

    Args:
        completed_tasks: 完了タスクのリスト

    Returns:
        出力行のリスト
    """
    lines = []

    if not completed_tasks:
        return lines

    # 今回のセッションで完了したタスクのみを新規記録対象とする
    # completed/ディレクトリ内の全ファイルから既存IDを抽出
    import re
    existing_ids = set()

    if COMPLETED_DIR.exists():
        for md_file in COMPLETED_DIR.glob("*.md"):
            if md_file.name.startswith("_"):
                continue
            try:
                content = md_file.read_text()
                existing_ids.update(re.findall(r'\*\*タスクID:\*\* (\w+)', content))
            except IOError:
                pass

    new_completions = [t for t in completed_tasks if t["task_id"] not in existing_ids]

    if not new_completions:
        return lines

    # 現在の週ファイルに追記
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    today = datetime.now().strftime("%Y-%m-%d")
    append_content = []

    # 日付ヘッダーを追加（新しい日の最初のタスクの場合）
    week_file = get_current_week_file()
    need_date_header = True
    if week_file.exists():
        try:
            existing_content = week_file.read_text()
            if f"## {today}" in existing_content:
                need_date_header = False
        except IOError:
            pass

    if need_date_header:
        append_content.append(f"\n## {today}\n")

    for task in new_completions:
        task_desc = task["task"]
        if len(task_desc) > 50:
            task_desc = task_desc[:50] + "..."

        append_content.append(f"### ✅ {task_desc}\n")
        append_content.append(f"- **タスクID:** {task['task_id']}")
        append_content.append(f"- **フロー:** {task['flow_name']}")
        append_content.append(f"- **完了記録:** {now}")
        append_content.append("- **記録方法:** Stop Hook (自動)")
        append_content.append("")

        lines.append(f"[TASK-COMPLETE] {task['task_id']}: {task_desc[:40]}")

    # ファイルに追記
    try:
        COMPLETED_DIR.mkdir(parents=True, exist_ok=True)

        # 週ファイルが存在しない場合はヘッダーを作成
        if not week_file.exists():
            year_month = datetime.now().strftime("%Y-%m")
            week_num = (datetime.now().day - 1) // 7 + 1
            week_key = f"{year_month}-w{week_num}"
            header = f"# 完了履歴: {week_key}\n\n---\n"
            week_file.write_text(header, encoding="utf-8")

        with open(week_file, "a", encoding="utf-8") as f:
            f.write("\n".join(append_content))
        lines.append(f"  → {week_file.name} に{len(new_completions)}件追記")
    except IOError as e:
        lines.append(f"[ERROR] completed書き込み失敗: {str(e)[:30]}")

    return lines


def check_status_file_sizes() -> List[str]:
    """
    status/配下のファイルサイズをチェック
    超過時は自動対策を実行（13.5: ファイル自動分割トリガー）

    Returns:
        警告行のリスト
    """
    lines = []
    oversized_files = []

    # チェック対象ディレクトリ
    dirs_to_check = [COMPLETED_DIR, QUEUE_DIR]

    for dir_path in dirs_to_check:
        if not dir_path.exists():
            continue

        for md_file in dir_path.glob("*.md"):
            if md_file.name.startswith("_"):
                continue

            try:
                content = md_file.read_text()
                tokens = len(content) // CHARS_PER_TOKEN

                if tokens > MAX_TOKENS:
                    rel_path = md_file.relative_to(STATUS_PATH)
                    oversized_files.append((md_file, str(rel_path), tokens))
            except IOError:
                pass

    if oversized_files:
        for md_file, rel_path, tokens in oversized_files:
            lines.append(f"[SIZE_WARN] {rel_path}: {tokens:,}トークン (上限{MAX_TOKENS:,})")

    return lines


def auto_move_completed_items() -> List[str]:
    """
    queue/p*.md から完了アイテムを closed/ に自動移動（13.6）

    Returns:
        処理結果のログ行
    """
    lines = []

    if not MOVE_COMPLETED_SCRIPT.exists():
        lines.append("[AUTO_MOVE] move_completed_items.py が見つかりません")
        return lines

    try:
        result = subprocess.run(
            ["python3", str(MOVE_COMPLETED_SCRIPT)],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(BASE_PATH)
        )

        if result.returncode == 0:
            # 結果からサマリーを抽出
            output = result.stdout
            moved_count = 0
            deleted_count = 0

            for line in output.split("\n"):
                if "移動（完了）:" in line:
                    try:
                        moved_count = int(line.split(":")[1].strip())
                    except (ValueError, IndexError):
                        pass
                elif "移動（断念）:" in line:
                    try:
                        moved_count += int(line.split(":")[1].strip())
                    except (ValueError, IndexError):
                        pass
                elif "削除（ゴミ）:" in line:
                    try:
                        deleted_count = int(line.split(":")[1].strip())
                    except (ValueError, IndexError):
                        pass

            if moved_count > 0 or deleted_count > 0:
                lines.append(f"[AUTO_MOVE] 完了: {moved_count}件移動, {deleted_count}件削除")
            # 移動対象なしの場合は何も出力しない（ノイズ削減）

        else:
            error_msg = result.stderr.strip()[:50] if result.stderr else "不明なエラー"
            lines.append(f"[AUTO_MOVE] 失敗: {error_msg}")

    except subprocess.TimeoutExpired:
        lines.append("[AUTO_MOVE] タイムアウト（30秒超過）")
    except Exception as e:
        lines.append(f"[AUTO_MOVE] エラー: {str(e)[:50]}")

    return lines


def generate_queue_stub() -> List[str]:
    """
    queue.md スタブを動的に生成（SFM-12.3対応）

    status/queue/p0.md, p1.md, p2.md の内容を要約して
    status/queue.md を生成する。

    Returns:
        処理結果のログ行
    """
    lines = []

    if not QUEUE_STUB_GENERATOR.exists():
        lines.append("[QUEUE_STUB] 警告: queue_stub_generator.py が見つかりません")
        return lines

    try:
        result = subprocess.run(
            ["python3", str(QUEUE_STUB_GENERATOR)],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=str(BASE_PATH)
        )

        if result.returncode == 0:
            # 成功ログは出力しない（セッション終了時のノイズを減らす）
            pass
        else:
            error_msg = result.stderr.strip()[:50] if result.stderr else "不明なエラー"
            lines.append(f"[QUEUE_STUB] 生成失敗: {error_msg}")

    except subprocess.TimeoutExpired:
        lines.append("[QUEUE_STUB] タイムアウト（10秒超過）")
    except Exception as e:
        lines.append(f"[QUEUE_STUB] エラー: {str(e)[:50]}")

    return lines


def generate_decisions_summary() -> List[str]:
    """
    今日の設計決定サマリーを生成（セッション終了時）

    Returns:
        サマリー行のリスト
    """
    lines = []
    today = datetime.now().strftime("%Y-%m-%d")
    file_path = DECISIONS_PATH / f"{today}.json"

    if not file_path.exists():
        return lines

    try:
        data = json.loads(file_path.read_text(encoding='utf-8'))
        decisions = data.get("decisions", [])

        if not decisions:
            return lines

        lines.append("[TODAY_DECISIONS_SUMMARY]")
        lines.append(f"  記録数: {len(decisions)}件")

        # 種別カウント
        by_type = {}
        high_conf_count = 0
        for d in decisions:
            dtype = d.get("type", "unknown")
            by_type[dtype] = by_type.get(dtype, 0) + 1
            if d.get("confidence", 0) >= 0.8:
                high_conf_count += 1

        # 種別内訳
        if by_type:
            type_items = sorted(by_type.items(), key=lambda x: -x[1])
            type_str = ", ".join(f"{k}:{v}" for k, v in type_items)
            lines.append(f"  種別: {type_str}")

        if high_conf_count > 0:
            lines.append(f"  高信頼度: {high_conf_count}件")

        # 主要な決定を最大3件表示
        lines.append("  ---")
        sorted_decisions = sorted(
            decisions,
            key=lambda d: d.get("confidence", 0),
            reverse=True
        )[:3]

        for d in sorted_decisions:
            dtype = d.get("type", "?")
            text = d.get("text", "")[:60]
            if len(d.get("text", "")) > 60:
                text += "..."
            lines.append(f"  [{dtype}] {text}")

        if len(decisions) > 3:
            lines.append(f"  ... 他{len(decisions) - 3}件は data/decisions/{today}.json を参照")

    except (json.JSONDecodeError, IOError):
        pass

    return lines


def check_session_reminders() -> List[str]:
    """
    セッション終了時のリマインダーを出力

    Returns:
        リマインダー行のリスト
    """
    lines = []

    # current.md の存在確認
    current_md = STATUS_PATH / "current.md"
    if current_md.exists():
        try:
            content = current_md.read_text()
            if "🟡" in content or "実行中" in content or "🟢" in content:
                lines.append("[REMINDER] current.md に実行中タスクあり - 更新してから終了する")
        except IOError:
            pass

    # queue/p0.md の存在確認（新ディレクトリ構造対応）
    p0_file = QUEUE_DIR / "p0.md"
    if p0_file.exists():
        try:
            content = p0_file.read_text()
            # P0タスクの件数を数える
            import re
            p0_count = len(re.findall(r'^###\s+', content, re.MULTILINE))
            if p0_count > 0:
                lines.append(f"[REMINDER] P0タスク {p0_count}件あり - 確認する")
        except IOError:
            pass

    return lines


def cleanup_test_mode_sandbox() -> List[str]:
    """
    テストモードのサンドボックスをクリーンアップ（E2E テスト環境対応）

    テストモードが有効な場合、セッション終了時に:
    1. サンドボックスディレクトリを削除
    2. テストレポートを表示

    Returns:
        処理結果のログ行
    """
    lines = []

    if not TESTMODE_AVAILABLE:
        return lines

    try:
        # テストモードが有効か確認
        if not TestMode.is_enabled():
            return lines

        # テストレポートを取得
        report = TestMode.get_report()
        test_id = report.get("test_id", "unknown")
        operations_count = report.get("operations_count", 0)
        sandbox_root = report.get("sandbox_root")

        # クリーンアップ実行（レポート出力後）
        cleanup_success = TestMode.cleanup(keep_sandbox=False)

        if cleanup_success:
            lines.append("[TEST_MODE_CLEANUP] テストサンドボックスをクリーンアップ")
            lines.append(f"  - Test ID: {test_id}")
            lines.append(f"  - 操作数: {operations_count}件")

            # operations ログから詳細情報を抽出
            operations = report.get("operations", [])
            file_writes = sum(1 for op in operations if op.get("operation") == "write_file")
            file_reads = sum(1 for op in operations if op.get("operation") == "read_file")
            tasks_queued = sum(1 for op in operations if op.get("operation") == "task_queued")

            if file_writes > 0:
                lines.append(f"  - ファイル書き込み: {file_writes}件")
            if file_reads > 0:
                lines.append(f"  - ファイル読み込み: {file_reads}件")
            if tasks_queued > 0:
                lines.append(f"  - タスクキュー: {tasks_queued}件")

            if sandbox_root:
                lines.append(f"  - テストログ: {sandbox_root}/test-run.json")
        else:
            lines.append("[TEST_MODE_CLEANUP_ERROR] サンドボックスのクリーンアップに失敗")

    except Exception as e:
        lines.append(f"[TEST_MODE_CLEANUP_ERROR] テストモードクリーンアップエラー: {str(e)[:50]}")

    return lines


def check_untested_files() -> List[str]:
    """
    セッション中に変更されたファイルでテストがないものを警告

    Returns:
        警告行のリスト
    """
    lines = []

    if not UNTESTED_FILES_TRACKER.exists():
        return lines

    try:
        tracker_data = json.loads(UNTESTED_FILES_TRACKER.read_text())
        sessions = tracker_data.get("sessions", {})

        # 全セッションの未テストファイルを集約
        all_untested = set()
        for session_data in sessions.values():
            untested_files = session_data.get("untested_files", [])
            all_untested.update(untested_files)

        if all_untested:
            lines.append(f"[NO-TEST-WARNING] {len(all_untested)}ファイルにテストがありません")
            # 最大5件表示
            for filepath in list(all_untested)[:5]:
                filename = Path(filepath).stem
                lines.append(f"  - {filepath}")
                lines.append(f"    → tests/test_{filename}.py を作成")
            if len(all_untested) > 5:
                lines.append(f"  ... 他 {len(all_untested) - 5}ファイル")

    except (json.JSONDecodeError, IOError) as e:
        lines.append(f"[WARN] untested_files.json 読み込みエラー: {str(e)[:30]}")

    return lines


def clear_untested_tracker() -> bool:
    """
    未テストファイルトラッカーをクリア（セッション終了時）

    Returns:
        クリア成功したか
    """
    try:
        if UNTESTED_FILES_TRACKER.exists():
            UNTESTED_FILES_TRACKER.unlink()
        return True
    except Exception:
        return False


def cleanup_orphaned_test_data(max_age_hours: int = 24) -> Dict[str, int]:
    """
    BUG-011: 孤立したテストデータを削除

    Args:
        max_age_hours: 削除対象とする最大経過時間（デフォルト24時間）

    Returns:
        削除結果の統計
    """
    stats = {
        "pending_assign_cleaned": 0,
        "task_contexts_deleted": 0,
        "test_mode_cleaned": 0,
        "pending_user_test_cleaned": 0,  # BUG-017: 追加
        "user_test_files_deleted": 0,    # BUG-017: 追加
        "errors": 0,
    }

    try:
        # 1. pending_assign.json の期限切れエントリ削除
        pending_file = DATA_PATH / "state" / "pending_assign.json"
        if pending_file.exists():
            try:
                data = json.loads(pending_file.read_text(encoding="utf-8"))
                if data and "expires_at" in data:
                    expires = datetime.fromisoformat(data["expires_at"])
                    if datetime.now() > expires:
                        pending_file.unlink()
                        stats["pending_assign_cleaned"] = 1
            except Exception:
                stats["errors"] += 1

        # 2. task_contexts の古いファイル削除（test_modeフラグまたは経過時間で判定）
        contexts_dir = DATA_PATH / "task_contexts"
        if contexts_dir.exists():
            cutoff = datetime.now() - timedelta(hours=max_age_hours)
            for ctx_file in contexts_dir.glob("ctx-*.json"):
                try:
                    # テストデータ識別: test_modeフラグをチェック
                    ctx_data = json.loads(ctx_file.read_text(encoding="utf-8"))
                    is_test_data = ctx_data.get("test_mode", False)

                    mtime = datetime.fromtimestamp(ctx_file.stat().st_mtime)
                    is_old = mtime < cutoff

                    # テストデータ または 24時間超の古いデータを削除
                    if is_test_data or is_old:
                        ctx_file.unlink()
                        stats["task_contexts_deleted"] += 1
                except Exception:
                    stats["errors"] += 1

        # 3. test_mode.json のリセット（並行実行安全性考慮）
        test_mode_file = DATA_PATH / "state" / "test_mode.json"
        if test_mode_file.exists():
            try:
                tm_data = json.loads(test_mode_file.read_text(encoding="utf-8"))
                # 期限切れまたは非アクティブなら削除
                if not tm_data.get("active", False):
                    test_mode_file.unlink()
                    stats["test_mode_cleaned"] = 1
            except Exception:
                # JSONパースエラーなら削除
                test_mode_file.unlink()
                stats["test_mode_cleaned"] = 1

        # BUG-017: pending_user_test.json の期限切れ削除
        pending_user_test_file = DATA_PATH / "state" / "pending_user_test.json"
        if pending_user_test_file.exists():
            try:
                data = json.loads(pending_user_test_file.read_text(encoding="utf-8"))
                if data and "expires_at" in data:
                    expires_str = data["expires_at"]
                    # タイムゾーン対応: fromisoformatでパース
                    expires = datetime.fromisoformat(expires_str)
                    # naive datetimeの場合はUTCとみなして比較
                    now = datetime.now(timezone.utc) if expires.tzinfo else datetime.now()
                    if now > expires:
                        pending_user_test_file.unlink()
                        stats["pending_user_test_cleaned"] = 1
            except Exception:
                stats["errors"] += 1

        # BUG-017: tmp/user-tests/ の古いファイル削除
        user_test_dir = BASE_PATH / "tmp" / "user-tests"
        if user_test_dir.exists():
            cutoff = datetime.now() - timedelta(hours=max_age_hours)
            for test_file in user_test_dir.glob("*-test-input.txt"):
                try:
                    mtime = datetime.fromtimestamp(test_file.stat().st_mtime)
                    if mtime < cutoff:
                        test_file.unlink()
                        stats["user_test_files_deleted"] += 1
                except Exception:
                    stats["errors"] += 1

    except Exception:
        stats["errors"] += 1

    return stats


def main():
    """メイン処理 - stdoutに出力"""
    start_time = time.time()

    # ログ開始（オプション）
    log_id = None
    if HOOK_LOGGER_AVAILABLE:
        try:
            logger = get_logger()
            log_id = logger.start("Stop", "scripts/hooks/session_end.py")
        except Exception:
            pass

    output = []
    checks = []

    # 仕様書準拠: [HOOK-FIRED] hook=..., trigger=...
    output.append(f"[HOOK-FIRED] hook=session_end, trigger=session-stop")

    # テストモード処理（E2E テスト環境対応）
    testmode_cleanup = cleanup_test_mode_sandbox()
    if testmode_cleanup:
        output.extend(testmode_cleanup)
        output.append("")
        checks.append({"name": "test_mode_cleanup", "passed": True, "severity": "info"})

    # IMPROVE-015: Hidden Message Monitor クリーンアップ
    if HIDDEN_MESSAGE_MONITOR_AVAILABLE:
        try:
            # セッションIDを環境変数から取得（設定されていない場合はスキップ）
            session_id = os.environ.get('CHAINCREW_SESSION_ID', '')
            if session_id:
                cleanup_result = cleanup_hidden_message_monitor(session_id)
                if cleanup_result == 1:
                    output.append("[CLEANUP] Hidden Message Monitor: SIGTERM で停止")
                elif cleanup_result == 2:
                    output.append("[CLEANUP] Hidden Message Monitor: SIGKILL で強制停止")
                # 0 (プロセスなし) や 3 (失敗) は出力しない
                checks.append({"name": "hidden_message_monitor_cleanup", "passed": True, "severity": "info"})
        except Exception as e:
            output.append(f"[WARN] Hidden Message Monitor cleanup failed: {str(e)[:50]}")
            checks.append({"name": "hidden_message_monitor_cleanup", "passed": False, "severity": "warning"})

    # BUG-011: 孤立テストデータのクリーンアップ
    orphan_stats = cleanup_orphaned_test_data()
    total_cleaned = (
        orphan_stats["pending_assign_cleaned"] +
        orphan_stats["task_contexts_deleted"] +
        orphan_stats["test_mode_cleaned"] +
        orphan_stats["pending_user_test_cleaned"] +
        orphan_stats["user_test_files_deleted"]
    )
    if total_cleaned > 0:
        output.append(f"[CLEANUP] Orphaned test data: {total_cleaned} items cleaned")
        if orphan_stats["task_contexts_deleted"] > 0:
            output.append(f"  → task_contexts: {orphan_stats['task_contexts_deleted']} files")
        output.append("")
        checks.append({"name": "orphan_cleanup", "passed": True, "severity": "info"})

    # queue.md スタブを動的生成（SFM-12.3対応）
    queue_stub_result = generate_queue_stub()
    if queue_stub_result:
        output.extend(queue_stub_result)
        output.append("")
        checks.append({"name": "queue_stub", "passed": False, "severity": "warning"})

    # 未コミット変更チェック
    uncommitted = check_uncommitted_changes()
    has_uncommitted_files = any("[UNCOMMITTED]" in line for line in uncommitted)

    if uncommitted:
        output.extend(uncommitted)
        output.append("")

    if has_uncommitted_files:
        checks.append({"name": "uncommitted_changes", "passed": False, "severity": "warning"})

        # 自動コミット実行
        auto_commit_result = auto_commit_changes()
        if auto_commit_result:
            output.extend(auto_commit_result)
            output.append("")
            checks.append({"name": "auto_commit", "passed": True, "severity": "info"})
    else:
        checks.append({"name": "uncommitted_changes", "passed": True, "severity": "info"})

    # 未テストファイルチェック（ISSUE-010対応）
    untested = check_untested_files()
    if untested:
        output.extend(untested)
        output.append("")
        checks.append({"name": "untested_files", "passed": False, "severity": "warning"})
    else:
        checks.append({"name": "untested_files", "passed": True, "severity": "info"})

    # 未プッシュコミットチェック
    unpushed = check_unpushed_commits()
    if unpushed:
        output.extend(unpushed)
        output.append("")
        checks.append({"name": "unpushed_commits", "passed": False, "severity": "warning"})
    else:
        checks.append({"name": "unpushed_commits", "passed": True, "severity": "info"})

    # 完了タスク検出・記録（新規追加）
    completed_tasks = detect_completed_tasks()
    task_records = record_completed_tasks(completed_tasks)
    if task_records:
        output.extend(task_records)
        output.append("")
        checks.append({"name": "task_completion_record", "passed": True, "severity": "info", "message": f"{len(completed_tasks)}件記録"})

    # 完了アイテム自動移動（13.6: タスクキューイング完全自動化）
    auto_move_result = auto_move_completed_items()
    if auto_move_result:
        output.extend(auto_move_result)
        output.append("")
        checks.append({"name": "auto_move_completed", "passed": True, "severity": "info"})

    # status/ファイルサイズチェック（SFM-7追加）
    size_warnings = check_status_file_sizes()
    if size_warnings:
        output.extend(size_warnings)
        output.append("  → python3 scripts/status_manager/migrate_completed.py または cleanup_queue.py を実行")
        output.append("")
        checks.append({"name": "status_file_size", "passed": False, "severity": "warning", "message": f"{len(size_warnings)}ファイル超過"})
    else:
        checks.append({"name": "status_file_size", "passed": True, "severity": "info"})

    # セッション終了リマインダー
    reminders = check_session_reminders()
    if reminders:
        output.extend(reminders)
        output.append("")

    # 今日の設計決定サマリー（2026-01-27: 設計決定自動記録システム）
    decisions_summary = generate_decisions_summary()
    if decisions_summary:
        output.extend(decisions_summary)
        output.append("")
        checks.append({"name": "decisions_summary", "passed": True, "severity": "info"})

    # 何も問題がなければクリーンを報告
    if not has_uncommitted_files and not unpushed and not task_records:
        output.append("[OK] 全変更コミット済み・プッシュ済み")
        output.append("")

    # Clean Exit 記録（CRITICAL-005対応）
    if CHECKPOINT_AVAILABLE:
        try:
            checkpoint_mgr = get_checkpoint_manager()
            if checkpoint_mgr.mark_clean_exit():
                output.append("[SESSION_STATE] 正常終了を記録")
            checkpoint_mgr.cleanup_old_checkpoints()
        except Exception:
            pass  # clean exit記録失敗してもセッション終了は続行

    # フック完了時間計算
    duration_ms = int((time.time() - start_time) * 1000)
    passed_checks = sum(1 for c in checks if c.get("passed", False))
    total_checks = len(checks)

    # 仕様書準拠: [HOOK-SUCCESS] hook=..., checks_passed=..., duration=...
    output.append(f"[HOOK-SUCCESS] hook=session_end, checks_passed={passed_checks}/{total_checks}, duration={duration_ms}ms")

    # stdoutに出力
    stdout_content = "\n".join(output)
    print(stdout_content)

    # ログ完了（オプション）
    if HOOK_LOGGER_AVAILABLE and log_id:
        try:
            logger = get_logger()
            for check in checks:
                logger.add_check(log_id, check["name"], check["passed"], check.get("severity", "info"), check.get("message", ""))
            logger.finish(
                log_id,
                status="success",
                exit_code=0,
                output={
                    "stdout_lines": len(output),
                    "tags_detected": HookLogger.extract_tags(stdout_content),
                    "alerts_count": HookLogger.count_alerts(stdout_content),
                }
            )
        except Exception:
            pass

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # フェールセーフ: エラーを記録してもブロックしない
        if FAILSAFE_AVAILABLE:
            log_hook_error("Stop", "session_end.py", e, os.getcwd())
        else:
            print(f"[HOOK FAILSAFE] session_end.py エラー: {e}", file=sys.stderr)
        sys.exit(0)  # ブロックしない
