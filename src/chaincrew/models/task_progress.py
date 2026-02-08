#!/usr/bin/env python3
"""
task_progress.py - タスク進捗管理モデル

タスクの進捗状態を細分化して管理するためのデータモデル。

- ProgressStatus: 進捗ステータス（pending → in_progress(10-90%) → completed）
- SubTask: サブタスクチェックリスト項目
- TaskProgress: タスク進捗の完全な状態

Usage:
    from chaincrew.models import TaskProgress, ProgressStatus

    # タスク作成
    progress = TaskProgress(task_id="TASK-001", title="機能実装")

    # サブタスク追加
    st1 = progress.add_subtask("Phase 1: 設計")
    st2 = progress.add_subtask("Phase 2: 実装")

    # サブタスク完了
    progress.complete_subtask(st1)
    progress.calculate_progress()  # 50%に自動計算

    # シリアライズ
    json_str = progress.to_json()
    restored = TaskProgress.from_json(json_str)
"""

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class ProgressStatus(Enum):
    """
    タスク進捗ステータス

    従来の2値（着手/完了）を細分化し、進捗率を表現する。
    """

    PENDING = "pending"              # 0%: 未着手
    IN_PROGRESS_10 = "in_progress_10"  # 10%: 着手直後
    IN_PROGRESS_25 = "in_progress_25"  # 25%: 初期段階
    IN_PROGRESS_50 = "in_progress_50"  # 50%: 中間地点
    IN_PROGRESS_75 = "in_progress_75"  # 75%: 後半
    IN_PROGRESS_90 = "in_progress_90"  # 90%: ほぼ完了
    COMPLETED = "completed"          # 100%: 完了

    @classmethod
    def from_percent(cls, percent: int) -> "ProgressStatus":
        """
        パーセントからステータスを取得

        Args:
            percent: 進捗率（0-100）

        Returns:
            対応するProgressStatus
        """
        if percent >= 100:
            return cls.COMPLETED
        elif percent >= 90:
            return cls.IN_PROGRESS_90
        elif percent >= 75:
            return cls.IN_PROGRESS_75
        elif percent >= 50:
            return cls.IN_PROGRESS_50
        elif percent >= 25:
            return cls.IN_PROGRESS_25
        elif percent >= 10:
            return cls.IN_PROGRESS_10
        else:
            return cls.PENDING

    def to_percent(self) -> int:
        """
        ステータスからパーセントを取得

        Returns:
            対応する進捗率
        """
        mapping = {
            ProgressStatus.PENDING: 0,
            ProgressStatus.IN_PROGRESS_10: 10,
            ProgressStatus.IN_PROGRESS_25: 25,
            ProgressStatus.IN_PROGRESS_50: 50,
            ProgressStatus.IN_PROGRESS_75: 75,
            ProgressStatus.IN_PROGRESS_90: 90,
            ProgressStatus.COMPLETED: 100,
        }
        return mapping.get(self, 0)

    def is_in_progress(self) -> bool:
        """
        作業中かどうか

        Returns:
            IN_PROGRESS系ならTrue
        """
        return self.value.startswith("in_progress")


@dataclass
class SubTask:
    """
    サブタスク（チェックリスト項目）

    Attributes:
        id: 一意のID
        description: サブタスクの説明
        completed: 完了フラグ
        completed_at: 完了日時
    """

    id: str
    description: str
    completed: bool = False
    completed_at: Optional[str] = None

    def complete(self) -> None:
        """サブタスクを完了としてマーク"""
        self.completed = True
        self.completed_at = datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        """辞書に変換"""
        return {
            "id": self.id,
            "description": self.description,
            "completed": self.completed,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SubTask":
        """辞書から復元"""
        return cls(
            id=data["id"],
            description=data["description"],
            completed=data.get("completed", False),
            completed_at=data.get("completed_at"),
        )


@dataclass
class TaskProgress:
    """
    タスク進捗の完全な状態

    Attributes:
        task_id: タスクID（TASK-XXX, IMPROVE-XXX等）
        title: タスクタイトル
        status: 進捗ステータス
        percent: 進捗率（0-100）
        subtasks: サブタスクリスト
        message: 最新の進捗メッセージ
        created_at: 作成日時
        updated_at: 更新日時
    """

    task_id: str
    title: str
    status: ProgressStatus = field(default=ProgressStatus.PENDING)
    percent: int = 0
    subtasks: List[SubTask] = field(default_factory=list)
    message: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def add_subtask(self, description: str) -> str:
        """
        サブタスクを追加

        Args:
            description: サブタスクの説明

        Returns:
            追加されたサブタスクのID
        """
        subtask_id = f"st-{uuid.uuid4().hex[:8]}"
        subtask = SubTask(id=subtask_id, description=description)
        self.subtasks.append(subtask)
        self._touch()
        return subtask_id

    def complete_subtask(self, subtask_id: str) -> bool:
        """
        サブタスクを完了としてマーク

        Args:
            subtask_id: サブタスクID

        Returns:
            成功したらTrue
        """
        for subtask in self.subtasks:
            if subtask.id == subtask_id:
                subtask.complete()
                self._touch()
                return True
        return False

    def calculate_progress(self) -> int:
        """
        サブタスクから進捗率を計算して更新

        Returns:
            計算された進捗率
        """
        self.percent = calculate_progress_from_subtasks(self.subtasks)
        self.status = ProgressStatus.from_percent(self.percent)
        self._touch()
        return self.percent

    def update_progress(self, percent: int, message: str = "") -> None:
        """
        進捗を手動で更新

        Args:
            percent: 進捗率（0-100）
            message: 進捗メッセージ
        """
        # クランプ
        self.percent = max(0, min(100, percent))
        self.status = ProgressStatus.from_percent(self.percent)
        if message:
            self.message = message
        self._touch()

    def _touch(self) -> None:
        """更新日時を更新"""
        self.updated_at = datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        """辞書に変換"""
        return {
            "task_id": self.task_id,
            "title": self.title,
            "status": self.status.value,
            "percent": self.percent,
            "subtasks": [st.to_dict() for st in self.subtasks],
            "message": self.message,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TaskProgress":
        """辞書から復元"""
        status_str = data.get("status", "pending")
        try:
            status = ProgressStatus(status_str)
        except ValueError:
            status = ProgressStatus.PENDING

        subtasks = [
            SubTask.from_dict(st_data)
            for st_data in data.get("subtasks", [])
        ]

        return cls(
            task_id=data["task_id"],
            title=data.get("title", ""),
            status=status,
            percent=data.get("percent", 0),
            subtasks=subtasks,
            message=data.get("message", ""),
            created_at=data.get("created_at", datetime.now().isoformat()),
            updated_at=data.get("updated_at", datetime.now().isoformat()),
        )

    def to_json(self) -> str:
        """JSONに変換"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, json_str: str) -> "TaskProgress":
        """JSONから復元"""
        data = json.loads(json_str)
        return cls.from_dict(data)


def calculate_progress_from_subtasks(subtasks: List[SubTask]) -> int:
    """
    サブタスクから進捗率を計算

    Args:
        subtasks: サブタスクリスト

    Returns:
        進捗率（0-100）
    """
    if not subtasks:
        return 0

    completed_count = sum(1 for st in subtasks if st.completed)
    return int((completed_count / len(subtasks)) * 100)
