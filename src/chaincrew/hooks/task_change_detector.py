#!/usr/bin/env python3
"""
タスク実行時のファイル変更検出モジュール - CRITICAL-014

Git差分ベースで変更ファイルを検出し、post_task.pyでの事後検証に使用する。

設計:
- Git差分から変更ファイルを検出（staged + unstaged）
- Task出力テキストからファイルパス参照を抽出
- 両方の結果をマージして検証対象ファイルリストを生成

Usage:
    from task_change_detector import detect_changed_files_git, extract_file_paths_from_output, merge_detected_files

    git_changes = detect_changed_files_git()
    output_changes = extract_file_paths_from_output(task_output)
    all_changes = merge_detected_files(git_changes, output_changes)
"""

import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Set

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()


def detect_changed_files_git() -> Dict[str, List[str]]:
    """
    Git差分から変更ファイルを検出

    staged（コミット予定）とunstaged（作業中）の両方を検出する。

    Returns:
        {
            "staged": ["path/to/file1.py", ...],
            "unstaged": ["path/to/file2.py", ...],
            "untracked": ["path/to/new_file.py", ...]
        }
    """
    result = {
        "staged": [],
        "unstaged": [],
        "untracked": []
    }

    try:
        # git status --porcelain で状態を取得
        # フォーマット: XY filename
        # X = staging area status, Y = working tree status
        proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(BASE_PATH),
            capture_output=True,
            text=True,
            timeout=10
        )

        if proc.returncode != 0:
            return result

        for line in proc.stdout.strip().split('\n'):
            if not line or len(line) < 3:
                continue

            status_staged = line[0]
            status_unstaged = line[1]
            file_path = line[3:].strip()

            # リネームの場合は " -> " で分割されている
            if " -> " in file_path:
                file_path = file_path.split(" -> ")[1]

            # Staged changes (Added, Modified, Deleted, Renamed)
            if status_staged in ('A', 'M', 'D', 'R', 'C'):
                result["staged"].append(file_path)

            # Unstaged changes
            if status_unstaged in ('M', 'D'):
                result["unstaged"].append(file_path)

            # Untracked files
            if status_staged == '?' and status_unstaged == '?':
                result["untracked"].append(file_path)

    except subprocess.TimeoutExpired:
        pass
    except FileNotFoundError:
        pass  # git not installed
    except Exception:
        pass

    return result


def get_recent_git_diff(minutes: int = 5) -> List[str]:
    """
    直近N分間のコミットで変更されたファイルを取得

    Args:
        minutes: 何分前までのコミットを対象にするか

    Returns:
        変更されたファイルパスのリスト
    """
    changed_files: List[str] = []

    try:
        # 直近のコミットで変更されたファイルを取得
        proc = subprocess.run(
            ["git", "diff", "--name-only", f"HEAD~1", "HEAD"],
            cwd=str(BASE_PATH),
            capture_output=True,
            text=True,
            timeout=10
        )

        if proc.returncode == 0:
            for line in proc.stdout.strip().split('\n'):
                if line:
                    changed_files.append(line)

    except Exception:
        pass

    return changed_files


def extract_file_paths_from_output(task_output: str) -> List[str]:
    """
    Task出力テキストからファイルパス参照を抽出

    以下のパターンを検出:
    - 絶対パス: /path/to/file.py
    - プロジェクト相対パス: src/module/file.py, scripts/hooks/file.py
    - フック出力のファイル参照: [FILE-CHANGE] Edit: path/to/file.py
    - Created/Modified/Deleted ファイル参照

    Args:
        task_output: サブエージェントの出力テキスト

    Returns:
        抽出されたファイルパスのリスト（重複なし）
    """
    found_paths: Set[str] = set()

    if not task_output:
        return []

    # パターン1: 絶対パス（Unix/macOS）
    # /Users/.../file.py, /home/.../file.py など
    abs_path_pattern = r'(/(?:Users|home|var|tmp|etc)[^\s\'"<>|]+\.(?:py|js|ts|json|yaml|yml|md|txt|sh))'
    for match in re.finditer(abs_path_pattern, task_output):
        path = match.group(1)
        # プロジェクト内のパスのみ追加
        if str(BASE_PATH) in path:
            try:
                rel_path = str(Path(path).relative_to(BASE_PATH))
                found_paths.add(rel_path)
            except ValueError:
                pass

    # パターン2: プロジェクト相対パス
    # src/, scripts/, tests/, config/, docs/ などで始まるパス
    rel_path_pattern = r'(?:^|[\s\'"(])((?:src|scripts|tests|config|docs|agents|status|data|logs)/[^\s\'"<>|)]+)'
    for match in re.finditer(rel_path_pattern, task_output, re.MULTILINE):
        path = match.group(1).rstrip('.,;:')
        if path:
            found_paths.add(path)

    # パターン3: フック出力形式
    # [FILE-CHANGE] Edit: path/to/file.py
    # [FILE-CHANGE] Write: path/to/file.py
    hook_output_pattern = r'\[FILE-CHANGE\]\s*(?:Edit|Write):\s*([^\s\n]+)'
    for match in re.finditer(hook_output_pattern, task_output):
        path = match.group(1)
        if path:
            found_paths.add(path)

    # パターン4: Created/Modified/Deleted 参照
    # Created: file.py, Modified: file.py, Deleted: file.py
    action_pattern = r'(?:Created|Modified|Deleted|Updated|Edited|Wrote):\s*([^\s\n,]+)'
    for match in re.finditer(action_pattern, task_output, re.IGNORECASE):
        path = match.group(1).strip('`"\'')
        if path and ('/' in path or path.endswith('.py')):
            found_paths.add(path)

    # パターン5: バッククォート内のパス参照
    # `src/module/file.py`
    backtick_pattern = r'`([^`]+(?:\.py|\.js|\.ts|\.json|\.yaml|\.yml|\.md))`'
    for match in re.finditer(backtick_pattern, task_output):
        path = match.group(1)
        if '/' in path:
            found_paths.add(path)

    return list(found_paths)


def merge_detected_files(
    git_changes: Dict[str, List[str]],
    output_changes: List[str]
) -> Dict[str, any]:
    """
    Git差分と出力テキストから検出されたファイルをマージ

    Args:
        git_changes: detect_changed_files_git()の結果
        output_changes: extract_file_paths_from_output()の結果

    Returns:
        {
            "all_files": ["path/to/file1.py", ...],  # 重複なしの全ファイル
            "git_staged": [...],
            "git_unstaged": [...],
            "git_untracked": [...],
            "from_output": [...],
            "verified_exists": [...]  # 実際に存在するファイルのみ
        }
    """
    all_files: Set[str] = set()

    # Git検出結果を追加
    for category in ["staged", "unstaged", "untracked"]:
        for path in git_changes.get(category, []):
            all_files.add(path)

    # 出力から検出されたパスを追加
    for path in output_changes:
        all_files.add(path)

    # 実際に存在するファイルを確認
    verified_exists: List[str] = []
    for path in all_files:
        full_path = BASE_PATH / path
        if full_path.exists():
            verified_exists.append(path)

    return {
        "all_files": list(all_files),
        "git_staged": git_changes.get("staged", []),
        "git_unstaged": git_changes.get("unstaged", []),
        "git_untracked": git_changes.get("untracked", []),
        "from_output": output_changes,
        "verified_exists": verified_exists
    }


def get_python_source_files(file_list: List[str]) -> List[str]:
    """
    ファイルリストからPythonソースファイル（テスト以外）を抽出

    Args:
        file_list: ファイルパスのリスト

    Returns:
        Pythonソースファイルのリスト（テストファイルは除外）
    """
    source_files: List[str] = []

    for path in file_list:
        # Pythonファイルのみ
        if not path.endswith('.py'):
            continue

        # テストファイルは除外
        if '/tests/' in path or path.startswith('tests/'):
            continue
        if Path(path).name.startswith('test_'):
            continue

        # src/ または scripts/ 配下のみ
        if path.startswith('src/') or path.startswith('scripts/'):
            source_files.append(path)

    return source_files


# =========================================
# CLI テスト用
# =========================================

if __name__ == "__main__":
    import sys

    print("=== Task Change Detector Test ===\n")

    # 1. Git差分テスト
    print("1. Git Changes:")
    git_changes = detect_changed_files_git()
    for category, files in git_changes.items():
        if files:
            print(f"  {category}:")
            for f in files:
                print(f"    - {f}")
    if not any(git_changes.values()):
        print("  (no changes detected)")

    # 2. 出力テキストからの抽出テスト
    if len(sys.argv) > 1:
        test_output = sys.argv[1]
    else:
        test_output = """
        [FILE-CHANGE] Edit: src/chaincrew/hooks/post_task.py
        Modified: scripts/hooks/test.py
        Created `src/module/new_file.py` successfully
        """

    print("\n2. Output Extraction Test:")
    output_files = extract_file_paths_from_output(test_output)
    for f in output_files:
        print(f"  - {f}")
    if not output_files:
        print("  (no paths extracted)")

    # 3. マージテスト
    print("\n3. Merged Results:")
    merged = merge_detected_files(git_changes, output_files)
    print(f"  Total files: {len(merged['all_files'])}")
    print(f"  Verified exists: {len(merged['verified_exists'])}")

    # 4. Pythonソースファイル抽出
    print("\n4. Python Source Files:")
    sources = get_python_source_files(merged['all_files'])
    for f in sources:
        print(f"  - {f}")
    if not sources:
        print("  (no Python source files)")
