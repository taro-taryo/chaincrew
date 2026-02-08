#!/usr/bin/env python3
"""
problem_detector.py のユニットテスト
"""

import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# テスト対象をインポート
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chaincrew.problem_detector import (
    ProblemDetector,
    DetectionCategory,
    Severity,
    Problem,
    DetectionResult,
    generate_tasks_from_problems,
    THRESHOLDS,
)


class TestProblemDetector:
    """ProblemDetector クラスのテスト"""

    def test_run_all_returns_detection_result(self):
        """run_all()がDetectionResultを返すこと"""
        detector = ProblemDetector()
        result = detector.run_all()

        assert isinstance(result, DetectionResult)
        assert result.timestamp is not None
        assert result.total_checks > 0
        assert isinstance(result.problems, list)
        assert isinstance(result.summary, dict)

    def test_run_all_with_category_filter(self):
        """カテゴリ指定でフィルタリングできること"""
        detector = ProblemDetector()
        result = detector.run_all(categories=["system"])

        # システムカテゴリのチェックのみ実行される
        assert result.total_checks >= 1
        # 他のカテゴリの問題は含まれない
        for problem in result.problems:
            assert problem.category == "system"

    def test_add_problem(self):
        """問題が正しく追加されること"""
        detector = ProblemDetector()
        detector._add_problem(
            category=DetectionCategory.SYSTEM,
            severity=Severity.HIGH,
            title="テスト問題",
            description="テスト説明",
            evidence={"key": "value"},
            suggested_action="テスト対応"
        )

        assert len(detector.problems) == 1
        problem = detector.problems[0]
        assert problem.category == "system"
        assert problem.severity == "high"
        assert problem.title == "テスト問題"
        assert len(problem.id) == 8  # ハッシュの長さ


class TestSystemChecks:
    """システム健全性チェックのテスト"""

    def test_check_disk_usage_normal(self):
        """ディスク使用率が正常な場合"""
        detector = ProblemDetector()

        # dfコマンドをモック
        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(
                returncode=0,
                stdout="Filesystem      Size  Used Avail Use% Mounted on\n/dev/disk1s1   460G  184G  276G  40% /\n"
            )
            detector._check_disk_usage()

        # 40%なので問題なし
        disk_problems = [p for p in detector.problems if "ディスク" in p.title]
        assert len(disk_problems) == 0

    def test_check_disk_usage_warning(self):
        """ディスク使用率が警告レベルの場合"""
        detector = ProblemDetector()

        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(
                returncode=0,
                stdout="Filesystem      Size  Used Avail Use% Mounted on\n/dev/disk1s1   460G  368G   92G  85% /\n"
            )
            detector._check_disk_usage()

        disk_problems = [p for p in detector.problems if "ディスク" in p.title]
        assert len(disk_problems) == 1
        assert disk_problems[0].severity == "medium"

    def test_check_disk_usage_critical(self):
        """ディスク使用率が危険レベルの場合"""
        detector = ProblemDetector()

        with patch('subprocess.run') as mock_run:
            mock_run.return_value = MagicMock(
                returncode=0,
                stdout="Filesystem      Size  Used Avail Use% Mounted on\n/dev/disk1s1   460G  440G   20G  96% /\n"
            )
            detector._check_disk_usage()

        disk_problems = [p for p in detector.problems if "ディスク" in p.title]
        assert len(disk_problems) == 1
        assert disk_problems[0].severity == "critical"


class TestExecutionChecks:
    """実行品質チェックのテスト"""

    def test_check_failure_rate_normal(self):
        """失敗率が正常な場合"""
        detector = ProblemDetector()

        # 成功タスクが多い状態をモック
        mock_state = {
            "tasks": [{"status": "completed"} for _ in range(18)] + [{"status": "failed"} for _ in range(2)]
        }

        with patch.object(Path, 'exists', return_value=True):
            with patch.object(Path, 'read_text', return_value=json.dumps(mock_state)):
                detector._check_failure_rate()

        # 10%なので問題なし
        rate_problems = [p for p in detector.problems if "失敗率" in p.title]
        assert len(rate_problems) == 0

    def test_check_failure_rate_high(self):
        """失敗率が高い場合"""
        detector = ProblemDetector()

        # 失敗タスクが多い状態をモック
        mock_state = {
            "tasks": [{"status": "completed"} for _ in range(8)] + [{"status": "failed"} for _ in range(12)]
        }

        with patch.object(Path, 'exists', return_value=True):
            with patch.object(Path, 'read_text', return_value=json.dumps(mock_state)):
                detector._check_failure_rate()

        # 60%なので警告
        rate_problems = [p for p in detector.problems if "失敗率" in p.title]
        assert len(rate_problems) == 1
        assert rate_problems[0].severity == "high"

    def test_check_failure_rate_critical(self):
        """失敗率が危険レベルの場合"""
        detector = ProblemDetector()

        mock_state = {
            "tasks": [{"status": "completed"} for _ in range(3)] + [{"status": "failed"} for _ in range(17)]
        }

        with patch.object(Path, 'exists', return_value=True):
            with patch.object(Path, 'read_text', return_value=json.dumps(mock_state)):
                detector._check_failure_rate()

        # 85%なので危険
        rate_problems = [p for p in detector.problems if "失敗率" in p.title]
        assert len(rate_problems) == 1
        assert rate_problems[0].severity == "critical"


class TestWorkflowChecks:
    """ワークフローチェックのテスト"""

    def test_check_pending_tasks_normal(self):
        """滞留タスクがない場合"""
        detector = ProblemDetector()

        with tempfile.TemporaryDirectory() as tmpdir:
            pending_dir = Path(tmpdir) / "pending"
            pending_dir.mkdir()

            # 最近作成されたタスク
            task_file = pending_dir / "task1.json"
            task_data = {
                "id": "test1",
                "created_at": datetime.now().isoformat()
            }
            task_file.write_text(json.dumps(task_data))

            with patch.dict('chaincrew.problem_detector.DIRS', {'pending_tasks': pending_dir}):
                detector._check_pending_tasks()

        pending_problems = [p for p in detector.problems if "滞留" in p.title]
        assert len(pending_problems) == 0

    def test_check_pending_tasks_warning(self):
        """滞留タスクがある場合（警告レベル）"""
        detector = ProblemDetector()

        with tempfile.TemporaryDirectory() as tmpdir:
            pending_dir = Path(tmpdir) / "pending"
            pending_dir.mkdir()

            # 30時間前に作成されたタスク
            task_file = pending_dir / "task1.json"
            created_at = datetime.now() - timedelta(hours=30)
            task_data = {
                "id": "test1",
                "created_at": created_at.isoformat()
            }
            task_file.write_text(json.dumps(task_data))

            with patch.dict('chaincrew.problem_detector.DIRS', {'pending_tasks': pending_dir}):
                detector._check_pending_tasks()

        pending_problems = [p for p in detector.problems if "滞留" in p.title]
        assert len(pending_problems) == 1
        assert pending_problems[0].severity == "medium"

    def test_check_pending_tasks_critical(self):
        """滞留タスクがある場合（危険レベル）"""
        detector = ProblemDetector()

        with tempfile.TemporaryDirectory() as tmpdir:
            pending_dir = Path(tmpdir) / "pending"
            pending_dir.mkdir()

            # 80時間前に作成されたタスク
            task_file = pending_dir / "task1.json"
            created_at = datetime.now() - timedelta(hours=80)
            task_data = {
                "id": "test1",
                "created_at": created_at.isoformat()
            }
            task_file.write_text(json.dumps(task_data))

            with patch.dict('chaincrew.problem_detector.DIRS', {'pending_tasks': pending_dir}):
                detector._check_pending_tasks()

        pending_problems = [p for p in detector.problems if "長期滞留" in p.title]
        assert len(pending_problems) == 1
        assert pending_problems[0].severity == "high"


class TestGenerateTasks:
    """タスク生成のテスト"""

    def test_generate_tasks_from_problems(self):
        """問題からタスクが生成されること"""
        problems = [
            Problem(
                id="abc12345",
                category="system",
                severity="high",
                title="テスト問題",
                description="テスト説明",
                evidence={},
                suggested_action="テスト対応",
                detected_at=datetime.now().isoformat()
            )
        ]

        tasks = generate_tasks_from_problems(problems, auto_queue=False)

        assert len(tasks) == 1
        assert tasks[0]["problem_id"] == "abc12345"
        assert tasks[0]["severity"] == "high"
        assert tasks[0]["priority"] == "P0"

    def test_severity_to_priority_mapping(self):
        """重大度から優先度への変換が正しいこと"""
        test_cases = [
            ("critical", "P0"),
            ("high", "P0"),
            ("medium", "P1"),
            ("low", "P2"),
        ]

        for severity, expected_priority in test_cases:
            problems = [
                Problem(
                    id="test",
                    category="system",
                    severity=severity,
                    title="Test",
                    description="Test",
                    evidence={},
                    suggested_action="Test",
                    detected_at=datetime.now().isoformat()
                )
            ]
            tasks = generate_tasks_from_problems(problems, auto_queue=False)
            assert tasks[0]["priority"] == expected_priority, f"Severity {severity} should map to {expected_priority}"


class TestProblemDataclass:
    """Problemデータクラスのテスト"""

    def test_problem_creation(self):
        """Problemが正しく作成されること"""
        problem = Problem(
            id="test123",
            category="system",
            severity="high",
            title="テスト",
            description="説明",
            evidence={"key": "value"},
            suggested_action="対応",
            detected_at="2026-01-18T00:00:00",
            auto_fixable=True,
            related_files=["/path/to/file"]
        )

        assert problem.id == "test123"
        assert problem.auto_fixable is True
        assert len(problem.related_files) == 1

    def test_problem_default_values(self):
        """デフォルト値が正しいこと"""
        problem = Problem(
            id="test",
            category="system",
            severity="low",
            title="Test",
            description="Test",
            evidence={},
            suggested_action="Test",
            detected_at="2026-01-18T00:00:00"
        )

        assert problem.auto_fixable is False
        assert problem.related_files == []


class TestDetectionResult:
    """DetectionResultデータクラスのテスト"""

    def test_detection_result_creation(self):
        """DetectionResultが正しく作成されること"""
        result = DetectionResult(
            timestamp="2026-01-18T00:00:00",
            total_checks=10,
            problems_found=2,
            problems=[],
            summary={"system": 1, "execution": 1}
        )

        assert result.total_checks == 10
        assert result.problems_found == 2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
