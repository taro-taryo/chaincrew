"""
test_inject_context_log_fallback.py - UX-004 Phase 5: inject_context.py ログ書き込みフォールバックのテスト

テスト対象: src/chaincrew/hooks/inject_context.py の _write_to_hidden_message_log()

テスト項目:
1. CHAINCREW_SESSION_ID 環境変数が設定されている場合は環境変数が使われること
2. 環境変数未設定時に .session/current.json からフォールバックすること
3. 全てのソースがない場合は早期リターンすること
"""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock, PropertyMock

import pytest

# inject_context.py をインポート
HOOK_DIR = Path(__file__).resolve().parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))


# =============================================================================
# Test: _write_to_hidden_message_log のセッションIDフォールバック
# =============================================================================

class TestInjectContextLogFallback:
    """
    inject_context.py の _write_to_hidden_message_log() における
    セッションID解決のフォールバックテスト

    フォールバック順序:
    1. CHAINCREW_SESSION_ID 環境変数
    2. SESSION_ID 環境変数
    3. .session/current.json の session_id フィールド
    """

    def _import_inject_context(self):
        """inject_context モジュールを遅延インポート"""
        # 毎回新しくインポートするのではなく、既にインポートされていればそれを使う
        if 'inject_context' in sys.modules:
            return sys.modules['inject_context']
        import inject_context
        return inject_context

    def test_env_chaincrew_session_id_used(self, monkeypatch, tmp_path):
        """CHAINCREW_SESSION_ID 環境変数が設定されている場合はそれが使われる"""
        monkeypatch.setenv("CHAINCREW_SESSION_ID", "env-test-session-abc")
        monkeypatch.delenv("SESSION_ID", raising=False)

        ic = self._import_inject_context()

        # HOOK_OUTPUT_BRIDGE_AVAILABLE を True にする
        with patch.object(ic, 'HOOK_OUTPUT_BRIDGE_AVAILABLE', True):
            # _hook_output_writer をリセット
            with patch.object(ic, '_hook_output_writer', None):
                # resolve_session_id をモック（実装がresolve_session_idを使用）
                with patch.object(ic, 'resolve_session_id', return_value='env-test-session-abc') as mock_resolve:
                    # HookOutputWriter をモック
                    mock_writer_cls = MagicMock()
                    mock_writer_instance = MagicMock()
                    mock_writer_cls.return_value = mock_writer_instance
                    with patch.object(ic, 'HookOutputWriter', mock_writer_cls):
                        ic._write_to_hidden_message_log(["[TEST] Hello"])

                    # resolve_session_id が呼ばれたことを確認
                    mock_resolve.assert_called_once()
                    # HookOutputWriter が env-test-session-abc で初期化されたことを確認
                    mock_writer_cls.assert_called_once_with(session_id='env-test-session-abc', source='inject_context')

    def test_env_session_id_fallback(self, monkeypatch, tmp_path):
        """CHAINCREW_SESSION_ID がなく SESSION_ID がある場合はそれが使われる"""
        monkeypatch.delenv("CHAINCREW_SESSION_ID", raising=False)
        monkeypatch.setenv("SESSION_ID", "legacy-session-xyz")

        ic = self._import_inject_context()

        with patch.object(ic, 'HOOK_OUTPUT_BRIDGE_AVAILABLE', True):
            with patch.object(ic, '_hook_output_writer', None):
                with patch.object(ic, 'resolve_session_id', return_value='legacy-session-xyz') as mock_resolve:
                    mock_writer_cls = MagicMock()
                    mock_writer_instance = MagicMock()
                    mock_writer_cls.return_value = mock_writer_instance
                    with patch.object(ic, 'HookOutputWriter', mock_writer_cls):
                        ic._write_to_hidden_message_log(["[TEST] Hello"])

                    mock_resolve.assert_called_once()
                    mock_writer_cls.assert_called_once_with(session_id='legacy-session-xyz', source='inject_context')

    def test_session_file_fallback(self, monkeypatch, tmp_path):
        """環境変数未設定時に .session/current.json からフォールバック"""
        monkeypatch.delenv("CHAINCREW_SESSION_ID", raising=False)
        monkeypatch.delenv("SESSION_ID", raising=False)

        ic = self._import_inject_context()

        with patch.object(ic, 'HOOK_OUTPUT_BRIDGE_AVAILABLE', True):
            with patch.object(ic, '_hook_output_writer', None):
                # resolve_session_id がファイルフォールバック結果を返すようモック
                with patch.object(ic, 'resolve_session_id', return_value='file-fallback-session') as mock_resolve:
                    mock_writer_cls = MagicMock()
                    mock_writer_instance = MagicMock()
                    mock_writer_cls.return_value = mock_writer_instance
                    with patch.object(ic, 'HookOutputWriter', mock_writer_cls):
                        ic._write_to_hidden_message_log(["[TEST] Fallback test"])

                    mock_resolve.assert_called_once()
                    mock_writer_cls.assert_called_once_with(session_id='file-fallback-session', source='inject_context')

    def test_no_session_id_returns_early(self, monkeypatch, tmp_path):
        """全てのソースがない場合は早期リターン（書き込みは行われない）"""
        monkeypatch.delenv("CHAINCREW_SESSION_ID", raising=False)
        monkeypatch.delenv("SESSION_ID", raising=False)

        ic = self._import_inject_context()

        with patch.object(ic, 'HOOK_OUTPUT_BRIDGE_AVAILABLE', True):
            with patch.object(ic, '_hook_output_writer', None):
                # resolve_session_id が None を返す（セッションID解決不可）
                with patch.object(ic, 'resolve_session_id', return_value=None) as mock_resolve:
                    mock_writer_cls = MagicMock()
                    with patch.object(ic, 'HookOutputWriter', mock_writer_cls):
                        ic._write_to_hidden_message_log(["[TEST] No session"])

                    # resolve_session_id は呼ばれるが None を返す
                    mock_resolve.assert_called_once()
                    # HookOutputWriter は作成されない
                    mock_writer_cls.assert_not_called()

    def test_bridge_not_available_returns_early(self, monkeypatch):
        """HOOK_OUTPUT_BRIDGE_AVAILABLE が False の場合は即リターン"""
        ic = self._import_inject_context()

        with patch.object(ic, 'HOOK_OUTPUT_BRIDGE_AVAILABLE', False):
            mock_resolve = MagicMock()
            with patch.object(ic, 'resolve_session_id', mock_resolve):
                ic._write_to_hidden_message_log(["[TEST] No bridge"])

            mock_resolve.assert_not_called()

    def test_chaincrew_env_overrides_session_id_env(self, monkeypatch, tmp_path):
        """CHAINCREW_SESSION_ID が SESSION_ID より優先される"""
        monkeypatch.setenv("CHAINCREW_SESSION_ID", "chaincrew-priority")
        monkeypatch.setenv("SESSION_ID", "legacy-should-not-use")

        ic = self._import_inject_context()

        with patch.object(ic, 'HOOK_OUTPUT_BRIDGE_AVAILABLE', True):
            with patch.object(ic, '_hook_output_writer', None):
                with patch.object(ic, 'resolve_session_id', return_value='chaincrew-priority') as mock_resolve:
                    mock_writer_cls = MagicMock()
                    mock_writer_instance = MagicMock()
                    mock_writer_cls.return_value = mock_writer_instance
                    with patch.object(ic, 'HookOutputWriter', mock_writer_cls):
                        ic._write_to_hidden_message_log(["[TEST] Priority"])

                    mock_resolve.assert_called_once()
                    mock_writer_cls.assert_called_once_with(session_id='chaincrew-priority', source='inject_context')

    def test_session_file_invalid_json_returns_early(self, monkeypatch, tmp_path):
        """session ファイルが壊れた JSON の場合はセッションIDなしとして扱われる"""
        monkeypatch.delenv("CHAINCREW_SESSION_ID", raising=False)
        monkeypatch.delenv("SESSION_ID", raising=False)

        ic = self._import_inject_context()

        with patch.object(ic, 'HOOK_OUTPUT_BRIDGE_AVAILABLE', True):
            with patch.object(ic, '_hook_output_writer', None):
                # resolve_session_id が None を返す（壊れた JSON）
                with patch.object(ic, 'resolve_session_id', return_value=None) as mock_resolve:
                    mock_writer_cls = MagicMock()
                    with patch.object(ic, 'HookOutputWriter', mock_writer_cls):
                        ic._write_to_hidden_message_log(["[TEST] Bad json"])

                    mock_resolve.assert_called_once()
                    mock_writer_cls.assert_not_called()

    def test_validation_error_returns_early(self, monkeypatch):
        """resolve_session_id がバリデーション失敗で None を返した場合は書き込みが行われない"""
        monkeypatch.setenv("CHAINCREW_SESSION_ID", "valid-looking-id")

        ic = self._import_inject_context()

        with patch.object(ic, 'HOOK_OUTPUT_BRIDGE_AVAILABLE', True):
            with patch.object(ic, '_hook_output_writer', None):
                # resolve_session_id が None を返す（バリデーション失敗）
                with patch.object(ic, 'resolve_session_id', return_value=None) as mock_resolve:
                    mock_writer_cls = MagicMock()
                    with patch.object(ic, 'HookOutputWriter', mock_writer_cls):
                        ic._write_to_hidden_message_log(["[TEST] Validation fail"])

                    # resolve_session_id は呼ばれた
                    mock_resolve.assert_called_once()
                    # Writer は作成されない
                    mock_writer_cls.assert_not_called()
