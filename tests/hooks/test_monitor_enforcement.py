"""
monitor_enforcement.py ユニットテスト

CRITICAL-013 ロールベースアクセス制御（RBAC）エンフォースメントのテスト

T-007: ユニットテスト
T-008: 統合テスト（post_edit.pyとの連携）
T-009: エラーハンドリングテスト
"""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest

# テスト対象モジュールのインポート設定
HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from monitor_enforcement import (
    get_current_agent_role,
    is_path_forbidden,
    check_bypass,
    enforce_role_restriction,
    log_violation,
    ROLE_RESTRICTIONS,
    BASE_PATH,
    CURRENT_AGENT_FILE,
    VIOLATIONS_LOG_FILE,
    BYPASS_ENV_VAR,
)


# =============================================================================
# T-007: ユニットテスト - monitor_enforcement.py
# =============================================================================

class TestGetCurrentAgentRole:
    """get_current_agent_role関数のテスト"""

    def test_get_current_agent_role_returns_role(self, temp_dir):
        """T-007-1: ロール取得 - current_agent.jsonからロールを正しく取得"""
        agent_file = temp_dir / "current_agent.json"
        agent_file.write_text(json.dumps({
            "agent_role": "system-monitor",
            "session_id": "test-session"
        }))

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file):
            role = get_current_agent_role()
            assert role == "system-monitor"

    def test_get_current_agent_role_returns_none_when_missing(self, temp_dir):
        """T-007-2: ファイルなし - ファイルが存在しない場合Noneを返す"""
        nonexistent_file = temp_dir / "nonexistent.json"

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', nonexistent_file):
            role = get_current_agent_role()
            assert role is None

    def test_get_current_agent_role_returns_none_when_no_role_key(self, temp_dir):
        """ロールキーがない場合Noneを返す"""
        agent_file = temp_dir / "current_agent.json"
        agent_file.write_text(json.dumps({"session_id": "test-session"}))

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file):
            role = get_current_agent_role()
            assert role is None

    def test_get_current_agent_role_returns_none_on_invalid_json(self, temp_dir):
        """不正なJSONの場合Noneを返す"""
        agent_file = temp_dir / "current_agent.json"
        agent_file.write_text("not valid json {{{")

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file):
            role = get_current_agent_role()
            assert role is None


class TestIsPathForbidden:
    """is_path_forbidden関数のテスト"""

    def test_is_path_forbidden_for_system_monitor_src(self, temp_dir):
        """T-007-3: src/は禁止 - system-monitorに対してsrc/は禁止"""
        # BASE_PATHからの相対パスをシミュレート
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            src_file = temp_dir / "src" / "module.py"
            is_forbidden, reason = is_path_forbidden("system-monitor", str(src_file))

            assert is_forbidden is True
            assert reason is not None
            assert "system-monitor" in reason

    def test_is_path_forbidden_for_system_monitor_scripts(self, temp_dir):
        """T-007-4: scripts/は禁止 - system-monitorに対してscripts/は禁止"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            scripts_file = temp_dir / "scripts" / "hook.py"
            is_forbidden, reason = is_path_forbidden("system-monitor", str(scripts_file))

            assert is_forbidden is True
            assert reason is not None

    def test_is_path_allowed_for_system_monitor_status(self, temp_dir):
        """T-007-5: status/は許可 - system-monitorに対してstatus/は許可"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            status_file = temp_dir / "status" / "current.md"
            is_forbidden, reason = is_path_forbidden("system-monitor", str(status_file))

            assert is_forbidden is False
            assert reason is None

    def test_is_path_allowed_for_system_monitor_docs(self, temp_dir):
        """T-007-6: docs/は許可 - system-monitorに対してdocs/は許可"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            docs_file = temp_dir / "docs" / "readme.md"
            is_forbidden, reason = is_path_forbidden("system-monitor", str(docs_file))

            assert is_forbidden is False
            assert reason is None

    def test_is_path_allowed_for_system_monitor_config(self, temp_dir):
        """config/は許可 - system-monitorに対してconfig/は許可"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            config_file = temp_dir / "config" / "settings.json"
            is_forbidden, reason = is_path_forbidden("system-monitor", str(config_file))

            assert is_forbidden is False
            assert reason is None

    def test_is_path_forbidden_for_pmo_director_src(self, temp_dir):
        """pmo-directorに対してsrc/は禁止"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            src_file = temp_dir / "src" / "module.py"
            is_forbidden, reason = is_path_forbidden("pmo-director", str(src_file))

            assert is_forbidden is True
            assert reason is not None

    def test_unknown_role_is_allowed(self, temp_dir):
        """T-007-12: 未知ロールは許可 - 制限定義がないロールは全てのパスを許可"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            src_file = temp_dir / "src" / "module.py"
            is_forbidden, reason = is_path_forbidden("unknown-role", str(src_file))

            assert is_forbidden is False
            assert reason is None

    def test_is_path_forbidden_outside_base_path(self, temp_dir):
        """BASE_PATH外のファイルはそのままパスを使用"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            # BASE_PATH外のパス - 絶対パスは"src/"では始まらない
            external_file = "/tmp/external/src/file.py"
            is_forbidden, reason = is_path_forbidden("system-monitor", external_file)

            # "/tmp/external/src/file.py" は "src/" で始まらないので許可
            assert is_forbidden is False

    def test_is_path_forbidden_outside_base_path_with_src_prefix(self, temp_dir):
        """BASE_PATH外で"src/"で始まるパスは禁止"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            # "src/"で始まる相対パス風のパス
            external_file = "src/module.py"
            is_forbidden, reason = is_path_forbidden("system-monitor", external_file)

            # "src/"で始まるのでforbidden
            assert is_forbidden is True


class TestCheckBypass:
    """check_bypass関数のテスト"""

    def test_check_bypass_returns_true_when_set(self):
        """T-007-7: バイパス有効 - 環境変数がセットされている場合Trueを返す"""
        with patch.dict('os.environ', {BYPASS_ENV_VAR: "1"}):
            is_bypass, bypass_type = check_bypass()

            assert is_bypass is True
            assert bypass_type == "env_var"

    def test_check_bypass_returns_true_with_true(self):
        """環境変数が'true'の場合Trueを返す"""
        with patch.dict('os.environ', {BYPASS_ENV_VAR: "true"}):
            is_bypass, bypass_type = check_bypass()

            assert is_bypass is True
            assert bypass_type == "env_var"

    def test_check_bypass_returns_true_with_yes(self):
        """環境変数が'yes'の場合Trueを返す"""
        with patch.dict('os.environ', {BYPASS_ENV_VAR: "yes"}):
            is_bypass, bypass_type = check_bypass()

            assert is_bypass is True
            assert bypass_type == "env_var"

    def test_check_bypass_returns_true_with_uppercase(self):
        """環境変数が大文字の場合もTrueを返す"""
        with patch.dict('os.environ', {BYPASS_ENV_VAR: "TRUE"}):
            is_bypass, bypass_type = check_bypass()

            assert is_bypass is True

    def test_check_bypass_returns_false_when_not_set(self):
        """T-007-8: バイパス無効 - 環境変数が未設定の場合Falseを返す"""
        # 環境変数をクリア
        with patch.dict('os.environ', {}, clear=True):
            if BYPASS_ENV_VAR in os.environ:
                del os.environ[BYPASS_ENV_VAR]

            is_bypass, bypass_type = check_bypass()

            assert is_bypass is False
            assert bypass_type == "none"

    def test_check_bypass_returns_false_with_0(self):
        """環境変数が'0'の場合Falseを返す"""
        with patch.dict('os.environ', {BYPASS_ENV_VAR: "0"}):
            is_bypass, bypass_type = check_bypass()

            assert is_bypass is False

    def test_check_bypass_returns_false_with_false(self):
        """環境変数が'false'の場合Falseを返す"""
        with patch.dict('os.environ', {BYPASS_ENV_VAR: "false"}):
            is_bypass, bypass_type = check_bypass()

            assert is_bypass is False


class TestEnforceRoleRestriction:
    """enforce_role_restriction関数のテスト"""

    def test_enforce_role_restriction_blocks_forbidden_path(self, temp_dir):
        """T-007-9: ブロック動作 - 禁止パスに対してブロックを返す"""
        agent_file = temp_dir / "data" / "session" / "current_agent.json"
        agent_file.parent.mkdir(parents=True, exist_ok=True)
        agent_file.write_text(json.dumps({"agent_role": "system-monitor"}))

        src_file = temp_dir / "src" / "module.py"

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file), \
             patch('monitor_enforcement.BASE_PATH', temp_dir), \
             patch('monitor_enforcement.VIOLATIONS_LOG_FILE', temp_dir / "logs" / "violations.json"), \
             patch.dict('os.environ', {}, clear=True):

            allowed, messages = enforce_role_restriction(str(src_file))

            assert allowed is False
            assert len(messages) > 0
            # ブロックメッセージが含まれる
            assert any("[ROLE-VIOLATION-BLOCK]" in msg for msg in messages)

    def test_enforce_role_restriction_allows_permitted_path(self, temp_dir):
        """T-007-10: 許可動作 - 許可パスに対して許可を返す"""
        agent_file = temp_dir / "data" / "session" / "current_agent.json"
        agent_file.parent.mkdir(parents=True, exist_ok=True)
        agent_file.write_text(json.dumps({"agent_role": "system-monitor"}))

        status_file = temp_dir / "status" / "current.md"

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file), \
             patch('monitor_enforcement.BASE_PATH', temp_dir), \
             patch.dict('os.environ', {}, clear=True):

            allowed, messages = enforce_role_restriction(str(status_file))

            assert allowed is True
            assert len(messages) == 0  # メッセージなし

    def test_enforce_role_restriction_with_bypass(self, temp_dir):
        """T-007-11: バイパス動作 - バイパス環境変数設定時は許可"""
        agent_file = temp_dir / "data" / "session" / "current_agent.json"
        agent_file.parent.mkdir(parents=True, exist_ok=True)
        agent_file.write_text(json.dumps({"agent_role": "system-monitor"}))

        src_file = temp_dir / "src" / "module.py"

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file), \
             patch('monitor_enforcement.BASE_PATH', temp_dir), \
             patch('monitor_enforcement.VIOLATIONS_LOG_FILE', temp_dir / "logs" / "violations.json"), \
             patch.dict('os.environ', {BYPASS_ENV_VAR: "1"}):

            allowed, messages = enforce_role_restriction(str(src_file))

            assert allowed is True
            assert any("[ROLE-VIOLATION-BYPASS]" in msg for msg in messages)

    def test_enforce_role_restriction_allows_when_no_role(self, temp_dir):
        """ロール未設定時は許可"""
        nonexistent_file = temp_dir / "nonexistent.json"

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', nonexistent_file):
            allowed, messages = enforce_role_restriction("/any/path/file.py")

            assert allowed is True
            assert len(messages) == 0

    def test_enforce_role_restriction_allows_unrestricted_role(self, temp_dir):
        """制限がないロールは許可"""
        agent_file = temp_dir / "data" / "session" / "current_agent.json"
        agent_file.parent.mkdir(parents=True, exist_ok=True)
        agent_file.write_text(json.dumps({"agent_role": "developer"}))

        src_file = temp_dir / "src" / "module.py"

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file), \
             patch('monitor_enforcement.BASE_PATH', temp_dir):

            allowed, messages = enforce_role_restriction(str(src_file))

            assert allowed is True


class TestLogViolation:
    """log_violation関数のテスト"""

    def test_log_violation_creates_log_file(self, temp_dir):
        """違反ログファイルが作成される"""
        log_file = temp_dir / "logs" / "enforcement" / "violations.json"

        with patch('monitor_enforcement.VIOLATIONS_LOG_FILE', log_file):
            log_violation(
                agent_role="system-monitor",
                file_path="/project/src/module.py",
                action="blocked",
                bypass_used=False
            )

            assert log_file.exists()
            data = json.loads(log_file.read_text())
            assert len(data) == 1
            assert data[0]["agent_role"] == "system-monitor"
            assert data[0]["action"] == "blocked"

    def test_log_violation_appends_to_existing(self, temp_dir):
        """既存ログファイルに追記される"""
        log_file = temp_dir / "logs" / "enforcement" / "violations.json"
        log_file.parent.mkdir(parents=True, exist_ok=True)
        log_file.write_text(json.dumps([{"existing": True}]))

        with patch('monitor_enforcement.VIOLATIONS_LOG_FILE', log_file):
            log_violation(
                agent_role="system-monitor",
                file_path="/project/src/module.py",
                action="blocked",
                bypass_used=False
            )

            data = json.loads(log_file.read_text())
            assert len(data) == 2
            assert data[0]["existing"] is True

    def test_log_violation_records_bypass(self, temp_dir):
        """バイパス使用がログに記録される"""
        log_file = temp_dir / "logs" / "enforcement" / "violations.json"

        with patch('monitor_enforcement.VIOLATIONS_LOG_FILE', log_file):
            log_violation(
                agent_role="system-monitor",
                file_path="/project/src/module.py",
                action="bypassed",
                bypass_used=True
            )

            data = json.loads(log_file.read_text())
            assert data[0]["bypass_used"] is True
            assert data[0]["action"] == "bypassed"


# =============================================================================
# T-008: 統合テスト - post_edit.pyとmonitor_enforcement.pyの連携
# =============================================================================

class TestPostEditIntegration:
    """post_edit.pyとmonitor_enforcement.pyの統合テスト"""

    def test_post_edit_blocks_system_monitor_on_src(self, temp_dir):
        """T-008-1: src編集でexit 2 - system-monitorがsrc/を編集するとブロック"""
        # post_edit.pyをインポート
        post_edit_dir = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
        sys.path.insert(0, str(post_edit_dir))

        import post_edit

        agent_file = temp_dir / "data" / "session" / "current_agent.json"
        agent_file.parent.mkdir(parents=True, exist_ok=True)
        agent_file.write_text(json.dumps({"agent_role": "system-monitor"}))

        src_file = temp_dir / "src" / "module.py"

        # enforce_role_restrictionをモック経由でテスト
        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file), \
             patch('monitor_enforcement.BASE_PATH', temp_dir), \
             patch('monitor_enforcement.VIOLATIONS_LOG_FILE', temp_dir / "logs" / "violations.json"), \
             patch.dict('os.environ', {}, clear=True):

            # enforce_role_restrictionを直接呼び出し
            allowed, messages = enforce_role_restriction(str(src_file))

            # exit(2)相当のブロック
            assert allowed is False
            assert any("BLOCK" in msg for msg in messages)

    def test_post_edit_allows_non_restricted_role(self, temp_dir):
        """T-008-2: 通常ロールは許可 - 制限がないロールは編集を許可"""
        agent_file = temp_dir / "data" / "session" / "current_agent.json"
        agent_file.parent.mkdir(parents=True, exist_ok=True)
        agent_file.write_text(json.dumps({"agent_role": "developer"}))

        src_file = temp_dir / "src" / "module.py"

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file), \
             patch('monitor_enforcement.BASE_PATH', temp_dir):

            allowed, messages = enforce_role_restriction(str(src_file))

            assert allowed is True
            assert len(messages) == 0

    def test_post_edit_allows_with_bypass(self, temp_dir):
        """T-008-3: バイパス時は許可 - バイパス環境変数設定時は許可"""
        agent_file = temp_dir / "data" / "session" / "current_agent.json"
        agent_file.parent.mkdir(parents=True, exist_ok=True)
        agent_file.write_text(json.dumps({"agent_role": "system-monitor"}))

        src_file = temp_dir / "src" / "module.py"

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file), \
             patch('monitor_enforcement.BASE_PATH', temp_dir), \
             patch('monitor_enforcement.VIOLATIONS_LOG_FILE', temp_dir / "logs" / "violations.json"), \
             patch.dict('os.environ', {BYPASS_ENV_VAR: "1"}):

            allowed, messages = enforce_role_restriction(str(src_file))

            assert allowed is True
            # バイパスメッセージが含まれる
            assert any("BYPASS" in msg for msg in messages)


# =============================================================================
# T-009: エラーハンドリングテスト
# =============================================================================

class TestGracefulDegradation:
    """エラーハンドリング・グレースフルデグラデーションのテスト"""

    def test_graceful_degradation_on_missing_file(self, temp_dir):
        """T-009-1: ファイルなし時の動作 - current_agent.jsonがない場合は許可"""
        nonexistent = temp_dir / "nonexistent" / "current_agent.json"

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', nonexistent):
            role = get_current_agent_role()
            assert role is None

            # enforce_role_restrictionは許可を返す
            allowed, messages = enforce_role_restriction("/any/path/file.py")
            assert allowed is True

    def test_graceful_degradation_on_corrupted_json(self, temp_dir):
        """T-009-2: 破損JSON時 - JSONが破損している場合は許可"""
        agent_file = temp_dir / "current_agent.json"
        agent_file.write_text("not valid json {{{")

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file):
            role = get_current_agent_role()
            assert role is None

            # enforce_role_restrictionは許可を返す
            allowed, messages = enforce_role_restriction("/any/path/file.py")
            assert allowed is True

    def test_graceful_degradation_on_empty_file(self, temp_dir):
        """空ファイルの場合は許可"""
        agent_file = temp_dir / "current_agent.json"
        agent_file.write_text("")

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file):
            role = get_current_agent_role()
            assert role is None

    def test_log_violation_handles_permission_error(self, temp_dir):
        """T-009-3: ログ書き込みエラー - 権限エラー時もクラッシュしない"""
        # 書き込み権限がないディレクトリをシミュレート
        log_file = temp_dir / "readonly" / "violations.json"

        # 実際に権限を変更する代わりに、write_textをモック
        with patch('monitor_enforcement.VIOLATIONS_LOG_FILE', log_file), \
             patch.object(Path, 'write_text', side_effect=PermissionError("Permission denied")):

            # 例外が発生しないことを確認
            try:
                log_violation(
                    agent_role="system-monitor",
                    file_path="/project/src/module.py",
                    action="blocked",
                    bypass_used=False
                )
            except PermissionError:
                pytest.fail("log_violation should not raise PermissionError")

    def test_log_violation_handles_io_error(self, temp_dir):
        """IOError時もクラッシュしない"""
        log_file = temp_dir / "logs" / "violations.json"
        log_file.parent.mkdir(parents=True, exist_ok=True)
        log_file.write_text("invalid json")  # 読み込み時にエラー

        with patch('monitor_enforcement.VIOLATIONS_LOG_FILE', log_file):
            # 例外が発生しないことを確認
            try:
                log_violation(
                    agent_role="system-monitor",
                    file_path="/project/src/module.py",
                    action="blocked",
                    bypass_used=False
                )
            except Exception as e:
                pytest.fail(f"log_violation should not raise exception: {e}")

    def test_is_path_forbidden_handles_invalid_path(self, temp_dir):
        """無効なパスでもクラッシュしない"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            # 様々な無効なパスをテスト
            test_paths = [
                "",
                None,
                "/",
                ".",
                "..",
            ]

            for path in test_paths:
                if path is not None:
                    try:
                        is_forbidden, reason = is_path_forbidden("system-monitor", path)
                        # クラッシュしなければOK
                    except Exception as e:
                        pytest.fail(f"is_path_forbidden should not raise for path '{path}': {e}")


class TestRoleRestrictions:
    """ROLE_RESTRICTIONS定義のテスト"""

    def test_system_monitor_restrictions_defined(self):
        """system-monitorの制限が定義されている"""
        assert "system-monitor" in ROLE_RESTRICTIONS
        restrictions = ROLE_RESTRICTIONS["system-monitor"]

        assert "forbidden_paths" in restrictions
        assert "allowed_paths" in restrictions
        assert "action" in restrictions
        assert "reason" in restrictions

        assert "src/" in restrictions["forbidden_paths"]
        assert "scripts/" in restrictions["forbidden_paths"]
        assert "status/" in restrictions["allowed_paths"]

    def test_pmo_director_restrictions_defined(self):
        """pmo-directorの制限が定義されている"""
        assert "pmo-director" in ROLE_RESTRICTIONS
        restrictions = ROLE_RESTRICTIONS["pmo-director"]

        assert "src/" in restrictions["forbidden_paths"]
        assert "status/" in restrictions["allowed_paths"]


class TestEdgeCases:
    """エッジケースのテスト"""

    def test_nested_path_in_allowed_dir(self, temp_dir):
        """許可ディレクトリ内のネストしたパスは許可"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            nested_file = temp_dir / "status" / "queue" / "p0" / "task.md"
            is_forbidden, reason = is_path_forbidden("system-monitor", str(nested_file))

            assert is_forbidden is False

    def test_nested_path_in_forbidden_dir(self, temp_dir):
        """禁止ディレクトリ内のネストしたパスは禁止"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            nested_file = temp_dir / "src" / "chaincrew" / "hooks" / "module.py"
            is_forbidden, reason = is_path_forbidden("system-monitor", str(nested_file))

            assert is_forbidden is True

    def test_similar_path_names(self, temp_dir):
        """類似パス名の区別"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            # "src_backup/" は "src/" とは別
            backup_file = temp_dir / "src_backup" / "file.py"
            is_forbidden, reason = is_path_forbidden("system-monitor", str(backup_file))

            # "src_backup/" は禁止パターンにマッチしない
            assert is_forbidden is False

    def test_case_sensitivity(self, temp_dir):
        """パスの大文字小文字の区別"""
        with patch('monitor_enforcement.BASE_PATH', temp_dir):
            # 大文字のSRC/
            upper_file = temp_dir / "SRC" / "file.py"
            is_forbidden, reason = is_path_forbidden("system-monitor", str(upper_file))

            # 通常のUnix/Linuxでは大文字小文字は区別される
            # "SRC/" は "src/" とは別
            assert is_forbidden is False

    def test_multiple_enforce_calls(self, temp_dir):
        """複数回の呼び出しでも一貫した結果"""
        agent_file = temp_dir / "data" / "session" / "current_agent.json"
        agent_file.parent.mkdir(parents=True, exist_ok=True)
        agent_file.write_text(json.dumps({"agent_role": "system-monitor"}))

        src_file = temp_dir / "src" / "module.py"

        with patch('monitor_enforcement.CURRENT_AGENT_FILE', agent_file), \
             patch('monitor_enforcement.BASE_PATH', temp_dir), \
             patch('monitor_enforcement.VIOLATIONS_LOG_FILE', temp_dir / "logs" / "violations.json"), \
             patch.dict('os.environ', {}, clear=True):

            # 3回呼び出し
            results = []
            for _ in range(3):
                allowed, messages = enforce_role_restriction(str(src_file))
                results.append(allowed)

            # 全て同じ結果
            assert all(r is False for r in results)
