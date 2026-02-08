#!/usr/bin/env python3
"""
core.py - Critical Quality Auditor コアモジュール

品質批評官のコアロジック。
全成果物・プロセス・報告を批判的に評価する。

2026-01-28事件（78テスト成功→本番クラッシュ）への対策として設立。
"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional


class Severity(Enum):
    """批判の重要度"""
    CRITICAL = "critical"  # 即座にブロック
    HIGH = "high"          # 強く警告
    MEDIUM = "medium"      # 警告
    LOW = "low"            # 情報提供


class Action(Enum):
    """推奨アクション"""
    BLOCK = "block"        # 進行を阻止
    WARN = "warn"          # 警告のみ
    INFO = "info"          # 情報提供のみ


@dataclass
class CriticismItem:
    """批判項目"""
    category: str
    description: str
    severity: Severity
    action: Action
    recommendation: str
    evidence: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """辞書形式に変換"""
        return {
            "category": self.category,
            "description": self.description,
            "severity": self.severity.value,
            "action": self.action.value,
            "recommendation": self.recommendation,
            "evidence": self.evidence,
        }


@dataclass
class CriticReport:
    """批判レポート"""
    target: str
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    items: List[CriticismItem] = field(default_factory=list)
    context: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """辞書形式に変換"""
        return {
            "target": self.target,
            "timestamp": self.timestamp,
            "items": [item.to_dict() for item in self.items],
            "context": self.context,
            "summary": {
                "total": len(self.items),
                "critical": len([i for i in self.items if i.severity == Severity.CRITICAL]),
                "high": len([i for i in self.items if i.severity == Severity.HIGH]),
                "medium": len([i for i in self.items if i.severity == Severity.MEDIUM]),
                "low": len([i for i in self.items if i.severity == Severity.LOW]),
            }
        }


class QualityAuditEngine:
    """
    品質批評エンジン

    全成果物・プロセス・報告を批判的に評価する。
    楽観を許さず、厳格な批判を行う。
    """

    def __init__(self, base_path: Path):
        """
        初期化

        Args:
            base_path: プロジェクトのベースパス
        """
        self.base_path = base_path
        self.report_dir = base_path / "logs" / "quality_audit"
        self.report_dir.mkdir(parents=True, exist_ok=True)

    def criticize(
        self,
        target: str,
        content: str,
        context: Optional[Dict[str, Any]] = None
    ) -> CriticReport:
        """
        批判を実行

        Args:
            target: 批判対象の名前
            content: 批判対象のコンテンツ
            context: 追加コンテキスト

        Returns:
            CriticReport: 批判レポート
        """
        if context is None:
            context = {}

        report = CriticReport(target=target, context=context)

        # 共通批判チェック
        report.items.extend(self._check_vague_claims(content))
        report.items.extend(self._check_missing_evidence(content))
        report.items.extend(self._check_overconfidence(content))

        return report

    def _check_vague_claims(self, content: str) -> List[CriticismItem]:
        """曖昧な主張をチェック"""
        items = []
        content_lower = content.lower()

        vague_patterns = [
            ("問題ありません", "「問題ありません」は具体的な確認なしに使用されている可能性"),
            ("大丈夫", "「大丈夫」は根拠なく使用されている可能性"),
            ("おそらく", "「おそらく」は不確実性を示す"),
            ("たぶん", "「たぶん」は不確実性を示す"),
            ("should be", "「should be」は確認されていない可能性"),
            ("probably", "「probably」は不確実性を示す"),
        ]

        for pattern, reason in vague_patterns:
            if pattern in content_lower:
                items.append(CriticismItem(
                    category="曖昧な主張",
                    description=reason,
                    severity=Severity.MEDIUM,
                    action=Action.WARN,
                    recommendation="具体的な確認結果を記載する",
                    evidence=f"検出パターン: '{pattern}'"
                ))

        return items

    def _check_missing_evidence(self, content: str) -> List[CriticismItem]:
        """証拠不足をチェック"""
        items = []
        content_lower = content.lower()

        # 完了系のキーワードがあるが証拠がない場合
        completion_keywords = ["完了", "done", "finished", "complete", "成功"]
        evidence_keywords = ["結果", "output", "log", "ログ", "確認", "verify"]

        has_completion = any(kw in content_lower for kw in completion_keywords)
        has_evidence = any(kw in content_lower for kw in evidence_keywords)

        if has_completion and not has_evidence:
            items.append(CriticismItem(
                category="証拠不足",
                description="完了を主張しているが証拠が不足",
                severity=Severity.HIGH,
                action=Action.WARN,
                recommendation="実行結果やログなどの具体的な証拠を提示する"
            ))

        return items

    def _check_overconfidence(self, content: str) -> List[CriticismItem]:
        """過信をチェック"""
        items = []
        content_lower = content.lower()

        overconfident_patterns = [
            ("完璧", "「完璧」という表現は過信の可能性"),
            ("perfect", "「perfect」という表現は過信の可能性"),
            ("絶対", "「絶対」という表現は過信の可能性"),
            ("間違いなく", "「間違いなく」という表現は過信の可能性"),
        ]

        for pattern, reason in overconfident_patterns:
            if pattern in content_lower:
                items.append(CriticismItem(
                    category="過信",
                    description=reason,
                    severity=Severity.MEDIUM,
                    action=Action.WARN,
                    recommendation="謙虚な表現を使用し、限界や前提条件を明記する"
                ))

        return items

    def save_report(self, report: CriticReport) -> Path:
        """
        レポートを保存

        Args:
            report: 批判レポート

        Returns:
            Path: 保存先パス
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"audit_{timestamp}.json"
        report_path = self.report_dir / filename

        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, ensure_ascii=False, indent=2)

        return report_path

    def format_output(self, report: CriticReport) -> List[str]:
        """
        レポートを出力用にフォーマット

        Args:
            report: 批判レポート

        Returns:
            List[str]: 出力行リスト
        """
        lines = []
        lines.append("")
        lines.append("=" * 50)
        lines.append(f"[QUALITY AUDIT] {report.target}")
        lines.append("=" * 50)

        if not report.items:
            lines.append("批判項目なし")
            return lines

        # 重要度別に分類
        critical_items = [i for i in report.items if i.severity == Severity.CRITICAL]
        high_items = [i for i in report.items if i.severity == Severity.HIGH]
        medium_items = [i for i in report.items if i.severity == Severity.MEDIUM]
        low_items = [i for i in report.items if i.severity == Severity.LOW]

        if critical_items:
            lines.append("")
            lines.append(f"🚨 CRITICAL ({len(critical_items)}件) - 即座に対応が必要")
            for item in critical_items:
                lines.append(f"  [{item.category}] {item.description}")
                lines.append(f"    推奨: {item.recommendation}")
                if item.evidence:
                    lines.append(f"    根拠: {item.evidence}")

        if high_items:
            lines.append("")
            lines.append(f"⚠️ HIGH ({len(high_items)}件) - 強く警告")
            for item in high_items:
                lines.append(f"  [{item.category}] {item.description}")
                lines.append(f"    推奨: {item.recommendation}")

        if medium_items:
            lines.append("")
            lines.append(f"📝 MEDIUM ({len(medium_items)}件) - 警告")
            for item in medium_items[:3]:  # 最大3件
                lines.append(f"  [{item.category}] {item.description}")
            if len(medium_items) > 3:
                lines.append(f"  ... 他 {len(medium_items) - 3}件")

        if low_items:
            lines.append("")
            lines.append(f"ℹ️ LOW ({len(low_items)}件) - 情報提供")

        lines.append("")
        return lines

    def should_block(self, report: CriticReport) -> bool:
        """
        ブロックすべきか判定

        Args:
            report: 批判レポート

        Returns:
            bool: ブロックすべきならTrue
        """
        for item in report.items:
            if item.action == Action.BLOCK:
                return True
            if item.severity == Severity.CRITICAL:
                return True
        return False


# テスト用
if __name__ == "__main__":
    # サンプル実行
    base_path = Path(__file__).resolve().parent.parent.parent.parent.parent
    engine = QualityAuditEngine(base_path)

    test_content = """
    作業完了しました。
    問題ありません。たぶん大丈夫です。
    """

    report = engine.criticize("テスト対象", test_content)

    for line in engine.format_output(report):
        print(line)

    print(f"\nブロック: {engine.should_block(report)}")
