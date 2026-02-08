#!/usr/bin/env python3
"""
ChainCrew Problem Detector - 自己問題発見・タスク自動生成

ChainCrewが自ら問題を発見し、タスクを自動生成する機能。
定期実行またはオンデマンドで問題を検出し、IDEAフローにキュー登録する。

検出対象:
1. システム健全性 - プロセス停止、ポート競合、ディスク容量
2. 実行品質 - 高失敗率、タイムアウト頻発、空出力多発
3. ファイル整合性 - 設定欠損、循環参照、古いファイル
4. ワークフロー異常 - 滞留タスク、Gate審査停滞、未処理キュー
5. コード品質 - 未使用関数、TODO放置、テスト不足

使用方法:
    # 全検査
    python3 scripts/chaincrew/problem_detector.py

    # カテゴリ指定
    python3 scripts/chaincrew/problem_detector.py --category system

    # 自動キュー登録
    python3 scripts/chaincrew/problem_detector.py --auto-queue

    # JSON出力
    python3 scripts/chaincrew/problem_detector.py --json

バージョン: 1.0.0
更新日: 2026-01-18
"""

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass, asdict, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Any, Callable
import hashlib

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
sys.path.insert(0, str(BASE_PATH))

# 内部モジュールのインポート
try:
    from scripts.report_issue import report_issue, SEVERITY_TO_PRIORITY
except ImportError:
    report_issue = None
    SEVERITY_TO_PRIORITY = {
        "critical": "P0",
        "high": "P0",
        "medium": "P1",
        "low": "P2",
    }


# =============================================================================
# 定数・設定
# =============================================================================

# 検出カテゴリ
class DetectionCategory(Enum):
    SYSTEM = "system"           # システム健全性
    EXECUTION = "execution"     # 実行品質
    FILE = "file"               # ファイル整合性
    WORKFLOW = "workflow"       # ワークフロー異常
    CODE = "code"               # コード品質


# 重大度
class Severity(Enum):
    CRITICAL = "critical"   # システム停止レベル → P0
    HIGH = "high"           # 機能不全 → P0
    MEDIUM = "medium"       # 改善必要 → P1
    LOW = "low"             # 軽微 → P2


# 閾値設定
THRESHOLDS = {
    "failure_rate_high": 50,        # 失敗率50%以上で警告
    "failure_rate_critical": 80,    # 失敗率80%以上で重大
    "timeout_count_warn": 3,        # タイムアウト3回以上で警告
    "empty_output_warn": 5,         # 空出力5回以上で警告
    "pending_task_warn_hours": 24,  # 24時間以上滞留で警告
    "pending_task_critical_hours": 72,  # 72時間以上で重大
    "disk_usage_warn": 80,          # ディスク使用率80%以上で警告
    "disk_usage_critical": 95,      # 95%以上で重大
    "stale_file_days": 30,          # 30日以上更新なしで警告
    "test_coverage_warn": 60,       # カバレッジ60%未満で警告
}

# ディレクトリパス
DIRS = {
    "logs": BASE_PATH / "logs",
    "outputs": BASE_PATH / "outputs",
    "data": BASE_PATH / "data",
    "agents": BASE_PATH / "agents",
    "config": BASE_PATH / "config",
    "scripts": BASE_PATH / "scripts",
    "tests": BASE_PATH / "tests",
    "pending_tasks": BASE_PATH / "data" / "tasks" / "pending",
    "chaincrew_state": BASE_PATH / "demo" / "chaincrew-state.json",
}


# =============================================================================
# データクラス
# =============================================================================

@dataclass
class Problem:
    """検出された問題"""
    id: str                          # 問題ID（ハッシュ）
    category: str                    # 検出カテゴリ
    severity: str                    # 重大度
    title: str                       # 問題タイトル
    description: str                 # 詳細説明
    evidence: Dict[str, Any]         # 根拠データ
    suggested_action: str            # 推奨対応
    detected_at: str                 # 検出日時
    auto_fixable: bool = False       # 自動修正可能か
    related_files: List[str] = field(default_factory=list)  # 関連ファイル


@dataclass
class DetectionResult:
    """検出結果全体"""
    timestamp: str
    total_checks: int
    problems_found: int
    problems: List[Problem]
    summary: Dict[str, int]          # カテゴリ別件数


# =============================================================================
# 問題検出器
# =============================================================================

class ProblemDetector:
    """問題検出のメインクラス"""

    def __init__(self):
        self.problems: List[Problem] = []
        self.checks_run = 0

    def run_all(self, categories: Optional[List[str]] = None) -> DetectionResult:
        """
        全検査を実行

        Args:
            categories: 検査するカテゴリ（Noneで全カテゴリ）

        Returns:
            DetectionResult: 検出結果
        """
        self.problems = []
        self.checks_run = 0

        # カテゴリ別の検査メソッド
        detectors: Dict[str, Callable] = {
            DetectionCategory.SYSTEM.value: self._detect_system_problems,
            DetectionCategory.EXECUTION.value: self._detect_execution_problems,
            DetectionCategory.FILE.value: self._detect_file_problems,
            DetectionCategory.WORKFLOW.value: self._detect_workflow_problems,
            DetectionCategory.CODE.value: self._detect_code_problems,
        }

        # 実行するカテゴリを決定
        target_categories = categories or list(detectors.keys())

        # 検査実行
        for category in target_categories:
            if category in detectors:
                detectors[category]()

        # 結果をまとめる
        summary = {}
        for cat in DetectionCategory:
            count = len([p for p in self.problems if p.category == cat.value])
            summary[cat.value] = count

        return DetectionResult(
            timestamp=datetime.now().isoformat(),
            total_checks=self.checks_run,
            problems_found=len(self.problems),
            problems=self.problems,
            summary=summary
        )

    def _add_problem(
        self,
        category: DetectionCategory,
        severity: Severity,
        title: str,
        description: str,
        evidence: Dict[str, Any],
        suggested_action: str,
        auto_fixable: bool = False,
        related_files: Optional[List[str]] = None
    ):
        """問題を追加"""
        # ユニークIDを生成
        content = f"{category.value}:{title}:{description}"
        problem_id = hashlib.sha256(content.encode()).hexdigest()[:8]

        problem = Problem(
            id=problem_id,
            category=category.value,
            severity=severity.value,
            title=title,
            description=description,
            evidence=evidence,
            suggested_action=suggested_action,
            detected_at=datetime.now().isoformat(),
            auto_fixable=auto_fixable,
            related_files=related_files or []
        )
        self.problems.append(problem)

    # -------------------------------------------------------------------------
    # システム健全性チェック
    # -------------------------------------------------------------------------

    def _detect_system_problems(self):
        """システム健全性の問題を検出"""
        self._check_chaincrew_process()
        self._check_disk_usage()
        self._check_port_availability()

    def _check_chaincrew_process(self):
        """ChainCrewプロセスの状態をチェック"""
        self.checks_run += 1

        pid_file = BASE_PATH / "tmp" / "chaincrew_monitor.pid"

        if not pid_file.exists():
            # PIDファイルがない = モニターが起動していない
            # これは問題とは限らない（意図的に停止している可能性）
            return

        try:
            pid = int(pid_file.read_text().strip())
            # プロセス存在確認
            result = subprocess.run(
                ["ps", "-p", str(pid)],
                capture_output=True,
                text=True
            )
            if result.returncode != 0:
                self._add_problem(
                    category=DetectionCategory.SYSTEM,
                    severity=Severity.HIGH,
                    title="ChainCrewモニタープロセス停止",
                    description=f"PIDファイル({pid})は存在するが、プロセスが見つからない。古いPIDファイルの可能性。",
                    evidence={"pid": pid, "pid_file": str(pid_file)},
                    suggested_action="モニターを再起動するか、古いPIDファイルを削除",
                    auto_fixable=True,
                    related_files=[str(pid_file)]
                )
        except (ValueError, OSError) as e:
            self._add_problem(
                category=DetectionCategory.SYSTEM,
                severity=Severity.MEDIUM,
                title="PIDファイル読み取りエラー",
                description=f"ChainCrewモニターのPIDファイルを読み取れない: {e}",
                evidence={"error": str(e)},
                suggested_action="PIDファイルを確認・再作成"
            )

    def _check_disk_usage(self):
        """ディスク使用率をチェック"""
        self.checks_run += 1

        try:
            # macOS/Linux対応
            result = subprocess.run(
                ["df", "-h", str(BASE_PATH)],
                capture_output=True,
                text=True
            )
            if result.returncode == 0:
                lines = result.stdout.strip().split("\n")
                if len(lines) >= 2:
                    # 使用率を抽出（例: "75%"）
                    parts = lines[1].split()
                    for part in parts:
                        if part.endswith("%"):
                            usage = int(part[:-1])
                            if usage >= THRESHOLDS["disk_usage_critical"]:
                                self._add_problem(
                                    category=DetectionCategory.SYSTEM,
                                    severity=Severity.CRITICAL,
                                    title="ディスク容量危険",
                                    description=f"ディスク使用率が{usage}%に達している。即座に対応が必要。",
                                    evidence={"usage_percent": usage, "threshold": THRESHOLDS["disk_usage_critical"]},
                                    suggested_action="不要なログ・キャッシュを削除"
                                )
                            elif usage >= THRESHOLDS["disk_usage_warn"]:
                                self._add_problem(
                                    category=DetectionCategory.SYSTEM,
                                    severity=Severity.MEDIUM,
                                    title="ディスク容量警告",
                                    description=f"ディスク使用率が{usage}%。整理を検討。",
                                    evidence={"usage_percent": usage, "threshold": THRESHOLDS["disk_usage_warn"]},
                                    suggested_action="古いログ・出力ファイルの整理"
                                )
                            break
        except Exception:
            pass  # ディスクチェックに失敗しても続行

    def _check_port_availability(self):
        """ポートの競合をチェック"""
        self.checks_run += 1

        port_file = BASE_PATH / "demo" / ".chaincrew-port"
        if port_file.exists():
            try:
                port = int(port_file.read_text().strip())
                # ポートが使用中かチェック
                import socket
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                result = sock.connect_ex(('localhost', port))
                sock.close()

                if result != 0:
                    # 接続できない = ポートが開いていない
                    # モニターが停止している可能性
                    pass  # _check_chaincrew_processで検出済み
            except (ValueError, OSError):
                pass

    # -------------------------------------------------------------------------
    # 実行品質チェック
    # -------------------------------------------------------------------------

    def _detect_execution_problems(self):
        """実行品質の問題を検出"""
        self._check_failure_rate()
        self._check_timeout_frequency()
        self._check_empty_outputs()

    def _check_failure_rate(self):
        """タスク失敗率をチェック"""
        self.checks_run += 1

        state_file = DIRS["chaincrew_state"]
        if not state_file.exists():
            return

        try:
            state = json.loads(state_file.read_text())
            tasks = state.get("tasks", [])

            if len(tasks) < 5:
                return  # サンプル数が少なすぎる

            # 直近20件の失敗率を計算
            recent_tasks = tasks[-20:]
            failed = sum(1 for t in recent_tasks if t.get("status") == "failed")
            rate = (failed / len(recent_tasks)) * 100

            if rate >= THRESHOLDS["failure_rate_critical"]:
                self._add_problem(
                    category=DetectionCategory.EXECUTION,
                    severity=Severity.CRITICAL,
                    title="タスク失敗率が危険水準",
                    description=f"直近{len(recent_tasks)}件中{failed}件が失敗（{rate:.0f}%）。システム全体の問題の可能性。",
                    evidence={"failure_rate": rate, "failed_count": failed, "total": len(recent_tasks)},
                    suggested_action="失敗タスクのログを分析し、共通原因を特定"
                )
            elif rate >= THRESHOLDS["failure_rate_high"]:
                self._add_problem(
                    category=DetectionCategory.EXECUTION,
                    severity=Severity.HIGH,
                    title="タスク失敗率が高い",
                    description=f"直近{len(recent_tasks)}件中{failed}件が失敗（{rate:.0f}%）。",
                    evidence={"failure_rate": rate, "failed_count": failed, "total": len(recent_tasks)},
                    suggested_action="失敗パターンを分析"
                )
        except (json.JSONDecodeError, OSError):
            pass

    def _check_timeout_frequency(self):
        """タイムアウト頻度をチェック"""
        self.checks_run += 1

        state_file = DIRS["chaincrew_state"]
        if not state_file.exists():
            return

        try:
            state = json.loads(state_file.read_text())
            tasks = state.get("tasks", [])

            # タイムアウトしたタスクをカウント
            timeout_tasks = [
                t for t in tasks[-20:]
                if "timeout" in str(t.get("error", "")).lower()
            ]

            if len(timeout_tasks) >= THRESHOLDS["timeout_count_warn"]:
                self._add_problem(
                    category=DetectionCategory.EXECUTION,
                    severity=Severity.MEDIUM,
                    title="タイムアウト多発",
                    description=f"直近20件中{len(timeout_tasks)}件がタイムアウト。処理時間の見直しが必要。",
                    evidence={"timeout_count": len(timeout_tasks)},
                    suggested_action="タイムアウト設定の見直しまたはタスク分割"
                )
        except (json.JSONDecodeError, OSError):
            pass

    def _check_empty_outputs(self):
        """空出力の頻度をチェック"""
        self.checks_run += 1

        outputs_dir = DIRS["outputs"] / "tasks"
        if not outputs_dir.exists():
            return

        # 直近の出力ディレクトリをチェック
        try:
            output_dirs = sorted(outputs_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)[:20]
            empty_count = 0

            for d in output_dirs:
                if d.is_dir():
                    # 出力ファイルが空かチェック
                    output_files = list(d.glob("*.md")) + list(d.glob("*.txt"))
                    if not output_files:
                        empty_count += 1
                    else:
                        # ファイルがあっても中身が空の場合
                        for f in output_files:
                            if f.stat().st_size < 50:  # 50バイト未満は実質空
                                empty_count += 1
                                break

            if empty_count >= THRESHOLDS["empty_output_warn"]:
                self._add_problem(
                    category=DetectionCategory.EXECUTION,
                    severity=Severity.MEDIUM,
                    title="空出力が多発",
                    description=f"直近{len(output_dirs)}件中{empty_count}件が空出力。エージェントの応答品質に問題がある可能性。",
                    evidence={"empty_count": empty_count, "total": len(output_dirs)},
                    suggested_action="EmptyOutputHandlerのログを確認し、原因を特定"
                )
        except OSError:
            pass

    # -------------------------------------------------------------------------
    # ファイル整合性チェック
    # -------------------------------------------------------------------------

    def _detect_file_problems(self):
        """ファイル整合性の問題を検出"""
        self._check_missing_configs()
        self._check_stale_files()
        self._check_agent_definitions()

    def _check_missing_configs(self):
        """必須設定ファイルの欠損をチェック"""
        self.checks_run += 1

        required_configs = [
            DIRS["config"] / "chaincrew_character.json",
            DIRS["config"] / "forbidden_patterns.json",
            DIRS["config"] / "rules" / "strategy_keywords.json",
        ]

        for config_path in required_configs:
            if not config_path.exists():
                self._add_problem(
                    category=DetectionCategory.FILE,
                    severity=Severity.HIGH,
                    title=f"設定ファイル欠損: {config_path.name}",
                    description=f"必須設定ファイル {config_path} が見つからない。",
                    evidence={"path": str(config_path)},
                    suggested_action="設定ファイルを復元またはテンプレートから作成",
                    related_files=[str(config_path)]
                )

    def _check_stale_files(self):
        """古いファイルをチェック"""
        self.checks_run += 1

        threshold_date = datetime.now() - timedelta(days=THRESHOLDS["stale_file_days"])
        stale_files = []

        # ログディレクトリの古いファイル
        logs_dir = DIRS["logs"]
        if logs_dir.exists():
            for log_file in logs_dir.rglob("*.json"):
                try:
                    mtime = datetime.fromtimestamp(log_file.stat().st_mtime)
                    if mtime < threshold_date:
                        stale_files.append(str(log_file))
                except OSError:
                    pass

        if len(stale_files) > 50:
            self._add_problem(
                category=DetectionCategory.FILE,
                severity=Severity.LOW,
                title="古いログファイルが多数",
                description=f"{THRESHOLDS['stale_file_days']}日以上前のログファイルが{len(stale_files)}件ある。ディスク容量を圧迫している可能性。",
                evidence={"count": len(stale_files), "sample": stale_files[:5]},
                suggested_action="古いログファイルをアーカイブまたは削除",
                auto_fixable=True
            )

    def _check_agent_definitions(self):
        """エージェント定義の整合性をチェック"""
        self.checks_run += 1

        agents_dir = DIRS["agents"]
        if not agents_dir.exists():
            self._add_problem(
                category=DetectionCategory.FILE,
                severity=Severity.CRITICAL,
                title="エージェントディレクトリ欠損",
                description="agents/ ディレクトリが存在しない。ChainCrewが動作不能。",
                evidence={"path": str(agents_dir)},
                suggested_action="agents/ディレクトリを復元"
            )
            return

        # 必須エージェントの確認
        required_agents = [
            "secretary.md",
            "ceo.md",
            "resource-allocator.md",
            "copywriter.md",
            "editor.md",
        ]

        for agent_name in required_agents:
            agent_path = agents_dir / agent_name
            if not agent_path.exists():
                self._add_problem(
                    category=DetectionCategory.FILE,
                    severity=Severity.HIGH,
                    title=f"必須エージェント欠損: {agent_name}",
                    description=f"必須エージェント定義 {agent_path} が見つからない。",
                    evidence={"agent": agent_name, "path": str(agent_path)},
                    suggested_action="エージェント定義ファイルを復元",
                    related_files=[str(agent_path)]
                )

    # -------------------------------------------------------------------------
    # ワークフロー異常チェック
    # -------------------------------------------------------------------------

    def _detect_workflow_problems(self):
        """ワークフローの問題を検出"""
        self._check_pending_tasks()
        self._check_pending_analysis()
        self._check_stuck_tasks()

    def _check_pending_tasks(self):
        """滞留タスクをチェック"""
        self.checks_run += 1

        pending_dir = DIRS["pending_tasks"]
        if not pending_dir.exists():
            return

        now = datetime.now()
        critical_tasks = []
        warn_tasks = []

        for task_file in pending_dir.glob("*.json"):
            try:
                task = json.loads(task_file.read_text())
                created_at = task.get("created_at", "")
                if created_at:
                    created_dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                    # タイムゾーンを除去して比較
                    created_dt = created_dt.replace(tzinfo=None)
                    age_hours = (now - created_dt).total_seconds() / 3600

                    if age_hours >= THRESHOLDS["pending_task_critical_hours"]:
                        critical_tasks.append({
                            "file": task_file.name,
                            "age_hours": round(age_hours),
                            "id": task.get("id", "unknown")
                        })
                    elif age_hours >= THRESHOLDS["pending_task_warn_hours"]:
                        warn_tasks.append({
                            "file": task_file.name,
                            "age_hours": round(age_hours),
                            "id": task.get("id", "unknown")
                        })
            except (json.JSONDecodeError, OSError, ValueError):
                pass

        if critical_tasks:
            self._add_problem(
                category=DetectionCategory.WORKFLOW,
                severity=Severity.HIGH,
                title=f"長期滞留タスク: {len(critical_tasks)}件",
                description=f"{THRESHOLDS['pending_task_critical_hours']}時間以上滞留しているタスクがある。処理が止まっている可能性。",
                evidence={"tasks": critical_tasks},
                suggested_action="滞留原因を調査し、処理を再開"
            )

        if warn_tasks:
            self._add_problem(
                category=DetectionCategory.WORKFLOW,
                severity=Severity.MEDIUM,
                title=f"滞留タスク警告: {len(warn_tasks)}件",
                description=f"{THRESHOLDS['pending_task_warn_hours']}時間以上滞留しているタスクがある。",
                evidence={"tasks": warn_tasks},
                suggested_action="タスクの優先度を見直し"
            )

    def _check_pending_analysis(self):
        """未処理の分析キューをチェック"""
        self.checks_run += 1

        pending_dir = DIRS["pending_tasks"]
        if not pending_dir.exists():
            return

        pending_count = len(list(pending_dir.glob("*.json")))

        if pending_count > 10:
            self._add_problem(
                category=DetectionCategory.WORKFLOW,
                severity=Severity.MEDIUM,
                title=f"未処理キュー蓄積: {pending_count}件",
                description=f"IDEAフローの未処理キューが{pending_count}件蓄積している。",
                evidence={"count": pending_count},
                suggested_action="python3 scripts/process_pending_analysis.py で処理"
            )

    def _check_stuck_tasks(self):
        """停滞タスクをチェック（in_progressのまま長時間）"""
        self.checks_run += 1

        state_file = DIRS["chaincrew_state"]
        if not state_file.exists():
            return

        try:
            state = json.loads(state_file.read_text())
            current_task = state.get("current_task", {})

            if current_task and current_task.get("status") == "in_progress":
                started_at = current_task.get("started_at", "")
                if started_at:
                    started_dt = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
                    started_dt = started_dt.replace(tzinfo=None)
                    age_hours = (datetime.now() - started_dt).total_seconds() / 3600

                    if age_hours >= 2:  # 2時間以上
                        self._add_problem(
                            category=DetectionCategory.WORKFLOW,
                            severity=Severity.HIGH,
                            title="タスク停滞検出",
                            description=f"タスクが{age_hours:.1f}時間in_progress状態。処理がハングしている可能性。",
                            evidence={
                                "task_id": current_task.get("id"),
                                "age_hours": round(age_hours, 1),
                                "task_description": current_task.get("description", "")[:100]
                            },
                            suggested_action="タスクをキャンセルして再実行"
                        )
        except (json.JSONDecodeError, OSError, ValueError):
            pass

    # -------------------------------------------------------------------------
    # コード品質チェック
    # -------------------------------------------------------------------------

    def _detect_code_problems(self):
        """コード品質の問題を検出"""
        self._check_todo_comments()
        self._check_test_coverage()

    def _check_todo_comments(self):
        """TODO/FIXMEコメントの放置をチェック"""
        self.checks_run += 1

        scripts_dir = DIRS["scripts"]
        if not scripts_dir.exists():
            return

        todos = []
        for py_file in scripts_dir.rglob("*.py"):
            try:
                content = py_file.read_text()
                for i, line in enumerate(content.split("\n"), 1):
                    if "TODO" in line or "FIXME" in line or "HACK" in line:
                        todos.append({
                            "file": str(py_file.relative_to(BASE_PATH)),
                            "line": i,
                            "content": line.strip()[:80]
                        })
            except (OSError, UnicodeDecodeError):
                pass

        if len(todos) > 20:
            self._add_problem(
                category=DetectionCategory.CODE,
                severity=Severity.LOW,
                title=f"TODO/FIXME多数: {len(todos)}件",
                description=f"コード内に{len(todos)}件のTODO/FIXMEコメントがある。技術的負債の蓄積。",
                evidence={"count": len(todos), "sample": todos[:5]},
                suggested_action="TODO項目を定期的にタスク化して解消"
            )

    def _check_test_coverage(self):
        """テストカバレッジをチェック"""
        self.checks_run += 1

        tests_dir = DIRS["tests"]
        scripts_dir = DIRS["scripts"]

        if not tests_dir.exists() or not scripts_dir.exists():
            return

        # スクリプト数とテスト数の比率で簡易判定
        script_count = len(list(scripts_dir.rglob("*.py")))
        test_count = len(list(tests_dir.rglob("test_*.py")))

        if script_count > 0:
            coverage_ratio = (test_count / script_count) * 100

            if coverage_ratio < THRESHOLDS["test_coverage_warn"]:
                self._add_problem(
                    category=DetectionCategory.CODE,
                    severity=Severity.LOW,
                    title="テストカバレッジ不足",
                    description=f"スクリプト{script_count}件に対しテストファイル{test_count}件。カバレッジが低い可能性。",
                    evidence={"scripts": script_count, "tests": test_count, "ratio": round(coverage_ratio)},
                    suggested_action="重要なスクリプトにテストを追加"
                )


# =============================================================================
# タスク自動生成
# =============================================================================

def generate_tasks_from_problems(problems: List[Problem], auto_queue: bool = False) -> List[Dict[str, Any]]:
    """
    検出した問題からタスクを生成

    Args:
        problems: 検出された問題リスト
        auto_queue: Trueならreport_issue経由でキューに登録

    Returns:
        生成されたタスク情報のリスト
    """
    tasks = []

    for problem in problems:
        # 重大度からカテゴリを決定
        category_map = {
            DetectionCategory.SYSTEM.value: "chaincrew",
            DetectionCategory.EXECUTION.value: "chaincrew",
            DetectionCategory.FILE.value: "script",
            DetectionCategory.WORKFLOW.value: "workflow",
            DetectionCategory.CODE.value: "script",
        }
        issue_category = category_map.get(problem.category, "other")

        task_info = {
            "problem_id": problem.id,
            "title": problem.title,
            "description": problem.description,
            "severity": problem.severity,
            "category": issue_category,
            "suggested_action": problem.suggested_action,
            "priority": SEVERITY_TO_PRIORITY.get(problem.severity, "P1"),
        }

        if auto_queue and report_issue:
            # report_issue経由でキューに登録
            result = report_issue(
                description=f"[自動検出] {problem.title}\n\n{problem.description}\n\n推奨対応: {problem.suggested_action}",
                severity=problem.severity,
                category=issue_category,
                context=f"problem_detector auto-detected: {problem.id}",
            )
            task_info["queue_result"] = result

        tasks.append(task_info)

    return tasks


# =============================================================================
# メイン
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="ChainCrew Problem Detector - 自己問題発見・タスク自動生成",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
例:
    python3 scripts/chaincrew/problem_detector.py
    python3 scripts/chaincrew/problem_detector.py --category system
    python3 scripts/chaincrew/problem_detector.py --auto-queue
    python3 scripts/chaincrew/problem_detector.py --json

カテゴリ:
    system    - システム健全性（プロセス、ディスク、ポート）
    execution - 実行品質（失敗率、タイムアウト、空出力）
    file      - ファイル整合性（設定欠損、古いファイル）
    workflow  - ワークフロー異常（滞留タスク、停滞）
    code      - コード品質（TODO放置、テスト不足）
        """
    )

    parser.add_argument(
        "--category", "-c",
        choices=[c.value for c in DetectionCategory],
        help="検査するカテゴリ（指定しなければ全カテゴリ）"
    )
    parser.add_argument(
        "--auto-queue", "-a",
        action="store_true",
        help="検出した問題を自動でIDEAフローにキュー登録"
    )
    parser.add_argument(
        "--json", "-j",
        action="store_true",
        help="JSON形式で出力"
    )
    parser.add_argument(
        "--severity-min",
        choices=[s.value for s in Severity],
        default="low",
        help="出力する最低重大度（デフォルト: low）"
    )

    args = parser.parse_args()

    # 検出実行
    detector = ProblemDetector()
    categories = [args.category] if args.category else None
    result = detector.run_all(categories)

    # 重大度フィルタリング
    severity_order = {Severity.CRITICAL.value: 0, Severity.HIGH.value: 1, Severity.MEDIUM.value: 2, Severity.LOW.value: 3}
    min_severity = severity_order.get(args.severity_min, 3)
    filtered_problems = [
        p for p in result.problems
        if severity_order.get(p.severity, 3) <= min_severity
    ]
    result.problems = filtered_problems
    result.problems_found = len(filtered_problems)

    # タスク生成
    tasks = []
    if filtered_problems:
        tasks = generate_tasks_from_problems(filtered_problems, args.auto_queue)

    # 出力
    if args.json:
        output = {
            "detection_result": asdict(result),
            "generated_tasks": tasks
        }
        # Problem dataclassのリストを辞書に変換
        output["detection_result"]["problems"] = [asdict(p) for p in result.problems]
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print("=" * 70)
        print("ChainCrew Problem Detector")
        print("=" * 70)
        print(f"検査日時: {result.timestamp}")
        print(f"実行チェック数: {result.total_checks}")
        print(f"検出問題数: {result.problems_found}")
        print()

        if result.problems:
            print("-" * 70)
            print("【検出された問題】")
            print("-" * 70)

            # 重大度順にソート
            sorted_problems = sorted(result.problems, key=lambda p: severity_order.get(p.severity, 3))

            for i, problem in enumerate(sorted_problems, 1):
                severity_icon = {
                    "critical": "🔴",
                    "high": "🟠",
                    "medium": "🟡",
                    "low": "🟢"
                }.get(problem.severity, "⚪")

                print(f"\n[{i}] {severity_icon} [{problem.severity.upper()}] {problem.title}")
                print(f"    カテゴリ: {problem.category}")
                print(f"    説明: {problem.description}")
                print(f"    推奨: {problem.suggested_action}")
                if problem.auto_fixable:
                    print("    ⚡ 自動修正可能")

            if args.auto_queue and tasks:
                print()
                print("-" * 70)
                print("【キュー登録結果】")
                print("-" * 70)
                for task in tasks:
                    status = "✅" if task.get("queue_result", {}).get("success") else "❌"
                    print(f"  {status} {task['title']}")
        else:
            print("✅ 問題は検出されませんでした")

        print()
        print("=" * 70)

    # 終了コード
    if any(p.severity in ["critical", "high"] for p in result.problems):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
