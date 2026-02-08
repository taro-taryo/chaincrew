#!/usr/bin/env python3
"""
SessionStart フック - セッション開始時の自動チェック

Claude Codeのフック機能により自動実行される。
手動でpythonを叩く必要なし。

統合内容:
- session_guard.py: ミッション・警告・インシデント確認
- check_state_staleness.py: リモート状態の古さチェック

出力: stdoutに出力した内容がClaudeのコンテキストに追加される
"""

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import List

# フェールセーフモジュール（絶対パスでインポート）
HOOK_SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOK_SCRIPT_DIR))
try:
    from hook_failsafe import log_hook_error
    FAILSAFE_AVAILABLE = True
except ImportError:
    FAILSAFE_AVAILABLE = False

# Checkpoint Manager インポート（CRITICAL-005対応）
try:
    from checkpoint import get_checkpoint_manager
    CHECKPOINT_AVAILABLE = True
except ImportError:
    CHECKPOINT_AVAILABLE = False

# ProgressTracker インポート（IMPROVE-002対応）
try:
    from progress_tracker import get_progress_tracker
    PROGRESS_TRACKER_AVAILABLE = True
except ImportError:
    PROGRESS_TRACKER_AVAILABLE = False

# TestMode インポート（T2.1統合）
try:
    sys.path.insert(0, str(HOOK_SCRIPT_DIR.parent))
    from test_mode import TestMode, get_test_mode
    TEST_MODE_AVAILABLE = True
except ImportError:
    TEST_MODE_AVAILABLE = False

# SDKチェッカー インポート（IMPROVE-004対応）
try:
    from sdk_checker import run_sdk_check_and_record
    SDK_CHECKER_AVAILABLE = True
except ImportError:
    SDK_CHECKER_AVAILABLE = False

# キュー整合性チェッカー インポート（BUG-014対応）
try:
    from queue_consistency import check_queue_consistency
    QUEUE_CONSISTENCY_AVAILABLE = True
except ImportError:
    QUEUE_CONSISTENCY_AVAILABLE = False

# HiddenMessageMonitor インポート（IMPROVE-015対応）
try:
    sys.path.insert(0, str(HOOK_SCRIPT_DIR.parent / "utils"))
    from hook_output_bridge import start_monitor_background, validate_session_id, SessionIdValidationError
    HIDDEN_MESSAGE_MONITOR_AVAILABLE = True
except ImportError:
    HIDDEN_MESSAGE_MONITOR_AVAILABLE = False

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()

# Python環境検出（scripts/python_env.py）
sys.path.insert(0, str(BASE_PATH / "scripts"))
try:
    from python_env import get_python_executable
    PYTHON_ENV_AVAILABLE = True
except ImportError:
    PYTHON_ENV_AVAILABLE = False
    def get_python_executable():
        return "python3"
DATA_PATH = BASE_PATH / "data"
STATUS_PATH = BASE_PATH / "status"
CONFIG_PATH = BASE_PATH / "config"
VIOLATIONS_PATH = DATA_PATH / "violations"
QUEUE_STUB_GENERATOR = BASE_PATH / "scripts" / "status_manager" / "queue_stub_generator.py"

# Critical Quality Auditor 関連パス（Phase 2: BC-006）
INCIDENTS_PATH = DATA_PATH / "incidents"

# 分解キュー関連（2.22: 自動タスク分解トリガー）
PENDING_DIR = DATA_PATH / "tasks" / "pending"

# リトライ設定（13.4: タスクキューイング完全自動化）
PENDING_PROCESS_MAX_RETRY = 3
PENDING_PROCESS_RETRY_DELAY = 2  # 秒

# 完了アイテム自動移動スクリプト
MOVE_COMPLETED_SCRIPT = BASE_PATH / "scripts" / "status_manager" / "move_completed_items.py"

# HookLogger インポート（オプション - 存在しなくても動作）
try:
    from hook_logger import get_logger, HookLogger
    HOOK_LOGGER_AVAILABLE = True
except ImportError:
    HOOK_LOGGER_AVAILABLE = False

def load_json(path: Path) -> dict:
    """JSONファイルを読み込み"""
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    return {}


def check_test_mode_status() -> list:
    """
    テストモード状態をチェック（T2.1統合）

    テストモードが有効な場合、ステータス情報を返す。
    前回のテストセッションが残っている場合は警告を返す。

    Returns:
        テストモード関連の出力行リスト
    """
    lines = []

    if not TEST_MODE_AVAILABLE:
        return lines

    try:
        # テストモード検出確認（サンドボックス初期化済み）
        if TestMode.is_enabled():
            lines.append("[TEST MODE] テストモード実行中")
            lines.append(f"  テストID: {TestMode.get_test_id()}")
            lines.append(f"  検出方法: {TestMode.get_detect_method()}")
            lines.append(f"  サンドボックス: {TestMode.get_sandbox_root()}")
            lines.append("")

            # 前回のテストセッションが残っていないかチェック
            # （複数のテストモードプロセスが並行実行されている場合の警告）
            import glob
            sandbox_parent = Path("/tmp")
            existing_sandboxes = list(sandbox_parent.glob("chaincrew-test-*"))
            if len(existing_sandboxes) > 1:
                lines.append("[WARN] 複数のテストサンドボックスが存在します:")
                for sb in sorted(existing_sandboxes)[-3:]:  # 最新3つを表示
                    try:
                        age = (datetime.now() - datetime.fromtimestamp(sb.stat().st_mtime)).total_seconds()
                        age_str = f"{int(age/3600)}時間前" if age >= 3600 else f"{int(age/60)}分前"
                        lines.append(f"  - {sb.name} ({age_str})")
                    except Exception:
                        lines.append(f"  - {sb.name}")
                lines.append("  → 不要なサンドボックスはクリーンアップを検討してください")
                lines.append("")

    except Exception as e:
        # テストモード確認失敗はログに記録するが、セッション開始をブロックしない
        pass

    return lines


def check_mission() -> list:
    """
    ミッション確認（config/mission.json から読み込み）

    注入内容:
    - [MISSION]: メインミッション
    - [CORE_RULE_3]: 最重要ルール3番目（目標関連）
    - [REMINDER]: リマインダー
    - [KPI]: 主要KPI（設定されている場合）

    プレースホルダー値（[YOUR_...で始まる値）は注入しない。
    mission.json が存在しない場合は .example からのコピーを案内。
    """
    lines = []
    mission_file = CONFIG_PATH / "mission.json"
    mission_example = CONFIG_PATH / "mission.json.example"

    # mission.json が存在しない場合
    if not mission_file.exists():
        if mission_example.exists():
            lines.append("[MISSION] 未設定 - 以下を実行してください:")
            lines.append("  cp config/mission.json.example config/mission.json")
            lines.append("  # その後 config/mission.json を編集")
        else:
            lines.append("[MISSION] config/mission.json が存在しません")
        return lines

    mission = load_json(mission_file)

    # ミッション
    mission_text = mission.get("mission", "")
    if mission_text and not mission_text.startswith("[YOUR_"):
        lines.append(f"[MISSION] {mission_text}")
    else:
        lines.append("[MISSION] config/mission.json で設定してください")

    # 最重要ルール3番目（core_rule_3）
    core_rule = mission.get("core_rule_3", {})
    rule_title = core_rule.get("title", "")
    rule_desc = core_rule.get("description", "")
    if rule_title and not rule_title.startswith("[YOUR_"):
        rule_line = f"[CORE_RULE_3] {rule_title}"
        if rule_desc and not rule_desc.startswith("["):
            rule_line += f" - {rule_desc}"
        lines.append(rule_line)

    # リマインダー
    reminder = mission.get("reminder", "")
    if reminder and not reminder.startswith("[YOUR_"):
        lines.append(f"[REMINDER] {reminder}")

    # KPI（設定されている場合のみ）
    kpis = mission.get("kpis", {})
    primary_metric = kpis.get("primary_metric", "")
    target_value = kpis.get("target_value", 0)
    if primary_metric and not primary_metric.startswith("[YOUR_") and target_value > 0:
        lines.append(f"[KPI] {primary_metric}: {target_value}")

    return lines


def check_violation_history() -> List[str]:
    """
    違反履歴を読み込み、セッション開始時に注入する

    ルール:
    - critical: 常に表示（最新3件）
    - high: 7日以内なら表示（最新2件）
    - repeat_count >= 2: 強調表示
    """
    lines = []
    violations_file = VIOLATIONS_PATH / "history.json"

    if not violations_file.exists():
        return lines

    try:
        data = json.loads(violations_file.read_text())
    except (json.JSONDecodeError, IOError):
        lines.append("[ERROR:FILE] 違反履歴読み込み失敗")
        return lines

    # 配列形式と辞書形式の両方に対応
    if isinstance(data, list):
        violations = data
        injection_rules = {}
        patterns = {}
    else:
        violations = data.get("violations", [])
        injection_rules = data.get("injection_rules", {})
        patterns = data.get("patterns", {})
    today = datetime.now().date()

    # 重大度別にフィルタリング
    critical_violations = []
    high_violations = []

    for v in violations:
        severity = v.get("severity", "medium")
        try:
            v_date = datetime.strptime(v.get("date", ""), "%Y-%m-%d").date()
            days_ago = (today - v_date).days
        except ValueError:
            days_ago = 999

        if severity == "critical":
            critical_violations.append(v)
        elif severity == "high":
            # 7日以内のhighのみ
            high_threshold = injection_rules.get("high", {}).get("days_threshold", 7)
            if days_ago <= high_threshold:
                high_violations.append(v)

    # 件数制限
    critical_max = injection_rules.get("critical", {}).get("max_count", 3)
    high_max = injection_rules.get("high", {}).get("max_count", 2)

    critical_violations = critical_violations[:critical_max]
    high_violations = high_violations[:high_max]

    # 違反履歴警告ヘッダー
    all_violations = critical_violations + high_violations
    if all_violations:
        lines.append("[REMINDER] 違反履歴を読まずに作業しない")
        lines.append("")

    # 出力
    for v in critical_violations:
        repeat = v.get("repeat_count", 1)
        repeat_str = f"（{repeat}回繰り返し）" if repeat >= 2 else ""
        lines.append(f"[VIOLATION:CRITICAL] {v.get('date')}: {v.get('description')}{repeat_str}")
        action = v.get("action", "")
        if action:
            lines.append(f"  → {action}")

    for v in high_violations:
        repeat = v.get("repeat_count", 1)
        repeat_str = f"（{repeat}回繰り返し）" if repeat >= 2 else ""
        lines.append(f"[VIOLATION:HIGH] {v.get('date')}: {v.get('description')}{repeat_str}")
        action = v.get("action", "")
        if action:
            lines.append(f"  → {action}")

    # パターン警告（critical statusのみ）
    for pattern_id, pattern_data in patterns.items():
        if pattern_data.get("status") == "critical":
            prevention = pattern_data.get("prevention", "")
            if prevention:
                lines.append(f"[PATTERN:CRITICAL] {pattern_data.get('description', pattern_id)}")
                lines.append(f"  → {prevention}")

    return lines


def check_critical_warnings() -> list:
    """重要警告をチェック"""
    lines = []
    decisions = load_json(DATA_PATH / "architecture_decisions.json")

    for key, value in decisions.items():
        decision = value.get("decision", "")
        if "禁止" in decision:
            component = value.get("component", key)
            alternative = value.get("alternative", "")
            lines.append(f"[FORBIDDEN] {component}: {decision}")
            if alternative:
                lines.append(f"  -> {alternative}")

    return lines


def check_recent_incidents() -> list:
    """直近インシデントをチェック"""
    lines = []
    decisions = load_json(DATA_PATH / "architecture_decisions.json")
    today = datetime.now().strftime("%Y-%m-%d")

    recent = []
    for key, value in decisions.items():
        for incident in value.get("incidents", []):
            if today in incident:
                recent.append(incident)

    if recent:
        lines.append("[INCIDENTS TODAY]")
        for r in recent[-3:]:
            lines.append(f"  - {r}")

    return lines


def check_pending_tasks() -> list:
    """未完了タスクをチェック（ISSUE-006対策: PENDINGリマインダー強化）"""
    lines = []
    current_md = STATUS_PATH / "current.md"

    if not current_md.exists():
        return lines

    content = current_md.read_text()

    # PENDING ISSUE を検出（ISSUE-006対策）
    pending_issues = []
    in_issues_section = False

    for line in content.split("\n"):
        # Current Issues セクションを検出
        if "## Current Issues" in line:
            in_issues_section = True
            continue

        # 次のセクションで終了
        if in_issues_section and line.startswith("## ") and "Current Issues" not in line:
            in_issues_section = False
            break

        # PENDING マーカーを検出
        if in_issues_section and ("⏸️ PENDING" in line or "🔴 NEW" in line):
            # ISSUE-XXX: を抽出
            if "ISSUE-" in line:
                import re
                match = re.search(r'(ISSUE-\d+):\s*(.+?)(?:⏸️|🔴)', line)
                if match:
                    pending_issues.append({
                        "id": match.group(1),
                        "title": match.group(2).strip()
                    })

    # 従来のチェック
    if "🟡" in content or "実行中" in content:
        lines.append("[PENDING] 未完了タスクあり - status/current.md を確認")

    # PENDING ISSUE がある場合は強調表示
    if pending_issues:
        lines.append("")
        lines.append("[PENDING_ISSUES] 中断されたタスクを再開する:")
        for issue in pending_issues:
            lines.append(f"  - {issue['id']}: {issue['title']}")
        lines.append("  → これらを優先して継続実行すること")

    return lines


def check_state_staleness() -> list:
    """リモート状態の古さをチェック"""
    lines = []
    remote_state = DATA_PATH / "remote-state" / "platform"

    # stats.json
    stats_file = remote_state / "stats.json"
    if stats_file.exists():
        try:
            stats = json.loads(stats_file.read_text())
            synced_at = stats.get("synced_at")
            if synced_at:
                synced_dt = datetime.fromisoformat(synced_at.replace("Z", "+00:00"))
                age = (datetime.now().astimezone() - synced_dt).days
                if age > 7:
                    lines.append(f"[STALE] stats.json: {age}日前 -> MCP get-stats で更新")
        except Exception:
            lines.append("[STALE] stats.json: 読み込みエラー")
    else:
        lines.append("[MISSING] stats.json が存在しない")

    return lines


def check_unsync_articles() -> list:
    """未同期記事をチェック"""
    lines = []
    articles_dir = DATA_PATH / "articles" / "platform"

    if not articles_dir.exists():
        return lines

    pending = []
    for article_dir in articles_dir.iterdir():
        if not article_dir.is_dir():
            continue
        meta_file = article_dir / "meta.json"
        if meta_file.exists():
            try:
                meta = json.loads(meta_file.read_text())
                if not meta.get("is_synced", True):
                    pending.append(article_dir.name)
            except Exception:
                pass

    if pending:
        lines.append(f"[UNSYNC] 未push記事: {', '.join(pending)}")

    return lines


def check_platform_strategy() -> list:
    """プラットフォーム戦略リマインダー（無効化）"""
    # カスタム戦略が必要な場合は独自に実装してください
    return []


# === Document Freshness Management 統合 (IMPROVE-008) ===

# FreshnessRulesLoader インポート
FRESHNESS_RULES_PATH = BASE_PATH / "scripts" / "maintenance"
sys.path.insert(0, str(FRESHNESS_RULES_PATH))
try:
    from freshness_rules import FreshnessRulesLoader
    from freshness_check import scan_directory, calculate_freshness_score
    FRESHNESS_AVAILABLE = True
except ImportError:
    FRESHNESS_AVAILABLE = False


def check_document_freshness() -> List[str]:
    """
    ドキュメント鮮度をチェック（IMPROVE-008対応）

    freshness-rules.jsonの設定に基づき、陳腐化したドキュメントを検出して警告する。
    永続保存対象（designs/, guides/等）は除外。

    Returns:
        List[str]: 出力行リスト
    """
    lines = []

    if not FRESHNESS_AVAILABLE:
        return lines

    try:
        loader = FreshnessRulesLoader()

        # 機能が無効なら何もしない
        if not loader.is_enabled():
            return lines

        config = loader.get_session_start_config()
        tags = config.get("tags", {})
        max_warnings = config.get("max_warnings", 10)

        # スキャン対象ディレクトリを取得
        scan_dirs = loader.get_scan_directories()

        # 各カテゴリの結果を収集
        stale_files = []
        archive_files = []
        obsolete_files = []

        for scan_dir in scan_dirs:
            target_dir = BASE_PATH / scan_dir

            if not target_dir.exists():
                continue

            # スキャン実行
            results = scan_directory(target_dir, base_path=BASE_PATH)

            for item in results:
                path = item.get("path", "")

                # 永続保存対象は除外
                if loader.is_permanent(path):
                    continue

                # パス別TTLでスコア再計算
                age_days = item.get("age_days", 0)
                ttl = loader.get_ttl_for_path(path)
                score = calculate_freshness_score(age_days, ttl_days=ttl)

                # ライフサイクルアクション取得
                action = loader.get_lifecycle_action(score)
                category = action.get("category", "fresh")

                if category == "stale":
                    stale_files.append({"path": path, "score": score, "age": age_days})
                elif category == "archive_candidate":
                    archive_files.append({"path": path, "score": score, "age": age_days})
                elif category == "obsolete":
                    obsolete_files.append({"path": path, "score": score, "age": age_days})

        # 警告数が0なら何も出力しない
        total_warnings = len(stale_files) + len(archive_files) + len(obsolete_files)
        if total_warnings == 0:
            return lines

        # サマリーヘッダー
        if config.get("show_summary", True):
            lines.append("[FRESHNESS] ドキュメント鮮度チェック")
            lines.append(f"  やや古い: {len(stale_files)}件, アーカイブ候補: {len(archive_files)}件, 陳腐化: {len(obsolete_files)}件")

        # obsolete を最優先で表示
        if obsolete_files:
            tag = tags.get("obsolete", "[FRESHNESS:OBSOLETE]")
            lines.append(f"{tag} 陳腐化ドキュメント ({len(obsolete_files)}件)")
            for f in sorted(obsolete_files, key=lambda x: x["score"])[:max_warnings]:
                lines.append(f"  - {f['path']} (スコア:{f['score']}, 経過:{f['age']}日)")
            if len(obsolete_files) > max_warnings:
                lines.append(f"  ... 他 {len(obsolete_files) - max_warnings}件")

        # archive_candidate
        if archive_files:
            tag = tags.get("archive_candidate", "[FRESHNESS:ARCHIVE]")
            remaining = max_warnings - min(len(obsolete_files), max_warnings)
            if remaining > 0:
                lines.append(f"{tag} アーカイブ候補 ({len(archive_files)}件)")
                for f in sorted(archive_files, key=lambda x: x["score"])[:remaining]:
                    lines.append(f"  - {f['path']} (スコア:{f['score']}, 経過:{f['age']}日)")
                if len(archive_files) > remaining:
                    lines.append(f"  ... 他 {len(archive_files) - remaining}件")

        # stale (表示枠が残っていれば)
        if stale_files and len(obsolete_files) + len(archive_files) < max_warnings:
            tag = tags.get("stale", "[FRESHNESS:WARN]")
            remaining = max_warnings - min(len(obsolete_files) + len(archive_files), max_warnings)
            if remaining > 0:
                lines.append(f"{tag} やや古いドキュメント ({len(stale_files)}件)")
                for f in sorted(stale_files, key=lambda x: x["score"])[:remaining]:
                    lines.append(f"  - {f['path']} (スコア:{f['score']}, 経過:{f['age']}日)")

        # アクション提案
        if obsolete_files or archive_files:
            lines.append("  → python3 scripts/maintenance/freshness_check.py --archive で詳細確認")

    except Exception as e:
        # エラーでもセッション開始をブロックしない
        lines.append(f"[FRESHNESS:ERROR] 鮮度チェックエラー: {str(e)[:50]}")

    return lines


# === Critical Quality Auditor 統合 (Phase 2: BC-006) ===

def check_quality_audit_incident_status() -> List[str]:
    """
    Critical Quality Auditor: インシデント状態をチェック

    アクティブなインシデントがある場合、セッション開始時に警告を注入する。
    インシデント対応は最優先であることを徹底する。

    設計書: /docs/designs/quality-auditor-hook-design.md

    Returns:
        List[str]: 出力行リスト
    """
    lines = []
    incident_file = INCIDENTS_PATH / "active.json"

    if not incident_file.exists():
        return lines

    try:
        data = json.loads(incident_file.read_text(encoding='utf-8'))
        incidents = data.get("incidents", [])
        active_incidents = [i for i in incidents if i.get("status") == "active"]

        if active_incidents:
            lines.append("[QUALITY_AUDIT:INCIDENT] アクティブなインシデントあり")
            lines.append("=" * 50)

            for inc in active_incidents[:5]:  # 最大5件表示
                title = inc.get("title", "不明")
                severity = inc.get("severity", "unknown").upper()
                created_at = inc.get("created_at", "不明")
                lines.append(f"  [{severity}] {title}")
                lines.append(f"    発生: {created_at}")

            lines.append("")
            lines.append("  [重要] インシデント対応を最優先する")
            lines.append("  → 通常タスクはインシデント解決後に実行")
            lines.append("=" * 50)

    except json.JSONDecodeError:
        lines.append("[QUALITY_AUDIT:INCIDENT] active.json の解析エラー")
    except Exception as e:
        # エラーでもセッション開始は続行
        pass

    return lines


def check_quality_audit_weekly_review() -> List[str]:
    """
    Critical Quality Auditor: 週次レビュートリガー

    毎週月曜日にセッションが開始された場合、週次レビューを促す。
    過去1週間の成果・問題・改善点を振り返ることを強制する。

    設計書: /docs/designs/quality-auditor-hook-design.md

    Returns:
        List[str]: 出力行リスト
    """
    lines = []

    # 月曜日（weekday() == 0）にトリガー
    if datetime.now().weekday() == 0:
        lines.append("[QUALITY_AUDIT:WEEKLY] 週次レビュー日（月曜日）")
        lines.append("=" * 50)
        lines.append("  [必須] 以下を実行する:")
        lines.append("  1. /audit を実行して組織プロセスを批判的に検証")
        lines.append("  2. 過去1週間のインシデント・問題を振り返り")
        lines.append("  3. 改善アクションを status/queue/ に登録")
        lines.append("")
        lines.append("  [Critical Quality Auditor 原則]")
        lines.append("  - 楽観を検証する")
        lines.append("  - 「問題なし」は疑え")
        lines.append("  - プロセスの欠陥を指摘する")
        lines.append("=" * 50)

    return lines


def check_quality_audit_recent_reports() -> List[str]:
    """
    Critical Quality Auditor: 直近のブロックレポートをチェック

    過去24時間以内にブロックが発生していた場合、警告を表示する。

    Returns:
        List[str]: 出力行リスト
    """
    lines = []
    reports_path = DATA_PATH / "quality-audit" / "reports"

    if not reports_path.exists():
        return lines

    try:
        # 過去24時間以内のレポートを検索
        now = datetime.now()
        recent_blocks = []

        for report_file in reports_path.glob("*.json"):
            try:
                data = json.loads(report_file.read_text(encoding='utf-8'))
                summary = data.get("summary", {})
                block_count = summary.get("block_count", 0)
                critical_count = summary.get("critical_count", 0)

                if block_count > 0 or critical_count > 0:
                    timestamp_str = data.get("timestamp", "")
                    if timestamp_str:
                        timestamp = datetime.fromisoformat(timestamp_str)
                        if (now - timestamp).total_seconds() < 86400:  # 24時間
                            recent_blocks.append({
                                "target": data.get("target", "不明"),
                                "block_count": block_count,
                                "critical_count": critical_count,
                                "timestamp": timestamp_str,
                            })
            except Exception:
                continue

        if recent_blocks:
            lines.append("[QUALITY_AUDIT:ALERT] 過去24時間以内にブロック発生")
            for block in recent_blocks[:3]:
                lines.append(f"  - {block['target']}: CRITICAL={block['critical_count']}, BLOCK={block['block_count']}")
            lines.append("  → 上記問題が解決されているか確認する")

    except Exception:
        pass

    return lines


def check_pending_analysis() -> List[str]:
    """
    分解待ちキュー（IDEA Input Queue）をチェック（2.22: 自動タスク分解トリガー）

    分解キューに未処理のユーザー入力がある場合に通知する。

    注意: これは「実行待ちタスク」(task_stack.json status=pending)とは別概念。
    - 分解待ちキュー: IDEA Decomposeステップ未処理（このディレクトリ）
    - 実行待ちタスク: 分解済み、ChainCrew実行待ち（check_task_stack_status()で報告）
    """
    lines = []

    if not PENDING_DIR.exists():
        return lines

    pending_files = list(PENDING_DIR.glob("*.json"))

    if not pending_files:
        return lines

    lines.append("[INPUT_QUEUE] 分解待ちキュー")
    lines.append(f"  未処理: {len(pending_files)}件")

    # 最古のファイル情報
    if pending_files:
        try:
            oldest = sorted(pending_files)[0]
            data = json.loads(oldest.read_text(encoding='utf-8'))
            created_at = data.get("created_at", "不明")
            user_input_preview = data.get("user_input", "")[:30]
            if user_input_preview:
                lines.append(f"  最古: {created_at} - \"{user_input_preview}...\"")
        except Exception:
            pass

    return lines


def check_task_stack_status() -> List[str]:
    """
    実行待ちタスク（Execution Queue）をカウント・報告

    task_stack.jsonのstatus=pendingタスクを報告する。

    注意: これは「分解待ちキュー」(pending/ディレクトリ)とは別概念。
    - 分解待ちキュー: IDEA Decomposeステップ未処理（check_pending_analysis()で報告）
    - 実行待ちタスク: 分解済み、ChainCrew実行待ち（この関数）

    issue-20260119_151416: 秘書が「保留中タスク0件」と誤報告した問題への対策
    """
    lines = []
    task_stack_file = DATA_PATH / "tasks" / "task_stack.json"

    if not task_stack_file.exists():
        return lines

    try:
        data = json.loads(task_stack_file.read_text(encoding='utf-8'))
        stack = data.get("stack", [])

        # ステータス別カウント
        pending_count = sum(1 for t in stack if t.get("status") == "pending")
        in_progress_count = sum(1 for t in stack if t.get("status") == "in_progress")

        if pending_count > 0:
            lines.append(f"[EXECUTION_QUEUE] 実行待ちタスク: {pending_count}件")
            # 先頭3件を表示
            pending_tasks = [t for t in stack if t.get("status") == "pending"][:3]
            for t in pending_tasks:
                task_preview = t.get("task", "")[:40]
                flow = t.get("flow_name", "auto")
                task_id = t.get("task_id", "?")
                lines.append(f"  - [{flow}] ({task_id}) {task_preview}...")

        if in_progress_count > 0:
            in_progress_tasks = [t for t in stack if t.get("status") == "in_progress"]
            for t in in_progress_tasks:
                task_preview = t.get("task", "")[:40]
                flow = t.get("flow_name", "auto")
                lines.append(f"[EXECUTION_QUEUE] 実行中: [{flow}] {task_preview}...")

    except Exception:
        pass

    return lines


def auto_process_pending() -> List[str]:
    """
    ペンディング分析を自動処理（2026-01-18: IDEAフロー自動化）
    リトライ機能付き（13.4: タスクキューイング完全自動化）

    セッション開始時にpending/の未処理ファイルを自動処理し、
    task_stackに登録する。

    Returns:
        処理結果のログ行
    """
    import time

    lines = []
    process_script = BASE_PATH / "scripts" / "process_pending_analysis.py"

    if not PENDING_DIR.exists():
        return lines

    pending_files = list(PENDING_DIR.glob("*.json"))
    if not pending_files:
        return lines

    if not process_script.exists():
        lines.append("[PENDING_PROCESS] エラー: process_pending_analysis.py が見つかりません")
        return lines

    lines.append(f"[PENDING_PROCESS] {len(pending_files)}件の自動処理を開始...")

    # リトライ付き処理（13.4）
    last_error = None
    success = False

    for attempt in range(PENDING_PROCESS_MAX_RETRY):
        try:
            python_cmd = get_python_executable()
            result = subprocess.run(
                [python_cmd, str(process_script), "--limit", "5", "--json"],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=str(BASE_PATH)
            )

            if result.returncode == 0:
                try:
                    process_result = json.loads(result.stdout)
                    processed = process_result.get("processed", 0)
                    tasks_registered = process_result.get("tasks_registered", 0)
                    failed = process_result.get("failed", 0)

                    lines.append(f"[PENDING_PROCESS] 完了: {processed}件処理, {tasks_registered}タスク登録")
                    if failed > 0:
                        lines.append(f"[PENDING_PROCESS] 警告: {failed}件失敗")

                    # ChainCrew自動実行トリガー（登録タスクがある場合）
                    if tasks_registered > 0:
                        chaincrew_result = trigger_chaincrew_background()
                        lines.extend(chaincrew_result)

                    success = True
                    break  # 成功したらループ終了

                except json.JSONDecodeError:
                    lines.append("[PENDING_PROCESS] 完了（詳細解析不可）")
                    success = True
                    break
            else:
                last_error = result.stderr.strip()[:100] if result.stderr else "不明なエラー"
                if attempt < PENDING_PROCESS_MAX_RETRY - 1:
                    lines.append(f"[PENDING_PROCESS] 試行{attempt + 1}失敗、リトライ中...")
                    time.sleep(PENDING_PROCESS_RETRY_DELAY)

        except subprocess.TimeoutExpired:
            last_error = "タイムアウト（60秒超過）"
            if attempt < PENDING_PROCESS_MAX_RETRY - 1:
                lines.append(f"[PENDING_PROCESS] 試行{attempt + 1}タイムアウト、リトライ中...")
                time.sleep(PENDING_PROCESS_RETRY_DELAY)
        except Exception as e:
            last_error = str(e)[:80]
            if attempt < PENDING_PROCESS_MAX_RETRY - 1:
                lines.append(f"[PENDING_PROCESS] 試行{attempt + 1}エラー、リトライ中...")
                time.sleep(PENDING_PROCESS_RETRY_DELAY)

    # 最終的に失敗した場合
    if not success:
        lines.append(f"[PENDING_PROCESS:FAILED] 最大{PENDING_PROCESS_MAX_RETRY}回リトライ後も失敗: {last_error}")

    return lines


def trigger_chaincrew_background() -> List[str]:
    """
    ChainCrewをバックグラウンドで起動（2026-01-18: IDEAフロー自動化 Phase 3）

    task_stackからpendingタスクを取得し、別プロセスでclaude_org.pyを起動する。
    セッション開始フックをブロックしないよう、バックグラウンド実行する。

    Returns:
        起動結果のログ行
    """
    lines = []
    claude_org_script = BASE_PATH / "scripts" / "claude_org.py"
    task_stack_file = DATA_PATH / "tasks" / "task_stack.json"

    # task_stackからpendingタスクを取得
    if not task_stack_file.exists():
        lines.append("[CHAINCREW] task_stackが存在しません")
        return lines

    try:
        stack_data = json.loads(task_stack_file.read_text(encoding='utf-8'))
        stack = stack_data.get("stack", [])

        # pending状態のタスクを探す（依存関係チェック付き）
        # task_idからステータスを引くためのマップを構築
        task_status_map = {
            entry.get("task_id"): entry.get("status")
            for entry in stack if entry.get("task_id")
        }

        next_task = None
        for entry in stack:
            if entry.get("status") != "pending":
                continue

            # 依存関係チェック
            context_snapshot = entry.get("context_snapshot", {}) or {}
            dependencies = context_snapshot.get("dependencies", [])

            # 依存タスクが全てcompletedか確認
            deps_satisfied = True
            waiting_deps = []
            for dep_task_id in dependencies:
                dep_status = task_status_map.get(dep_task_id)
                if dep_status != "completed":
                    deps_satisfied = False
                    waiting_deps.append(dep_task_id)

            if not deps_satisfied:
                # 依存関係待ちのタスクはスキップ（ログ出力）
                task_id = entry.get("task_id", "?")
                task_preview = entry.get("task", "")[:30]
                lines.append(f"[CHAINCREW] 依存待ち: ({task_id}) {task_preview}... -> 待機中: {waiting_deps}")
                continue

            # 依存関係が満たされたタスクを採用
            next_task = entry
            break

        if not next_task:
            lines.append("[CHAINCREW] 実行待ちタスクなし")
            return lines

        task = next_task.get("task", "")
        flow_name = next_task.get("flow_name", "auto")
        task_id = next_task.get("task_id", "unknown")

        if not claude_org_script.exists():
            lines.append("[CHAINCREW] エラー: claude_org.py が見つかりません")
            return lines

        # バックグラウンドでclaude_org.pyを起動
        cmd = [
            "python3", str(claude_org_script),
            task,
            "--flow", flow_name,
            "--no-monitor"  # バックグラウンド実行時はモニター不要
        ]

        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(BASE_PATH),
            start_new_session=True  # 親プロセスから独立
        )

        lines.append(f"[CHAINCREW] バックグラウンド起動 (PID: {process.pid})")
        lines.append(f"[CHAINCREW] タスク: {task[:50]}...")
        lines.append(f"[CHAINCREW] フロー: {flow_name}, ID: {task_id}")

    except json.JSONDecodeError:
        lines.append("[CHAINCREW] エラー: task_stack.json の解析に失敗")
    except Exception as e:
        lines.append(f"[CHAINCREW] 起動エラー: {str(e)[:80]}")

    return lines


# SFM-8: status/ファイルサイズ監視
MAX_TOKENS = 18000
CHARS_PER_TOKEN = 4
COMPLETED_DIR = STATUS_PATH / "completed"
QUEUE_DIR = STATUS_PATH / "queue"

# セッションコンテキスト関連（IMPROVE-010対応）
SESSION_DIR = DATA_PATH / "session"


def load_session_context() -> List[str]:
    """
    セッションコンテキストファイルを自動読み込み（IMPROVE-010対応）

    data/session/session_context_*.md を検出し、最新のファイル内容を返す。
    セッション再起動時にコンテキストが失われる問題を解決。

    Returns:
        出力行のリスト（Claudeに注入される）
    """
    lines = []

    try:
        if not SESSION_DIR.exists():
            return lines

        # session_context_*.md パターンのファイルをスキャン
        context_files = list(SESSION_DIR.glob("session_context_*.md"))

        if not context_files:
            return lines

        # 複数ある場合はファイル名の日付順で最新を採用
        # session_context_20260205.md のようなフォーマットを想定
        latest_file = sorted(context_files, key=lambda f: f.name, reverse=True)[0]

        # ファイル内容を読み込み
        content = latest_file.read_text(encoding='utf-8')

        if not content.strip():
            return lines

        # 出力フォーマット
        lines.append("[SESSION_CONTEXT] 前セッションコンテキストを読み込みました")
        lines.append(f"  ファイル: {latest_file.name}")
        lines.append("")
        lines.append("--- セッションコンテキスト開始 ---")
        lines.extend(content.rstrip().split('\n'))
        lines.append("--- セッションコンテキスト終了 ---")

    except Exception as e:
        lines.append(f"[SESSION_CONTEXT:ERROR] コンテキスト読み込み失敗: {str(e)[:50]}")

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
            # 成功ログは出力しない（セッション開始時のノイズを減らす）
            pass
        else:
            error_msg = result.stderr.strip()[:50] if result.stderr else "不明なエラー"
            lines.append(f"[QUEUE_STUB] 生成失敗: {error_msg}")

    except subprocess.TimeoutExpired:
        lines.append("[QUEUE_STUB] タイムアウト（10秒超過）")
    except Exception as e:
        lines.append(f"[QUEUE_STUB] エラー: {str(e)[:50]}")

    return lines


def check_status_file_sizes() -> List[str]:
    """
    status/配下のファイルサイズをチェック（セッション開始時）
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
        lines.append("[STATUS_SIZE_WARN] 以下のファイルがトークン上限を超過:")
        for md_file, rel_path, tokens in oversized_files:
            lines.append(f"  - {rel_path}: {tokens:,}トークン (上限{MAX_TOKENS:,})")

        # queue/pX.md が超過している場合: 完了アイテム移動を試みる（13.5）
        queue_oversized = [f for f in oversized_files if f[0].parent.name == "queue" and f[0].name.startswith("p")]
        if queue_oversized and MOVE_COMPLETED_SCRIPT.exists():
            lines.append("  → queue/超過のため完了アイテム自動移動を試行...")
            auto_move_result = auto_move_completed_items()
            lines.extend(auto_move_result)

        # completed/*.md が超過している場合: 警告のみ（週別分割は複雑なため手動推奨）
        completed_oversized = [f for f in oversized_files if f[0].parent.name == "completed"]
        if completed_oversized:
            lines.append("  → completed/超過: python3 scripts/status_manager/migrate_completed.py を実行推奨")

    return lines


def auto_move_completed_items() -> List[str]:
    """
    queue/p*.md から完了アイテムを closed/ に自動移動（13.6）

    Returns:
        処理結果のログ行
    """
    lines = []

    if not MOVE_COMPLETED_SCRIPT.exists():
        lines.append("    [AUTO_MOVE] move_completed_items.py が見つかりません")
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
            if "移動（完了）:" in output:
                for line in output.split("\n"):
                    if "移動（完了）:" in line or "移動（断念）:" in line or "削除（ゴミ）:" in line:
                        lines.append(f"    [AUTO_MOVE] {line.strip()}")
            else:
                lines.append("    [AUTO_MOVE] 移動対象なし")
        else:
            error_msg = result.stderr.strip()[:50] if result.stderr else "不明なエラー"
            lines.append(f"    [AUTO_MOVE] 失敗: {error_msg}")

    except subprocess.TimeoutExpired:
        lines.append("    [AUTO_MOVE] タイムアウト（30秒超過）")
    except Exception as e:
        lines.append(f"    [AUTO_MOVE] エラー: {str(e)[:50]}")

    return lines


def export_project_root_to_claude_env():
    """
    PROJECT_ROOT を CLAUDE_ENV_FILE に書き込む

    これにより、後続のフックやBashコマンドで $PROJECT_ROOT 変数が使用可能になる。
    カレントディレクトリが変わっても、フックスクリプトが正しいパスで実行される。
    """
    claude_env_file = os.environ.get("CLAUDE_ENV_FILE")
    if claude_env_file:
        try:
            with open(claude_env_file, "a") as f:
                f.write(f'export PROJECT_ROOT="{BASE_PATH}"\n')
        except Exception:
            pass  # 書き込み失敗してもセッション開始は続行


def format_time() -> str:
    """現在時刻をHH:MM:SS形式で返す"""
    return datetime.now().strftime("%H:%M:%S")


def start_hidden_message_monitor() -> List[str]:
    """
    HiddenMessageMonitorを起動（IMPROVE-015対応）

    セッションIDを生成し、CLAUDE_ENV_FILEに書き込んでから
    モニターをバックグラウンドで起動する。

    Returns:
        出力行のリスト
    """
    import uuid

    lines = []

    if not HIDDEN_MESSAGE_MONITOR_AVAILABLE:
        return lines

    try:
        # セッションIDを生成（タイムスタンプ + UUID短縮形）
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        short_uuid = str(uuid.uuid4())[:8]
        session_id = f"session_{timestamp}_{short_uuid}"

        # バリデーション
        validate_session_id(session_id)

        # CLAUDE_ENV_FILE に書き込み（後続フックで使用可能にする）
        claude_env_file = os.environ.get("CLAUDE_ENV_FILE")
        if claude_env_file:
            try:
                with open(claude_env_file, "a") as f:
                    f.write(f'export CHAINCREW_SESSION_ID="{session_id}"\n')
            except Exception:
                pass  # 書き込み失敗しても続行

        # .session/current.json にもsession_idを同期（monitor.sh自動検出用）
        # BUG-036: ファイルが無ければ作成（Single Source of Truth保証）
        session_file = BASE_PATH / ".session" / "current.json"
        try:
            session_file.parent.mkdir(parents=True, exist_ok=True)
            if session_file.exists():
                with open(session_file, "r") as f:
                    session_data = json.load(f)
            else:
                session_data = {}
            # session_idを更新（ログファイル名と一致させる）
            session_data["session_id"] = session_id
            session_data["updated_at"] = datetime.now().isoformat()
            with open(session_file, "w") as f:
                json.dump(session_data, f, indent=2)
        except Exception:
            pass  # 失敗しても続行

        # モニターをバックグラウンドで起動
        process = start_monitor_background(
            session_id=session_id,
            priority_filter='HIGH,MEDIUM'
        )

        if process:
            lines.append(f"[MONITOR] HiddenMessageMonitor起動 (PID: {process.pid})")
            lines.append(f"[MONITOR] セッションID: {session_id}")
        else:
            lines.append("[MONITOR:WARN] HiddenMessageMonitor起動失敗")

        # セッション開始時に監視コマンドを自動表示（UX-004v2）
        lines.append("")
        lines.append(f"[MONITOR-CMD] 別ターミナルで: cd {BASE_PATH} && ./monitor.sh")

    except SessionIdValidationError as e:
        lines.append(f"[MONITOR:ERROR] セッションIDバリデーションエラー: {e}")
    except Exception as e:
        lines.append(f"[MONITOR:ERROR] 起動エラー: {str(e)[:50]}")

    return lines


def main():
    """メイン処理 - stdoutに出力"""
    import time
    start_time = time.time()

    # PROJECT_ROOT を CLAUDE_ENV_FILE に書き込む（最優先）
    export_project_root_to_claude_env()

    # HiddenMessageMonitorを起動（IMPROVE-015対応）
    monitor_result = start_hidden_message_monitor()

    # ログ開始（オプション）
    log_id = None
    if HOOK_LOGGER_AVAILABLE:
        try:
            logger = get_logger()
            log_id = logger.start("SessionStart", "scripts/hooks/session_start.py")
        except Exception:
            pass

    # task_stack.json と current.md の同期（不整合解消）
    try:
        sys.path.insert(0, str(BASE_PATH / "scripts"))
        from task_stack_manager import TaskStackManager
        mgr = TaskStackManager()
        synced = mgr.sync_current_md()
        # 同期があった場合のみログに記録（出力はしない）
    except Exception:
        pass  # 同期失敗してもセッション開始は続行

    # queue.md スタブを動的生成（SFM-12.3対応）
    queue_stub_result = generate_queue_stub()
    # エラー時のみ出力

    output = []
    checks = []

    # 仕様書準拠: [HOOK-FIRED] hook=..., trigger=...
    output.append(f"[HOOK-FIRED] hook=session_start, trigger=session-init")

    # HiddenMessageMonitor起動結果（IMPROVE-015対応）
    if monitor_result:
        output.extend(monitor_result)
        output.append("")
        has_error = any("[MONITOR:ERROR]" in line for line in monitor_result)
        has_warn = any("[MONITOR:WARN]" in line for line in monitor_result)
        checks.append({
            "name": "hidden_message_monitor",
            "passed": not (has_error or has_warn),
            "severity": "error" if has_error else ("warning" if has_warn else "info"),
            "message": "HiddenMessageMonitor起動完了" if not (has_error or has_warn) else "起動失敗"
        })

    # キュー整合性チェック（BUG-014対応）
    if QUEUE_CONSISTENCY_AVAILABLE:
        try:
            consistency_result = check_queue_consistency()
            if consistency_result:
                output.extend(consistency_result)
                output.append("")
                # エラー有無でcheckステータスを決定
                has_error = any("[QUEUE_CONSISTENCY:ERROR]" in line for line in consistency_result)
                has_repair = any("[QUEUE_REPAIR]" in line for line in consistency_result)
                has_warn = any("[QUEUE_WARN]" in line for line in consistency_result)
                checks.append({
                    "name": "queue_consistency",
                    "passed": not has_error,
                    "severity": "error" if has_error else ("warning" if (has_repair or has_warn) else "info"),
                    "message": "キュー整合性チェック完了"
                })
        except Exception as e:
            output.append(f"[QUEUE_CONSISTENCY:ERROR] チェック失敗: {str(e)[:50]}")
            output.append("")
            checks.append({
                "name": "queue_consistency",
                "passed": False,
                "severity": "error",
                "message": f"チェック失敗: {str(e)[:30]}"
            })

    # テストモード状態チェック（T2.1統合）
    test_mode_status = check_test_mode_status()
    if test_mode_status:
        output.extend(test_mode_status)
        checks.append({"name": "test_mode_status", "passed": True, "severity": "info", "message": "テストモード実行中"})

    # クラッシュリカバリーチェック（CRITICAL-005対応）
    if CHECKPOINT_AVAILABLE:
        try:
            checkpoint_mgr = get_checkpoint_manager()
            recovery_summary = checkpoint_mgr.get_recovery_summary()
            if recovery_summary:
                output.append("[RECOVERY] 前回セッションの中断を検出")
                output.append(f"  - 最終チェックポイント: {recovery_summary.get('timestamp', '不明')}")
                if recovery_summary.get('current_task'):
                    output.append(f"  - 未完了タスク: {recovery_summary['current_task']}")
                if recovery_summary.get('modified_files_count', 0) > 0:
                    output.append(f"  - 変更済みファイル: {recovery_summary['modified_files_count']}件")
                    for f in recovery_summary.get('modified_files', [])[:3]:
                        output.append(f"    - {f}")
                if recovery_summary.get('last_tool'):
                    output.append(f"  - 最終操作: {recovery_summary['last_tool']}")
                output.append("  → 状態を復元しました。継続してください。")
                output.append("")
                checks.append({"name": "crash_recovery", "passed": True, "severity": "warning", "message": "前回セッション中断検出"})
            else:
                # クラッシュなし - 古いチェックポイントをクリーンアップ
                checkpoint_mgr.cleanup_old_checkpoints()
        except Exception:
            pass  # リカバリーチェック失敗してもセッション開始は続行

    # タスク進捗復元（IMPROVE-002対応）
    if PROGRESS_TRACKER_AVAILABLE:
        try:
            tracker = get_progress_tracker()
            progress_lines = tracker.format_for_session_start()
            if progress_lines:
                output.extend(progress_lines)
                output.append("")
                checks.append({"name": "task_progress", "passed": True, "severity": "info", "message": "進捗情報表示"})
        except Exception:
            pass  # 進捗チェック失敗してもセッション開始は続行

    # queue.md スタブ生成エラーがあれば出力
    if queue_stub_result:
        output.extend(queue_stub_result)
        output.append("")
        checks.append({"name": "queue_stub", "passed": False, "severity": "warning"})

    # セッションコンテキスト読み込み（IMPROVE-010対応）
    session_context = load_session_context()
    if session_context:
        output.extend(session_context)
        output.append("")
        # エラー有無でcheckステータスを決定
        has_error = any("[SESSION_CONTEXT:ERROR]" in line for line in session_context)
        checks.append({
            "name": "session_context",
            "passed": not has_error,
            "severity": "error" if has_error else "info",
            "message": "コンテキスト読み込みエラー" if has_error else "前セッションコンテキスト読み込み"
        })

    # ミッション
    output.extend(check_mission())
    output.append("")
    checks.append({"name": "mission_check", "passed": True, "severity": "info"})

    # 違反履歴自動注入（新規追加）
    violations = check_violation_history()
    if violations:
        output.extend(violations)
        output.append("")
        checks.append({"name": "violation_history", "passed": True, "severity": "warning", "message": f"{len(violations)}件表示"})

    # 重要警告
    warnings = check_critical_warnings()
    if warnings:
        output.extend(warnings)
        output.append("")
        checks.append({"name": "critical_warnings", "passed": True, "severity": "warning"})

    # 直近インシデント
    incidents = check_recent_incidents()
    if incidents:
        output.extend(incidents)
        output.append("")
        checks.append({"name": "recent_incidents", "passed": True, "severity": "warning"})

    # 未完了タスク
    pending = check_pending_tasks()
    if pending:
        output.extend(pending)
        output.append("")
        checks.append({"name": "pending_tasks", "passed": True, "severity": "info"})

    # 分解待ちキュー（IDEA Input Queue）チェック
    pending_analysis = check_pending_analysis()
    if pending_analysis:
        output.extend(pending_analysis)
        output.append("")
        checks.append({"name": "input_queue", "passed": True, "severity": "info"})

        # 自動処理実行（2026-01-18: IDEAフロー自動化）
        auto_process_result = auto_process_pending()
        if auto_process_result:
            output.extend(auto_process_result)
            output.append("")
            checks.append({"name": "auto_process_pending", "passed": True, "severity": "info"})

    # 実行待ちタスク（Execution Queue）チェック - issue-20260119_151416対策
    execution_queue = check_task_stack_status()
    if execution_queue:
        output.extend(execution_queue)
        output.append("")
        checks.append({"name": "execution_queue", "passed": True, "severity": "info"})

    # status/ファイルサイズチェック（SFM-8追加）
    size_warnings = check_status_file_sizes()
    if size_warnings:
        output.extend(size_warnings)
        output.append("")
        checks.append({"name": "status_file_size", "passed": False, "severity": "warning"})

    # ドキュメント鮮度チェック（IMPROVE-008追加）
    freshness_warnings = check_document_freshness()
    if freshness_warnings:
        output.extend(freshness_warnings)
        output.append("")
        has_obsolete = any("[FRESHNESS:OBSOLETE]" in line for line in freshness_warnings)
        checks.append({
            "name": "document_freshness",
            "passed": not has_obsolete,
            "severity": "warning" if has_obsolete else "info",
            "message": "陳腐化ドキュメントあり" if has_obsolete else "鮮度チェック完了"
        })

    # リモート状態
    stale = check_state_staleness()
    if stale:
        output.extend(stale)
        output.append("")
        checks.append({"name": "state_staleness", "passed": True, "severity": "info"})

    # 未同期記事
    unsync = check_unsync_articles()
    if unsync:
        output.extend(unsync)
        output.append("")

    # プラットフォーム戦略リマインダー
    platform_strategy = check_platform_strategy()
    if platform_strategy:
        output.extend(platform_strategy)
        output.append("")

    # === Critical Quality Auditor チェック (Phase 2: BC-006) ===

    # インシデント状態チェック（最優先）
    bc_incidents = check_quality_audit_incident_status()
    if bc_incidents:
        output.extend(bc_incidents)
        output.append("")
        checks.append({"name": "quality_audit_incidents", "passed": False, "severity": "critical", "message": "アクティブインシデントあり"})

    # 週次レビュートリガー（月曜日）
    bc_weekly = check_quality_audit_weekly_review()
    if bc_weekly:
        output.extend(bc_weekly)
        output.append("")
        checks.append({"name": "quality_audit_weekly", "passed": True, "severity": "warning", "message": "週次レビュー日"})

    # 直近ブロックレポートチェック
    bc_recent = check_quality_audit_recent_reports()
    if bc_recent:
        output.extend(bc_recent)
        output.append("")
        checks.append({"name": "quality_audit_recent_blocks", "passed": False, "severity": "warning", "message": "直近ブロックあり"})

    # フック完了時間計算
    duration_ms = int((time.time() - start_time) * 1000)
    passed_checks = sum(1 for c in checks if c.get("passed", False))
    total_checks = len(checks)

    # 仕様書準拠: [HOOK-SUCCESS] hook=..., checks_passed=..., duration=...
    output.append(f"[HOOK-SUCCESS] hook=session_start, checks_passed={passed_checks}/{total_checks}, duration={duration_ms}ms")

    # stdoutに出力（Claudeのコンテキストに追加される）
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
            log_hook_error("SessionStart", "session_start.py", e, os.getcwd())
        else:
            print(f"[HOOK FAILSAFE] session_start.py エラー: {e}", file=sys.stderr)
        sys.exit(0)  # ブロックしない
