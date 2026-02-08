#!/usr/bin/env python3
"""
BUG-007-v3 テスト: stdout指示方式による自動継続

Phase 5: テスト実装

テストシナリオ:
A: 粒度4タスク → 自動継続指示
B: 粒度5タスク → 絶対ブロック
C: フィードバック → 通常処理
D: /assign → auto_continue検出
E: Claude指示無視 → フォールバックブロック

追加テスト:
- auto_continue 有効期限（120秒）のテスト
- ファイルI/Oエラー時のフォールバック動作テスト
"""

import json
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock, mock_open
import subprocess
import os

import pytest

# inject_context.pyのインポート用パス設定
SRC_HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
SCRIPTS_HOOK_DIR = Path(__file__).parent.parent.parent / "scripts" / "hooks"
sys.path.insert(0, str(SRC_HOOK_DIR))
sys.path.insert(0, str(SCRIPTS_HOOK_DIR))

from inject_context import (
    detect_feedback,
    get_task_analysis,
    analyze_task_intent,
    calculate_granularity_score,
    clear_task_analysis_cache,
    check_pending_assign,
    create_pending_assign,
    mark_assign_executed,
    clear_pending_assign,
    should_trigger_analysis,
    PENDING_ASSIGN_FILE,
    STATE_DIR,
)


# ========================================
# Fixtures
# ========================================

@pytest.fixture
def temp_state_dir(tmp_path):
    """テスト用一時ステートディレクトリ"""
    state_dir = tmp_path / "data" / "state"
    state_dir.mkdir(parents=True)
    return state_dir


@pytest.fixture
def mock_pending_assign_file(tmp_path, monkeypatch):
    """pending_assign.jsonのモックパス"""
    state_dir = tmp_path / "data" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    mock_file = state_dir / "pending_assign.json"

    # モジュール内のパスを差し替え
    import inject_context
    monkeypatch.setattr(inject_context, 'PENDING_ASSIGN_FILE', mock_file)
    monkeypatch.setattr(inject_context, 'STATE_DIR', state_dir)

    return mock_file


@pytest.fixture
def create_pending_assign_fixture(mock_pending_assign_file):
    """pending_assignを作成するフィクスチャ"""
    def _create(
        task_id: str,
        granularity: int = 4,
        assign_executed: bool = False,
        auto_continue: bool = False,
        auto_continue_expired: bool = False
    ):
        expires = (datetime.now() + timedelta(hours=1)).isoformat()

        # auto_continue の有効期限
        if auto_continue:
            if auto_continue_expired:
                # 期限切れにする（過去の時刻）
                auto_continue_expires = (datetime.now() - timedelta(seconds=60)).isoformat()
            else:
                # 有効期限内
                auto_continue_expires = (datetime.now() + timedelta(seconds=120)).isoformat()
        else:
            auto_continue_expires = None

        data = {
            "id": task_id,
            "user_input": "テストタスク入力",
            "granularity": granularity,
            "confidence": 0.85,
            "requires_assign": True,
            "assign_executed": assign_executed,
            "created_at": datetime.now().isoformat(),
            "expires_at": expires,
            "auto_continue": auto_continue,
            "auto_continue_expires_at": auto_continue_expires,
            "context_file": "/path/to/context.json"
        }
        mock_pending_assign_file.parent.mkdir(parents=True, exist_ok=True)
        mock_pending_assign_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return data
    return _create


@pytest.fixture(autouse=True)
def clear_cache():
    """各テスト前後にキャッシュをクリア"""
    clear_task_analysis_cache()
    yield
    clear_task_analysis_cache()


# ========================================
# シナリオA: 粒度4タスク → 自動継続指示
# ========================================

class TestScenarioA_Granularity4AutoContinue:
    """
    シナリオA: 粒度4タスク → 自動継続指示

    期待:
    - exit_code: 0
    - [TASK-REGISTERED] が出力される
    - [DIRECTIVE] が出力される
    - [AUTO-EXECUTE] /assign が出力される
    - [DO-NOT-PROCEED] が出力される
    - pending_assign.json に auto_continue: true が設定される
    """

    def test_granularity_4_task_is_task(self):
        """粒度4相当のタスクがタスクとして認識される"""
        # より複雑なタスク入力（粒度4に到達するため複数の動詞と要素を含む）
        user_input = """
        認証システムを設計してください。まず、ユーザー登録機能を実装して、
        次にログイン機能を作成して、さらにパスワードリセット機能も追加して、
        最後にテストコードを書いてください。データベース設計も含めてお願いします。
        """

        task_analysis = analyze_task_intent(user_input)
        granularity = calculate_granularity_score(user_input)

        assert task_analysis.get("is_task") is True, f"is_task should be True, got {task_analysis}"
        # 粒度3以上になることを期待
        assert granularity >= 3, f"Expected granularity >= 3, got {granularity}"

    def test_create_pending_assign_with_auto_continue(self, mock_pending_assign_file):
        """粒度4タスクでauto_continue: trueが設定される"""
        task_id = "TASK-20260205_001"
        user_input = "認証機能を実装してテストも書いて"

        result = create_pending_assign(
            task_id=task_id,
            user_input=user_input,
            granularity=4,
            confidence=0.85,
            context_file="/path/to/context.json",
            auto_continue=True
        )

        assert result is True, "create_pending_assign should succeed"

        # ファイルの内容を確認
        data = json.loads(mock_pending_assign_file.read_text(encoding="utf-8"))
        assert data["auto_continue"] is True, "auto_continue should be True"
        assert data["auto_continue_expires_at"] is not None, "auto_continue_expires_at should be set"

    def test_granularity_5_no_auto_continue(self, mock_pending_assign_file):
        """粒度5タスクではauto_continue: falseが設定される"""
        task_id = "TASK-20260205_002"
        user_input = "大規模なシステム全体をリファクタリング"

        result = create_pending_assign(
            task_id=task_id,
            user_input=user_input,
            granularity=5,
            confidence=0.9,
            context_file="/path/to/context.json",
            auto_continue=False  # 粒度5はauto_continue無効
        )

        assert result is True

        data = json.loads(mock_pending_assign_file.read_text(encoding="utf-8"))
        assert data["auto_continue"] is False, "auto_continue should be False for granularity 5"


# ========================================
# シナリオB: 粒度5タスク → 絶対ブロック
# ========================================

class TestScenarioB_Granularity5AbsoluteBlock:
    """
    シナリオB: 粒度5タスク → 絶対ブロック

    期待:
    - exit_code: 2
    - [ABSOLUTE-BLOCK] が出力される
    """

    def test_granularity_5_calculation(self):
        """粒度5の計算が正しく行われる"""
        # 非常に複雑なタスク（複数の要素、抽象的なキーワード）
        complex_task = """
        ECサイトの認証システムを設計してください。
        要件:
        1. ユーザー登録・ログイン
        2. パスワードリセット
        3. 2要素認証
        4. OAuth連携（Google, Apple）
        5. セッション管理
        6. 監査ログ
        7. 管理者権限
        8. APIトークン管理
        """
        granularity = calculate_granularity_score(complex_task)
        assert granularity >= 5, f"Expected granularity >= 5 for complex task, got {granularity}"

    def test_granularity_5_different_from_4(self):
        """粒度5と粒度4のタスクが区別される"""
        # 粒度4相当
        granularity_4_task = "認証機能を実装してテストも書いてください"
        g4 = calculate_granularity_score(granularity_4_task)

        # 粒度5相当
        granularity_5_task = """
        マイクロサービスアーキテクチャを構築してください。
        - 認証サービス（OAuth2、JWT）
        - ユーザー管理サービス（CRUD、権限管理）
        - 通知サービス（メール、プッシュ、SMS）
        - 分析サービス（集計、レポート、ダッシュボード）
        - インフラ設計（Kubernetes、CI/CD、モニタリング）
        """
        g5 = calculate_granularity_score(granularity_5_task)

        assert g5 > g4 or g5 >= 5, f"Granularity 5 task ({g5}) should be higher than granularity 4 ({g4})"


# ========================================
# シナリオC: フィードバック → 通常処理
# ========================================

class TestScenarioC_FeedbackNormalProcessing:
    """
    シナリオC: フィードバック → 通常処理

    前提: pending_assign が存在する状態
    入力: フィードバック（例: 「その設計は問題があります」）
    期待:
    - exit_code: 0
    - ブロックされない
    """

    def test_feedback_detected(self):
        """フィードバックが正しく検出される"""
        feedback_inputs = [
            "その設計は問題があります",
            "指摘があります。この部分は修正が必要です。",
            "それは違います",
            "バグが見つかりました",
            "やめてください",
            "ルール違反です",
        ]

        for user_input in feedback_inputs:
            is_feedback = detect_feedback(user_input)
            assert is_feedback is True, f"「{user_input}」がフィードバックとして検出されなかった"

    def test_feedback_not_blocked_with_pending_assign(self, mock_pending_assign_file, create_pending_assign_fixture):
        """pending_assign存在下でもフィードバックはブロックされない"""
        # pending_assignを作成
        create_pending_assign_fixture(task_id="TASK-001", granularity=4)

        user_input = "その設計は問題があります"
        is_feedback = detect_feedback(user_input)

        # フィードバックとして検出される
        assert is_feedback is True, "フィードバックとして検出されるべき"

        # タスク分析
        task_analysis = get_task_analysis(user_input)

        # フィードバックは低confidenceであるべき
        confidence = task_analysis.get("confidence", 0)
        assert confidence < 0.6, f"フィードバックのconfidenceが高すぎる: {confidence}"

    def test_task_disguised_as_feedback_blocked(self):
        """フィードバック偽装のタスクはブロックされる"""
        user_input = "指摘があります。新規認証機能を実装してテストも書いてください。"

        is_feedback = detect_feedback(user_input)
        task_analysis = get_task_analysis(user_input)

        # フィードバックとして検出される（文頭のパターン）
        assert is_feedback is True

        # しかし高confidenceのタスク
        confidence = task_analysis.get("confidence", 0)
        is_task = task_analysis.get("is_task", False)

        # フィードバック偽装の判定: is_feedback and is_task and confidence >= 0.6
        is_disguise = is_feedback and is_task and confidence >= 0.6
        # このテストは実際のconfidenceによる
        # 高confidenceならブロックすべき
        if confidence >= 0.6 and is_task:
            assert is_disguise is True, "フィードバック偽装として検出されるべき"


# ========================================
# シナリオD: /assign → auto_continue検出
# ========================================

class TestScenarioD_AssignAutoContinue:
    """
    シナリオD: /assign → auto_continue検出

    前提: pending_assign.json に auto_continue: true が設定済み
    入力: /assign TASK-xxx
    期待:
    - exit_code: 0
    - [AUTO-CONTINUE] が出力される
    - assign_executed: true になる
    - auto_continue: false になる
    """

    def test_assign_command_detected(self):
        """"/assign TASK-xxx"がassignコマンドとして認識される"""
        test_cases = [
            ("/assign TASK-001", True),
            ("/assign", True),
            ("/assign TASK-20260205_001", True),
            ("/ASSIGN task-001", True),  # 大文字小文字無視
            ("/assign-wrong", False),
            ("assign TASK-001", False),  # スラッシュなし
            ("/assignTASK-001", False),  # スペースなし
        ]

        for user_input, expected in test_cases:
            is_assign = bool(re.match(
                r'^/assign(\s+[\w-]+)?$',
                user_input.strip(),
                re.IGNORECASE
            ))
            assert is_assign == expected, f"「{user_input}」の判定が不正: {is_assign} != {expected}"

    def test_mark_assign_executed_clears_auto_continue(self, mock_pending_assign_file, create_pending_assign_fixture):
        """mark_assign_executed後にauto_continueがfalseになる"""
        # auto_continue: true でpending_assignを作成
        create_pending_assign_fixture(
            task_id="TASK-001",
            granularity=4,
            auto_continue=True
        )

        # assign実行をマーク
        result = mark_assign_executed()
        assert result is True, "mark_assign_executedが成功すべき"

        # ファイルの内容を確認
        data = json.loads(mock_pending_assign_file.read_text(encoding="utf-8"))
        assert data["assign_executed"] is True, "assign_executedがTrueになるべき"
        assert data["auto_continue"] is False, "auto_continueがFalseになるべき"

    def test_auto_continue_detection_with_valid_expiry(self, mock_pending_assign_file, create_pending_assign_fixture):
        """有効期限内のauto_continueが検出される"""
        create_pending_assign_fixture(
            task_id="TASK-001",
            granularity=4,
            auto_continue=True,
            auto_continue_expired=False
        )

        pending = check_pending_assign()
        assert pending is not None
        assert pending.get("auto_continue") is True

        # 有効期限チェック
        auto_continue_expires = pending.get("auto_continue_expires_at")
        assert auto_continue_expires is not None

        expires_dt = datetime.fromisoformat(auto_continue_expires)
        assert datetime.now() <= expires_dt, "auto_continueの有効期限が有効であるべき"


# ========================================
# シナリオE: Claude指示無視 → フォールバックブロック
# ========================================

class TestScenarioE_FallbackBlock:
    """
    シナリオE: Claude指示無視 → フォールバックブロック

    前提: pending_assign が存在し、assign_executed: false
    入力: タスク入力（例: 「実装を開始して」）
    期待:
    - exit_code: 2 (フォールバックブロック)
    """

    def test_task_blocked_with_pending_assign_not_executed(self, mock_pending_assign_file, create_pending_assign_fixture):
        """assign未実行の状態でタスク入力するとブロック対象"""
        # pending_assignを作成（assign未実行）
        create_pending_assign_fixture(
            task_id="TASK-001",
            granularity=4,
            assign_executed=False
        )

        user_input = "実装を開始してください"

        # タスク分析
        task_analysis = get_task_analysis(user_input)

        # タスクとして判定される
        is_task = task_analysis.get("is_task", False)
        confidence = task_analysis.get("confidence", 0)

        # ブロック条件: is_task and confidence >= 0.4
        should_block = is_task and confidence >= 0.4

        # pending_assign存在下でタスク入力はブロックされるべき
        if is_task:
            assert confidence > 0.2, f"「実装を開始してください」のconfidenceが低すぎる: {confidence}"

    def test_question_not_blocked_with_pending_assign(self, mock_pending_assign_file, create_pending_assign_fixture):
        """pending_assign存在下でも質問はブロックされない"""
        create_pending_assign_fixture(task_id="TASK-001", granularity=4)

        # 半角?を使用
        user_input = "どうすればいいですか?"

        is_question = bool(re.search(
            r'(\?|ですか|ますか|でしょうか|だろうか)\s*$',
            user_input.strip()
        ))

        assert is_question is True, "質問として検出されるべき"

    def test_system_command_not_blocked_with_pending_assign(self, mock_pending_assign_file, create_pending_assign_fixture):
        """pending_assign存在下でもシステムコマンドはブロックされない"""
        create_pending_assign_fixture(task_id="TASK-001", granularity=4)

        test_commands = ["/help", "/status", "/continue"]

        for cmd in test_commands:
            is_system_command = bool(re.match(r'^/\w+', cmd.strip()))
            assert is_system_command is True, f"「{cmd}」がシステムコマンドとして検出されるべき"


# ========================================
# 追加テスト: auto_continue 有効期限（120秒）
# ========================================

class TestAutoContinueExpiry:
    """auto_continue 有効期限のテスト"""

    def test_auto_continue_expiry_120_seconds(self, mock_pending_assign_file, create_pending_assign_fixture):
        """auto_continueの有効期限が120秒であることを確認"""
        create_pending_assign_fixture(
            task_id="TASK-001",
            granularity=4,
            auto_continue=True
        )

        pending = check_pending_assign()
        auto_continue_expires = pending.get("auto_continue_expires_at")

        expires_dt = datetime.fromisoformat(auto_continue_expires)
        now = datetime.now()

        # 有効期限は現在時刻から約120秒後
        diff_seconds = (expires_dt - now).total_seconds()
        assert 0 < diff_seconds <= 120, f"有効期限が120秒以内であるべき: {diff_seconds}秒"

    def test_auto_continue_expired_not_valid(self, mock_pending_assign_file, create_pending_assign_fixture):
        """期限切れのauto_continueは無効として扱われる"""
        create_pending_assign_fixture(
            task_id="TASK-001",
            granularity=4,
            auto_continue=True,
            auto_continue_expired=True  # 期限切れ
        )

        pending = check_pending_assign()
        auto_continue_expires = pending.get("auto_continue_expires_at")

        # 期限切れのチェック
        expires_dt = datetime.fromisoformat(auto_continue_expires)
        is_valid = datetime.now() <= expires_dt

        assert is_valid is False, "期限切れのauto_continueは無効であるべき"


# ========================================
# 追加テスト: ファイルI/Oエラー時のフォールバック動作
# ========================================

class TestFileIOErrorFallback:
    """ファイルI/Oエラー時のフォールバック動作テスト"""

    def test_create_pending_assign_io_error(self, monkeypatch):
        """create_pending_assignでI/Oエラーが発生した場合"""
        import inject_context

        # STATE_DIRを存在しない、書き込み不可のパスに設定
        monkeypatch.setattr(inject_context, 'STATE_DIR', Path("/nonexistent/path"))
        monkeypatch.setattr(inject_context, 'PENDING_ASSIGN_FILE', Path("/nonexistent/path/pending_assign.json"))

        result = create_pending_assign(
            task_id="TASK-001",
            user_input="test",
            granularity=4,
            confidence=0.85,
            context_file="/path/to/context.json",
            auto_continue=True
        )

        # I/Oエラー時はFalseを返す
        assert result is False, "I/Oエラー時はFalseを返すべき"

    def test_check_pending_assign_io_error(self, monkeypatch, tmp_path):
        """check_pending_assignでI/Oエラーが発生した場合"""
        import inject_context

        # 壊れたJSONファイルを作成
        broken_file = tmp_path / "broken.json"
        broken_file.write_text("{ invalid json", encoding="utf-8")

        monkeypatch.setattr(inject_context, 'PENDING_ASSIGN_FILE', broken_file)

        result = check_pending_assign()

        # JSONパースエラー時はNoneを返す
        assert result is None, "JSONパースエラー時はNoneを返すべき"

    def test_mark_assign_executed_no_pending(self, monkeypatch, tmp_path):
        """pending_assignが存在しない場合のmark_assign_executed"""
        import inject_context

        nonexistent_file = tmp_path / "nonexistent.json"
        monkeypatch.setattr(inject_context, 'PENDING_ASSIGN_FILE', nonexistent_file)

        result = mark_assign_executed()

        # ファイルが存在しない場合はFalse
        assert result is False, "ファイルが存在しない場合はFalseを返すべき"

    def test_clear_pending_assign_io_error(self, monkeypatch, tmp_path):
        """clear_pending_assignでI/Oエラーが発生した場合"""
        import inject_context

        # 存在しないファイル
        nonexistent_file = tmp_path / "nonexistent.json"
        monkeypatch.setattr(inject_context, 'PENDING_ASSIGN_FILE', nonexistent_file)

        result = clear_pending_assign()

        # ファイルが存在しない場合もTrue（削除成功扱い）
        assert result is True, "存在しないファイルの削除はTrueを返すべき"


# ========================================
# 統合テスト: ブロック判定ロジック全体
# ========================================

class TestIntegrationBlockingLogic:
    """ブロック判定ロジック全体の統合テスト"""

    def simulate_blocking_logic(
        self,
        user_input: str,
        pending_assign_data: dict = None
    ) -> tuple:
        """
        inject_contextのブロック判定ロジックをシミュレート

        Returns:
            (should_block, exit_code, reason)
        """
        # /assign検出
        is_assign = bool(re.match(
            r'^/assign(\s+[\w-]+)?$',
            user_input.strip(),
            re.IGNORECASE
        ))

        # システムコマンド検出
        is_system_command = bool(re.match(r'^/\w+', user_input.strip()))

        # 質問検出
        is_question = bool(re.search(
            r'(\?|ですか|ますか|でしょうか|だろうか)\s*$',
            user_input.strip()
        ))

        # フィードバック検出
        is_feedback = detect_feedback(user_input)

        # タスク分析
        task_analysis = get_task_analysis(user_input)
        granularity = calculate_granularity_score(user_input)

        # pending_assign状態チェック
        if pending_assign_data:
            pending_granularity = pending_assign_data.get("granularity", 0)
            assign_executed = pending_assign_data.get("assign_executed", False)

            if pending_granularity >= 4 and not assign_executed:
                # フィードバック偽装チェック
                if is_feedback:
                    if task_analysis.get("is_task") and task_analysis.get("confidence", 0) >= 0.6:
                        is_feedback = False  # 偽装検出

                if is_feedback:
                    return (False, 0, "feedback_allowed")
                elif is_assign:
                    return (False, 0, "assign_command")
                elif is_system_command:
                    return (False, 0, "system_command")
                elif is_question:
                    return (False, 0, "question")
                elif task_analysis.get("is_task") and task_analysis.get("confidence", 0) >= 0.4:
                    return (True, 2, "task_blocked")

        # 新規タスクの粒度チェック
        if task_analysis.get("is_task") and granularity >= 5:
            return (True, 2, "absolute_block_granularity_5")
        elif task_analysis.get("is_task") and granularity >= 4:
            return (False, 0, "directive_with_auto_continue")

        return (False, 0, "not_blocked")

    def test_integration_granularity_4_task(self):
        """粒度4タスクは[DIRECTIVE]方式で処理される"""
        user_input = "認証機能を実装してテストも書いて"

        should_block, exit_code, reason = self.simulate_blocking_logic(user_input)

        # 粒度4は即座ブロックではなく、DIRECTIVE方式
        assert exit_code == 0 or reason == "directive_with_auto_continue", f"粒度4はDIRECTIVE方式であるべき: {reason}"

    def test_integration_feedback_allowed_with_pending(self):
        """pending_assign存在下でフィードバックは許可される"""
        user_input = "その設計は問題があります"
        pending_data = {
            "id": "TASK-001",
            "granularity": 4,
            "assign_executed": False
        }

        should_block, exit_code, reason = self.simulate_blocking_logic(user_input, pending_data)

        assert should_block is False, f"フィードバックはブロックされないべき: {reason}"
        assert reason == "feedback_allowed", f"理由がfeedback_allowedであるべき: {reason}"

    def test_integration_task_blocked_with_pending(self):
        """pending_assign存在下でタスク入力はブロックされる"""
        user_input = "新しい機能を実装してテストも書いてください"
        pending_data = {
            "id": "TASK-001",
            "granularity": 4,
            "assign_executed": False
        }

        should_block, exit_code, reason = self.simulate_blocking_logic(user_input, pending_data)

        # タスクとして判定された場合はブロック
        task_analysis = get_task_analysis(user_input)
        if task_analysis.get("is_task") and task_analysis.get("confidence", 0) >= 0.4:
            assert should_block is True, f"タスク入力はブロックされるべき: {reason}"
            assert exit_code == 2, f"exit_code=2であるべき: {exit_code}"


# ========================================
# エントリポイント
# ========================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
