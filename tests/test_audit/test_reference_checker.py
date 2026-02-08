"""
ReferenceChecker ユニットテスト

scripts/audit/reference_checker.py のテスト
"""

import pytest
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from audit.reference_checker import ReferenceChecker
from audit.models import AuditIssue


class TestReferenceCheckerInitialization:
    """ReferenceChecker初期化のテスト"""

    def test_init_with_project_root(self, temp_dir):
        """プロジェクトルートで初期化できること"""
        checker = ReferenceChecker(temp_dir)
        assert checker.project_root == temp_dir


class TestCheckAgentDefinitions:
    """check_agent_definitions (R-01) のテスト"""

    def test_missing_agents_directory(self, temp_dir):
        """agents/ディレクトリがない場合"""
        checker = ReferenceChecker(temp_dir)
        issues = checker.check_agent_definitions()

        assert len(issues) == 1
        assert issues[0].check_id == "R-01"
        assert issues[0].severity == "critical"
        assert "agents/ ディレクトリが存在しません" in issues[0].message

    def test_referenced_agent_not_found(self, temp_dir):
        """FLOWSで参照されているがファイルがないエージェント"""
        # agents/ディレクトリを作成
        agents_dir = temp_dir / "agents"
        agents_dir.mkdir()
        (agents_dir / "copywriter.md").write_text("# Copywriter")

        # constants.pyをモック
        checker = ReferenceChecker(temp_dir)
        with patch.object(checker, '_get_flows_agents') as mock_flows:
            mock_flows.return_value = {
                "content": ["copywriter", "nonexistent_agent"]
            }
            issues = checker.check_agent_definitions()

        # nonexistent_agentが見つからない
        missing_issues = [i for i in issues if "nonexistent_agent" in i.message]
        assert len(missing_issues) == 1
        assert missing_issues[0].severity == "high"

    def test_unused_agent_warning(self, temp_dir):
        """存在するがFLOWSで参照されていないエージェント"""
        agents_dir = temp_dir / "agents"
        agents_dir.mkdir()
        (agents_dir / "copywriter.md").write_text("# Copywriter")
        (agents_dir / "unused_agent.md").write_text("# Unused Agent")

        checker = ReferenceChecker(temp_dir)
        with patch.object(checker, '_get_flows_agents') as mock_flows:
            mock_flows.return_value = {
                "content": ["copywriter"]
            }
            issues = checker.check_agent_definitions()

        # unused_agentは低重要度の警告
        unused_issues = [i for i in issues if "unused_agent" in i.message and "参照されていません" in i.message]
        assert len(unused_issues) == 1
        assert unused_issues[0].severity == "low"

    def test_all_agents_matched(self, temp_dir):
        """全エージェントが一致する場合issueなし"""
        agents_dir = temp_dir / "agents"
        agents_dir.mkdir()
        (agents_dir / "copywriter.md").write_text("# Copywriter")
        (agents_dir / "editor.md").write_text("# Editor")

        checker = ReferenceChecker(temp_dir)
        with patch.object(checker, '_get_flows_agents') as mock_flows:
            mock_flows.return_value = {
                "content": ["copywriter", "editor"]
            }
            issues = checker.check_agent_definitions()

        # 高/中重要度のissueがない
        high_medium_issues = [i for i in issues if i.severity in ("critical", "high", "medium")]
        assert len(high_medium_issues) == 0


class TestCheckConfigReferences:
    """check_config_references (R-02) のテスト"""

    def test_missing_config_directory(self, temp_dir):
        """config/ディレクトリがない場合"""
        checker = ReferenceChecker(temp_dir)
        issues = checker.check_config_references()

        assert len(issues) == 1
        assert issues[0].check_id == "R-02"
        assert "config/ ディレクトリが存在しません" in issues[0].message

    def test_invalid_json(self, temp_dir):
        """無効なJSONファイル"""
        config_dir = temp_dir / "config"
        config_dir.mkdir()
        (config_dir / "invalid.json").write_text("not valid json {{{")

        checker = ReferenceChecker(temp_dir)
        issues = checker.check_config_references()

        json_errors = [i for i in issues if "JSON" in i.message]
        assert len(json_errors) == 1

    def test_missing_path_reference(self, temp_dir):
        """設定内のパス参照が存在しない場合"""
        config_dir = temp_dir / "config"
        config_dir.mkdir()
        config_data = {
            "template_path": "templates/nonexistent.md",
            "output_dir": "outputs/"
        }
        (config_dir / "settings.json").write_text(json.dumps(config_data))

        checker = ReferenceChecker(temp_dir)
        issues = checker.check_config_references()

        # template_pathの参照先がない
        path_issues = [i for i in issues if "参照先が存在しません" in i.message]
        assert len(path_issues) >= 1

    def test_valid_path_references(self, temp_dir):
        """パス参照が存在する場合issueなし"""
        config_dir = temp_dir / "config"
        config_dir.mkdir()
        templates_dir = temp_dir / "templates"
        templates_dir.mkdir()
        (templates_dir / "article.md").write_text("# Template")

        config_data = {
            "template_path": "templates/article.md"
        }
        (config_dir / "settings.json").write_text(json.dumps(config_data))

        checker = ReferenceChecker(temp_dir)
        issues = checker.check_config_references()

        # パス参照のissueがない
        path_issues = [i for i in issues if "参照先が存在しません" in i.message and "template" in i.message.lower()]
        assert len(path_issues) == 0

    def test_template_variable_ignored(self, temp_dir):
        """テンプレート変数({xxx})を含むパスは無視"""
        config_dir = temp_dir / "config"
        config_dir.mkdir()
        config_data = {
            "output_path": "outputs/{date}/report.md"
        }
        (config_dir / "settings.json").write_text(json.dumps(config_data))

        checker = ReferenceChecker(temp_dir)
        issues = checker.check_config_references()

        # テンプレート変数はissueにならない
        template_issues = [i for i in issues if "{date}" in i.message]
        assert len(template_issues) == 0


class TestCheckJsonStructure:
    """check_json_structure (R-03) のテスト"""

    def test_missing_mission_json(self, temp_dir):
        """mission.jsonがない場合"""
        config_dir = temp_dir / "config"
        config_dir.mkdir()

        checker = ReferenceChecker(temp_dir)
        issues = checker.check_json_structure()

        mission_issues = [i for i in issues if "mission.json" in i.file]
        assert len(mission_issues) == 1

    def test_mission_json_missing_required_key(self, temp_dir):
        """mission.jsonに必須キーがない場合"""
        config_dir = temp_dir / "config"
        config_dir.mkdir()
        (config_dir / "mission.json").write_text('{"other_key": "value"}')

        checker = ReferenceChecker(temp_dir)
        issues = checker.check_json_structure()

        # missionキーがない
        missing_key_issues = [i for i in issues if "必須キー" in i.message and "mission" in i.message]
        assert len(missing_key_issues) == 1

    def test_valid_mission_json(self, temp_dir):
        """有効なmission.jsonの場合"""
        config_dir = temp_dir / "config"
        config_dir.mkdir()
        (config_dir / "mission.json").write_text('{"mission": "Test mission"}')

        checker = ReferenceChecker(temp_dir)
        issues = checker.check_json_structure()

        # mission.jsonに関するissueがない（他のファイルはあるかも）
        mission_key_issues = [i for i in issues if "mission.json" in i.file and "必須キー" in i.message]
        assert len(mission_key_issues) == 0


class TestCheckImportModules:
    """check_import_modules (R-04) のテスト"""

    def test_missing_scripts_directory(self, temp_dir):
        """scripts/ディレクトリがない場合"""
        checker = ReferenceChecker(temp_dir)
        issues = checker.check_import_modules()
        # scripts/がなければissueなし
        assert len(issues) == 0

    def test_relative_import_not_found(self, temp_dir):
        """相対インポート先が存在しない場合"""
        scripts_dir = temp_dir / "scripts"
        scripts_dir.mkdir()
        (scripts_dir / "main.py").write_text("from .nonexistent import func")

        checker = ReferenceChecker(temp_dir)
        issues = checker.check_import_modules()

        # 相対インポートのエラー
        rel_import_issues = [i for i in issues if "相対インポート" in i.message]
        assert len(rel_import_issues) >= 1

    def test_valid_relative_import(self, temp_dir):
        """有効な相対インポート"""
        scripts_dir = temp_dir / "scripts"
        pkg_dir = scripts_dir / "mypkg"
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "__init__.py").write_text("")
        (pkg_dir / "module_a.py").write_text("def func_a(): pass")
        (pkg_dir / "module_b.py").write_text("from .module_a import func_a")

        checker = ReferenceChecker(temp_dir)
        issues = checker.check_import_modules()

        # module_aへの相対インポートは有効
        rel_import_issues = [i for i in issues if "module_a" in i.message and "R-04" in i.id]
        assert len(rel_import_issues) == 0


class TestRunAll:
    """run_all メソッドのテスト"""

    def test_run_all_returns_combined_issues(self, temp_dir):
        """全チェックの結果を結合して返す"""
        # 最小限の構造を作成
        (temp_dir / "agents").mkdir()
        (temp_dir / "config").mkdir()
        (temp_dir / "scripts").mkdir()

        checker = ReferenceChecker(temp_dir)
        with patch.object(checker, '_get_flows_agents') as mock_flows:
            mock_flows.return_value = {}
            issues = checker.run_all()

        # 何らかのissueが返される（構造不完全のため）
        assert isinstance(issues, list)


class TestGetPassedChecks:
    """get_passed_checks メソッドのテスト"""

    def test_returns_checks_with_no_issues(self, temp_dir):
        """issueがないチェックを返す"""
        # 完全な構造を作成
        agents_dir = temp_dir / "agents"
        agents_dir.mkdir()
        (agents_dir / "copywriter.md").write_text("# Copywriter")

        config_dir = temp_dir / "config"
        config_dir.mkdir()
        (config_dir / "mission.json").write_text('{"mission": "Test"}')

        scripts_dir = temp_dir / "scripts"
        scripts_dir.mkdir()

        checker = ReferenceChecker(temp_dir)
        with patch.object(checker, '_get_flows_agents') as mock_flows:
            mock_flows.return_value = {"content": ["copywriter"]}
            checker.run_all()
            passed = checker.get_passed_checks()

        # いくつかのチェックがパスしているはず
        assert len(passed) > 0


class TestGetSkippedChecks:
    """get_skipped_checks メソッドのテスト"""

    def test_returns_empty_by_default(self, temp_dir):
        """デフォルトでは空"""
        checker = ReferenceChecker(temp_dir)
        skipped = checker.get_skipped_checks()
        assert skipped == []


class TestIssueIdGeneration:
    """課題ID生成のテスト"""

    def test_sequential_issue_ids(self, temp_dir):
        """連番のissue IDが生成されること"""
        (temp_dir / "agents").mkdir()

        checker = ReferenceChecker(temp_dir)
        with patch.object(checker, '_get_flows_agents') as mock_flows:
            mock_flows.return_value = {
                "content": ["agent1", "agent2", "agent3"]  # 全部存在しない
            }
            issues = checker.check_agent_definitions()

        # R-01-001, R-01-002, R-01-003 のような形式
        ids = [i.id for i in issues if i.check_id == "R-01"]
        assert len(ids) == len(set(ids))  # ユニーク
        assert all(i.startswith("R-01-") for i in ids)


class TestRelativePath:
    """相対パス変換のテスト"""

    def test_converts_to_relative_path(self, temp_dir):
        """相対パスに変換されること"""
        agents_dir = temp_dir / "agents"
        agents_dir.mkdir()

        checker = ReferenceChecker(temp_dir)
        with patch.object(checker, '_get_flows_agents') as mock_flows:
            mock_flows.return_value = {"content": ["missing"]}
            issues = checker.check_agent_definitions()

        # 相対パスになっている
        missing_issues = [i for i in issues if "missing" in i.message]
        if missing_issues:
            assert missing_issues[0].file == "agents/missing.md"


class TestNestedConfigReferences:
    """ネストされた設定参照のテスト"""

    def test_nested_path_reference(self, temp_dir):
        """ネストされたオブジェクト内のパス参照"""
        config_dir = temp_dir / "config"
        config_dir.mkdir()

        config_data = {
            "database": {
                "path": "data/db.sqlite"  # ネストされたパス
            },
            "templates": {
                "article_template": "templates/article.md"
            }
        }
        (config_dir / "settings.json").write_text(json.dumps(config_data))

        checker = ReferenceChecker(temp_dir)
        issues = checker.check_config_references()

        # ネストされたパス参照も検出される
        path_issues = [i for i in issues if "参照先が存在しません" in i.message]
        assert len(path_issues) >= 1

    def test_array_path_references(self, temp_dir):
        """配列内のパス参照"""
        config_dir = temp_dir / "config"
        config_dir.mkdir()

        config_data = {
            "include_paths": [
                {"path": "src/"},
                {"path": "lib/"}
            ]
        }
        (config_dir / "settings.json").write_text(json.dumps(config_data))

        checker = ReferenceChecker(temp_dir)
        issues = checker.check_config_references()

        # 配列内のパス参照も検出される
        path_issues = [i for i in issues if "参照先が存在しません" in i.message]
        assert len(path_issues) >= 1
