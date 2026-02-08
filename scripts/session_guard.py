#!/usr/bin/env python3
"""
セッション開始時の強制チェックシステム

目的:
- start.sh → session_manager.py → この スクリプトが自動実行
- 忘れる余地をなくす
- 全てデータ駆動（ベタ書きしない）

データソース:
- architecture_decisions.json: アーキテクチャ判断
- remote-state/platform/stats.json: KPI状況
- config/mission.json: ミッション定義
- docs/violation-history.md: 違反履歴
"""
import json
import sys
from datetime import datetime
from pathlib import Path

# src/ をパスに追加（chaincrew パッケージインポート用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from chaincrew.paths import get_project_root

BASE_PATH = get_project_root()

# 色定義（ANSI）
RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
BOLD = "\033[1m"
RESET = "\033[0m"


def print_section(title: str, color: str = BLUE):
    """セクションヘッダー表示"""
    width = 60
    print(f"\n{color}{'=' * width}{RESET}")
    print(f"{color}{BOLD}{title.center(width)}{RESET}")
    print(f"{color}{'=' * width}{RESET}")


def load_json(path: Path) -> dict:
    """JSONファイルを読み込み"""
    if path.exists():
        return json.loads(path.read_text())
    return {}


def load_architecture_decisions() -> dict:
    """アーキテクチャ判断を読み込み"""
    return load_json(BASE_PATH / "data" / "architecture_decisions.json")


def load_mission() -> dict:
    """ミッション定義を読み込み"""
    return load_json(BASE_PATH / "config" / "mission.json")


def load_sales_stats() -> dict:
    """KPI統計を読み込み"""
    return load_json(BASE_PATH / "data" / "remote-state" / "platform" / "stats.json")


def check_mission():
    """ミッション確認（データ駆動）"""
    print_section("🎯 ミッション", YELLOW)

    mission = load_mission()
    stats = load_sales_stats()

    # ミッション表示（データから）
    mission_text = mission.get("mission", "[YOUR_MISSION_HERE]")
    print(f"\n{BOLD}{mission_text}{RESET}")

    # KPI状況（データから）
    total_sales = stats.get("total_sales", 0)
    total_views = stats.get("total_views", 0)
    print(f"\n{RED}{BOLD}KPI: {total_sales}件{RESET}（{total_views}ビュー）")

    # リマインド（データから）
    reminder = mission.get("reminder", "ミッション達成が目的。準備だけで終わるな。")
    print(f"\n{YELLOW}{reminder}{RESET}")


def check_critical_warnings():
    """重要警告を表示（データ駆動）"""
    print_section("⚠️ 重要警告", RED)

    decisions = load_architecture_decisions()

    # 禁止・要注意の判断を動的に抽出
    for key, value in decisions.items():
        decision = value.get("decision", "")
        if "禁止" in decision or "要注意" in decision:
            component = value.get("component", key)
            alternative = value.get("alternative", "")
            print(f"\n{RED}{BOLD}【{component}】{decision}{RESET}")
            if alternative:
                print(f"  → {alternative}")


def check_pending_tasks():
    """未完了タスク確認"""
    current_md = BASE_PATH / "status" / "current.md"

    if current_md.exists():
        content = current_md.read_text()
        if "🟡" in content or "実行中" in content:
            print_section("📋 未完了タスクあり", YELLOW)
            print(f"\n{YELLOW}status/current.md を確認する{RESET}")


def check_root_problems():
    """根本問題をリマインド（データ駆動）"""
    print_section("🔴 根本問題（忘れるな）", RED)

    mission = load_mission()
    problems = mission.get("root_problems", [])

    if not problems:
        print(f"\n{YELLOW}config/mission.json に root_problems を定義する{RESET}")
        return

    for i, problem in enumerate(problems, 1):
        print(f"\n{i}. {problem}")


def check_recent_incidents():
    """直近のインシデント確認（データ駆動）"""
    decisions = load_architecture_decisions()
    today = datetime.now().strftime("%Y-%m-%d")

    recent_incidents = []
    for key, value in decisions.items():
        incidents = value.get("incidents", [])
        for incident in incidents:
            if today in incident or datetime.now().strftime("%Y-%m-%d")[:7] in incident:
                recent_incidents.append(incident)

    if recent_incidents:
        print_section("🚨 直近インシデント", RED)
        for incident in recent_incidents[-3:]:  # 最新3件
            print(f"\n{RED}{incident}{RESET}")
        print(f"\n{YELLOW}同じ違反を繰り返すな。{RESET}")


def run_all_checks() -> bool:
    """
    全チェックを実行

    Returns:
        True: 続行可能
        False: ブロック（重大問題あり）
    """
    print(f"\n{BOLD}【セッション開始チェック】{RESET}")
    print(f"時刻: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # 1. ミッション確認
    check_mission()

    # 2. 重要警告
    check_critical_warnings()

    # 3. 根本問題
    check_root_problems()

    # 4. 直近インシデント
    check_recent_incidents()

    # 5. 未完了タスク
    check_pending_tasks()

    # 最後にリマインド
    print_section("✅ チェック完了", GREEN)
    print(f"\n{GREEN}上記を確認してから作業を開始する。{RESET}")
    print(f"{YELLOW}目的はミッション達成。準備だけで終わるな。{RESET}\n")

    return True


if __name__ == "__main__":
    result = run_all_checks()
    sys.exit(0 if result else 1)
