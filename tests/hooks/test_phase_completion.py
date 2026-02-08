#!/usr/bin/env python3
"""
test_phase_completion.py - Phase完了検出とE2Eテスト自動実行のテスト
"""

import json
import sys
from pathlib import Path
from datetime import datetime

import pytest

# モジュールパスを追加
HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from phase_completion import (
    detect_phase_completion,
    find_phase_tests,
    generate_test_request_message,
    PHASE_COMPLETION_PATTERNS,
    TASK_ID_PATTERNS,
)


class TestDetectPhaseCompletion:
    """Phase完了検出テスト"""

    def test_detect_english_pattern(self):
        """英語パターン検出"""
        text = "E2E-001 Phase 1: complete"
        result = detect_phase_completion(text)

        assert result is not None
        assert result["task_id"] == "E2E-001"
        assert result["phase"] == 1

    def test_detect_english_pattern_done(self):
        """英語パターン検出 (done)"""
        text = "TASK-001 Phase 2 is now done"
        result = detect_phase_completion(text)

        assert result is not None
        assert result["task_id"] == "TASK-001"
        assert result["phase"] == 2

    def test_detect_english_pattern_finished(self):
        """英語パターン検出 (finished)"""
        text = "Completed Phase 3 for IMPROVE-005"
        result = detect_phase_completion(text)

        assert result is not None
        assert result["task_id"] == "IMPROVE-005"
        assert result["phase"] == 3

    def test_detect_japanese_pattern(self):
        """日本語パターン検出"""
        text = "CRITICAL-001 Phase 1: 完了"
        result = detect_phase_completion(text)

        assert result is not None
        assert result["task_id"] == "CRITICAL-001"
        assert result["phase"] == 1

    def test_detect_japanese_pattern_alt(self):
        """日本語パターン検出 (終了)"""
        text = "QA-002 フェーズ2が終了しました"
        result = detect_phase_completion(text)

        assert result is not None
        assert result["task_id"] == "QA-002"
        assert result["phase"] == 2

    def test_detect_subtask_pattern_done(self):
        """サブタスクパターン検出 (DONE)"""
        text = "E2E-001 T1.1: DONE"
        result = detect_phase_completion(text)

        assert result is not None
        assert result["task_id"] == "E2E-001"
        assert result["phase"] == 1
        assert result["subtask"] == "1.1"

    def test_detect_subtask_pattern_checkbox(self):
        """サブタスクパターン検出 (checkbox)"""
        text = "TASK-001 [x] T2.3"
        result = detect_phase_completion(text)

        assert result is not None
        assert result["task_id"] == "TASK-001"
        assert result["phase"] == 2
        assert result["subtask"] == "2.3"

    def test_detect_subtask_pattern_emoji(self):
        """サブタスクパターン検出 (emoji)"""
        text = "IMPROVE-003 ✅ T1.5"
        result = detect_phase_completion(text)

        assert result is not None
        assert result["task_id"] == "IMPROVE-003"
        assert result["phase"] == 1
        assert result["subtask"] == "1.5"

    def test_no_detection_without_task_id(self):
        """タスクIDなしでは検出しない"""
        text = "Phase 1: complete"
        result = detect_phase_completion(text)

        assert result is None

    def test_no_detection_without_phase(self):
        """Phase情報なしでは検出しない"""
        text = "E2E-001 is working"
        result = detect_phase_completion(text)

        assert result is None

    def test_no_detection_empty_text(self):
        """空テキスト"""
        result = detect_phase_completion("")
        assert result is None

    def test_no_detection_none(self):
        """Noneテキスト"""
        result = detect_phase_completion(None)
        assert result is None

    def test_detection_has_timestamp(self):
        """検出結果にタイムスタンプが含まれる"""
        text = "E2E-001 Phase 1: complete"
        result = detect_phase_completion(text)

        assert result is not None
        assert "detected_at" in result
        # ISO形式であることを確認
        datetime.fromisoformat(result["detected_at"])


class TestFindPhaseTests:
    """Phase関連テストファイル検索テスト"""

    def test_find_phase_tests_returns_list(self, tmp_path):
        """リストを返す"""
        result = find_phase_tests("E2E-001", 1)
        assert isinstance(result, list)

    def test_find_phase_tests_empty_for_nonexistent(self):
        """存在しないタスクでは空リスト"""
        result = find_phase_tests("NONEXISTENT-999", 99)
        assert result == []


class TestGenerateTestRequestMessage:
    """テスト依頼メッセージ生成テスト"""

    def test_generate_basic_message(self):
        """基本メッセージ生成"""
        message = generate_test_request_message("E2E-001", 1)

        assert "E2E-001" in message
        assert "Phase 1" in message
        assert "[TEST]" in message
        assert "/test-input" in message

    def test_generate_message_with_passed_result(self):
        """成功結果付きメッセージ"""
        test_result = {
            "passed": True,
            "test_result": {"test_count": 5}
        }
        message = generate_test_request_message("TASK-001", 2, test_result)

        assert "✅" in message
        assert "PASSED" in message
        assert "5" in message

    def test_generate_message_with_failed_result(self):
        """失敗結果付きメッセージ"""
        test_result = {
            "passed": False,
            "test_result": {"failed_count": 3}
        }
        message = generate_test_request_message("TASK-001", 2, test_result)

        assert "❌" in message
        assert "FAILED" in message
        assert "3" in message

    def test_generate_message_user_test_required(self):
        """ユーザーテスト必須メッセージ"""
        test_result = {
            "passed": False,
            "user_test_required": True
        }
        message = generate_test_request_message("IMPROVE-001", 1, test_result)

        assert "⚠️" in message
        assert "見つかりません" in message


class TestTaskIdPatterns:
    """タスクIDパターンテスト"""

    def test_e2e_pattern(self):
        """E2Eパターン"""
        import re
        text = "Working on E2E-001"
        for pattern in TASK_ID_PATTERNS:
            match = re.search(pattern, text)
            if match:
                assert match.group(1) == "E2E-001"
                return
        pytest.fail("E2E pattern not matched")

    def test_task_pattern(self):
        """TASKパターン"""
        import re
        text = "TASK-123 is complete"
        for pattern in TASK_ID_PATTERNS:
            match = re.search(pattern, text)
            if match:
                assert match.group(1) == "TASK-123"
                return
        pytest.fail("TASK pattern not matched")

    def test_improve_pattern(self):
        """IMPROVEパターン"""
        import re
        text = "IMPROVE-007 Phase 1"
        for pattern in TASK_ID_PATTERNS:
            match = re.search(pattern, text)
            if match:
                assert match.group(1) == "IMPROVE-007"
                return
        pytest.fail("IMPROVE pattern not matched")

    def test_critical_pattern(self):
        """CRITICALパターン"""
        import re
        text = "CRITICAL-014 done"
        for pattern in TASK_ID_PATTERNS:
            match = re.search(pattern, text)
            if match:
                assert match.group(1) == "CRITICAL-014"
                return
        pytest.fail("CRITICAL pattern not matched")

    def test_qa_pattern(self):
        """QAパターン"""
        import re
        text = "QA-003 Phase 2"
        for pattern in TASK_ID_PATTERNS:
            match = re.search(pattern, text)
            if match:
                assert match.group(1) == "QA-003"
                return
        pytest.fail("QA pattern not matched")


class TestPhaseCompletionPatterns:
    """Phase完了パターンテスト"""

    def test_patterns_exist(self):
        """パターンが定義されている"""
        assert len(PHASE_COMPLETION_PATTERNS) > 0

    def test_english_complete_pattern(self):
        """英語 complete パターン"""
        import re
        text = "Phase 1: complete"
        matched = False
        for pattern in PHASE_COMPLETION_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                matched = True
                break
        assert matched

    def test_english_done_pattern(self):
        """英語 done パターン"""
        import re
        text = "Phase 2 is now done"
        matched = False
        for pattern in PHASE_COMPLETION_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                matched = True
                break
        assert matched

    def test_japanese_kanryo_pattern(self):
        """日本語 完了 パターン"""
        import re
        text = "Phase 1: 完了"
        matched = False
        for pattern in PHASE_COMPLETION_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                matched = True
                break
        assert matched

    def test_subtask_done_pattern(self):
        """サブタスク DONE パターン"""
        import re
        text = "T1.1: DONE"
        matched = False
        for pattern in PHASE_COMPLETION_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                matched = True
                break
        assert matched


class TestIntegration:
    """統合テスト"""

    def test_full_detection_workflow(self):
        """完全な検出ワークフロー"""
        # 実際のタスク出力をシミュレート
        task_output = """
        Working on E2E-001 Phase 1 implementation.

        Completed tasks:
        - [x] T1.1: TestMode class implementation
        - [x] T1.2: inject_context.py integration
        - [x] T1.3: Basic test suite creation

        Phase 1: complete

        All 57 tests passing.
        """

        result = detect_phase_completion(task_output)

        assert result is not None
        assert result["task_id"] == "E2E-001"
        assert result["phase"] == 1

    def test_multiline_detection(self):
        """複数行テキストでの検出"""
        text = """
        Task: IMPROVE-003
        Status: Phase 2 終了

        Next: Phase 3
        """

        result = detect_phase_completion(text)

        assert result is not None
        assert result["task_id"] == "IMPROVE-003"
        assert result["phase"] == 2
