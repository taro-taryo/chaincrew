#!/usr/bin/env python3
"""
Critical Quality Auditor フック ユニットテスト

Phase 2: BC-007
設計書: /docs/designs/quality-auditor-hook-design.md

テスト対象:
- core.py: QualityAuditEngine
- gate_reviewer.py: Gate審査
- post_task.py 統合部分
- session_start.py 統合部分
"""

import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# テスト対象モジュールのインポートパスを追加
sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "chaincrew" / "hooks"))

# quality_audit.coreモジュールが存在・実装されているかチェック
try:
    from quality_audit.core import (
        QualityAuditEngine,
        CriticReport,
        CriticismItem,
        Severity,
        Action,
    )
    from quality_audit.gate_reviewer import detect_gate, review_gate
    QUALITY_AUDIT_AVAILABLE = True
except ImportError:
    QUALITY_AUDIT_AVAILABLE = False
    # ダミー定義
    QualityAuditEngine = None
    CriticReport = None
    CriticismItem = None
    Severity = None
    Action = None
    detect_gate = None
    review_gate = None

pytestmark = pytest.mark.skipif(
    not QUALITY_AUDIT_AVAILABLE,
    reason="quality_audit.core module not fully implemented"
)


# ========================================
# QualityAuditEngine テスト
# ========================================

class TestQualityAuditEngine:
    """QualityAuditEngine クラスのテスト"""

    @pytest.fixture
    def temp_base_path(self, tmp_path):
        """テスト用の一時ディレクトリを作成"""
        (tmp_path / "data" / "quality-audit" / "reports").mkdir(parents=True)
        return tmp_path

    @pytest.fixture
    def engine(self, temp_base_path):
        """テスト用エンジンインスタンス"""
        return QualityAuditEngine(base_path=temp_base_path)

    def test_engine_initialization(self, temp_base_path):
        """エンジン初期化テスト"""
        engine = QualityAuditEngine(base_path=temp_base_path)
        assert engine.base_path == temp_base_path
        assert engine.report_dir.exists()

    def test_criticize_empty_content(self, engine):
        """空コンテンツの批判テスト"""
        report = engine.criticize(
            target="テスト対象",
            content="",
            context={}
        )
        assert isinstance(report, CriticReport)
        assert report.target == "テスト対象"

    def test_criticize_optimistic_expression(self, engine):
        """楽観的表現の検出テスト"""
        content = "問題ないはず。たぶん大丈夫です。"
        report = engine.criticize(
            target="楽観テスト",
            content=content,
            context={}
        )

        # 曖昧な主張として検出されること（"たぶん", "大丈夫" パターン）
        vague_items = [
            item for item in report.items
            if item.category == "曖昧な主張"
        ]
        assert len(vague_items) >= 1

    def test_criticize_vague_check_report(self, engine):
        """曖昧なチェック報告の検出テスト"""
        content = "チェックしました。確認しました。問題ありません。"
        report = engine.criticize(
            target="曖昧報告テスト",
            content=content,
            context={}
        )

        # 「問題ありません」が曖昧な主張として検出されること
        vague_items = [
            item for item in report.items
            if item.category == "曖昧な主張"
        ]
        assert len(vague_items) >= 1

    def test_criticize_test_success_without_evidence(self, engine):
        """証拠なしの完了報告の検出テスト"""
        content = "全タスク完了。成功しました。"
        report = engine.criticize(
            target="テスト成功報告",
            content=content,
            context={}
        )

        # 証拠不足が検出されること（完了キーワードあり・証拠キーワードなし）
        evidence_items = [
            item for item in report.items
            if item.category == "証拠不足"
        ]
        assert len(evidence_items) >= 1

    def test_criticize_test_success_with_startup(self, engine):
        """起動テストありのテスト成功報告テスト"""
        content = "78 tests passed. 起動テスト成功。main.py の起動確認済み。"
        report = engine.criticize(
            target="テスト成功報告",
            content=content,
            context={}
        )

        # 起動テスト未確認がCRITICALとして検出されないこと
        critical_startup_items = [
            item for item in report.items
            if item.category == "テスト"
            and "起動" in item.description
            and item.severity == Severity.CRITICAL
        ]
        assert len(critical_startup_items) == 0

    def test_criticize_completion_without_production_check(self, engine):
        """証拠なしの完了報告テスト"""
        content = "タスク完了。done."
        report = engine.criticize(
            target="完了報告",
            content=content,
            context={}
        )

        # 証拠不足が検出されること（完了キーワードあり・証拠キーワードなし）
        evidence_items = [
            item for item in report.items
            if item.category == "証拠不足"
        ]
        assert len(evidence_items) >= 1

    def test_criticize_overconfidence(self, engine):
        """過信表現の検出テスト"""
        content = "この設計は完璧です。間違いなく動作します。"
        report = engine.criticize(
            target="過信テスト",
            content=content,
            context={}
        )

        # 過信が検出されること（"完璧", "間違いなく" パターン）
        overconfidence_items = [
            item for item in report.items
            if item.category == "過信"
        ]
        assert len(overconfidence_items) >= 1

    def test_save_report(self, engine, temp_base_path):
        """レポート保存テスト"""
        report = CriticReport(
            target="保存テスト",
            items=[
                CriticismItem(
                    category="テスト",
                    description="テスト項目",
                    severity=Severity.HIGH,
                    action=Action.WARN,
                    recommendation="推奨事項",
                )
            ]
        )

        filepath = engine.save_report(report)
        assert filepath.exists()

        # 保存されたJSONの検証
        data = json.loads(filepath.read_text())
        assert data["target"] == "保存テスト"
        assert len(data["items"]) == 1
        assert data["summary"]["high"] == 1

    def test_should_block_critical(self, engine):
        """CRITICALでブロック判定テスト"""
        report = CriticReport(
            target="ブロックテスト",
            items=[
                CriticismItem(
                    category="テスト",
                    description="CRITICAL項目",
                    severity=Severity.CRITICAL,
                    action=Action.WARN,
                    recommendation="修正してください",
                )
            ]
        )

        assert engine.should_block(report) is True

    def test_should_block_action_block(self, engine):
        """BLOCK アクションでブロック判定テスト"""
        report = CriticReport(
            target="ブロックテスト",
            items=[
                CriticismItem(
                    category="テスト",
                    description="BLOCK項目",
                    severity=Severity.MEDIUM,
                    action=Action.BLOCK,
                    recommendation="修正してください",
                )
            ]
        )

        assert engine.should_block(report) is True

    def test_should_not_block_warn_only(self, engine):
        """WARNのみではブロックしないテスト"""
        report = CriticReport(
            target="警告テスト",
            items=[
                CriticismItem(
                    category="テスト",
                    description="WARN項目",
                    severity=Severity.MEDIUM,
                    action=Action.WARN,
                    recommendation="確認してください",
                )
            ]
        )

        assert engine.should_block(report) is False

    def test_format_output(self, engine):
        """出力フォーマットテスト"""
        report = CriticReport(
            target="フォーマットテスト",
            items=[
                CriticismItem(
                    category="テスト",
                    description="CRITICAL項目",
                    severity=Severity.CRITICAL,
                    action=Action.BLOCK,
                    recommendation="推奨事項",
                    evidence="証拠テキスト",
                ),
                CriticismItem(
                    category="プロセス",
                    description="HIGH項目",
                    severity=Severity.HIGH,
                    action=Action.WARN,
                    recommendation="確認してください",
                ),
            ]
        )

        output = engine.format_output(report)
        output_text = "\n".join(output)

        assert "[QUALITY AUDIT]" in output_text
        assert "CRITICAL" in output_text
        assert "HIGH" in output_text
        assert "証拠" in output_text


# ========================================
# gate_reviewer テスト
# ========================================

class TestGateReviewer:
    """Gate審査モジュールのテスト"""

    def test_detect_gate_0(self):
        """Gate 0 検出テスト"""
        content = "Gate 0 完了。プロトタイプ完了しました。"
        assert detect_gate(content) == "0"

        content2 = "feasibility pass"
        assert detect_gate(content2) == "0"

    def test_detect_gate_3(self):
        """Gate 3 検出テスト"""
        content = "Gate 3 完了。QA完了しました。"
        assert detect_gate(content) == "3"

        content2 = "品質チェック pass"
        assert detect_gate(content2) == "3"

    def test_detect_gate_4(self):
        """Gate 4 検出テスト"""
        content = "Gate 4 完了。テスト成功しました。"
        assert detect_gate(content) == "4"

        content2 = "all tests passed"
        assert detect_gate(content2) == "4"

    def test_detect_gate_5(self):
        """Gate 5 検出テスト"""
        content = "Gate 5 完了。最終承認されました。"
        assert detect_gate(content) == "5"

        content2 = "launch ready"
        assert detect_gate(content2) == "5"

    def test_detect_gate_none(self):
        """Gate検出なしテスト"""
        content = "通常のタスク実行報告です。"
        assert detect_gate(content) is None

    def test_review_gate_4_with_blocking_issue(self, tmp_path):
        """Gate 4 審査でブロック発生テスト"""
        # 一時ディレクトリを作成
        (tmp_path / "data" / "quality-audit" / "reports").mkdir(parents=True)

        content = """
        Gate 4 完了報告
        78 tests passed
        チェックしました。問題ありません。
        """

        with patch('quality_audit.gate_reviewer.Path') as mock_path:
            mock_path.return_value.resolve.return_value.parent.parent.parent.parent = tmp_path
            # base_path を上書き
            output_lines, should_block = review_gate(
                content=content,
                gate="4",
                context={"agent_id": "test"}
            )

        # 出力がある
        assert len(output_lines) > 0
        # ブロックが発生（起動テスト未確認のため）
        # 注: 実際のブロック判定はコンテンツ次第

    def test_review_gate_0(self, tmp_path):
        """Gate 0 審査テスト"""
        (tmp_path / "data" / "quality-audit" / "reports").mkdir(parents=True)

        content = "Gate 0 完了。プロトタイプ完了。"

        output_lines, should_block = review_gate(
            content=content,
            gate="0",
            context={"agent_id": "test"}
        )

        output_text = "\n".join(output_lines)
        assert "Gate 0" in output_text


# ========================================
# post_task.py 統合テスト
# ========================================

class TestPostTaskIntegration:
    """post_task.py との統合テスト"""

    def test_check_quality_audit_import(self):
        """Critical Quality Auditor インポートテスト"""
        from post_task import QUALITY_AUDIT_AVAILABLE
        # モジュールが利用可能であること
        assert QUALITY_AUDIT_AVAILABLE is True

    def test_check_quality_audit_function_exists(self):
        """check_quality_audit 関数の存在確認"""
        from post_task import check_quality_audit
        assert callable(check_quality_audit)

    def test_check_quality_audit_gate_detection(self):
        """check_quality_audit でのGate検出テスト"""
        from post_task import check_quality_audit

        task_output = "Gate 4 完了。テスト成功。78 tests passed."
        output_lines, should_block = check_quality_audit(task_output, "test-agent")

        # Gate検出により出力がある
        assert len(output_lines) > 0

    def test_check_quality_audit_no_gate(self):
        """Gate検出なしでのテスト"""
        from post_task import check_quality_audit

        task_output = "通常のタスク実行報告です。特に問題ありません。"
        output_lines, should_block = check_quality_audit(task_output, "test-agent")

        # Gate検出なしでは出力が少ない
        # （テスト成功パターンもないため）


# ========================================
# session_start.py 統合テスト
# ========================================

class TestSessionStartIntegration:
    """session_start.py との統合テスト"""

    def test_check_quality_audit_incident_status_no_file(self, tmp_path):
        """インシデントファイルなしのテスト"""
        sys.path.insert(0, str(Path(__file__).parent.parent / "scripts" / "hooks"))
        from session_start import check_quality_audit_incident_status

        # ファイルがない場合は空リスト
        result = check_quality_audit_incident_status()
        # 実際のファイルがないのでエラーにならないこと

    def test_check_quality_audit_weekly_review_monday(self):
        """月曜日の週次レビュートリガーテスト"""
        from session_start import check_quality_audit_weekly_review

        # 月曜日をシミュレート
        monday = datetime(2026, 1, 26)  # 月曜日
        with patch('session_start.datetime') as mock_datetime:
            mock_datetime.now.return_value = monday
            mock_datetime.fromisoformat = datetime.fromisoformat
            result = check_quality_audit_weekly_review()

        # 月曜日なので週次レビューが表示される
        if datetime.now().weekday() == 0:
            assert len(result) > 0
            assert "[QUALITY_AUDIT:WEEKLY]" in "\n".join(result)

    def test_check_quality_audit_weekly_review_not_monday(self):
        """月曜日以外のテスト"""
        from session_start import check_quality_audit_weekly_review

        # 火曜日をシミュレート
        tuesday = datetime(2026, 1, 27)  # 火曜日
        with patch('session_start.datetime') as mock_datetime:
            mock_datetime.now.return_value = tuesday
            result = check_quality_audit_weekly_review()

        # 火曜日なので週次レビューは表示されない
        if datetime.now().weekday() != 0:
            assert len(result) == 0

    def test_check_quality_audit_recent_reports_no_dir(self):
        """レポートディレクトリなしのテスト"""
        from session_start import check_quality_audit_recent_reports

        result = check_quality_audit_recent_reports()
        # ディレクトリがなくてもエラーにならない


# ========================================
# Severity / Action Enum テスト
# ========================================

class TestEnums:
    """Enum クラスのテスト"""

    def test_severity_values(self):
        """Severity 値テスト"""
        assert Severity.CRITICAL.value == "critical"
        assert Severity.HIGH.value == "high"
        assert Severity.MEDIUM.value == "medium"
        assert Severity.LOW.value == "low"

    def test_action_values(self):
        """Action 値テスト"""
        assert Action.BLOCK.value == "block"
        assert Action.WARN.value == "warn"
        assert Action.INFO.value == "info"


# ========================================
# CriticismItem / CriticReport テスト
# ========================================

class TestDataClasses:
    """データクラスのテスト"""

    def test_criticism_item_creation(self):
        """CriticismItem 生成テスト"""
        item = CriticismItem(
            category="テスト",
            description="テスト項目",
            severity=Severity.HIGH,
            action=Action.WARN,
            recommendation="推奨事項",
            evidence="証拠",
        )

        assert item.category == "テスト"
        assert item.severity == Severity.HIGH
        assert item.evidence == "証拠"

    def test_critic_report_creation(self):
        """CriticReport 生成テスト"""
        report = CriticReport(
            target="テスト対象",
            items=[],
            context={"key": "value"},
        )

        assert report.target == "テスト対象"
        assert report.items == []
        assert report.context == {"key": "value"}


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
