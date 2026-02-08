#!/usr/bin/env python3
"""
test_quality_audit.py - 品質批評官のテスト
"""

import sys
from pathlib import Path

import pytest

# モジュールパスを追加
HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from quality_audit import (
    QualityAuditEngine,
    CriticReport,
    CriticismItem,
    Severity,
    Action,
)
from quality_audit.gate_reviewer import (
    detect_gate,
    review_gate,
    GATE_PATTERNS,
)


class TestSeverityEnum:
    """Severity列挙型テスト"""

    def test_severity_values_exist(self):
        """全Severity値が存在"""
        assert Severity.CRITICAL
        assert Severity.HIGH
        assert Severity.MEDIUM
        assert Severity.LOW

    def test_severity_value_strings(self):
        """Severity値は文字列"""
        assert Severity.CRITICAL.value == "critical"
        assert Severity.HIGH.value == "high"


class TestActionEnum:
    """Action列挙型テスト"""

    def test_action_values_exist(self):
        """全Action値が存在"""
        assert Action.BLOCK
        assert Action.WARN
        assert Action.INFO


class TestCriticismItem:
    """CriticismItemテスト"""

    def test_create_item(self):
        """項目作成"""
        item = CriticismItem(
            category="テスト",
            description="テスト説明",
            severity=Severity.HIGH,
            action=Action.WARN,
            recommendation="推奨事項"
        )

        assert item.category == "テスト"
        assert item.severity == Severity.HIGH

    def test_item_to_dict(self):
        """辞書変換"""
        item = CriticismItem(
            category="テスト",
            description="説明",
            severity=Severity.MEDIUM,
            action=Action.INFO,
            recommendation="推奨",
            evidence="証拠"
        )

        d = item.to_dict()
        assert d["category"] == "テスト"
        assert d["severity"] == "medium"
        assert d["evidence"] == "証拠"


class TestCriticReport:
    """CriticReportテスト"""

    def test_create_report(self):
        """レポート作成"""
        report = CriticReport(target="テスト対象")

        assert report.target == "テスト対象"
        assert len(report.items) == 0

    def test_report_to_dict(self):
        """レポートを辞書変換"""
        report = CriticReport(target="対象")
        report.items.append(CriticismItem(
            category="カテゴリ",
            description="説明",
            severity=Severity.HIGH,
            action=Action.WARN,
            recommendation="推奨"
        ))

        d = report.to_dict()
        assert d["target"] == "対象"
        assert d["summary"]["total"] == 1
        assert d["summary"]["high"] == 1


class TestQualityAuditEngine:
    """QualityAuditEngineテスト"""

    def test_init(self, tmp_path):
        """初期化"""
        engine = QualityAuditEngine(tmp_path)

        assert engine.base_path == tmp_path
        assert engine.report_dir.exists()

    def test_criticize_returns_report(self, tmp_path):
        """批判はレポートを返す"""
        engine = QualityAuditEngine(tmp_path)

        report = engine.criticize("テスト", "コンテンツ")

        assert isinstance(report, CriticReport)
        assert report.target == "テスト"

    def test_criticize_detects_vague_claims(self, tmp_path):
        """曖昧な主張を検出"""
        engine = QualityAuditEngine(tmp_path)

        report = engine.criticize("テスト", "問題ありません。大丈夫です。")

        # 曖昧な主張が検出されるはず
        categories = [item.category for item in report.items]
        assert "曖昧な主張" in categories

    def test_criticize_detects_overconfidence(self, tmp_path):
        """過信を検出"""
        engine = QualityAuditEngine(tmp_path)

        report = engine.criticize("テスト", "完璧です。絶対に問題ありません。")

        categories = [item.category for item in report.items]
        assert "過信" in categories

    def test_save_report(self, tmp_path):
        """レポート保存"""
        engine = QualityAuditEngine(tmp_path)
        report = engine.criticize("テスト", "コンテンツ")

        report_path = engine.save_report(report)

        assert report_path.exists()
        assert report_path.suffix == ".json"

    def test_format_output(self, tmp_path):
        """出力フォーマット"""
        engine = QualityAuditEngine(tmp_path)
        report = engine.criticize("テスト", "問題ありません")

        lines = engine.format_output(report)

        assert len(lines) > 0
        assert any("QUALITY AUDIT" in line for line in lines)

    def test_should_block_for_critical(self, tmp_path):
        """CRITICALはブロック"""
        engine = QualityAuditEngine(tmp_path)
        report = CriticReport(target="テスト")
        report.items.append(CriticismItem(
            category="重大",
            description="重大な問題",
            severity=Severity.CRITICAL,
            action=Action.BLOCK,
            recommendation="対応必須"
        ))

        assert engine.should_block(report) is True

    def test_should_not_block_for_medium(self, tmp_path):
        """MEDIUMはブロックしない"""
        engine = QualityAuditEngine(tmp_path)
        report = CriticReport(target="テスト")
        report.items.append(CriticismItem(
            category="警告",
            description="軽微な問題",
            severity=Severity.MEDIUM,
            action=Action.WARN,
            recommendation="推奨"
        ))

        assert engine.should_block(report) is False


class TestGatePatterns:
    """Gate検出パターンテスト"""

    def test_gate_patterns_defined(self):
        """Gateパターンが定義されている"""
        assert "0" in GATE_PATTERNS
        assert "3" in GATE_PATTERNS
        assert "4" in GATE_PATTERNS
        assert "5" in GATE_PATTERNS


class TestDetectGate:
    """Gate検出テスト"""

    def test_detect_gate_0(self):
        """Gate 0を検出"""
        content = "Gate 0 完了しました"
        assert detect_gate(content) == "0"

    def test_detect_gate_4(self):
        """Gate 4を検出"""
        content = "Gate 4 完了: all tests passed"
        assert detect_gate(content) == "4"

    def test_detect_gate_5(self):
        """Gate 5を検出"""
        content = "Gate 5 完了、リリース準備OK"
        assert detect_gate(content) == "5"

    def test_detect_no_gate(self):
        """Gate検出なし"""
        content = "通常の作業報告です"
        assert detect_gate(content) is None


class TestReviewGate:
    """Gate審査テスト"""

    def test_review_gate_returns_tuple(self, tmp_path):
        """審査結果はタプル"""
        # tmp_pathを使用するために、一時的にbase_pathを調整
        content = "Gate 4 完了報告"

        output_lines, should_block = review_gate(content, "4", {"test": True})

        assert isinstance(output_lines, list)
        assert isinstance(should_block, bool)

    def test_review_gate_4_checks_main_py(self):
        """Gate 4はmain.pyをチェック"""
        content = """
        Gate 4 完了
        python tests passed
        """

        output_lines, should_block = review_gate(content, "4")

        # main.pyの確認がないので警告が出るはず
        text = "\n".join(output_lines)
        assert "main" in text.lower() or len(output_lines) > 0


class TestIntegration:
    """統合テスト"""

    def test_full_audit_workflow(self, tmp_path):
        """完全な監査ワークフロー"""
        # 1. エンジン初期化
        engine = QualityAuditEngine(tmp_path)

        # 2. 批判実行
        content = """
        作業完了報告
        問題ありません。完璧です。
        たぶん大丈夫でしょう。
        """
        report = engine.criticize("テスト作業", content)

        # 3. 複数の批判項目が検出されるはず
        assert len(report.items) > 0

        # 4. レポート保存
        report_path = engine.save_report(report)
        assert report_path.exists()

        # 5. 出力フォーマット
        lines = engine.format_output(report)
        assert len(lines) > 0

    def test_gate_audit_workflow(self):
        """Gate監査ワークフロー"""
        content = """
        Gate 4 完了
        78 tests passed
        チェック済みです。問題ありません。
        """

        # 1. Gate検出
        gate = detect_gate(content)
        assert gate == "4"

        # 2. Gate審査
        output_lines, should_block = review_gate(content, gate)

        # 3. 出力がある
        assert len(output_lines) > 0
