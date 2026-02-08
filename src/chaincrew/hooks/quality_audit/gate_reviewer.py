#!/usr/bin/env python3
"""
Gate審査用 Critical Quality Auditor フック

PostToolUse(Task) から呼び出され、Gate審査を実施する。
Gate 0, 3, 4, 5 での自動介入を行う。

設計書: /docs/designs/quality-auditor-hook-design.md
"""

import re
import sys
from pathlib import Path
from typing import List, Optional, Tuple, Dict, Any

from .core import (
    QualityAuditEngine,
    CriticReport,
    CriticismItem,
    Severity,
    Action,
)


# Gate検出パターン
GATE_PATTERNS: Dict[str, str] = {
    "0": r"Gate\s*0.*完了|feasibility.*pass|プロトタイプ.*完了",
    "3": r"Gate\s*3.*完了|QA.*完了|品質チェック.*pass",
    "4": r"Gate\s*4.*完了|テスト.*成功|all\s*tests?\s*pass",
    "5": r"Gate\s*5.*完了|最終承認|launch\s*ready|リリース準備",
}


def detect_gate(content: str) -> Optional[str]:
    """
    Gate番号を検出

    Args:
        content: 検出対象のコンテンツ

    Returns:
        Optional[str]: 検出されたGate番号（"0", "3", "4", "5"）またはNone
    """
    for gate_num, pattern in GATE_PATTERNS.items():
        if re.search(pattern, content, re.IGNORECASE):
            return gate_num
    return None


def review_gate(
    content: str,
    gate: str,
    context: Optional[Dict[str, Any]] = None
) -> Tuple[List[str], bool]:
    """
    Gate審査を実施

    Args:
        content: 審査対象のコンテンツ
        gate: Gate番号
        context: 追加コンテキスト（agent_id等）

    Returns:
        Tuple[List[str], bool]: (出力行リスト, ブロックすべきか)
    """
    if context is None:
        context = {}

    # QualityAuditEngine初期化
    base_path = Path(__file__).resolve().parent.parent.parent.parent.parent
    engine = QualityAuditEngine(base_path)

    # 共通批判実行
    report = engine.criticize(
        target=f"Gate {gate} 審査",
        content=content,
        context={"gate": gate, **context}
    )

    # Gate固有の追加チェック
    if gate == "0":
        report.items.extend(_gate0_special_checks(content))
    elif gate == "3":
        report.items.extend(_gate3_special_checks(content))
    elif gate == "4":
        report.items.extend(_gate4_special_checks(content))
    elif gate == "5":
        report.items.extend(_gate5_special_checks(content))

    # レポート保存
    report_path = engine.save_report(report)

    # 出力生成
    output_lines = engine.format_output(report)
    output_lines.append(f"\nレポート保存先: {report_path}")

    # ブロック判定
    should_block = engine.should_block(report)

    return output_lines, should_block


def _gate0_special_checks(content: str) -> List[CriticismItem]:
    """
    Gate 0 特別チェック（プロトタイプ・技術検証）

    - 本当に動くのか？
    - 技術的に実現可能か？
    """
    items: List[CriticismItem] = []
    content_lower = content.lower()

    # 動作確認の証拠
    if "動作" not in content_lower and "running" not in content_lower:
        items.append(CriticismItem(
            category="プロトタイプ",
            description="動作確認の記録がない",
            severity=Severity.HIGH,
            action=Action.WARN,
            recommendation="プロトタイプが実際に動作することを確認し、証拠を提示する"
        ))

    # 技術的課題の洗い出し
    risk_patterns = ["リスク", "課題", "問題", "risk", "issue", "problem"]
    if not any(p in content_lower for p in risk_patterns):
        items.append(CriticismItem(
            category="プロトタイプ",
            description="技術的リスク・課題の分析がない",
            severity=Severity.MEDIUM,
            action=Action.WARN,
            recommendation="技術的リスクと課題を洗い出し、対策を明記する"
        ))

    return items


def _gate3_special_checks(content: str) -> List[CriticismItem]:
    """
    Gate 3 特別チェック（QA完了・公開前）

    - 成果物の実用性
    - ユーザー視点での品質
    """
    items: List[CriticismItem] = []
    content_lower = content.lower()

    # 顧客視点の確認
    customer_patterns = ["顧客", "ユーザー", "user", "customer", "利用者"]
    if not any(p in content_lower for p in customer_patterns):
        items.append(CriticismItem(
            category="QA",
            description="顧客視点での品質確認がない",
            severity=Severity.HIGH,
            action=Action.WARN,
            recommendation="顧客が実際に使えるか、顧客視点で検証する"
        ))

    # 品質基準の明示
    quality_patterns = ["品質", "基準", "criteria", "quality", "standard"]
    if not any(p in content_lower for p in quality_patterns):
        items.append(CriticismItem(
            category="QA",
            description="品質基準が明示されていない",
            severity=Severity.MEDIUM,
            action=Action.WARN,
            recommendation="何をもって品質OKとするか、基準を明記する"
        ))

    return items


def _gate4_special_checks(content: str) -> List[CriticismItem]:
    """
    Gate 4 特別チェック（テスト成功後の検証）

    2026-01-28事件対策:
    - テスト成功でも本番で動くか？
    - 起動テストは含まれているか？
    """
    items: List[CriticismItem] = []
    content_lower = content.lower()

    # main.py 起動確認（2026-01-28事件の直接対策）
    if "python" in content_lower and "main" not in content_lower:
        items.append(CriticismItem(
            category="テスト",
            description="main.py 起動テストが未確認",
            severity=Severity.CRITICAL,
            action=Action.BLOCK,
            evidence="2026-01-28: 78テストPASS→本番起動不能",
            recommendation="python3 main.py での起動テストを実行する"
        ))

    # インポートエラーチェック
    import_check_patterns = ["import", "インポート", "モジュール"]
    if not any(p in content_lower for p in import_check_patterns):
        items.append(CriticismItem(
            category="テスト",
            description="インポートエラーの確認がない",
            severity=Severity.HIGH,
            action=Action.WARN,
            evidence="2026-01-28: copypilot_enforcer.pyのコピー漏れでImportError",
            recommendation="全モジュールのインポートが成功することを確認する"
        ))

    # 本番環境との差異確認
    production_patterns = ["本番", "production", "prod", "staging", "環境"]
    if not any(p in content_lower for p in production_patterns):
        items.append(CriticismItem(
            category="テスト",
            description="本番環境との差異が確認されていない",
            severity=Severity.HIGH,
            action=Action.WARN,
            recommendation="本番環境と同等の条件でテストする"
        ))

    return items


def _gate5_special_checks(content: str) -> List[CriticismItem]:
    """
    Gate 5 特別チェック（最終承認・リリース前）

    - 全プロセスの振り返り
    - 5層防御の確認
    """
    items: List[CriticismItem] = []

    # 5層防御（Gate 0-4）の確認
    defense_layers = ["Gate 0", "Gate 1", "Gate 2", "Gate 3", "Gate 4"]
    missing_gates = [g for g in defense_layers if g not in content]

    if missing_gates:
        items.append(CriticismItem(
            category="プロセス",
            description=f"以下のGateの確認記録がない: {', '.join(missing_gates)}",
            severity=Severity.MEDIUM,
            action=Action.WARN,
            recommendation="全Gateの通過記録を明記する"
        ))

    # リリース影響範囲の確認
    impact_patterns = ["影響", "impact", "範囲", "scope"]
    content_lower = content.lower()
    if not any(p in content_lower for p in impact_patterns):
        items.append(CriticismItem(
            category="リリース",
            description="リリースの影響範囲が明記されていない",
            severity=Severity.MEDIUM,
            action=Action.WARN,
            recommendation="リリースによる影響範囲を明記する"
        ))

    # ロールバック計画の確認
    rollback_patterns = ["ロールバック", "rollback", "切り戻し", "revert"]
    if not any(p in content_lower for p in rollback_patterns):
        items.append(CriticismItem(
            category="リリース",
            description="ロールバック計画がない",
            severity=Severity.HIGH,
            action=Action.WARN,
            recommendation="問題発生時のロールバック計画を策定する"
        ))

    return items


# コマンドライン実行用
if __name__ == "__main__":
    import json

    # テスト用
    test_content = """
    Gate 4 完了報告

    テスト結果: 78 tests passed
    チェックしました。問題ありません。
    """

    gate = detect_gate(test_content)
    if gate:
        output_lines, should_block = review_gate(test_content, gate, {"agent_id": "test"})
        for line in output_lines:
            print(line)
        print(f"\nブロック: {should_block}")
        sys.exit(2 if should_block else 0)
    else:
        print("Gate検出なし")
        sys.exit(0)
