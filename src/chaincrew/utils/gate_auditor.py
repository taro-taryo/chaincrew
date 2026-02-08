"""
Gate Auditor - Critical Quality Auditor Gate統合

CRITICAL-001対応: フロー完了時にCritical Quality Auditorによる
厳格な品質検証を実施する。

Gate審査ポイント:
- Gate 0: プロトタイプ完了後（feasibilityフロー）
- Gate 3: QA完了後・公開前（content, launchフロー）
- Gate 4: テスト成功後（infraフロー）
- Gate 5: 最終承認前（launchフロー）

設計書: /docs/designs/critical-quality-auditor-integration.md
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field

from .constants import QUALITY_GATE_CONFIG, BASE_PATH
from .models import TaskResult


@dataclass
class AuditFinding:
    """監査で検出された問題"""
    severity: str  # CRITICAL, HIGH, MEDIUM, LOW
    description: str
    check_type: str
    evidence: str = ""
    recommendation: str = ""


@dataclass
class AuditResult:
    """監査結果"""
    gate: str
    flow: str
    task: str
    passed: bool
    findings: List[AuditFinding] = field(default_factory=list)
    audited_at: str = field(default_factory=lambda: datetime.now().isoformat())
    auditor: str = "Critical Quality Auditor"

    def to_dict(self) -> Dict[str, Any]:
        """辞書形式に変換"""
        return {
            "gate": self.gate,
            "flow": self.flow,
            "task": self.task[:200],
            "passed": self.passed,
            "findings": [
                {
                    "severity": f.severity,
                    "description": f.description,
                    "check_type": f.check_type,
                    "evidence": f.evidence[:500] if f.evidence else "",
                    "recommendation": f.recommendation,
                }
                for f in self.findings
            ],
            "audited_at": self.audited_at,
            "auditor": self.auditor,
        }

    def has_blocking_issues(self) -> bool:
        """ブロッキング問題があるか"""
        severity_config = QUALITY_GATE_CONFIG.get("severity_levels", {})
        for finding in self.findings:
            level_config = severity_config.get(finding.severity, {})
            if level_config.get("block", False):
                return True
        return False


class GateAuditor:
    """
    Gate Auditor - フロー完了時の品質監査

    Critical Quality Auditorの検証ロジックをGate審査ポイントで実行する。
    """

    def __init__(self, base_path: Path = None):
        self.base_path = base_path or BASE_PATH
        self.config = QUALITY_GATE_CONFIG
        self.report_path = self.base_path / self.config.get("report_path", "data/quality-audit/reports")
        self.report_path.mkdir(parents=True, exist_ok=True)

    def should_audit(self, flow: str, task: str, trigger: str) -> bool:
        """
        監査を実行すべきかどうかを判定

        Args:
            flow: フロー名
            task: タスク内容
            trigger: トリガー種別（prototype_complete, qa_complete等）

        Returns:
            監査を実行すべき場合True
        """
        # 機能が無効の場合
        if not self.config.get("enabled", True):
            return False

        # スキップパターンに該当する場合
        skip_patterns = self.config.get("skip_patterns", [])
        for pattern in skip_patterns:
            if pattern in task:
                return False

        # トリガーに対応するGateを検索
        for gate_name, gate_config in self.config.get("gates", {}).items():
            if gate_config.get("trigger") == trigger:
                if flow in gate_config.get("flows", []):
                    return True

        return False

    def get_gate_for_flow(self, flow: str, trigger: str) -> Optional[str]:
        """
        フローとトリガーに対応するGate名を取得

        Args:
            flow: フロー名
            trigger: トリガー種別

        Returns:
            Gate名（gate_0, gate_3等）またはNone
        """
        for gate_name, gate_config in self.config.get("gates", {}).items():
            if gate_config.get("trigger") == trigger:
                if flow in gate_config.get("flows", []):
                    return gate_name
        return None

    def audit(
        self,
        gate: str,
        flow: str,
        task: str,
        result: TaskResult,
        output: str = ""
    ) -> AuditResult:
        """
        Gate監査を実行

        Args:
            gate: Gate名（gate_0, gate_3, gate_4, gate_5）
            flow: フロー名
            task: タスク内容
            result: タスク実行結果
            output: タスク出力

        Returns:
            AuditResult: 監査結果
        """
        gate_config = self.config.get("gates", {}).get(gate, {})
        checks = gate_config.get("checks", [])

        findings = []

        # 各チェックを実行
        for check_type in checks:
            check_findings = self._run_check(check_type, task, result, output)
            findings.extend(check_findings)

        # 結果判定
        passed = not any(
            f.severity in ["CRITICAL", "HIGH"]
            for f in findings
        )

        audit_result = AuditResult(
            gate=gate,
            flow=flow,
            task=task,
            passed=passed,
            findings=findings,
        )

        # レポート保存
        self._save_report(audit_result)

        return audit_result

    def _run_check(
        self,
        check_type: str,
        task: str,
        result: TaskResult,
        output: str
    ) -> List[AuditFinding]:
        """
        個別チェックを実行

        Args:
            check_type: チェック種別
            task: タスク内容
            result: タスク実行結果
            output: タスク出力

        Returns:
            検出された問題のリスト
        """
        check_methods = {
            "execution_test": self._check_execution_test,
            "dependency_check": self._check_dependencies,
            "customer_usability": self._check_customer_usability,
            "edge_cases": self._check_edge_cases,
            "production_readiness": self._check_production_readiness,
            "integration_test": self._check_integration_test,
            "full_process_review": self._check_full_process,
        }

        check_method = check_methods.get(check_type)
        if check_method:
            return check_method(task, result, output)

        return []

    def _check_execution_test(
        self,
        task: str,
        result: TaskResult,
        output: str
    ) -> List[AuditFinding]:
        """本当に動くかチェック"""
        findings = []

        # テスト実行の証拠がない
        test_keywords = ["テスト", "test", "pytest", "検証", "動作確認"]
        has_test_evidence = any(kw in output.lower() for kw in test_keywords)

        if not has_test_evidence:
            findings.append(AuditFinding(
                severity="HIGH",
                description="テスト実行の証拠がない",
                check_type="execution_test",
                evidence="出力にテスト関連キーワードが見つからない",
                recommendation="pytest等でテストを実行し、結果を含めてください",
            ))

        # 成功フラグがFalseの場合
        if not result.success:
            findings.append(AuditFinding(
                severity="CRITICAL",
                description="タスク実行が失敗している",
                check_type="execution_test",
                evidence=f"result.success = False",
                recommendation="エラーを修正してから再実行してください",
            ))

        return findings

    def _check_dependencies(
        self,
        task: str,
        result: TaskResult,
        output: str
    ) -> List[AuditFinding]:
        """依存関係チェック"""
        findings = []

        # インポートエラーパターン
        import_error_patterns = [
            r"ModuleNotFoundError",
            r"ImportError",
            r"No module named",
        ]

        for pattern in import_error_patterns:
            if re.search(pattern, output, re.IGNORECASE):
                findings.append(AuditFinding(
                    severity="CRITICAL",
                    description="依存関係エラーが検出された",
                    check_type="dependency_check",
                    evidence=f"パターン '{pattern}' が出力に含まれている",
                    recommendation="必要な依存パッケージをインストールしてください",
                ))
                break

        return findings

    def _check_customer_usability(
        self,
        task: str,
        result: TaskResult,
        output: str
    ) -> List[AuditFinding]:
        """顧客視点での使用可能性チェック"""
        findings = []

        # 出力が短すぎる
        if len(output.strip()) < 100:
            findings.append(AuditFinding(
                severity="MEDIUM",
                description="出力が短すぎる - ユーザーに価値を提供できていない可能性",
                check_type="customer_usability",
                evidence=f"出力長: {len(output.strip())}文字",
                recommendation="より詳細な出力を提供してください",
            ))

        # 「TODO」「FIXME」が残っている
        if "TODO" in output or "FIXME" in output:
            findings.append(AuditFinding(
                severity="MEDIUM",
                description="未完了マーカー（TODO/FIXME）が残っている",
                check_type="customer_usability",
                evidence="出力にTODOまたはFIXMEが含まれている",
                recommendation="全てのTODO/FIXMEを解決してください",
            ))

        return findings

    def _check_edge_cases(
        self,
        task: str,
        result: TaskResult,
        output: str
    ) -> List[AuditFinding]:
        """エッジケース考慮チェック"""
        findings = []

        # エラーハンドリングの言及がない
        error_handling_keywords = ["例外", "エラー処理", "try", "except", "catch", "error handling"]
        has_error_handling = any(kw in output.lower() for kw in error_handling_keywords)

        if not has_error_handling and "コード" in task:
            findings.append(AuditFinding(
                severity="LOW",
                description="エラーハンドリングの言及がない",
                check_type="edge_cases",
                evidence="出力にエラー処理関連キーワードがない",
                recommendation="エッジケースとエラーハンドリングを考慮してください",
            ))

        return findings

    def _check_production_readiness(
        self,
        task: str,
        result: TaskResult,
        output: str
    ) -> List[AuditFinding]:
        """本番環境での動作準備チェック"""
        findings = []

        # デバッグコードが残っている
        debug_patterns = [
            r"print\s*\(",
            r"console\.log",
            r"debugger",
            r"breakpoint\(\)",
        ]

        for pattern in debug_patterns:
            if re.search(pattern, output):
                findings.append(AuditFinding(
                    severity="MEDIUM",
                    description="デバッグコードが残っている可能性",
                    check_type="production_readiness",
                    evidence=f"パターン '{pattern}' が検出された",
                    recommendation="デバッグコードを削除してください",
                ))

        # 環境依存の警告
        if "localhost" in output or "127.0.0.1" in output:
            findings.append(AuditFinding(
                severity="MEDIUM",
                description="ローカルホスト参照が残っている",
                check_type="production_readiness",
                evidence="localhost または 127.0.0.1 が出力に含まれている",
                recommendation="本番環境用の設定に変更してください",
            ))

        return findings

    def _check_integration_test(
        self,
        task: str,
        result: TaskResult,
        output: str
    ) -> List[AuditFinding]:
        """統合テストチェック"""
        findings = []

        # 統合テストの証拠
        integration_keywords = ["統合テスト", "integration test", "E2E", "end-to-end"]
        has_integration_test = any(kw in output.lower() for kw in integration_keywords)

        if not has_integration_test and "infra" in task.lower():
            findings.append(AuditFinding(
                severity="MEDIUM",
                description="統合テストの証拠がない",
                check_type="integration_test",
                evidence="統合テスト関連キーワードが見つからない",
                recommendation="統合テストを実行し、結果を含めてください",
            ))

        return findings

    def _check_full_process(
        self,
        task: str,
        result: TaskResult,
        output: str
    ) -> List[AuditFinding]:
        """全プロセスレビュー"""
        findings = []

        # 最終確認チェックリスト項目
        checklist_items = [
            ("テスト", "テスト実行の確認"),
            ("レビュー", "レビュー実施の確認"),
            ("完了", "完了状態の確認"),
        ]

        missing_items = []
        for keyword, description in checklist_items:
            if keyword not in output:
                missing_items.append(description)

        if missing_items:
            findings.append(AuditFinding(
                severity="LOW",
                description="最終チェックリスト項目が不足",
                check_type="full_process_review",
                evidence=f"不足項目: {', '.join(missing_items)}",
                recommendation="最終チェックリストを全て確認してください",
            ))

        return findings

    def _save_report(self, audit_result: AuditResult) -> Path:
        """監査レポートを保存"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"audit_{audit_result.gate}_{timestamp}.json"
        report_file = self.report_path / filename

        report_data = {
            "audit_result": audit_result.to_dict(),
            "config_used": {
                "gate": audit_result.gate,
                "checks": self.config.get("gates", {}).get(audit_result.gate, {}).get("checks", []),
            },
        }

        report_file.write_text(json.dumps(report_data, ensure_ascii=False, indent=2))

        return report_file


def get_auditor(base_path: Path = None) -> GateAuditor:
    """GateAuditorインスタンスを取得"""
    return GateAuditor(base_path)
