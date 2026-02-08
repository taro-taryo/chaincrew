"""
EmptyOutputHandler テスト

QA-011: ハンドラ系テストコード作成
対象: scripts/chaincrew/empty_output_handler.py
"""

import pytest
import json
from unittest.mock import patch, MagicMock
from pathlib import Path
from datetime import datetime, timedelta

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from chaincrew.empty_output_handler import EmptyOutputHandler, EmptyOutputResult


class TestEmptyOutputHandlerInit:
    """EmptyOutputHandler初期化テスト"""

    def test_init_creates_handler(self, tmp_path):
        """初期化が正常に完了する"""
        with patch('chaincrew.empty_output_handler.LOGS_DIR', tmp_path / "logs"):
            with patch('chaincrew.empty_output_handler.FIX_HISTORY_FILE', tmp_path / "data" / "fix_history.json"):
                handler = EmptyOutputHandler()
                assert handler is not None


class TestEmptyOutputHandlerCheck:
    """EmptyOutputHandler.check()のテスト"""

    @pytest.fixture
    def handler(self, tmp_path):
        with patch('chaincrew.empty_output_handler.LOGS_DIR', tmp_path / "logs"):
            with patch('chaincrew.empty_output_handler.FIX_HISTORY_FILE', tmp_path / "data" / "fix_history.json"):
                return EmptyOutputHandler()

    # === 空パターン検出テスト ===

    def test_empty_string_detected(self, handler):
        """空文字は空として検出"""
        result = handler.check("", True, "test-task")

        assert result.is_empty is True
        assert "空" in result.reason or "Null" in result.reason

    def test_none_output_detected(self, handler):
        """Noneは空として検出"""
        result = handler.check(None, True, "test-task")

        assert result.is_empty is True

    def test_none_string_detected(self, handler):
        """'None'文字列は空として検出"""
        result = handler.check("None", True, "test-task")

        assert result.is_empty is True
        assert "空パターン" in result.reason

    def test_null_string_detected(self, handler):
        """'null'文字列は空として検出"""
        result = handler.check("null", True, "test-task")

        assert result.is_empty is True

    def test_success_message_detected(self, handler):
        """'成功しました'は空として検出"""
        result = handler.check("成功しました", True, "test-task")

        assert result.is_empty is True

    def test_completed_message_detected(self, handler):
        """'完了しました'は空として検出"""
        result = handler.check("完了しました", True, "test-task")

        assert result.is_empty is True

    def test_no_subtask_output_detected(self, handler):
        """'サブタスクの出力がありません'は空として検出"""
        result = handler.check("サブタスクの出力がありません", True, "test-task")

        assert result.is_empty is True

    # === 短すぎる出力テスト ===

    def test_short_output_failed_task_detected(self, handler):
        """短すぎる出力（失敗タスク）は空として検出"""
        result = handler.check("エラー", False, "test-task")

        assert result.is_empty is True
        assert "短すぎる" in result.reason

    def test_short_output_successful_task_not_detected(self, handler):
        """短いが成功フラグありは正常"""
        result = handler.check("/path/to/file.txt", True, "test-task")

        assert result.is_empty is False

    # === 正常出力テスト ===

    def test_valid_markdown_not_detected(self, handler):
        """Markdown構造は正常出力"""
        output = "## タイトル\n\n### 概要\n\n- 項目1\n- 項目2\n" * 5
        result = handler.check(output, True, "test-task")

        assert result.is_empty is False
        assert "正常" in result.reason

    def test_valid_code_block_not_detected(self, handler):
        """コードブロックは正常出力"""
        output = "```python\ndef hello():\n    print('hello')\n```" * 3
        result = handler.check(output, True, "test-task")

        assert result.is_empty is False

    def test_valid_bullet_list_not_detected(self, handler):
        """箇条書きは正常出力"""
        output = "- 項目1\n- 項目2\n- 項目3\n" * 10
        result = handler.check(output, True, "test-task")

        assert result.is_empty is False

    def test_valid_numbered_list_not_detected(self, handler):
        """番号付きリストは正常出力"""
        output = "1. 項目1\n2. 項目2\n3. 項目3\n" * 10
        result = handler.check(output, True, "test-task")

        assert result.is_empty is False

    # === 失敗タスクの意味のあるコンテンツ ===

    def test_failed_task_with_meaningful_content(self, handler):
        """失敗タスクでも意味のあるコンテンツは正常"""
        output = "## エラーレポート\n\n- エラー1: 説明\n- エラー2: 説明\n" * 5
        result = handler.check(output, False, "test-task")

        assert result.is_empty is False

    def test_failed_task_without_meaningful_content(self, handler):
        """失敗タスクで意味のないコンテンツは空"""
        output = "何か問題が発生しました。"
        result = handler.check(output, False, "test-task")

        assert result.is_empty is True


class TestEmptyOutputHandlerHasMeaningfulContent:
    """EmptyOutputHandler._has_meaningful_content()のテスト"""

    @pytest.fixture
    def handler(self, tmp_path):
        with patch('chaincrew.empty_output_handler.LOGS_DIR', tmp_path / "logs"):
            with patch('chaincrew.empty_output_handler.FIX_HISTORY_FILE', tmp_path / "data" / "fix_history.json"):
                return EmptyOutputHandler()

    def test_markdown_heading_is_meaningful(self, handler):
        """Markdown見出しは意味のあるコンテンツ"""
        assert handler._has_meaningful_content("## 見出し") is True

    def test_python_function_is_meaningful(self, handler):
        """Python関数定義は意味のあるコンテンツ"""
        assert handler._has_meaningful_content("def my_function():") is True

    def test_python_class_is_meaningful(self, handler):
        """Pythonクラス定義は意味のあるコンテンツ"""
        assert handler._has_meaningful_content("class MyClass:") is True

    def test_code_block_is_meaningful(self, handler):
        """コードブロックは意味のあるコンテンツ"""
        assert handler._has_meaningful_content("```python\ncode\n```") is True

    def test_bullet_list_is_meaningful(self, handler):
        """箇条書きは意味のあるコンテンツ"""
        assert handler._has_meaningful_content("- 項目1") is True

    def test_numbered_list_is_meaningful(self, handler):
        """番号付きリストは意味のあるコンテンツ"""
        assert handler._has_meaningful_content("1. 項目1") is True

    def test_japanese_bracket_heading_is_meaningful(self, handler):
        """日本語括弧見出しは意味のあるコンテンツ"""
        assert handler._has_meaningful_content("【セクション】") is True

    def test_separator_is_meaningful(self, handler):
        """区切り線は意味のあるコンテンツ"""
        assert handler._has_meaningful_content("===") is True

    def test_file_info_is_meaningful(self, handler):
        """ファイル情報は意味のあるコンテンツ"""
        assert handler._has_meaningful_content("ファイル: test.py") is True

    def test_path_is_meaningful(self, handler):
        """パスは意味のあるコンテンツ"""
        assert handler._has_meaningful_content("/path/to/file") is True

    def test_plain_text_is_not_meaningful(self, handler):
        """単なるテキストは意味のあるコンテンツではない"""
        assert handler._has_meaningful_content("何かのメッセージです。") is False


class TestEmptyOutputHandlerHandleEmpty:
    """EmptyOutputHandler.handle_empty()のテスト"""

    @pytest.fixture
    def handler(self, tmp_path):
        with patch('chaincrew.empty_output_handler.LOGS_DIR', tmp_path / "logs"):
            with patch('chaincrew.empty_output_handler.FIX_HISTORY_FILE', tmp_path / "data" / "fix_history.json"):
                h = EmptyOutputHandler()
                return h, tmp_path

    def test_handle_empty_logs_detection(self, handler):
        """空検知ログが記録される"""
        h, tmp_path = handler
        logs_dir = tmp_path / "logs"

        with patch.object(h, '_call_chaincrew_fix', return_value=(False, "テスト")):
            with patch.object(h, '_is_fix_limit_reached', return_value=False):
                with patch.object(h, '_log_empty_detection') as mock_log:
                    h.handle_empty(
                        task="テストタスク",
                        task_id="test-123",
                        flow_name="content",
                        error_info="エラー情報"
                    )
                    mock_log.assert_called_once()

    def test_handle_empty_returns_fix_result(self, handler):
        """修正結果を返す"""
        h, _ = handler
        with patch.object(h, '_call_chaincrew_fix', return_value=(True, "修正成功")):
            with patch.object(h, '_is_fix_limit_reached', return_value=False):
                with patch.object(h, '_record_fix_attempt'):
                    success, message = h.handle_empty(
                        task="タスク",
                        task_id="test-123",
                        flow_name="content"
                    )

                    assert success is True
                    assert "修正成功" in message

    def test_handle_empty_respects_fix_limit(self, handler):
        """修正上限を尊重する"""
        h, _ = handler
        with patch.object(h, '_is_fix_limit_reached', return_value=True):
            success, message = h.handle_empty(
                task="タスク",
                task_id="test-123",
                flow_name="content"
            )

            assert success is False
            assert "修正上限" in message


class TestEmptyOutputHandlerFixLimit:
    """EmptyOutputHandler修正上限テスト"""

    @pytest.fixture
    def handler(self, tmp_path):
        with patch('chaincrew.empty_output_handler.LOGS_DIR', tmp_path / "logs"):
            with patch('chaincrew.empty_output_handler.FIX_HISTORY_FILE', tmp_path / "fix_history.json"):
                return EmptyOutputHandler()

    def test_no_history_returns_false(self, handler, tmp_path):
        """履歴なしでFalse"""
        fix_history = tmp_path / "fix_history.json"
        # ファイルが存在しない状態をシミュレート
        with patch('chaincrew.empty_output_handler.FIX_HISTORY_FILE', fix_history):
            assert handler._is_fix_limit_reached("content") is False

    def test_under_limit_returns_false(self, handler, tmp_path):
        """上限未満でFalse"""
        fix_history = tmp_path / "fix_history.json"

        # 2件の履歴を作成
        history = {
            "fixes": [
                {
                    "timestamp": datetime.now().isoformat(),
                    "flow_name": "content",
                    "success": True,
                    "message": "修正1"
                },
                {
                    "timestamp": datetime.now().isoformat(),
                    "flow_name": "content",
                    "success": True,
                    "message": "修正2"
                }
            ]
        }
        fix_history.write_text(json.dumps(history))

        with patch('chaincrew.empty_output_handler.FIX_HISTORY_FILE', fix_history):
            assert handler._is_fix_limit_reached("content") is False

    def test_at_limit_returns_true(self, handler, tmp_path):
        """上限到達でTrue"""
        fix_history = tmp_path / "fix_history.json"

        # 3件の履歴を作成
        history = {
            "fixes": [
                {
                    "timestamp": datetime.now().isoformat(),
                    "flow_name": "content",
                    "success": True,
                    "message": f"修正{i}"
                }
                for i in range(3)
            ]
        }
        fix_history.write_text(json.dumps(history))

        with patch('chaincrew.empty_output_handler.FIX_HISTORY_FILE', fix_history):
            assert handler._is_fix_limit_reached("content") is True

    def test_old_history_not_counted(self, handler, tmp_path):
        """24時間以上前の履歴はカウントしない"""
        fix_history = tmp_path / "fix_history.json"

        # 25時間前の履歴を作成
        old_time = datetime.now() - timedelta(hours=25)
        history = {
            "fixes": [
                {
                    "timestamp": old_time.isoformat(),
                    "flow_name": "content",
                    "success": True,
                    "message": f"修正{i}"
                }
                for i in range(5)
            ]
        }
        fix_history.write_text(json.dumps(history))

        with patch('chaincrew.empty_output_handler.FIX_HISTORY_FILE', fix_history):
            assert handler._is_fix_limit_reached("content") is False

    def test_different_flow_not_counted(self, handler, tmp_path):
        """別フローの履歴はカウントしない"""
        fix_history = tmp_path / "fix_history.json"

        # 別フローの履歴を作成
        history = {
            "fixes": [
                {
                    "timestamp": datetime.now().isoformat(),
                    "flow_name": "infra",  # contentではない
                    "success": True,
                    "message": f"修正{i}"
                }
                for i in range(5)
            ]
        }
        fix_history.write_text(json.dumps(history))

        with patch('chaincrew.empty_output_handler.FIX_HISTORY_FILE', fix_history):
            assert handler._is_fix_limit_reached("content") is False


class TestEmptyOutputResult:
    """EmptyOutputResultモデルのテスト"""

    def test_empty_output_result_creation(self):
        """EmptyOutputResult作成"""
        result = EmptyOutputResult(
            is_empty=True,
            reason="テスト理由"
        )

        assert result.is_empty is True
        assert result.reason == "テスト理由"
        assert result.auto_fix_attempted is False
        assert result.auto_fix_success is False
        assert result.fix_message == ""

    def test_empty_output_result_with_fix(self):
        """修正情報付きEmptyOutputResult"""
        result = EmptyOutputResult(
            is_empty=True,
            reason="空検出",
            auto_fix_attempted=True,
            auto_fix_success=True,
            fix_message="修正完了"
        )

        assert result.auto_fix_attempted is True
        assert result.auto_fix_success is True
        assert result.fix_message == "修正完了"
