"""
GateAuditor テスト

CRITICAL-001対応: Critical Quality Auditor Gate統合テスト
対象: scripts/chaincrew/gate_auditor.py
"""

import pytest
import json
from unittest.mock import MagicMock, patch
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from chaincrew.gate_auditor import GateAuditor, AuditResult, AuditFinding, get_auditor
from chaincrew.models import TaskResult


class TestGateAuditorInit:
    """GateAuditor初期化テスト"""

    def test_init_creates_auditor(self, tmp_path):
        """初期化が正常に完了する"""
        auditor = GateAuditor(tmp_path)
        assert auditor is not None
        assert auditor.base_path == tmp_path

    def test_init_creates_report_directory(self, tmp_path):
        """レポートディレクトリが作成される"""
        auditor = GateAuditor(tmp_path)
        assert auditor.report_path.exists()

    def test_get_auditor_returns_instance(self):
        """get_auditor()がインスタンスを返す"""
        auditor = get_auditor()
        assert isinstance(auditor, GateAuditor)


class TestGateAuditorShouldAudit:
    """GateAuditor.should_audit()のテスト"""

    @pytest.fixture
    def auditor(self, tmp_path):
        return GateAuditor(tmp_path)

    def test_should_audit_feasibility_flow(self, auditor):
        """feasibilityフローでprototype_completeトリガーはTrue"""
        result = auditor.should_audit(
            flow="feasibility",
            task="技術検証を行う",
            trigger="prototype_complete"
        )
        assert result is True

    def test_should_audit_content_flow(self, auditor):
        """contentフローでqa_completeトリガーはTrue"""
        result = auditor.should_audit(
            flow="content",
            task="記事を書く",
            trigger="qa_complete"
        )
        assert result is True

    def test_should_audit_launch_flow(self, auditor):
        """launchフローでfinal_approvalトリガーはTrue"""
        result = auditor.should_audit(
            flow="launch",
            task="成果物を公開",
            trigger="final_approval"
        )
        assert result is True

    def test_should_audit_infra_flow(self, auditor):
        """infraフローでtest_successトリガーはTrue"""
        result = auditor.should_audit(
            flow="infra",
            task="バグ修正",
            trigger="test_success"
        )
        assert result is True

    def test_should_not_audit_wrong_flow(self, auditor):
        """対象外フローはFalse"""
        result = auditor.should_audit(
            flow="research",
            task="市場調査",
            trigger="qa_complete"
        )
        assert result is False

    def test_should_not_audit_skip_pattern(self, auditor):
        """Skip pattern returns False"""
        result = auditor.should_audit(
            flow="content",
            task="urgent article writing",
            trigger="qa_complete"
        )
        assert result is False

    def test_should_not_audit_15min_rule(self, auditor):
        """15-minute rule skip"""
        result = auditor.should_audit(
            flow="feasibility",
            task="15-minute rule PoC implementation",
            trigger="prototype_complete"
        )
        assert result is False

    def test_should_not_audit_disabled(self, auditor):
        """機能が無効の場合False"""
        auditor.config["enabled"] = False
        result = auditor.should_audit(
            flow="content",
            task="記事を書く",
            trigger="qa_complete"
        )
        assert result is False


class TestGateAuditorGetGateForFlow:
    """GateAuditor.get_gate_for_flow()のテスト"""

    @pytest.fixture
    def auditor(self, tmp_path):
        return GateAuditor(tmp_path)

    def test_get_gate_0_for_feasibility(self, auditor):
        """feasibility + prototype_complete → gate_0"""
        gate = auditor.get_gate_for_flow("feasibility", "prototype_complete")
        assert gate == "gate_0"

    def test_get_gate_3_for_content(self, auditor):
        """content + qa_complete → gate_3"""
        gate = auditor.get_gate_for_flow("content", "qa_complete")
        assert gate == "gate_3"

    def test_get_gate_4_for_infra(self, auditor):
        """infra + test_success → gate_4"""
        gate = auditor.get_gate_for_flow("infra", "test_success")
        assert gate == "gate_4"

    def test_get_gate_5_for_launch(self, auditor):
        """launch + final_approval → gate_5"""
        gate = auditor.get_gate_for_flow("launch", "final_approval")
        assert gate == "gate_5"

    def test_get_gate_none_for_unknown(self, auditor):
        """未知の組み合わせはNone"""
        gate = auditor.get_gate_for_flow("unknown", "unknown_trigger")
        assert gate is None


class TestGateAuditorAudit:
    """GateAuditor.audit()のテスト"""

    @pytest.fixture
    def auditor(self, tmp_path):
        return GateAuditor(tmp_path)

    @pytest.fixture
    def success_result(self):
        return TaskResult(
            success=True,
            output="テスト成功",
            task_id="test-123",
            retry_count=0,
            duration_seconds=10.0
        )

    def test_audit_returns_result(self, auditor, success_result):
        """audit()がAuditResultを返す"""
        result = auditor.audit(
            gate="gate_3",
            flow="content",
            task="記事を書く",
            result=success_result,
            output="## タイトル\n\n本文です。" * 20
        )
        assert isinstance(result, AuditResult)
        assert result.gate == "gate_3"
        assert result.flow == "content"

    def test_audit_passes_with_good_output(self, auditor, success_result):
        """良い出力で監査パス"""
        output = """
## テスト結果

テストを実行しました。

### 検証内容
- 機能テスト: 合格
- レビュー済み
- 完了確認済み
""" * 5
        result = auditor.audit(
            gate="gate_3",
            flow="content",
            task="記事を書く",
            result=success_result,
            output=output
        )
        # CRITICAL/HIGHがなければpass
        blocking = any(f.severity in ["CRITICAL", "HIGH"] for f in result.findings)
        assert result.passed == (not blocking)

    def test_audit_fails_on_failed_task(self, auditor):
        """タスク失敗時は監査失敗"""
        failed_result = TaskResult(
            success=False,
            output="エラー",
            task_id="test-123",
            retry_count=0,
            duration_seconds=10.0
        )
        result = auditor.audit(
            gate="gate_0",
            flow="feasibility",
            task="PoC実装",
            result=failed_result,
            output="エラーが発生しました"
        )
        # 失敗タスクにはCRITICAL findingが追加される
        critical_findings = [f for f in result.findings if f.severity == "CRITICAL"]
        assert len(critical_findings) >= 1

    def test_audit_detects_import_error(self, auditor, success_result):
        """インポートエラー検出"""
        output = "ModuleNotFoundError: No module named 'xyz'"
        result = auditor.audit(
            gate="gate_0",
            flow="feasibility",
            task="PoC実装",
            result=success_result,
            output=output
        )
        dep_findings = [f for f in result.findings if f.check_type == "dependency_check"]
        assert len(dep_findings) >= 1
        assert dep_findings[0].severity == "CRITICAL"

    def test_audit_saves_report(self, auditor, success_result):
        """監査レポートが保存される"""
        auditor.audit(
            gate="gate_3",
            flow="content",
            task="テストタスク",
            result=success_result,
            output="テスト出力"
        )
        # レポートファイルが存在することを確認
        reports = list(auditor.report_path.glob("audit_*.json"))
        assert len(reports) >= 1


class TestGateAuditorChecks:
    """GateAuditor個別チェックのテスト"""

    @pytest.fixture
    def auditor(self, tmp_path):
        return GateAuditor(tmp_path)

    @pytest.fixture
    def success_result(self):
        return TaskResult(
            success=True,
            output="OK",
            task_id="test-123",
            retry_count=0,
            duration_seconds=10.0
        )

    def test_check_execution_test_no_evidence(self, auditor, success_result):
        """テスト実行証拠なしでHIGH"""
        findings = auditor._check_execution_test(
            task="実装",
            result=success_result,
            output="実装しました"
        )
        high_findings = [f for f in findings if f.severity == "HIGH"]
        assert len(high_findings) >= 1

    def test_check_execution_test_with_evidence(self, auditor, success_result):
        """テスト実行証拠ありでfindingなし"""
        findings = auditor._check_execution_test(
            task="実装",
            result=success_result,
            output="テストを実行して確認しました。pytest passed"
        )
        high_findings = [f for f in findings if f.severity == "HIGH"]
        assert len(high_findings) == 0

    def test_check_customer_usability_short_output(self, auditor, success_result):
        """短すぎる出力でMEDIUM"""
        findings = auditor._check_customer_usability(
            task="記事",
            result=success_result,
            output="短い"
        )
        medium_findings = [f for f in findings if f.severity == "MEDIUM"]
        assert len(medium_findings) >= 1

    def test_check_customer_usability_todo_remaining(self, auditor, success_result):
        """TODO残存でMEDIUM"""
        findings = auditor._check_customer_usability(
            task="記事",
            result=success_result,
            output="長い出力です" * 20 + " TODO: 後で修正"
        )
        medium_findings = [f for f in findings if f.severity == "MEDIUM"]
        assert len(medium_findings) >= 1

    def test_check_production_readiness_debug_code(self, auditor, success_result):
        """デバッグコード残存でMEDIUM"""
        findings = auditor._check_production_readiness(
            task="実装",
            result=success_result,
            output="print(debug_value)"
        )
        medium_findings = [f for f in findings if f.severity == "MEDIUM"]
        assert len(medium_findings) >= 1

    def test_check_production_readiness_localhost(self, auditor, success_result):
        """localhost参照でMEDIUM"""
        findings = auditor._check_production_readiness(
            task="実装",
            result=success_result,
            output="API_URL = 'http://localhost:8080'"
        )
        medium_findings = [f for f in findings if f.severity == "MEDIUM"]
        assert len(medium_findings) >= 1


class TestAuditResult:
    """AuditResultモデルのテスト"""

    def test_audit_result_creation(self):
        """AuditResult作成"""
        result = AuditResult(
            gate="gate_3",
            flow="content",
            task="テストタスク",
            passed=True
        )
        assert result.gate == "gate_3"
        assert result.passed is True

    def test_audit_result_to_dict(self):
        """辞書変換"""
        result = AuditResult(
            gate="gate_3",
            flow="content",
            task="テストタスク",
            passed=True,
            findings=[
                AuditFinding(
                    severity="MEDIUM",
                    description="テスト問題",
                    check_type="test"
                )
            ]
        )
        d = result.to_dict()
        assert d["gate"] == "gate_3"
        assert len(d["findings"]) == 1

    def test_has_blocking_issues_with_critical(self):
        """CRITICAL問題ありでTrue"""
        result = AuditResult(
            gate="gate_3",
            flow="content",
            task="テスト",
            passed=False,
            findings=[
                AuditFinding(severity="CRITICAL", description="問題", check_type="test")
            ]
        )
        assert result.has_blocking_issues() is True

    def test_has_blocking_issues_with_high(self):
        """HIGH問題ありでTrue"""
        result = AuditResult(
            gate="gate_3",
            flow="content",
            task="テスト",
            passed=False,
            findings=[
                AuditFinding(severity="HIGH", description="問題", check_type="test")
            ]
        )
        assert result.has_blocking_issues() is True

    def test_has_blocking_issues_with_medium_only(self):
        """MEDIUM問題のみでFalse"""
        result = AuditResult(
            gate="gate_3",
            flow="content",
            task="テスト",
            passed=False,
            findings=[
                AuditFinding(severity="MEDIUM", description="問題", check_type="test")
            ]
        )
        assert result.has_blocking_issues() is False


class TestAuditFinding:
    """AuditFindingモデルのテスト"""

    def test_finding_creation(self):
        """AuditFinding作成"""
        finding = AuditFinding(
            severity="HIGH",
            description="テスト問題",
            check_type="execution_test",
            evidence="証拠",
            recommendation="推奨事項"
        )
        assert finding.severity == "HIGH"
        assert finding.description == "テスト問題"

    def test_finding_default_values(self):
        """デフォルト値"""
        finding = AuditFinding(
            severity="LOW",
            description="軽微",
            check_type="test"
        )
        assert finding.evidence == ""
        assert finding.recommendation == ""
