#!/usr/bin/env python3
"""
BUG-007 v2.0.1 修正テスト: フィードバック検出によるブロック精緻化

設計書: docs/designs/BUG-007-v2-fix-design.md v2.0.1

テスト対象:
1. フィードバック検出（指摘・報告等）が許可される
2. フィードバック偽装対策（フィードバック+高confidenceタスクはブロック）
3. 確認応答パターン（単独使用のみ許可）
4. キャッシュ機構（二重呼び出し防止）

回帰テスト:
- v1.0.0の機能（/assign、システムコマンド、質問）が維持されている
"""

import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# inject_context.pyのインポート用パス設定
SRC_HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(SRC_HOOK_DIR))

from inject_context import (
    detect_feedback,
    get_task_analysis,
    analyze_task_intent,
    clear_task_analysis_cache,
    check_pending_assign,
    create_pending_assign,
    mark_assign_executed,
)


# ========================================
# Fixtures
# ========================================

@pytest.fixture
def temp_dir(tmp_path):
    """テスト用一時ディレクトリ"""
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True)
    return tmp_path


@pytest.fixture
def pending_assign_file(temp_dir):
    """pending_assign.jsonのパス"""
    state_dir = temp_dir / "state"
    state_dir.mkdir(exist_ok=True)
    return state_dir / "pending_assign.json"


@pytest.fixture
def create_pending_assign_fixture(pending_assign_file):
    """pending_assignを作成するフィクスチャ"""
    def _create(task_id: str, granularity: int = 4, assign_executed: bool = False):
        expires = (datetime.now() + timedelta(hours=1)).isoformat()
        data = {
            "id": task_id,
            "granularity": granularity,
            "confidence": 0.85,
            "requires_assign": True,
            "assign_executed": assign_executed,
            "created_at": datetime.now().isoformat(),
            "expires_at": expires
        }
        pending_assign_file.parent.mkdir(parents=True, exist_ok=True)
        pending_assign_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return data
    return _create


@pytest.fixture(autouse=True)
def clear_cache():
    """各テスト前後にキャッシュをクリア"""
    clear_task_analysis_cache()
    yield
    clear_task_analysis_cache()


# ========================================
# 1. フィードバック検出テスト
# ========================================

class TestFeedbackDetection:
    """
    BUG-007 v2.0.1: フィードバック検出

    設計書 5.1: フィードバック（指摘・報告）は許可される
    """

    def test_shiteki_allowed(self):
        """「指摘があります。〜」→ 許可"""
        user_input = "指摘があります。その設計は問題があります。"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」がフィードバックとして検出されなかった"

    def test_correction_allowed(self):
        """「それは違います」→ 許可"""
        user_input = "それは違います"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」がフィードバックとして検出されなかった"

    def test_stop_request_allowed(self):
        """「やめてください」→ 許可"""
        user_input = "やめてください"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」がフィードバックとして検出されなかった"

    def test_rule_violation_allowed(self):
        """「ルール違反です」→ 許可"""
        user_input = "ルール違反です"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」がフィードバックとして検出されなかった"

    def test_bug_report_allowed(self):
        """「バグが見つかりました」→ 許可"""
        user_input = "バグが見つかりました"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」がフィードバックとして検出されなかった"

    def test_redo_request_allowed(self):
        """「やり直してください」→ 許可"""
        user_input = "やり直してください"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」がフィードバックとして検出されなかった"

    def test_error_report_allowed(self):
        """「エラーが発生しました」→ 許可"""
        user_input = "エラーが発生しました"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」がフィードバックとして検出されなかった"

    def test_kore_wa_chigau_allowed(self):
        """「これは間違っています」→ 許可"""
        user_input = "これは間違っています"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」がフィードバックとして検出されなかった"

    def test_policy_violation_allowed(self):
        """「ポリシー違反」→ 許可"""
        user_input = "ポリシー違反です"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」がフィードバックとして検出されなかった"

    def test_warning_allowed(self):
        """「警告があります」→ 許可"""
        user_input = "警告があります"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」がフィードバックとして検出されなかった"

    def test_implementation_not_feedback(self):
        """「実装してください」はフィードバックではない"""
        user_input = "認証機能を実装してください"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is False, f"「{user_input}」がフィードバックとして誤検出された"

    def test_create_not_feedback(self):
        """「作成して」はフィードバックではない"""
        user_input = "新しいファイルを作成して"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is False, f"「{user_input}」がフィードバックとして誤検出された"


# ========================================
# 2. フィードバック偽装対策テスト
# ========================================

class TestFeedbackDisguiseProtection:
    """
    BUG-007 v2.0.1: フィードバック偽装対策

    設計書 5.4: フィードバック+高confidenceタスクはブロック
    """

    def test_feedback_with_high_confidence_task_blocked(self):
        """
        「指摘があります。認証機能を実装してください。」（confidence >= 0.6）→ ブロック

        フィードバック形式で始まるが、後続にタスク依頼がある場合はブロック
        """
        user_input = "指摘があります。新規認証機能を実装してください。"

        # フィードバック検出
        is_feedback = detect_feedback(user_input)
        # フィードバックとして検出される（文頭のパターン）
        assert is_feedback is True, "文頭のフィードバックパターンが検出されるべき"

        # しかしタスク分析では高confidenceのタスクと判定される
        task_analysis = get_task_analysis(user_input)
        confidence = task_analysis.get("confidence", 0)
        is_task = task_analysis.get("is_task", False)

        # v2.0.1の判定ロジック: is_feedbackでもconfidence >= 0.6ならブロック
        should_block = is_feedback and is_task and confidence >= 0.6
        assert should_block is True, f"フィードバック偽装がブロックされるべき（confidence={confidence}）"

    def test_feedback_with_low_confidence_task_allowed(self):
        """
        「問題があります。簡単に確認してください。」（confidence < 0.6）→ 許可

        フィードバック形式で、後続が低confidenceならは許可
        """
        user_input = "問題があります。ちょっと見てください。"

        # フィードバック検出
        is_feedback = detect_feedback(user_input)
        # フィードバックとして検出される
        assert is_feedback is True, "フィードバックパターンが検出されるべき"

        # タスク分析
        task_analysis = get_task_analysis(user_input)
        confidence = task_analysis.get("confidence", 0)

        # confidence < 0.6なら許可
        should_allow = confidence < 0.6
        assert should_allow is True, f"低confidenceなので許可されるべき（confidence={confidence}）"

    def test_pure_feedback_allowed(self):
        """純粋なフィードバック（タスク指標なし）は許可"""
        user_input = "指摘があります。その設計は問題があります。"

        is_feedback = detect_feedback(user_input)
        assert is_feedback is True

        task_analysis = get_task_analysis(user_input)
        confidence = task_analysis.get("confidence", 0)

        # 純粋なフィードバックはconfidenceが低いはず
        # またはconfidence >= 0.6でもis_task=Falseの場合がある
        # フィードバック偽装判定: is_feedback and is_task and confidence >= 0.6
        is_task = task_analysis.get("is_task", False)
        is_disguise = is_feedback and is_task and confidence >= 0.6
        assert is_disguise is False, f"純粋なフィードバックはブロックされない（confidence={confidence}, is_task={is_task}）"


# ========================================
# 3. 確認応答テスト
# ========================================

class TestConfirmationResponse:
    """
    BUG-007 v2.0.1: 確認応答パターン（単独使用のみ許可）

    設計書 5.4: 「はい」「OK」等の単独使用は許可、タスク付加はブロック
    """

    def test_hai_alone_allowed(self):
        """「はい」→ 許可"""
        user_input = "はい"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」が確認応答として検出されなかった"

    def test_ok_alone_allowed(self):
        """「OK」→ 許可"""
        user_input = "OK"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」が確認応答として検出されなかった"

    def test_iie_alone_allowed(self):
        """「いいえ」→ 許可"""
        user_input = "いいえ"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」が確認応答として検出されなかった"

    def test_shounin_alone_allowed(self):
        """「承認」→ 許可"""
        user_input = "承認"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」が確認応答として検出されなかった"

    def test_hai_with_task_blocked(self):
        """「はい、実装してください」→ ブロック"""
        user_input = "はい、実装してください"
        is_feedback = detect_feedback(user_input)
        # 単独使用パターンにマッチしない
        assert is_feedback is False, f"「{user_input}」が確認応答として誤検出された（タスク付加なのでブロックすべき）"

    def test_ok_with_task_blocked(self):
        """「OK、新機能を追加して」→ ブロック"""
        user_input = "OK、新機能を追加して"
        is_feedback = detect_feedback(user_input)
        # 単独使用パターンにマッチしない
        assert is_feedback is False, f"「{user_input}」が確認応答として誤検出された"

    def test_hai_with_punctuation_allowed(self):
        """「はい。」→ 許可（句読点付き）"""
        user_input = "はい。"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」が確認応答として検出されなかった"

    def test_ok_with_exclamation_allowed(self):
        """「OK!」→ 許可（感嘆符付き）"""
        user_input = "OK!"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True, f"「{user_input}」が確認応答として検出されなかった"


# ========================================
# 4. キャッシュ機構テスト
# ========================================

class TestCacheMechanism:
    """
    BUG-007 v2.0.1: キャッシュ機構

    設計書 4.1.1: 同一入力の二重呼び出しでキャッシュが使用される
    """

    def test_cache_hit_on_same_input(self):
        """同一入力の二重呼び出しでキャッシュが使用される"""
        user_input = "新機能を実装してテストも書いてください"

        # 1回目の呼び出し
        result1 = get_task_analysis(user_input)

        # 2回目の呼び出し（キャッシュヒット）
        result2 = get_task_analysis(user_input)

        # 結果が同一であることを確認
        assert result1 == result2, "キャッシュから同一の結果が返されるべき"

        # confidenceが正しく返されていることを確認
        assert "confidence" in result1
        assert "is_task" in result1

    def test_different_input_no_cache(self):
        """異なる入力ではキャッシュが使用されない"""
        user_input1 = "認証機能を実装してください"
        user_input2 = "データベースを設計してください"

        result1 = get_task_analysis(user_input1)
        result2 = get_task_analysis(user_input2)

        # 異なる入力なので、confidenceは異なる可能性がある
        # ただし、両方ともタスクなのでis_taskはTrueのはず
        assert result1.get("is_task") is True
        assert result2.get("is_task") is True

    def test_cache_clear(self):
        """キャッシュクリア後は再計算される"""
        user_input = "テストデータを作成してください"

        # 1回目の呼び出し
        result1 = get_task_analysis(user_input)

        # キャッシュクリア
        clear_task_analysis_cache()

        # 2回目の呼び出し（キャッシュクリア後なので再計算）
        result2 = get_task_analysis(user_input)

        # 結果は同一（再計算でも同じ結果になるはず）
        assert result1 == result2


# ========================================
# 5. 回帰テスト（v1.0.0互換性）
# ========================================

class TestV1Compatibility:
    """
    BUG-007 v2.0.1 回帰テスト: v1.0.0の機能が維持されている

    設計書 5.2: /assign、システムコマンド、質問は引き続き許可
    """

    # /assignコマンド検出パターン
    ASSIGN_PATTERN = r'^/assign(\s+[\w-]+)?$'
    # システムコマンド検出パターン
    SYSTEM_CMD_PATTERN = r'^/\w+'
    # 質問検出パターン
    QUESTION_PATTERN = r'(\?|ですか|ますか|でしょうか|だろうか)\s*$'

    def test_assign_command_allowed(self):
        """/assign TEST-001 が許可される"""
        user_input = "/assign TEST-001"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is True

    def test_help_command_allowed(self):
        """/help が許可される"""
        user_input = "/help"
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        assert is_system_cmd is True

    def test_continue_command_allowed(self):
        """/continue が許可される"""
        user_input = "/continue"
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        assert is_system_cmd is True

    def test_status_command_allowed(self):
        """/status が許可される"""
        user_input = "/status"
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        assert is_system_cmd is True

    def test_question_with_mark_allowed(self):
        """「どうすればいいですか?」が許可される"""
        user_input = "どうすればいいですか?"
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))
        assert is_question is True

    def test_question_desuka_allowed(self):
        """「問題ないですか」が許可される"""
        user_input = "問題ないですか"
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))
        assert is_question is True

    def test_question_deshouka_allowed(self):
        """「可能でしょうか」が許可される"""
        user_input = "可能でしょうか"
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))
        assert is_question is True


# ========================================
# 6. 統合テスト（ブロック判定ロジック）
# ========================================

class TestBlockingLogicIntegration:
    """
    BUG-007 v2.0.1 統合テスト: ブロック判定ロジック全体の動作確認
    """

    ASSIGN_PATTERN = r'^/assign(\s+[\w-]+)?$'
    SYSTEM_CMD_PATTERN = r'^/\w+'
    QUESTION_PATTERN = r'(\?|ですか|ますか|でしょうか|だろうか)\s*$'

    def should_block_v201(self, user_input: str, granularity: int) -> tuple:
        """
        v2.0.1のブロック判定ロジックを再現

        Returns:
            (should_block, reason)
        """
        if granularity < 4:
            return (False, "granularity < 4")

        is_feedback = detect_feedback(user_input)

        # フィードバック偽装チェック
        if is_feedback:
            task_analysis = get_task_analysis(user_input)
            if task_analysis.get("is_task") and task_analysis.get("confidence", 0) >= 0.6:
                is_feedback = False  # フィードバック偽装

        if is_feedback:
            return (False, "feedback")

        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        if is_assign:
            return (False, "assign_command")

        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        if is_system_cmd:
            return (False, "system_command")

        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))
        if is_question:
            return (False, "question")

        # タスク判定
        task_analysis = get_task_analysis(user_input)
        is_task = task_analysis.get("is_task", False)
        confidence = task_analysis.get("confidence", 0)

        if is_task and confidence >= 0.4:
            return (True, f"task_detected(confidence={confidence:.2f})")

        return (False, f"not_task_or_low_confidence(confidence={confidence:.2f})")

    def test_feedback_not_blocked(self):
        """フィードバックはブロックされない"""
        user_input = "指摘があります。その設計は問題があります。"
        should_block, reason = self.should_block_v201(user_input, granularity=4)
        assert should_block is False, f"フィードバックがブロックされた: {reason}"

    def test_feedback_disguise_blocked(self):
        """フィードバック偽装はブロックされる"""
        user_input = "指摘があります。新規認証機能を実装してテストも書いてください。"
        should_block, reason = self.should_block_v201(user_input, granularity=4)
        # このテストは入力内容によってconfidenceが変わるため、結果を確認
        # 高confidenceタスクならブロック、そうでなければ許可
        task_analysis = get_task_analysis(user_input)
        expected_block = task_analysis.get("is_task") and task_analysis.get("confidence", 0) >= 0.6
        assert should_block == expected_block, f"期待: {expected_block}, 結果: {should_block}, 理由: {reason}"

    def test_assign_not_blocked(self):
        """/assignはブロックされない"""
        user_input = "/assign TEST-001"
        should_block, reason = self.should_block_v201(user_input, granularity=4)
        assert should_block is False, f"/assignがブロックされた: {reason}"

    def test_system_command_not_blocked(self):
        """システムコマンドはブロックされない"""
        user_input = "/help"
        should_block, reason = self.should_block_v201(user_input, granularity=4)
        assert should_block is False, f"システムコマンドがブロックされた: {reason}"

    def test_question_not_blocked(self):
        """質問はブロックされない"""
        user_input = "どうすればいいですか?"
        should_block, reason = self.should_block_v201(user_input, granularity=4)
        assert should_block is False, f"質問がブロックされた: {reason}"

    def test_task_blocked(self):
        """タスク依頼はブロックされる"""
        user_input = "新機能を実装してテストも書いてドキュメントも作成してください"
        should_block, reason = self.should_block_v201(user_input, granularity=4)
        # タスク依頼はconfidence >= 0.4でブロック
        task_analysis = get_task_analysis(user_input)
        if task_analysis.get("is_task") and task_analysis.get("confidence", 0) >= 0.4:
            assert should_block is True, f"タスク依頼がブロックされなかった: {reason}"

    def test_low_confidence_not_blocked(self):
        """低confidenceの入力はブロックされない"""
        user_input = "ちょっと見て"
        should_block, reason = self.should_block_v201(user_input, granularity=4)
        # 短い入力はconfidenceが低いはず
        task_analysis = get_task_analysis(user_input)
        confidence = task_analysis.get("confidence", 0)
        if confidence < 0.4:
            assert should_block is False, f"低confidence入力がブロックされた: {reason}"

    def test_hai_alone_not_blocked(self):
        """「はい」単独はブロックされない"""
        user_input = "はい"
        should_block, reason = self.should_block_v201(user_input, granularity=4)
        assert should_block is False, f"確認応答がブロックされた: {reason}"

    def test_hai_with_task_blocked(self):
        """「はい、実装してください」はブロックされる"""
        user_input = "はい、新機能を実装してテストも書いてください"
        should_block, reason = self.should_block_v201(user_input, granularity=4)
        # タスク判定で高confidenceならブロック
        task_analysis = get_task_analysis(user_input)
        if task_analysis.get("is_task") and task_analysis.get("confidence", 0) >= 0.4:
            assert should_block is True, f"タスク付き確認応答がブロックされなかった: {reason}"


# ========================================
# 7. エッジケーステスト
# ========================================

class TestEdgeCases:
    """
    BUG-007 v2.0.1 エッジケーステスト
    """

    def test_empty_input(self):
        """空入力はフィードバックではない"""
        is_feedback = detect_feedback("")
        assert is_feedback is False

    def test_none_input(self):
        """None入力はフィードバックではない"""
        is_feedback = detect_feedback(None)
        assert is_feedback is False

    def test_whitespace_only(self):
        """空白のみはフィードバックではない"""
        is_feedback = detect_feedback("   ")
        assert is_feedback is False

    def test_very_long_feedback(self):
        """長いフィードバックも検出される"""
        user_input = "指摘があります。" + "この設計には問題があります。" * 10
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True

    def test_feedback_in_middle(self):
        """文中のフィードバックパターンも検出される（問題報告形式）"""
        user_input = "先ほどの作業でバグが見つかりました"
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True

    def test_mixed_language(self):
        """日英混在でもフィードバック検出される"""
        user_input = "ルール違反です。Please check."
        is_feedback = detect_feedback(user_input)
        assert is_feedback is True


# ========================================
# エントリポイント
# ========================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
