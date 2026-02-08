#!/usr/bin/env python3
"""
ChainCrew異常診断エンジン

chaincrew_monitor.pyから呼び出され、異常を診断し、修正方針を決定する。

使用方法:
    python3 chaincrew_diagnosis.py --anomalies '["missing_agent:ceo.md", "high_failure_rate:75%"]'
    python3 chaincrew_diagnosis.py --file /path/to/anomalies.json
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional


# =============================================================================
# 定数
# =============================================================================

BASE_DIR = Path(__file__).resolve().parent.parent
AGENTS_DIR = BASE_DIR / "agents"
DATA_DIR = BASE_DIR / "data" / "chaincrew"
DIAGNOSIS_RESULT_FILE = DATA_DIR / "diagnosis_result.json"

# フロー定義: 各フローで使用するエージェント
FLOW_AGENTS = {
    "content": [
        "copywriter.md", "copy-editor.md", "human-voice-checker.md",
        "editor.md", "content-qa-specialist.md", "legal-compliance-checker.md",
        "fact-checker.md", "final-review-specialist.md"
    ],
    "research": [
        "trend-analyst.md", "niche-hunter.md", "pricing-analyst.md",
        "strategy-director.md"
    ],
    "qa": [
        "content-qa-specialist.md", "legal-compliance-checker.md",
        "fact-checker.md", "final-review-specialist.md", "qa-lead.md"
    ],
    "launch": [
        "operations-lead.md", "qa-lead.md", "launch-planner.md",
        "platform-integration-specialist.md", "thumbnail-designer.md"
    ],
    "feasibility": [
        "technical-feasibility-analyst.md", "rapid-prototyper.md",
        "fallback-coordinator.md", "operations-lead.md"
    ]
}

# コアエージェント: 複数フローで共通使用されるエージェント
CORE_AGENTS = [
    "secretary.md", "resource-allocator.md", "qa-lead.md",
    "operations-lead.md", "strategy-director.md"
]


# =============================================================================
# 列挙型・データクラス
# =============================================================================

class AnomalyType(Enum):
    """異常の種類"""
    STRUCTURAL = "STRUCTURAL"   # ファイル欠損、参照切れ
    EXECUTION = "EXECUTION"     # 高失敗率、タイムアウト
    QUALITY = "QUALITY"         # 違反急増、品質低下


class Priority(Enum):
    """修正優先度"""
    P0 = "P0"  # システム停止レベル（即時修正）
    P1 = "P1"  # 機能低下レベル（24時間以内）
    P2 = "P2"  # 品質低下レベル（1週間以内）


@dataclass
class ParsedAnomaly:
    """パースされた異常情報"""
    raw: str
    anomaly_type: AnomalyType
    category: str
    detail: str
    value: Optional[str] = None


@dataclass
class ImpactAssessment:
    """影響範囲評価"""
    affected_flows: list
    affected_agents: list
    system_impact: str  # "critical", "moderate", "minor"


@dataclass
class DiagnosisResult:
    """診断結果"""
    timestamp: str
    anomalies: list
    diagnoses: list
    overall_priority: str
    recommended_actions: list
    fix_command: str


@dataclass
class SingleDiagnosis:
    """単一異常の診断"""
    anomaly: str
    anomaly_type: str
    category: str
    detail: str
    priority: str
    impact: dict
    fix_strategy: str


# =============================================================================
# 異常パーサー
# =============================================================================

class AnomalyParser:
    """異常情報をパースして構造化する"""

    # 異常パターン定義
    PATTERNS = {
        # STRUCTURAL
        r"missing_agent:(.+)": (AnomalyType.STRUCTURAL, "missing_agent"),
        r"missing_file:(.+)": (AnomalyType.STRUCTURAL, "missing_file"),
        r"broken_reference:(.+)": (AnomalyType.STRUCTURAL, "broken_reference"),
        r"invalid_path:(.+)": (AnomalyType.STRUCTURAL, "invalid_path"),

        # EXECUTION
        r"high_failure_rate:(\d+)%?": (AnomalyType.EXECUTION, "high_failure_rate"),
        r"timeout:(.+)": (AnomalyType.EXECUTION, "timeout"),
        r"execution_error:(.+)": (AnomalyType.EXECUTION, "execution_error"),
        r"cli_error:(.+)": (AnomalyType.EXECUTION, "cli_error"),
        r"flow_stuck:(.+)": (AnomalyType.EXECUTION, "flow_stuck"),

        # QUALITY
        r"violation_spike:(\d+)": (AnomalyType.QUALITY, "violation_spike"),
        r"quality_drop:(.+)": (AnomalyType.QUALITY, "quality_drop"),
        r"repeat_violation:(.+)": (AnomalyType.QUALITY, "repeat_violation"),
        r"human_work_excess:(\d+)": (AnomalyType.QUALITY, "human_work_excess"),
    }

    def parse(self, anomaly_str: str) -> ParsedAnomaly:
        """異常文字列をパースして構造化"""
        for pattern, (anomaly_type, category) in self.PATTERNS.items():
            match = re.match(pattern, anomaly_str, re.IGNORECASE)
            if match:
                detail = match.group(1) if match.groups() else ""
                return ParsedAnomaly(
                    raw=anomaly_str,
                    anomaly_type=anomaly_type,
                    category=category,
                    detail=detail,
                    value=detail
                )

        # パターンに一致しない場合はデフォルト
        return ParsedAnomaly(
            raw=anomaly_str,
            anomaly_type=AnomalyType.QUALITY,
            category="unknown",
            detail=anomaly_str,
            value=None
        )


# =============================================================================
# 影響範囲評価器
# =============================================================================

class ImpactAnalyzer:
    """異常の影響範囲を評価する"""

    def analyze(self, parsed: ParsedAnomaly) -> ImpactAssessment:
        """影響範囲を分析"""
        affected_flows = []
        affected_agents = []
        system_impact = "minor"

        if parsed.anomaly_type == AnomalyType.STRUCTURAL:
            affected_flows, affected_agents, system_impact = self._analyze_structural(parsed)
        elif parsed.anomaly_type == AnomalyType.EXECUTION:
            affected_flows, affected_agents, system_impact = self._analyze_execution(parsed)
        elif parsed.anomaly_type == AnomalyType.QUALITY:
            affected_flows, affected_agents, system_impact = self._analyze_quality(parsed)

        return ImpactAssessment(
            affected_flows=affected_flows,
            affected_agents=affected_agents,
            system_impact=system_impact
        )

    def _analyze_structural(self, parsed: ParsedAnomaly) -> tuple:
        """STRUCTURAL異常の影響分析"""
        affected_flows = []
        affected_agents = []
        system_impact = "minor"

        if parsed.category == "missing_agent":
            agent_name = parsed.detail
            affected_agents.append(agent_name)

            # このエージェントを使用するフローを特定
            for flow_name, agents in FLOW_AGENTS.items():
                if agent_name in agents:
                    affected_flows.append(flow_name)

            # コアエージェントの場合は critical
            if agent_name in CORE_AGENTS:
                system_impact = "critical"
                affected_flows = list(FLOW_AGENTS.keys())  # 全フロー影響
            elif affected_flows:
                system_impact = "moderate"

        elif parsed.category in ["missing_file", "broken_reference", "invalid_path"]:
            system_impact = "moderate"
            # ファイル名からエージェントを推定
            if ".md" in parsed.detail:
                affected_agents.append(parsed.detail)

        return affected_flows, affected_agents, system_impact

    def _analyze_execution(self, parsed: ParsedAnomaly) -> tuple:
        """EXECUTION異常の影響分析"""
        affected_flows = []
        affected_agents = []
        system_impact = "minor"

        if parsed.category == "high_failure_rate":
            try:
                rate = int(parsed.detail.replace("%", ""))
                if rate >= 80:
                    system_impact = "critical"
                    affected_flows = list(FLOW_AGENTS.keys())
                elif rate >= 50:
                    system_impact = "moderate"
            except ValueError:
                system_impact = "moderate"

        elif parsed.category == "timeout":
            system_impact = "moderate"
            # タイムアウトしたフローを特定
            for flow_name in FLOW_AGENTS.keys():
                if flow_name in parsed.detail.lower():
                    affected_flows.append(flow_name)

        elif parsed.category in ["execution_error", "cli_error"]:
            system_impact = "moderate"

        elif parsed.category == "flow_stuck":
            system_impact = "moderate"
            for flow_name in FLOW_AGENTS.keys():
                if flow_name in parsed.detail.lower():
                    affected_flows.append(flow_name)

        return affected_flows, affected_agents, system_impact

    def _analyze_quality(self, parsed: ParsedAnomaly) -> tuple:
        """QUALITY異常の影響分析"""
        affected_flows = []
        affected_agents = []
        system_impact = "minor"

        if parsed.category == "violation_spike":
            try:
                count = int(parsed.detail)
                if count >= 10:
                    system_impact = "moderate"
                    affected_flows = ["content", "qa"]
            except ValueError:
                pass

        elif parsed.category == "repeat_violation":
            system_impact = "moderate"
            affected_flows = ["content", "qa"]

        elif parsed.category == "human_work_excess":
            system_impact = "minor"

        return affected_flows, affected_agents, system_impact


# =============================================================================
# 優先度決定器
# =============================================================================

class PriorityDecider:
    """修正優先度を決定する"""

    def decide(self, parsed: ParsedAnomaly, impact: ImpactAssessment) -> Priority:
        """優先度を決定"""
        # システム影響度ベースの判定
        if impact.system_impact == "critical":
            return Priority.P0

        # 異常タイプベースの追加判定
        if parsed.anomaly_type == AnomalyType.STRUCTURAL:
            if parsed.category == "missing_agent" and parsed.detail in CORE_AGENTS:
                return Priority.P0
            return Priority.P1

        if parsed.anomaly_type == AnomalyType.EXECUTION:
            if parsed.category == "high_failure_rate":
                try:
                    rate = int(parsed.detail.replace("%", ""))
                    if rate >= 80:
                        return Priority.P0
                    elif rate >= 50:
                        return Priority.P1
                except ValueError:
                    pass
            return Priority.P1

        if parsed.anomaly_type == AnomalyType.QUALITY:
            if impact.system_impact == "moderate":
                return Priority.P1
            return Priority.P2

        return Priority.P2


# =============================================================================
# 修正戦略生成器
# =============================================================================

class FixStrategyGenerator:
    """修正戦略を生成する"""

    def generate(self, parsed: ParsedAnomaly, impact: ImpactAssessment, priority: Priority) -> str:
        """修正戦略を生成"""
        if parsed.anomaly_type == AnomalyType.STRUCTURAL:
            return self._structural_strategy(parsed)
        elif parsed.anomaly_type == AnomalyType.EXECUTION:
            return self._execution_strategy(parsed)
        elif parsed.anomaly_type == AnomalyType.QUALITY:
            return self._quality_strategy(parsed)
        return "手動確認が必要"

    def _structural_strategy(self, parsed: ParsedAnomaly) -> str:
        """STRUCTURAL異常の修正戦略"""
        if parsed.category == "missing_agent":
            return f"エージェント定義ファイル {parsed.detail} を復元または再作成"
        elif parsed.category == "missing_file":
            return f"ファイル {parsed.detail} を復元"
        elif parsed.category == "broken_reference":
            return f"参照先 {parsed.detail} を修正"
        elif parsed.category == "invalid_path":
            return f"パス {parsed.detail} を修正"
        return "ファイル構造を確認・修復"

    def _execution_strategy(self, parsed: ParsedAnomaly) -> str:
        """EXECUTION異常の修正戦略"""
        if parsed.category == "high_failure_rate":
            return "失敗パターンを分析し、claude_org.pyのエラーハンドリングを改善"
        elif parsed.category == "timeout":
            return "タイムアウト設定を見直し、処理を分割"
        elif parsed.category == "execution_error":
            return f"実行エラー {parsed.detail} の原因を特定し修正"
        elif parsed.category == "cli_error":
            return "Claude CLI の設定・環境を確認"
        elif parsed.category == "flow_stuck":
            return "フローの状態をリセットし、ブロッカーを特定"
        return "実行ログを確認し、原因を特定"

    def _quality_strategy(self, parsed: ParsedAnomaly) -> str:
        """QUALITY異常の修正戦略"""
        if parsed.category == "violation_spike":
            return "違反パターンを分析し、エージェント定義を強化"
        elif parsed.category == "repeat_violation":
            return f"繰り返し違反 {parsed.detail} のルートコーズを特定し、プロセスを改善"
        elif parsed.category == "human_work_excess":
            return "自動化可能なタスクを特定し、Human Work Manager 経由に移行"
        return "品質基準を見直し、チェックポイントを追加"


# =============================================================================
# 診断エンジン本体
# =============================================================================

class DiagnosisEngine:
    """ChainCrew異常診断エンジン"""

    def __init__(self):
        self.parser = AnomalyParser()
        self.impact_analyzer = ImpactAnalyzer()
        self.priority_decider = PriorityDecider()
        self.fix_generator = FixStrategyGenerator()

    def diagnose(self, anomalies: list) -> DiagnosisResult:
        """異常リストを診断"""
        diagnoses = []
        all_priorities = []
        all_actions = []

        for anomaly in anomalies:
            # パース
            parsed = self.parser.parse(anomaly)

            # 影響分析
            impact = self.impact_analyzer.analyze(parsed)

            # 優先度決定
            priority = self.priority_decider.decide(parsed, impact)
            all_priorities.append(priority)

            # 修正戦略生成
            fix_strategy = self.fix_generator.generate(parsed, impact, priority)
            all_actions.append(fix_strategy)

            # 診断結果を構造化
            diagnosis = SingleDiagnosis(
                anomaly=anomaly,
                anomaly_type=parsed.anomaly_type.value,
                category=parsed.category,
                detail=parsed.detail,
                priority=priority.value,
                impact={
                    "affected_flows": impact.affected_flows,
                    "affected_agents": impact.affected_agents,
                    "system_impact": impact.system_impact
                },
                fix_strategy=fix_strategy
            )
            diagnoses.append(asdict(diagnosis))

        # 全体の優先度を決定（最も高い優先度）
        overall_priority = self._get_highest_priority(all_priorities)

        # 修正コマンドを生成
        fix_command = self._generate_fix_command(diagnoses, overall_priority)

        result = DiagnosisResult(
            timestamp=datetime.now().isoformat(),
            anomalies=anomalies,
            diagnoses=diagnoses,
            overall_priority=overall_priority.value,
            recommended_actions=list(set(all_actions)),
            fix_command=fix_command
        )

        return result

    def _get_highest_priority(self, priorities: list) -> Priority:
        """最も高い優先度を取得"""
        if Priority.P0 in priorities:
            return Priority.P0
        elif Priority.P1 in priorities:
            return Priority.P1
        return Priority.P2

    def _generate_fix_command(self, diagnoses: list, priority: Priority) -> str:
        """chaincrew_fix.py 呼び出しコマンドを生成"""
        # 最も重要な問題のサマリーを作成
        summaries = []
        for d in diagnoses:
            summaries.append(f"{d['category']}: {d['detail']}")

        task_description = f"[{priority.value}] " + "; ".join(summaries[:3])
        if len(summaries) > 3:
            task_description += f" (他{len(summaries)-3}件)"

        return f'python3 {BASE_DIR}/scripts/chaincrew_fix.py "{task_description}"'


# =============================================================================
# ファイル操作
# =============================================================================

def ensure_data_dir():
    """データディレクトリを確保"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def save_result(result: DiagnosisResult):
    """診断結果を保存"""
    ensure_data_dir()
    with open(DIAGNOSIS_RESULT_FILE, "w", encoding="utf-8") as f:
        json.dump(asdict(result), f, ensure_ascii=False, indent=2)


def load_anomalies_from_file(filepath: str) -> list:
    """JSONファイルから異常リストを読み込み"""
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)

    # リストまたは {"anomalies": [...]} 形式に対応
    if isinstance(data, list):
        return data
    elif isinstance(data, dict) and "anomalies" in data:
        return data["anomalies"]
    else:
        raise ValueError("Invalid anomalies file format")


# =============================================================================
# メイン
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="ChainCrew異常診断エンジン",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用例:
    python3 chaincrew_diagnosis.py --anomalies '["missing_agent:ceo.md", "high_failure_rate:75%"]'
    python3 chaincrew_diagnosis.py --file /path/to/anomalies.json

異常形式:
    STRUCTURAL: missing_agent:xxx.md, missing_file:xxx, broken_reference:xxx, invalid_path:xxx
    EXECUTION: high_failure_rate:XX%, timeout:xxx, execution_error:xxx, cli_error:xxx, flow_stuck:xxx
    QUALITY: violation_spike:N, quality_drop:xxx, repeat_violation:xxx, human_work_excess:N

優先度:
    P0: システム停止レベル（即時修正）
    P1: 機能低下レベル（24時間以内）
    P2: 品質低下レベル（1週間以内）
        """
    )

    parser.add_argument(
        "--anomalies",
        type=str,
        help="異常リスト（JSON文字列）"
    )
    parser.add_argument(
        "--file",
        type=str,
        help="異常リストを含むJSONファイルのパス"
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(DIAGNOSIS_RESULT_FILE),
        help=f"診断結果の出力先（デフォルト: {DIAGNOSIS_RESULT_FILE}）"
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="標準出力を抑制"
    )
    parser.add_argument(
        "--execute-fix",
        action="store_true",
        help="診断後、自動的にchaincrew_fix.pyを実行"
    )

    args = parser.parse_args()

    # 異常リストの取得
    anomalies = []
    if args.anomalies:
        try:
            anomalies = json.loads(args.anomalies)
        except json.JSONDecodeError as e:
            print(f"エラー: 異常リストのJSONパースに失敗: {e}", file=sys.stderr)
            sys.exit(1)
    elif args.file:
        try:
            anomalies = load_anomalies_from_file(args.file)
        except Exception as e:
            print(f"エラー: ファイル読み込みに失敗: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        parser.print_help()
        print("\nエラー: --anomalies または --file のいずれかを指定してください", file=sys.stderr)
        sys.exit(1)

    if not anomalies:
        print("エラー: 異常リストが空です", file=sys.stderr)
        sys.exit(1)

    # 診断実行
    engine = DiagnosisEngine()
    result = engine.diagnose(anomalies)

    # 結果保存
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(asdict(result), f, ensure_ascii=False, indent=2)

    # 出力
    if not args.quiet:
        print("=" * 70)
        print("ChainCrew 異常診断結果")
        print("=" * 70)
        print(f"診断日時: {result.timestamp}")
        print(f"検出異常数: {len(result.anomalies)}")
        print(f"全体優先度: {result.overall_priority}")
        print()

        print("-" * 70)
        print("【診断詳細】")
        print("-" * 70)
        for i, diag in enumerate(result.diagnoses, 1):
            print(f"\n[{i}] {diag['anomaly']}")
            print(f"    種類: {diag['anomaly_type']}")
            print(f"    カテゴリ: {diag['category']}")
            print(f"    優先度: {diag['priority']}")
            print(f"    影響: {diag['impact']['system_impact']}")
            if diag['impact']['affected_flows']:
                print(f"    影響フロー: {', '.join(diag['impact']['affected_flows'])}")
            if diag['impact']['affected_agents']:
                print(f"    影響エージェント: {', '.join(diag['impact']['affected_agents'])}")
            print(f"    修正戦略: {diag['fix_strategy']}")

        print()
        print("-" * 70)
        print("【推奨アクション】")
        print("-" * 70)
        for i, action in enumerate(result.recommended_actions, 1):
            print(f"  {i}. {action}")

        print()
        print("-" * 70)
        print("【修正コマンド】")
        print("-" * 70)
        print(f"  {result.fix_command}")

        print()
        print("=" * 70)
        print(f"診断結果を保存しました: {output_path}")
        print("=" * 70)

    # 自動修正実行
    if args.execute_fix and result.overall_priority in ["P0", "P1"]:
        import subprocess
        if not args.quiet:
            print()
            print("修正を自動実行します...")

        try:
            subprocess.run(result.fix_command, shell=True, check=False)
        except Exception as e:
            print(f"修正実行エラー: {e}", file=sys.stderr)
            sys.exit(1)

    # 終了コードを優先度に基づいて設定
    if result.overall_priority == "P0":
        sys.exit(2)  # Critical
    elif result.overall_priority == "P1":
        sys.exit(1)  # Warning
    else:
        sys.exit(0)  # OK


if __name__ == "__main__":
    main()
