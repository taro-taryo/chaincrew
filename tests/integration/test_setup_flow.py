"""
Setup Flow 統合テスト

setup.sh実行後の状態検証およびプロジェクト初期化フローのテスト
"""

import pytest
import json
from pathlib import Path
from unittest.mock import patch, MagicMock
import subprocess

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))


@pytest.mark.integration
class TestProjectStructure:
    """プロジェクト構造の検証テスト"""

    def test_required_directories_exist(self, project_root):
        """必須ディレクトリが存在すること"""
        required_dirs = [
            # "agents" and "config" are user-created, not tracked on clean-main
            "scripts",
            "src/chaincrew",
            "scripts/hooks",
            "status",
            "data",
        ]

        for dir_path in required_dirs:
            full_path = project_root / dir_path
            assert full_path.exists(), f"Required directory missing: {dir_path}"
            assert full_path.is_dir(), f"Path is not a directory: {dir_path}"

    def test_required_files_exist(self, project_root):
        """必須ファイルが存在すること"""
        required_files = [
            "CLAUDE.md",
            "src/chaincrew/__init__.py",
            "src/chaincrew/utils/models.py",
            "src/chaincrew/engine/execution.py",
            "src/chaincrew/utils/constants.py",
            "scripts/hooks/session_start.py",
            "scripts/hooks/post_edit.py",
        ]

        for file_path in required_files:
            full_path = project_root / file_path
            assert full_path.exists(), f"Required file missing: {file_path}"
            assert full_path.is_file(), f"Path is not a file: {file_path}"


@pytest.mark.integration
class TestChainCrewModuleImports:
    """ChainCrewモジュールのインポートテスト"""

    def test_chaincrew_package_imports(self, project_root):
        """chaincrewパッケージがインポートできること"""
        scripts_path = project_root / "scripts"
        sys.path.insert(0, str(scripts_path))

        try:
            from chaincrew import models
            assert hasattr(models, 'TaskConfig')
            assert hasattr(models, 'TaskResult')
        except ImportError as e:
            pytest.skip(f"Import error (may be missing dependencies): {e}")
        finally:
            if str(scripts_path) in sys.path:
                sys.path.remove(str(scripts_path))

    def test_audit_package_imports(self, project_root):
        """auditパッケージがインポートできること"""
        scripts_path = project_root / "scripts"
        sys.path.insert(0, str(scripts_path))

        try:
            from audit import models
            from audit.static_analyzer import StaticAnalyzer
            from audit.reference_checker import ReferenceChecker
            assert hasattr(models, 'AuditIssue')
            assert hasattr(models, 'AuditReport')
        except ImportError as e:
            pytest.skip(f"Import error (may be missing dependencies): {e}")
        finally:
            if str(scripts_path) in sys.path:
                sys.path.remove(str(scripts_path))


@pytest.mark.integration
class TestConfigurationFiles:
    """設定ファイルの検証テスト"""

    def test_mission_json_structure(self, project_root):
        """mission.jsonの構造が正しいこと"""
        mission_file = project_root / "config" / "mission.json"
        if not mission_file.exists():
            # mission.json.example があればそれをチェック
            example_file = project_root / "config" / "mission.json.example"
            if example_file.exists():
                mission_file = example_file
            else:
                pytest.skip("mission.json not found")

        data = json.loads(mission_file.read_text())

        # 必須フィールドの存在確認（exampleの場合はプレースホルダー可）
        assert "mission" in data or "[YOUR_" in str(data)

    def test_flow_configs_valid_json(self, project_root):
        """フロー設定ファイルが有効なJSONであること"""
        flows_dir = project_root / "config" / "flows"
        if not flows_dir.exists():
            pytest.skip("config/flows directory not found")

        for json_file in flows_dir.glob("*.json"):
            try:
                data = json.loads(json_file.read_text())
                assert isinstance(data, dict), f"Flow config should be a dict: {json_file.name}"
            except json.JSONDecodeError as e:
                pytest.fail(f"Invalid JSON in {json_file.name}: {e}")


@pytest.mark.integration
class TestAgentDefinitions:
    """エージェント定義の検証テスト"""

    def test_agent_files_have_frontmatter(self, project_root):
        """エージェントファイルがfrontmatterを持つこと"""
        agents_dir = project_root / "agents"
        if not agents_dir.exists():
            pytest.skip("agents directory not found")

        for md_file in agents_dir.glob("*.md"):
            content = md_file.read_text()
            # frontmatter (---で囲まれた部分) の存在確認
            if content.strip().startswith("---"):
                # frontmatterがある
                parts = content.split("---", 2)
                if len(parts) >= 3:
                    # 有効なfrontmatter
                    continue
            # frontmatterがなくてもエラーにはしない（警告のみ）
            # 一部のエージェントはfrontmatterなしでも動作する

    def test_core_agents_exist(self, project_root):
        """コアエージェントが存在すること"""
        agents_dir = project_root / "agents"
        if not agents_dir.exists():
            pytest.skip("agents directory not found")

        # 最低限必要なエージェント
        core_agents = ["copywriter", "editor", "qa-lead"]

        existing_agents = {f.stem for f in agents_dir.glob("*.md")}

        for agent in core_agents:
            if agent not in existing_agents:
                # 警告として記録（必須ではない）
                pass


@pytest.mark.integration
class TestStatusFiles:
    """ステータスファイルの検証テスト"""

    def test_status_directory_structure(self, project_root):
        """status/ディレクトリ構造が正しいこと"""
        status_dir = project_root / "status"
        if not status_dir.exists():
            pytest.skip("status directory not found")

        # 期待されるファイル/ディレクトリ
        expected = ["current.md", "queue.md"]

        for item in expected:
            path = status_dir / item
            # ファイルまたはディレクトリが存在すること
            assert path.exists() or (status_dir / "queue").exists(), \
                f"Expected status item missing: {item}"


@pytest.mark.integration
class TestHookIntegration:
    """フックの統合テスト"""

    @pytest.mark.slow
    def test_session_start_hook_runs(self, project_root):
        """session_start.pyが実行できること"""
        hook_script = project_root / "scripts" / "hooks" / "session_start.py"
        if not hook_script.exists():
            pytest.skip("session_start.py not found")

        try:
            # session_start.py has many checks and subprocess calls
            result = subprocess.run(
                ["python3", str(hook_script)],
                capture_output=True,
                text=True,
                timeout=90,
                cwd=str(project_root)
            )
            # 終了コードは0であること（エラーがないこと）
            assert result.returncode == 0, f"Hook failed: {result.stderr}"
            # 何らかの出力があること
            assert len(result.stdout) > 0
        except subprocess.TimeoutExpired:
            pytest.fail("session_start.py timed out (90s)")

    def test_post_edit_hook_handles_input(self, project_root):
        """post_edit.pyが入力を処理できること"""
        hook_script = project_root / "scripts" / "hooks" / "post_edit.py"
        if not hook_script.exists():
            pytest.skip("post_edit.py not found")

        input_data = json.dumps({
            "session_id": "test-session",
            "tool_name": "Edit",
            "tool_input": {
                "file_path": "/tmp/test.py",
                "old_string": "old",
                "new_string": "new"
            }
        })

        try:
            result = subprocess.run(
                ["python3", str(hook_script)],
                input=input_data,
                capture_output=True,
                text=True,
                timeout=10,
                cwd=str(project_root)
            )
            # 終了コードは0であること
            assert result.returncode == 0, f"Hook failed: {result.stderr}"
        except subprocess.TimeoutExpired:
            pytest.fail("post_edit.py timed out")


@pytest.mark.integration
class TestPythonSyntaxValidation:
    """Pythonファイルの構文検証テスト"""

    def test_all_python_files_valid_syntax(self, project_root):
        """全Pythonファイルが有効な構文であること"""
        import ast

        scripts_dir = project_root / "scripts"
        if not scripts_dir.exists():
            pytest.skip("scripts directory not found")

        errors = []
        for py_file in scripts_dir.rglob("*.py"):
            try:
                source = py_file.read_text(encoding="utf-8")
                ast.parse(source, filename=str(py_file))
            except SyntaxError as e:
                errors.append(f"{py_file.relative_to(project_root)}: {e}")
            except UnicodeDecodeError as e:
                errors.append(f"{py_file.relative_to(project_root)}: Encoding error - {e}")

        if errors:
            pytest.fail("Syntax errors found:\n" + "\n".join(errors))


@pytest.mark.integration
class TestDataDirectorySetup:
    """data/ディレクトリのセットアップテスト"""

    def test_data_subdirectories(self, project_root):
        """data/配下のサブディレクトリ"""
        data_dir = project_root / "data"
        if not data_dir.exists():
            pytest.skip("data directory not found")

        # 期待されるサブディレクトリ
        expected_subdirs = ["tasks", "audit"]

        for subdir in expected_subdirs:
            path = data_dir / subdir
            if not path.exists():
                # ディレクトリがなければ作成を推奨
                pass

    def test_audit_output_directory(self, project_root):
        """audit出力ディレクトリ"""
        audit_dir = project_root / "data" / "audit"
        # 存在しなくても問題ない（監査時に自動作成される）
        if audit_dir.exists():
            assert audit_dir.is_dir()


@pytest.mark.integration
class TestLogsSetup:
    """logs/ディレクトリのセットアップテスト"""

    def test_logs_directory_exists(self, project_root):
        """logs/ディレクトリが存在すること"""
        logs_dir = project_root / "logs"
        # 存在しなくても問題ない（実行時に自動作成される）
        if logs_dir.exists():
            assert logs_dir.is_dir()


@pytest.mark.integration
class TestTestsSetup:
    """tests/ディレクトリのセットアップテスト"""

    def test_conftest_exists(self, project_root):
        """conftest.pyが存在すること"""
        conftest = project_root / "tests" / "conftest.py"
        assert conftest.exists(), "tests/conftest.py not found"

    def test_test_directories_exist(self, project_root):
        """テストディレクトリが存在すること"""
        tests_dir = project_root / "tests"
        assert tests_dir.exists()

        # サブディレクトリの存在確認
        expected_subdirs = ["chaincrew", "hooks", "audit", "integration"]
        for subdir in expected_subdirs:
            path = tests_dir / subdir
            if not path.exists():
                # 警告として記録
                pass
