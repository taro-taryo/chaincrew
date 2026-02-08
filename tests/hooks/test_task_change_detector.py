#!/usr/bin/env python3
"""
task_change_detector.py のテスト - CRITICAL-014

Git差分ベースのファイル変更検出モジュールのテスト
"""

import pytest
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

# テスト対象モジュールのパスを追加
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"))

from task_change_detector import (
    detect_changed_files_git,
    extract_file_paths_from_output,
    merge_detected_files,
    get_python_source_files,
    get_recent_git_diff,
    BASE_PATH
)


class TestDetectChangedFilesGit:
    """detect_changed_files_git() のテスト"""

    def test_returns_dict_structure(self):
        """戻り値の構造が正しいこと"""
        result = detect_changed_files_git()
        assert isinstance(result, dict)
        assert "staged" in result
        assert "unstaged" in result
        assert "untracked" in result

    def test_returns_lists(self):
        """各カテゴリがリストであること"""
        result = detect_changed_files_git()
        assert isinstance(result["staged"], list)
        assert isinstance(result["unstaged"], list)
        assert isinstance(result["untracked"], list)

    @patch("task_change_detector.subprocess.run")
    def test_handles_git_not_installed(self, mock_run):
        """gitがインストールされていない場合のハンドリング"""
        mock_run.side_effect = FileNotFoundError()
        result = detect_changed_files_git()
        assert result == {"staged": [], "unstaged": [], "untracked": []}

    @patch("task_change_detector.subprocess.run")
    def test_handles_timeout(self, mock_run):
        """タイムアウト時のハンドリング"""
        import subprocess
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="git", timeout=10)
        result = detect_changed_files_git()
        assert result == {"staged": [], "unstaged": [], "untracked": []}

    @patch("task_change_detector.subprocess.run")
    def test_parses_staged_files(self, mock_run):
        """ステージング済みファイルのパース"""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="M  src/file1.py\nA  src/file2.py\n"
        )
        result = detect_changed_files_git()
        assert "src/file1.py" in result["staged"]
        assert "src/file2.py" in result["staged"]

    @patch("task_change_detector.subprocess.run")
    def test_parses_unstaged_files(self, mock_run):
        """未ステージングファイルのパース"""
        # git status --porcelain フォーマット:
        # " M" = 未ステージングの変更, " D" = 未ステージングの削除
        # ファイルパスは位置[3:]から（XY + スペース + ファイル名）
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=" M src/modified.py\n D src/deleted.py\n"
        )
        result = detect_changed_files_git()
        # line[1]が'M'または'D'のときunstagedにマッチ
        assert "src/modified.py" in result["unstaged"] or "src/deleted.py" in result["unstaged"]

    @patch("task_change_detector.subprocess.run")
    def test_parses_untracked_files(self, mock_run):
        """未追跡ファイルのパース"""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="?? new_file.py\n?? another_new.py\n"
        )
        result = detect_changed_files_git()
        assert "new_file.py" in result["untracked"]
        assert "another_new.py" in result["untracked"]


class TestExtractFilePathsFromOutput:
    """extract_file_paths_from_output() のテスト"""

    def test_empty_output(self):
        """空の出力"""
        result = extract_file_paths_from_output("")
        assert result == []

    def test_none_output(self):
        """None入力"""
        result = extract_file_paths_from_output(None)
        assert result == []

    def test_extracts_hook_output_format(self):
        """フック出力形式からの抽出"""
        output = "[FILE-CHANGE] Edit: src/module/file.py"
        result = extract_file_paths_from_output(output)
        assert "src/module/file.py" in result

    def test_extracts_write_format(self):
        """Write形式からの抽出"""
        output = "[FILE-CHANGE] Write: scripts/hooks/new.py"
        result = extract_file_paths_from_output(output)
        assert "scripts/hooks/new.py" in result

    def test_extracts_relative_paths(self):
        """プロジェクト相対パスの抽出"""
        output = "Modified src/chaincrew/hooks/post_task.py successfully"
        result = extract_file_paths_from_output(output)
        assert "src/chaincrew/hooks/post_task.py" in result

    def test_extracts_created_modified_format(self):
        """Created/Modified形式からの抽出"""
        output = "Created: src/new_module.py\nModified: tests/test_module.py"
        result = extract_file_paths_from_output(output)
        assert "src/new_module.py" in result
        assert "tests/test_module.py" in result

    def test_extracts_backtick_paths(self):
        """バッククォート内のパスの抽出"""
        output = "Updated file `src/module/utils.py` with new function"
        result = extract_file_paths_from_output(output)
        assert "src/module/utils.py" in result

    def test_multiple_paths(self):
        """複数パスの抽出"""
        output = """
        [FILE-CHANGE] Edit: src/file1.py
        [FILE-CHANGE] Write: src/file2.py
        Modified: scripts/hooks/test.py
        """
        result = extract_file_paths_from_output(output)
        assert len(result) >= 3


class TestMergeDetectedFiles:
    """merge_detected_files() のテスト"""

    def test_empty_inputs(self):
        """空の入力"""
        git_changes = {"staged": [], "unstaged": [], "untracked": []}
        output_changes = []
        result = merge_detected_files(git_changes, output_changes)
        assert result["all_files"] == []
        assert result["verified_exists"] == []

    def test_merges_git_and_output(self):
        """Git差分と出力の両方をマージ"""
        git_changes = {"staged": ["file1.py"], "unstaged": ["file2.py"], "untracked": []}
        output_changes = ["file3.py", "file4.py"]
        result = merge_detected_files(git_changes, output_changes)
        assert len(result["all_files"]) == 4

    def test_deduplicates_files(self):
        """重複ファイルの除去"""
        git_changes = {"staged": ["same_file.py"], "unstaged": [], "untracked": []}
        output_changes = ["same_file.py"]
        result = merge_detected_files(git_changes, output_changes)
        assert result["all_files"].count("same_file.py") == 1

    def test_preserves_categories(self):
        """カテゴリ情報の保持"""
        git_changes = {
            "staged": ["staged.py"],
            "unstaged": ["unstaged.py"],
            "untracked": ["untracked.py"]
        }
        output_changes = ["output.py"]
        result = merge_detected_files(git_changes, output_changes)
        assert result["git_staged"] == ["staged.py"]
        assert result["git_unstaged"] == ["unstaged.py"]
        assert result["git_untracked"] == ["untracked.py"]
        assert result["from_output"] == ["output.py"]


class TestGetPythonSourceFiles:
    """get_python_source_files() のテスト"""

    def test_empty_list(self):
        """空のリスト"""
        result = get_python_source_files([])
        assert result == []

    def test_filters_python_files(self):
        """Pythonファイルのみ抽出"""
        files = ["src/file.py", "src/file.js", "src/file.json"]
        result = get_python_source_files(files)
        assert "src/file.py" in result
        assert "src/file.js" not in result
        assert "src/file.json" not in result

    def test_excludes_test_files(self):
        """テストファイルを除外"""
        files = ["src/module.py", "tests/test_module.py", "src/test_other.py"]
        result = get_python_source_files(files)
        assert "src/module.py" in result
        assert "tests/test_module.py" not in result
        assert "src/test_other.py" not in result

    def test_includes_src_and_scripts(self):
        """src/とscripts/配下のみ含める"""
        files = [
            "src/module.py",
            "scripts/tool.py",
            "config/settings.py",
            "docs/example.py"
        ]
        result = get_python_source_files(files)
        assert "src/module.py" in result
        assert "scripts/tool.py" in result
        assert "config/settings.py" not in result
        assert "docs/example.py" not in result


class TestGetRecentGitDiff:
    """get_recent_git_diff() のテスト"""

    @patch("task_change_detector.subprocess.run")
    def test_returns_list(self, mock_run):
        """リストを返すこと"""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="file1.py\nfile2.py\n"
        )
        result = get_recent_git_diff()
        assert isinstance(result, list)

    @patch("task_change_detector.subprocess.run")
    def test_handles_error(self, mock_run):
        """エラー時は空リストを返すこと"""
        mock_run.side_effect = Exception("git error")
        result = get_recent_git_diff()
        assert result == []


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
