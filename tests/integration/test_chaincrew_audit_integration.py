"""
ChainCrew 監査システム統合テスト

監査システム全体の統合テスト
- 静的解析 + 参照整合性の連携
- 監査レポート生成
- E2Eワークフロー
"""

import pytest
import json
from pathlib import Path
from datetime import datetime
from unittest.mock import patch, MagicMock

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from audit.models import AuditIssue, AuditSummary, AuditReport
from audit.static_analyzer import StaticAnalyzer
from audit.reference_checker import ReferenceChecker


@pytest.mark.integration
class TestAuditSystemIntegration:
    """監査システム統合テスト"""

    @pytest.fixture
    def mock_project(self, temp_dir):
        """テスト用プロジェクト構造を作成"""
        # ディレクトリ構造
        (temp_dir / "agents").mkdir()
        (temp_dir / "config").mkdir()
        (temp_dir / "scripts").mkdir()
        (temp_dir / "scripts" / "chaincrew").mkdir()

        # エージェント定義
        (temp_dir / "agents" / "copywriter.md").write_text("# Copywriter Agent")
        (temp_dir / "agents" / "editor.md").write_text("# Editor Agent")

        # 設定ファイル
        (temp_dir / "config" / "mission.json").write_text(json.dumps({
            "mission": "Test mission"
        }))

        # Pythonファイル
        (temp_dir / "scripts" / "main.py").write_text("""
import os
from pathlib import Path

def main():
    print("Hello, World!")

if __name__ == "__main__":
    main()
""")

        (temp_dir / "scripts" / "chaincrew" / "__init__.py").write_text("")
        (temp_dir / "scripts" / "chaincrew" / "models.py").write_text("""
from dataclasses import dataclass

@dataclass
class TaskConfig:
    task: str
    task_id: str = ""
""")

        return temp_dir

    def test_static_analyzer_and_reference_checker_integration(self, mock_project):
        """静的解析と参照整合性チェックの統合"""
        # 静的解析を実行
        static_analyzer = StaticAnalyzer(
            [mock_project / "scripts"],
            project_root=mock_project
        )
        static_issues = static_analyzer.run_all()

        # 参照整合性チェックを実行
        ref_checker = ReferenceChecker(mock_project)
        with patch.object(ref_checker, '_get_flows_agents') as mock_flows:
            mock_flows.return_value = {"content": ["copywriter", "editor"]}
            ref_issues = ref_checker.run_all()

        # 両方の結果を結合
        all_issues = static_issues + ref_issues

        # 正常なプロジェクトなので重大なissueは少ない
        critical_issues = [i for i in all_issues if i.severity == "critical"]
        assert len(critical_issues) == 0

    def test_audit_report_generation(self, mock_project):
        """監査レポート生成の統合テスト"""
        # 監査を実行
        static_analyzer = StaticAnalyzer(
            [mock_project / "scripts"],
            project_root=mock_project
        )
        static_issues = static_analyzer.run_all()

        ref_checker = ReferenceChecker(mock_project)
        with patch.object(ref_checker, '_get_flows_agents') as mock_flows:
            mock_flows.return_value = {"content": ["copywriter", "editor"]}
            ref_issues = ref_checker.run_all()

        # レポート生成
        all_issues = static_issues + ref_issues
        report = AuditReport(
            timestamp=datetime.now().isoformat(),
            summary=AuditSummary.from_issues(all_issues),
            issues=all_issues,
            passed_checks=static_analyzer.get_passed_checks() + ref_checker.get_passed_checks(),
            skipped_checks=static_analyzer.get_skipped_checks() + ref_checker.get_skipped_checks(),
            execution_time_sec=1.5,
            target_path=str(mock_project)
        )

        # レポートが正しく生成されていること
        assert report.summary.total_issues == len(all_issues)
        assert len(report.passed_checks) > 0

        # JSON出力
        json_output = report.to_json()
        assert json.loads(json_output) is not None

        # HTML出力
        html_output = report.to_html()
        assert "<!DOCTYPE html>" in html_output
        assert "Audit Report" in html_output

    def test_audit_report_save(self, mock_project, temp_dir):
        """監査レポートのファイル保存テスト"""
        report = AuditReport(
            timestamp=datetime.now().isoformat(),
            summary=AuditSummary(total_issues=2, critical=0, high=1, medium=1, low=0),
            issues=[
                AuditIssue(
                    id="S-01-001",
                    category="static_analysis",
                    check_id="S-01",
                    severity="high",
                    file="test.py",
                    message="Test issue"
                ),
                AuditIssue(
                    id="R-01-001",
                    category="reference",
                    check_id="R-01",
                    severity="medium",
                    file="config.json",
                    message="Reference issue"
                ),
            ],
            passed_checks=["S-02", "S-03"],
            skipped_checks=["E-01"],
            execution_time_sec=2.0,
            target_path=str(mock_project)
        )

        output_dir = temp_dir / "audit_output"

        # JSON保存
        json_path = report.save_json(str(output_dir))
        assert Path(json_path).exists()
        saved_data = json.loads(Path(json_path).read_text())
        assert saved_data["summary"]["total_issues"] == 2

        # HTML保存
        html_path = report.save_html(str(output_dir))
        assert Path(html_path).exists()
        html_content = Path(html_path).read_text()
        assert "S-01-001" in html_content
        assert "R-01-001" in html_content


@pytest.mark.integration
class TestAuditWithProblematicCode:
    """問題のあるコードに対する監査テスト"""

    @pytest.fixture
    def problematic_project(self, temp_dir):
        """問題のあるプロジェクト構造を作成"""
        (temp_dir / "agents").mkdir()
        (temp_dir / "config").mkdir()
        (temp_dir / "scripts").mkdir()

        # 構文エラーのあるファイル
        (temp_dir / "scripts" / "syntax_error.py").write_text("""
def broken_function(
    print("missing parenthesis")
""")

        # セキュリティ問題のあるファイル
        (temp_dir / "scripts" / "security_issue.py").write_text("""
PASSWORD = "hardcoded_password_123"
API_KEY = "sk-abcdefghijklmnop123456"

def dangerous():
    user_input = input()
    eval(user_input)
""")

        # 未使用インポートのあるファイル
        (temp_dir / "scripts" / "unused_imports.py").write_text("""
import os
import sys
import json
import re

# Only os is used
print(os.getcwd())
""")

        # 不正なJSON
        (temp_dir / "config" / "invalid.json").write_text("not valid json {{{")

        # 必須キーがないmission.json
        (temp_dir / "config" / "mission.json").write_text('{"other": "value"}')

        return temp_dir

    def test_detects_all_issues(self, problematic_project):
        """全ての問題を検出すること"""
        # 静的解析
        static_analyzer = StaticAnalyzer(
            [problematic_project / "scripts"],
            project_root=problematic_project
        )
        static_issues = static_analyzer.run_all()

        # 参照整合性
        ref_checker = ReferenceChecker(problematic_project)
        with patch.object(ref_checker, '_get_flows_agents') as mock_flows:
            mock_flows.return_value = {}
            ref_issues = ref_checker.run_all()

        all_issues = static_issues + ref_issues

        # 構文エラーが検出されること
        syntax_issues = [i for i in all_issues if i.check_id == "S-01"]
        assert len(syntax_issues) >= 1

        # セキュリティ問題が検出されること
        security_issues = [i for i in all_issues if i.check_id == "S-06"]
        assert len(security_issues) >= 2  # パスワード, eval

        # 未使用インポートが検出されること
        unused_issues = [i for i in all_issues if i.check_id == "S-03"]
        assert len(unused_issues) >= 2  # sys, json, re

        # JSONパースエラーが検出されること
        json_issues = [i for i in all_issues if "JSON" in i.message]
        assert len(json_issues) >= 1

        # 必須キー不足が検出されること
        missing_key_issues = [i for i in all_issues if "必須キー" in i.message]
        assert len(missing_key_issues) >= 1

    def test_severity_levels_correct(self, problematic_project):
        """重要度が正しく設定されていること"""
        static_analyzer = StaticAnalyzer(
            [problematic_project / "scripts"],
            project_root=problematic_project
        )
        issues = static_analyzer.run_all()

        # 構文エラーはcritical
        syntax_issues = [i for i in issues if i.check_id == "S-01"]
        for issue in syntax_issues:
            assert issue.severity in ("critical", "high")

        # ハードコードされたパスワードはcritical
        password_issues = [i for i in issues if "パスワード" in i.message]
        for issue in password_issues:
            assert issue.severity == "critical"

        # 未使用インポートはlow
        unused_issues = [i for i in issues if i.check_id == "S-03"]
        for issue in unused_issues:
            assert issue.severity == "low"


@pytest.mark.integration
class TestAuditReportRoundTrip:
    """監査レポートのシリアライズ/デシリアライズテスト"""

    def test_json_round_trip(self, sample_audit_report_data):
        """JSON経由のラウンドトリップ"""
        # サンプルデータからレポート作成
        original = AuditReport.from_dict(sample_audit_report_data)

        # JSON変換
        json_str = original.to_json()

        # JSON復元
        restored = AuditReport.from_json(json_str)

        # 内容が一致すること
        assert restored.timestamp == original.timestamp
        assert restored.summary.total_issues == original.summary.total_issues
        assert len(restored.issues) == len(original.issues)
        assert restored.passed_checks == original.passed_checks

    def test_issue_round_trip(self):
        """AuditIssueのラウンドトリップ"""
        original = AuditIssue(
            id="S-01-001",
            category="static_analysis",
            check_id="S-01",
            severity="high",
            file="test.py",
            message="エラーメッセージ",
            line=42,
            fix_hint="修正のヒント"
        )

        # 辞書変換
        d = original.to_dict()

        # 復元
        restored = AuditIssue.from_dict(d)

        # 全フィールドが一致
        assert restored.id == original.id
        assert restored.category == original.category
        assert restored.check_id == original.check_id
        assert restored.severity == original.severity
        assert restored.file == original.file
        assert restored.message == original.message
        assert restored.line == original.line
        assert restored.fix_hint == original.fix_hint


@pytest.mark.integration
class TestAuditFilteringAndGrouping:
    """監査結果のフィルタリングとグルーピングテスト"""

    @pytest.fixture
    def report_with_mixed_issues(self):
        """様々な種類のissueを含むレポート"""
        issues = [
            AuditIssue(id="S-01-001", category="static_analysis", check_id="S-01", severity="critical", file="a.py", message="Syntax error"),
            AuditIssue(id="S-03-001", category="static_analysis", check_id="S-03", severity="low", file="b.py", message="Unused import"),
            AuditIssue(id="S-06-001", category="static_analysis", check_id="S-06", severity="critical", file="c.py", message="Security issue"),
            AuditIssue(id="R-01-001", category="reference", check_id="R-01", severity="high", file="d.md", message="Missing agent"),
            AuditIssue(id="R-02-001", category="reference", check_id="R-02", severity="medium", file="e.json", message="Invalid path"),
        ]
        return AuditReport(
            timestamp=datetime.now().isoformat(),
            summary=AuditSummary.from_issues(issues),
            issues=issues,
            passed_checks=[],
            skipped_checks=[],
            execution_time_sec=1.0,
            target_path="project/"
        )

    def test_filter_by_severity(self, report_with_mixed_issues):
        """重要度でフィルタ"""
        report = report_with_mixed_issues

        critical = report.get_issues_by_severity("critical")
        assert len(critical) == 2

        high = report.get_issues_by_severity("high")
        assert len(high) == 1

        low = report.get_issues_by_severity("low")
        assert len(low) == 1

    def test_filter_by_category(self, report_with_mixed_issues):
        """カテゴリでフィルタ"""
        report = report_with_mixed_issues

        static = report.get_issues_by_category("static_analysis")
        assert len(static) == 3

        reference = report.get_issues_by_category("reference")
        assert len(reference) == 2

    def test_has_critical_issues(self, report_with_mixed_issues):
        """クリティカル課題の有無"""
        report = report_with_mixed_issues
        assert report.has_critical_issues() is True

    def test_summary_counts(self, report_with_mixed_issues):
        """サマリーのカウント"""
        report = report_with_mixed_issues

        assert report.summary.total_issues == 5
        assert report.summary.critical == 2
        assert report.summary.high == 1
        assert report.summary.medium == 1
        assert report.summary.low == 1
