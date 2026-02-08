"""
ChainCrew - 記事管理ハンドラー

contentフロー完了時に、記事の編集状態を追跡し、
CopyPilotタスクを自動生成する。

v2.0（2026-01-17）:
- pre_publish_check統合（フック駆動）
- チェック未PASSの場合はpushをブロック
- 人間が手動でチェックを叩く必要なし

v1.0（2026-01-16）:
- contentフロー完了時の自動バージョン管理
- article_manager.py連携
- CopyPilotタスク自動生成
"""

import re
import subprocess
import logging
from pathlib import Path
from typing import Optional, Tuple
from dataclasses import dataclass

from .constants import BASE_PATH

# 親ディレクトリのpre_publish_checkをインポート
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pre_publish_check import PrePublishChecker

logger = logging.getLogger(__name__)


@dataclass
class ArticleUpdateResult:
    """記事更新結果"""
    article_id: str
    updated: bool
    local_version: int
    copypilot_task: Optional[str] = None
    error: Optional[str] = None
    # v2.0追加: 投稿前チェック結果
    publish_check_passed: bool = False
    publish_check_failed: list = None  # 失敗したチェック項目


class ArticleHandler:
    """
    記事管理ハンドラー

    ChainCrewのcontentフロー完了時に呼び出され、
    記事の編集状態を追跡してCopyPilotタスクを生成する。
    """

    # 記事IDを示すパターン
    ARTICLE_PATTERNS = [
        r'vol\d+',           # vol1, vol2, vol3, ...
        r'free-\d+',         # free-01, free-02, ...
    ]

    def __init__(self, base_path: Path = None):
        self.base_path = base_path or BASE_PATH
        self.articles_dir = self.base_path / "data" / "articles" / "platform"
        self.article_manager = self.base_path / "scripts" / "article_manager.py"
        # v2.0: 投稿前チェッカー（フック駆動）
        self.publish_checker = PrePublishChecker()

    def detect_article_id(self, task: str, output: str) -> Optional[str]:
        """
        タスク内容と出力から記事IDを検出

        Args:
            task: タスク内容
            output: エージェント出力

        Returns:
            検出した記事ID、なければNone
        """
        combined = f"{task} {output}"

        for pattern in self.ARTICLE_PATTERNS:
            match = re.search(pattern, combined, re.IGNORECASE)
            if match:
                article_id = match.group(0).lower()
                # 記事ディレクトリが存在するか確認
                if (self.articles_dir / article_id).exists():
                    return article_id

        return None

    def is_content_flow(self, flow: str) -> bool:
        """contentフローかどうか"""
        return flow == "content"

    def handle(
        self,
        task: str,
        output: str,
        flow: str,
        task_id: str
    ) -> Optional[ArticleUpdateResult]:
        """
        記事更新をハンドル

        contentフローの場合、記事IDを検出して
        バージョン更新とCopyPilotタスク生成を行う。

        Args:
            task: タスク内容
            output: エージェント出力
            flow: フロー名
            task_id: タスクID

        Returns:
            更新結果、または記事が検出されなかった場合None
        """
        # contentフロー以外は無視
        if not self.is_content_flow(flow):
            return None

        # 記事IDを検出
        article_id = self.detect_article_id(task, output)
        if not article_id:
            return None

        # 編集メッセージを生成
        edit_message = f"ChainCrew {task_id}: {task[:50]}"

        try:
            # article_manager.py edit を呼び出し
            edit_result = subprocess.run(
                ["python3", str(self.article_manager), "edit", article_id, edit_message],
                capture_output=True,
                text=True,
                timeout=30
            )

            if edit_result.returncode != 0:
                return ArticleUpdateResult(
                    article_id=article_id,
                    updated=False,
                    local_version=0,
                    error=f"edit failed: {edit_result.stderr}"
                )

            # バージョン番号を出力から抽出
            version_match = re.search(r'v\d+ → v(\d+)', edit_result.stdout)
            local_version = int(version_match.group(1)) if version_match else 1

            # v2.0: 投稿前チェック（フック駆動・自動実行）
            logger.info(f"[v2.0] 投稿前チェック自動実行: {article_id}")
            all_passed, passed, failed = self.publish_checker.check_all(article_id)

            if not all_passed:
                # チェック未PASSの場合はpushをブロック
                logger.warning(f"[v2.0] 投稿前チェック失敗: {article_id}")
                for f in failed:
                    logger.warning(f"  - {f}")
                return ArticleUpdateResult(
                    article_id=article_id,
                    updated=True,
                    local_version=local_version,
                    error=f"投稿前チェック失敗: {'; '.join(failed)}",
                    publish_check_passed=False,
                    publish_check_failed=failed
                )

            # チェックPASS → 投稿許可を自動発行
            logger.info(f"[v2.0] 投稿前チェック合格: {article_id}")
            permission = self.publish_checker.issue_permission(article_id)

            # article_manager.py push を呼び出し
            push_result = subprocess.run(
                ["python3", str(self.article_manager), "push", article_id],
                capture_output=True,
                text=True,
                timeout=30
            )

            if push_result.returncode != 0:
                return ArticleUpdateResult(
                    article_id=article_id,
                    updated=True,
                    local_version=local_version,
                    error=f"push failed: {push_result.stderr}",
                    publish_check_passed=True
                )

            # CopyPilotタスクパスを出力から抽出
            task_match = re.search(r'出力先: (.+\.json)', push_result.stdout)
            copypilot_task = task_match.group(1) if task_match else None

            return ArticleUpdateResult(
                article_id=article_id,
                updated=True,
                local_version=local_version,
                copypilot_task=copypilot_task,
                publish_check_passed=True
            )

        except subprocess.TimeoutExpired:
            return ArticleUpdateResult(
                article_id=article_id,
                updated=False,
                local_version=0,
                error="timeout"
            )
        except Exception as e:
            return ArticleUpdateResult(
                article_id=article_id,
                updated=False,
                local_version=0,
                error=str(e)
            )
