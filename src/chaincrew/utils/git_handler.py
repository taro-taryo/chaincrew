"""
ChainCrew v3.22.0 - Git操作ハンドラー

タスク成功時の自動コミット機能を提供する。

v3.22.0追加（2026-01-17）:
- 閾値変更: 200→500件
- 分割コミット: 200-500件は自動的にディレクトリ単位で分割
- 手動確認通知: 500件超は/tmp/chaincrew_manual_commit_required.jsonに記録

v3.12.0追加（2026-01-XX）:
- GitHandler: git操作の統合管理
- CommitGranularity: コミット粒度制御
- CommitDecision: コミット判断結果
"""

import json
import logging
import subprocess
from datetime import datetime
from enum import Enum
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Dict

from .models import TaskResult

logger = logging.getLogger(__name__)


class CommitGranularity(Enum):
    """コミット粒度"""
    SINGLE = "single"      # 単一ファイル
    LOGICAL = "logical"    # 論理単位（同一ディレクトリ/機能）
    TASK = "task"          # タスク単位
    AUTO_SPLIT = "auto_split"  # v3.22: 自動分割（200-500件）
    MANUAL = "manual"      # 手動確認必要（500件超）


@dataclass
class CommitDecision:
    """コミット判断結果"""
    granularity: CommitGranularity
    files: List[str] = field(default_factory=list)
    message: str = ""
    requires_human: bool = False
    split_groups: Dict[str, List[str]] = field(default_factory=dict)  # v3.22: 分割コミット用グループ


class GitHandler:
    """Git操作ハンドラー"""

    def __init__(self, base_path: Path = None):
        """
        Args:
            base_path: リポジトリのベースパス
        """
        self.base_path = base_path or Path.cwd()

    def should_commit(self, task_result: TaskResult) -> bool:
        """
        コミットすべきか判断する

        Args:
            task_result: タスク実行結果

        Returns:
            bool: タスク成功かつ変更ファイルがあればTrue
        """
        if not task_result.success:
            return False

        changed_files = self.get_changed_files()
        if not changed_files:
            logger.debug("変更ファイルなし、コミット不要")
            return False

        return True

    def get_changed_files(self) -> List[str]:
        """
        変更ファイル一覧を取得

        Returns:
            List[str]: 変更されたファイルパスのリスト
        """
        try:
            # core.quotePath=false で日本語ファイル名をそのまま出力
            result = subprocess.run(
                ["git", "-c", "core.quotePath=false", "status", "--porcelain"],
                cwd=str(self.base_path),
                capture_output=True,
                text=True,
                timeout=30
            )

            if result.returncode != 0:
                logger.error(f"git status失敗: {result.stderr}")
                return []

            files = []
            # 注意: strip()を先にするとファイル名先頭のスペースが消える
            # splitlines()を使って各行を個別に処理する
            for line in result.stdout.splitlines():
                if line.strip():
                    # porcelain形式: "XY filename" or "XY orig -> new"
                    # 最初の2文字がステータス、3文字目がスペース
                    file_part = line[3:].strip()
                    # リネームの場合は " -> " で分割
                    if " -> " in file_part:
                        file_part = file_part.split(" -> ")[-1]
                    files.append(file_part)

            return files

        except subprocess.TimeoutExpired:
            logger.error("git status タイムアウト")
            return []
        except Exception as e:
            logger.error(f"git status エラー: {e}")
            return []

    def generate_commit_message(self, task: str, files: List[str]) -> str:
        """
        Conventional Commits形式でコミットメッセージを生成

        Args:
            task: タスク内容
            files: 変更ファイルリスト

        Returns:
            str: コミットメッセージ
        """
        # タスク内容からtype推定
        task_lower = task.lower()

        if any(kw in task_lower for kw in ["fix", "修正", "バグ", "bug"]):
            commit_type = "fix"
        elif any(kw in task_lower for kw in ["add", "追加", "新規", "create", "作成", "implement", "実装"]):
            commit_type = "feat"
        elif any(kw in task_lower for kw in ["refactor", "リファクタ", "整理"]):
            commit_type = "refactor"
        elif any(kw in task_lower for kw in ["doc", "ドキュメント", "readme"]):
            commit_type = "docs"
        elif any(kw in task_lower for kw in ["test", "テスト"]):
            commit_type = "test"
        elif any(kw in task_lower for kw in ["style", "format", "フォーマット"]):
            commit_type = "style"
        elif any(kw in task_lower for kw in ["ci", "build", "deploy", "デプロイ"]):
            commit_type = "ci"
        else:
            commit_type = "chore"

        # スコープ推定（最初のファイルのディレクトリ）
        scope = ""
        if files:
            first_file = Path(files[0])
            parts = first_file.parts
            if len(parts) > 1:
                # 最初のディレクトリをスコープとする
                scope = parts[0]

        # タスクから要約抽出（最初の50文字）
        summary = task.replace("\n", " ")[:50].strip()
        if len(task) > 50:
            summary += "..."

        # メッセージ組み立て
        if scope:
            message = f"{commit_type}({scope}): {summary}"
        else:
            message = f"{commit_type}: {summary}"

        # ファイル情報を本文に追加
        if len(files) <= 10:
            file_list = "\n".join([f"- {f}" for f in files])
            message += f"\n\n変更ファイル:\n{file_list}"
        else:
            message += f"\n\n変更ファイル: {len(files)}件"

        return message

    def commit(self, message: str, files: List[str]) -> bool:
        """
        git add + commitを実行

        Args:
            message: コミットメッセージ
            files: コミット対象ファイル

        Returns:
            bool: 成功ならTrue
        """
        if not files:
            logger.warning("コミット対象ファイルなし")
            return False

        try:
            # git add
            add_result = subprocess.run(
                ["git", "add"] + files,
                cwd=str(self.base_path),
                capture_output=True,
                text=True,
                timeout=60
            )

            if add_result.returncode != 0:
                logger.error(f"git add失敗: {add_result.stderr}")
                return False

            # git commit
            commit_result = subprocess.run(
                ["git", "commit", "-m", message],
                cwd=str(self.base_path),
                capture_output=True,
                text=True,
                timeout=120  # pre-commit hookがあるため長めに
            )

            if commit_result.returncode != 0:
                # pre-commit hookでの失敗は許容（警告のみ）
                if "pre-commit" in commit_result.stderr.lower():
                    logger.warning(f"pre-commit hook警告: {commit_result.stderr}")
                else:
                    logger.error(f"git commit失敗: {commit_result.stderr}")
                return False

            logger.info(f"コミット成功: {message[:50]}...")
            return True

        except subprocess.TimeoutExpired:
            logger.error("git commit タイムアウト")
            return False
        except Exception as e:
            logger.error(f"git commit エラー: {e}")
            return False

    def stash_changes(self, message: str) -> bool:
        """
        変更を退避

        Args:
            message: stashメッセージ

        Returns:
            bool: 成功ならTrue
        """
        try:
            result = subprocess.run(
                ["git", "stash", "push", "-m", message],
                cwd=str(self.base_path),
                capture_output=True,
                text=True,
                timeout=30
            )

            if result.returncode != 0:
                logger.error(f"git stash push失敗: {result.stderr}")
                return False

            logger.info(f"stash成功: {message}")
            return True

        except subprocess.TimeoutExpired:
            logger.error("git stash タイムアウト")
            return False
        except Exception as e:
            logger.error(f"git stash エラー: {e}")
            return False

    def pop_stash(self) -> bool:
        """
        退避した変更を復元

        Returns:
            bool: 成功ならTrue
        """
        try:
            result = subprocess.run(
                ["git", "stash", "pop"],
                cwd=str(self.base_path),
                capture_output=True,
                text=True,
                timeout=30
            )

            if result.returncode != 0:
                logger.error(f"git stash pop失敗: {result.stderr}")
                return False

            logger.info("stash pop成功")
            return True

        except subprocess.TimeoutExpired:
            logger.error("git stash pop タイムアウト")
            return False
        except Exception as e:
            logger.error(f"git stash pop エラー: {e}")
            return False

    def decide_commit_granularity(self, files: List[str]) -> CommitDecision:
        """
        コミット粒度を決定

        Args:
            files: 変更ファイルリスト

        Returns:
            CommitDecision: コミット判断結果

        v3.22変更:
        - 200件以下: 従来通り（SINGLE/LOGICAL/TASK）
        - 200-500件: AUTO_SPLIT（ディレクトリ単位で自動分割コミット）
        - 500件超: MANUAL（手動確認必要、通知ファイル作成）
        """
        file_count = len(files)

        # ディレクトリ単位でグループ化（共通処理）
        dir_groups = self._group_files_by_directory(files)

        # v3.22: 500件超は手動確認（通知ファイル作成）
        if file_count > 500:
            self._create_manual_commit_notification(files, dir_groups)
            return CommitDecision(
                granularity=CommitGranularity.MANUAL,
                files=files,
                requires_human=True,
                split_groups=dir_groups
            )

        # v3.22: 200-500件は自動分割コミット
        if file_count > 200:
            logger.info(f"[v3.22] 変更ファイル{file_count}件: 自動分割コミットを試行")
            return CommitDecision(
                granularity=CommitGranularity.AUTO_SPLIT,
                files=files,
                split_groups=dir_groups
            )

        # 単一ファイル
        if file_count == 1:
            return CommitDecision(
                granularity=CommitGranularity.SINGLE,
                files=files
            )

        # 同一ディレクトリに収まる場合は論理単位
        if len(dir_groups) == 1:
            return CommitDecision(
                granularity=CommitGranularity.LOGICAL,
                files=files
            )

        # 複数ディレクトリにまたがる場合はタスク単位
        return CommitDecision(
            granularity=CommitGranularity.TASK,
            files=files
        )

    def _group_files_by_directory(self, files: List[str]) -> Dict[str, List[str]]:
        """
        ファイルをトップレベルディレクトリでグループ化

        v3.22追加: 分割コミット用
        """
        dir_groups = {}
        for f in files:
            parts = Path(f).parts
            # トップレベルディレクトリでグループ化（より大きな粒度）
            if len(parts) > 1:
                top_dir = parts[0]
            else:
                top_dir = "."
            if top_dir not in dir_groups:
                dir_groups[top_dir] = []
            dir_groups[top_dir].append(f)
        return dir_groups

    def _create_manual_commit_notification(self, files: List[str], dir_groups: Dict[str, List[str]]) -> None:
        """
        手動確認が必要な場合に通知ファイルを作成

        v3.22追加: 明示的な人間への通知
        """
        notification_file = Path("/tmp/chaincrew_manual_commit_required.json")
        notification = {
            "timestamp": datetime.now().isoformat(),
            "total_files": len(files),
            "groups": {k: len(v) for k, v in dir_groups.items()},
            "message": f"変更ファイル{len(files)}件が蓄積しています。手動でコミットを分割してください。",
            "suggested_action": "git status で確認後、ディレクトリ単位でコミットすることを推奨"
        }
        try:
            notification_file.write_text(json.dumps(notification, ensure_ascii=False, indent=2))
            logger.warning(f"[v3.22] 手動コミット通知ファイル作成: {notification_file}")
        except Exception as e:
            logger.error(f"[v3.22] 通知ファイル作成失敗: {e}")

    def auto_commit_on_success(self, task_result: TaskResult, task: str) -> Optional[str]:
        """
        タスク成功時に自動コミットを試みる

        Args:
            task_result: タスク実行結果
            task: タスク内容

        Returns:
            Optional[str]: コミットハッシュ（成功時）、None（コミットしなかった場合）

        v3.22変更:
        - AUTO_SPLIT時は分割コミットを実行
        """
        if not self.should_commit(task_result):
            return None

        files = self.get_changed_files()
        decision = self.decide_commit_granularity(files)

        if decision.requires_human:
            logger.warning(f"[v3.22] 変更ファイル{len(files)}件: 手動確認が必要（通知ファイル作成済み）")
            return None

        # v3.22: AUTO_SPLIT時は分割コミットを実行
        if decision.granularity == CommitGranularity.AUTO_SPLIT:
            return self._execute_split_commits(task, decision.split_groups)

        message = self.generate_commit_message(task, files)

        if self.commit(message, files):
            return self._get_latest_commit_hash()

        return None

    def _execute_split_commits(self, task: str, groups: Dict[str, List[str]]) -> Optional[str]:
        """
        分割コミットを実行

        v3.22追加: 200-500件の変更を自動的にディレクトリ単位で分割コミット

        Args:
            task: タスク内容
            groups: ディレクトリ別ファイルグループ

        Returns:
            Optional[str]: 最後のコミットハッシュ
        """
        logger.info(f"[v3.22] 分割コミット開始: {len(groups)}グループ")

        committed_count = 0
        last_hash = None

        for dir_name, files in sorted(groups.items()):
            if not files:
                continue

            # グループ別のコミットメッセージ生成
            message = f"chore({dir_name}): {task[:30]}... ({len(files)}件)"

            if self.commit(message, files):
                committed_count += 1
                last_hash = self._get_latest_commit_hash()
                logger.info(f"[v3.22] 分割コミット成功: {dir_name} ({len(files)}件)")
            else:
                logger.warning(f"[v3.22] 分割コミット失敗: {dir_name}")

        logger.info(f"[v3.22] 分割コミット完了: {committed_count}/{len(groups)}グループ")
        return last_hash

    def _get_latest_commit_hash(self) -> Optional[str]:
        """
        最新コミットハッシュを取得

        v3.22追加: 共通化
        """
        try:
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=str(self.base_path),
                capture_output=True,
                text=True,
                timeout=10
            )
            if result.returncode == 0:
                return result.stdout.strip()[:8]  # 短縮ハッシュ
        except Exception:
            pass
        return "committed"
