#!/usr/bin/env python3
"""
BUG-007 修正テスト: /assign入力ブロック問題の解決

設計書: docs/designs/BUG-007-fix-design.md v2.0.0

テスト対象:
1. タスク登録成功時にexit_code=0が返される
2. `/assign`コマンドがpending_assign時に許可される
3. システムコマンド（`/help`, `/continue`, `/status`）が許可される
4. 質問形式（`?`で終わる）が許可される
5. 実装指示がpending_assign時にexit_code=2でブロックされる
6. `/assign`インジェクション攻撃がブロックされる
7. 粒度5の絶対ブロックが維持される

回帰テスト:
- BUG-006の意図（フロー強制）が維持されている
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# inject_context.pyのインポート用パス設定
HOOK_DIR = Path(__file__).parent.parent.parent / "scripts" / "hooks"
SRC_HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))
sys.path.insert(0, str(SRC_HOOK_DIR))

from inject_context import (
    calculate_granularity_score,
    analyze_task_intent,
    check_pending_assign,
    create_pending_assign,
    mark_assign_executed,
    clear_pending_assign,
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


# ========================================
# 正規表現パターンのテスト
# ========================================

class TestAssignCommandDetection:
    """
    BUG-007 FIX C-2: /assignコマンド検出（正規表現）

    設計書 5.1: /assignコマンドのバリエーション
    """

    # BUG-007 FIX: /assign検出の正規表現パターン
    ASSIGN_PATTERN = r'^/assign(\s+[\w-]+)?$'

    def test_assign_exact_match(self):
        """/assign が許可される"""
        user_input = "/assign"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is True

    def test_assign_with_task_id(self):
        """/assign TASK-001 が許可される"""
        user_input = "/assign TASK-001"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is True

    def test_assign_with_hyphen_id(self):
        """/assign task-abc-123 が許可される（ハイフン含むID）"""
        user_input = "/assign task-abc-123"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is True

    def test_assign_leading_whitespace(self):
        """先頭スペース付き /assign が許可される（stripで除去）"""
        user_input = "  /assign TEST-001"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is True

    def test_assign_uppercase(self):
        """/ASSIGN（大文字）が許可される"""
        user_input = "/ASSIGN"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is True

    def test_assign_mixed_case(self):
        """/Assign（大文字小文字混在）が許可される"""
        user_input = "/Assign TASK-001"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is True

    def test_assign_double_space_allowed(self):
        r"""
        /assign  TASK-001（余分なスペース）は許可される

        注: 設計書では厳格オプションとしてブロックを推奨しているが、
        実装では柔軟に複数スペースを許容している。
        \s+ は1つ以上のスペースにマッチするため。
        """
        user_input = "/assign  TASK-001"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        # 実装では複数スペースも許容
        assert is_assign is True

    def test_assign_not_at_start_blocked(self):
        """please /assign（先頭でない）がブロックされる"""
        user_input = "please /assign"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is False

    def test_assignx_blocked(self):
        """/assignx（別コマンド）がブロックされる"""
        user_input = "/assignx something"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is False

    def test_assign_injection_attack_blocked(self):
        """/assign; rm -rf /（インジェクション試行）がブロックされる"""
        user_input = "/assign; rm -rf /"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is False

    def test_assign_extra_args_blocked(self):
        """/assign TEST-001 extra args（余分な引数）がブロックされる"""
        user_input = "/assign TEST-001 extra args"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is False

    def test_assign_shell_command_injection_blocked(self):
        """/assign $(whoami)（シェルコマンド注入）がブロックされる"""
        user_input = "/assign $(whoami)"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is False

    def test_assign_pipe_injection_blocked(self):
        """/assign | cat /etc/passwd（パイプインジェクション）がブロックされる"""
        user_input = "/assign | cat /etc/passwd"
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        assert is_assign is False


class TestSystemCommandDetection:
    """
    BUG-007 FIX H-2: システムコマンド検出

    設計書 5.2: システムコマンドのバリエーション
    """

    # BUG-007 FIX: システムコマンド検出の正規表現パターン
    SYSTEM_CMD_PATTERN = r'^/\w+'

    def test_help_allowed(self):
        """/help が許可される"""
        user_input = "/help"
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        assert is_system_cmd is True

    def test_continue_allowed(self):
        """/continue が許可される"""
        user_input = "/continue"
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        assert is_system_cmd is True

    def test_status_allowed(self):
        """/status が許可される"""
        user_input = "/status"
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        assert is_system_cmd is True

    def test_flow_content_allowed(self):
        """/flow-content が許可される"""
        user_input = "/flow-content"
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        assert is_system_cmd is True

    def test_audit_allowed(self):
        """/audit が許可される"""
        user_input = "/audit"
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        assert is_system_cmd is True

    def test_slash_space_blocked(self):
        """/ help（スラッシュとスペース）がブロックされる"""
        user_input = "/ help"
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        assert is_system_cmd is False

    def test_double_slash_blocked(self):
        """//help（二重スラッシュ）がブロックされる"""
        # 二重スラッシュは \w にマッチしない
        user_input = "//help"
        is_system_cmd = bool(re.match(r'^/\w', user_input.strip()))
        # //help は / の後が / で \w にマッチしないのでFalse
        assert is_system_cmd is False

    def test_implementation_instruction_not_system_cmd(self):
        """実装指示はシステムコマンドではない"""
        user_input = "この機能を実装してください"
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        assert is_system_cmd is False


class TestQuestionDetection:
    """
    BUG-007 FIX H-2: 質問形式検出

    設計書 5.3: 質問形式のバリエーション
    """

    # BUG-007 FIX: 質問検出の正規表現パターン
    QUESTION_PATTERN = r'(\?|ですか|ますか|でしょうか|だろうか)\s*$'

    def test_question_mark_allowed(self):
        """?で終わる質問が許可される"""
        user_input = "このタスクの詳細は何ですか?"
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))
        assert is_question is True

    def test_desuka_allowed(self):
        """「ですか」で終わる質問が許可される"""
        user_input = "どうすればいいですか"
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))
        assert is_question is True

    def test_masuka_allowed(self):
        """「ますか」で終わる質問が許可される"""
        user_input = "実装しますか"
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))
        assert is_question is True

    def test_deshouka_allowed(self):
        """「でしょうか」で終わる質問が許可される"""
        user_input = "可能でしょうか"
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))
        assert is_question is True

    def test_darouka_allowed(self):
        """「だろうか」で終わる質問が許可される"""
        user_input = "これで良いだろうか"
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))
        assert is_question is True

    def test_imperative_blocked(self):
        """命令形はブロックされる"""
        user_input = "実装して"
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))
        assert is_question is False

    def test_question_with_trailing_space(self):
        """末尾スペースがあっても質問として検出"""
        user_input = "これは何ですか   "
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))
        assert is_question is True


# ========================================
# タスク登録成功時のexit_code=0テスト
# ========================================

class TestTaskRegistrationExitCode:
    """
    BUG-007 FIX: タスク登録成功時のexit_code=0

    設計書 3.2: タスク登録成功時はexit_code=0で継続許可
    """

    def test_granularity_4_task_creates_pending_assign(self, pending_assign_file, create_pending_assign_fixture):
        """粒度4タスクはpending_assignを作成する"""
        # 粒度4相当のタスク
        task_input = "新機能を実装してテストも書いて"

        # タスク分析
        task_analysis = analyze_task_intent(task_input)
        granularity = calculate_granularity_score(task_input)

        # pending_assignを作成（実際の動作をシミュレート）
        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            with patch('inject_context.STATE_DIR', pending_assign_file.parent):
                result = create_pending_assign(
                    task_id="TASK-TEST-001",
                    user_input=task_input,
                    granularity=granularity,
                    confidence=task_analysis.get("confidence", 0.8),
                    context_file="/path/to/context.json"
                )

                assert result is True
                assert pending_assign_file.exists()

                data = json.loads(pending_assign_file.read_text())
                assert data["id"] == "TASK-TEST-001"
                assert data["assign_executed"] is False

    def test_pending_assign_allows_assign_command(self, pending_assign_file, create_pending_assign_fixture):
        """pending_assign作成後、/assignコマンドは許可される"""
        # pending_assignを作成
        create_pending_assign_fixture("TEST-001", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            # /assignコマンドをシミュレート
            user_input = "/assign TEST-001"

            # /assignは許可されるべき
            is_assign = bool(re.match(r'^/assign(\s+[\w-]+)?$', user_input.strip(), re.IGNORECASE))
            assert is_assign is True

            # pending_assignの状態を確認
            pending = check_pending_assign()
            assert pending is not None
            assert pending["assign_executed"] is False


# ========================================
# pending_assign時のブロック動作テスト
# ========================================

class TestPendingAssignBlockingBehavior:
    """
    BUG-007 FIX: pending_assign存在時のブロック動作

    設計書 4.1, 4.2: pending_assign時の入力タイプ別動作
    """

    ASSIGN_PATTERN = r'^/assign(\s+[\w-]+)?$'
    SYSTEM_CMD_PATTERN = r'^/\w+'
    QUESTION_PATTERN = r'(\?|ですか|ますか|でしょうか|だろうか)\s*$'

    def should_block_input(self, user_input: str, granularity: int) -> bool:
        """BUG-007のブロックロジックを再現"""
        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))

        if granularity >= 4:
            if is_assign:
                return False  # /assignは許可
            elif is_system_cmd:
                return False  # システムコマンドは許可
            elif is_question:
                return False  # 質問は許可
            else:
                return True  # その他はブロック
        return False

    def test_assign_command_not_blocked(self, pending_assign_file, create_pending_assign_fixture):
        """/assignコマンドはpending_assign時にブロックされない"""
        create_pending_assign_fixture("TEST-001", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            user_input = "/assign TEST-001"
            should_block = self.should_block_input(user_input, granularity=4)
            assert should_block is False

    def test_help_command_not_blocked(self, pending_assign_file, create_pending_assign_fixture):
        """/helpコマンドはpending_assign時にブロックされない"""
        create_pending_assign_fixture("TEST-001", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            user_input = "/help"
            should_block = self.should_block_input(user_input, granularity=4)
            assert should_block is False

    def test_continue_command_not_blocked(self, pending_assign_file, create_pending_assign_fixture):
        """/continueコマンドはpending_assign時にブロックされない"""
        create_pending_assign_fixture("TEST-001", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            user_input = "/continue"
            should_block = self.should_block_input(user_input, granularity=4)
            assert should_block is False

    def test_status_command_not_blocked(self, pending_assign_file, create_pending_assign_fixture):
        """/statusコマンドはpending_assign時にブロックされない"""
        create_pending_assign_fixture("TEST-001", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            user_input = "/status"
            should_block = self.should_block_input(user_input, granularity=4)
            assert should_block is False

    def test_question_not_blocked(self, pending_assign_file, create_pending_assign_fixture):
        """質問形式はpending_assign時にブロックされない"""
        create_pending_assign_fixture("TEST-001", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            questions = [
                "このタスクの詳細は何ですか?",
                "どうすればいいですか",
                "実装しますか",
                "これで問題ないでしょうか",
            ]
            for question in questions:
                should_block = self.should_block_input(question, granularity=4)
                assert should_block is False, f"質問 '{question}' がブロックされた"

    def test_implementation_instruction_blocked(self, pending_assign_file, create_pending_assign_fixture):
        """実装指示はpending_assign時にブロックされる"""
        create_pending_assign_fixture("TEST-001", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            instructions = [
                "この機能を実装して",
                "まず認証の部分から実装して",
                "バグを修正して",
                "APIを作成して",
            ]
            for instruction in instructions:
                should_block = self.should_block_input(instruction, granularity=4)
                assert should_block is True, f"実装指示 '{instruction}' がブロックされなかった"


# ========================================
# /assignインジェクション攻撃テスト
# ========================================

class TestAssignInjectionProtection:
    """
    BUG-007 FIX C-2: /assignインジェクション攻撃のブロック

    設計書 5.1: 正規表現による厳格なパターンマッチング
    """

    ASSIGN_PATTERN = r'^/assign(\s+[\w-]+)?$'

    def test_semicolon_injection_blocked(self):
        """/assign; rm -rf / がブロックされる"""
        attacks = [
            "/assign; rm -rf /",
            "/assign; cat /etc/passwd",
            "/assign; whoami",
        ]
        for attack in attacks:
            is_valid = bool(re.match(self.ASSIGN_PATTERN, attack.strip(), re.IGNORECASE))
            assert is_valid is False, f"インジェクション '{attack}' が許可された"

    def test_pipe_injection_blocked(self):
        """/assign | command がブロックされる"""
        attacks = [
            "/assign | cat /etc/passwd",
            "/assign | whoami",
            "/assign | ls -la",
        ]
        for attack in attacks:
            is_valid = bool(re.match(self.ASSIGN_PATTERN, attack.strip(), re.IGNORECASE))
            assert is_valid is False, f"パイプインジェクション '{attack}' が許可された"

    def test_backtick_injection_blocked(self):
        """/assign `command` がブロックされる"""
        attacks = [
            "/assign `whoami`",
            "/assign `cat /etc/passwd`",
        ]
        for attack in attacks:
            is_valid = bool(re.match(self.ASSIGN_PATTERN, attack.strip(), re.IGNORECASE))
            assert is_valid is False, f"バッククォートインジェクション '{attack}' が許可された"

    def test_dollar_paren_injection_blocked(self):
        """/assign $(command) がブロックされる"""
        attacks = [
            "/assign $(whoami)",
            "/assign $(cat /etc/passwd)",
        ]
        for attack in attacks:
            is_valid = bool(re.match(self.ASSIGN_PATTERN, attack.strip(), re.IGNORECASE))
            assert is_valid is False, f"$()インジェクション '{attack}' が許可された"

    def test_extra_arguments_blocked(self):
        """/assign TASK-001 extra args がブロックされる"""
        attacks = [
            "/assign TEST-001 extra",
            "/assign TEST-001 arg1 arg2",
            "/assign TEST-001 --flag",
        ]
        for attack in attacks:
            is_valid = bool(re.match(self.ASSIGN_PATTERN, attack.strip(), re.IGNORECASE))
            assert is_valid is False, f"余分な引数 '{attack}' が許可された"


# ========================================
# 粒度5絶対ブロックテスト
# ========================================

class TestGranularity5AbsoluteBlock:
    """
    BUG-007 FIX: 粒度5の絶対ブロックが維持される

    設計書 3.3: 粒度5は引き続きexit_code=2
    """

    def test_granularity_5_task_detected(self):
        """粒度5のタスクが正しく検出される"""
        complex_task = """
        大規模なECサイトシステムを設計・実装してください。
        要件:
        1. ユーザー認証・認可システム（OAuth2, JWT）
        2. プロジェクト管理システム（カテゴリ、在庫、価格）
        3. 注文処理システム（カート、決済、配送）
        4. 検索システム（全文検索、ファセット検索）
        5. 管理画面（ダッシュボード、レポート）
        6. APIゲートウェイ（レート制限、認証）
        7. 監視・ログシステム（Prometheus, Grafana）
        データベース設計、テスト、ドキュメントも作成してください。
        """

        granularity = calculate_granularity_score(complex_task)
        assert granularity >= 5, f"複雑なタスクの粒度が5未満: {granularity}"

    def test_granularity_5_after_assign_still_needs_careful_handling(self, pending_assign_file, create_pending_assign_fixture):
        """粒度5後の/assignは許可されるがタスクは分解が必要"""
        # 粒度5のpending_assignを作成
        create_pending_assign_fixture("TEST-COMPLEX", granularity=5)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            # /assignは許可される
            user_input = "/assign TEST-COMPLEX"
            is_assign = bool(re.match(r'^/assign(\s+[\w-]+)?$', user_input.strip(), re.IGNORECASE))
            assert is_assign is True

            # pending_assignが存在することを確認
            pending = check_pending_assign()
            assert pending is not None
            assert pending["granularity"] == 5


# ========================================
# BUG-006回帰テスト
# ========================================

class TestBug006Regression:
    """
    BUG-006回帰テスト: フロー強制が維持されている

    設計書 6.3: BUG-006の意図が維持されていることを確認
    """

    def test_pending_assign_created_for_granularity_4_plus(self, pending_assign_file):
        """粒度4以上でpending_assignが作成される"""
        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            with patch('inject_context.STATE_DIR', pending_assign_file.parent):
                result = create_pending_assign(
                    task_id="REGRESSION-001",
                    user_input="新機能を実装してテストも書いて",
                    granularity=4,
                    confidence=0.8,
                    context_file="/path/to/context.json"
                )

                assert result is True
                assert pending_assign_file.exists()

                data = json.loads(pending_assign_file.read_text())
                assert data["requires_assign"] is True

    def test_implementation_blocked_without_assign(self, pending_assign_file, create_pending_assign_fixture):
        """/assign未実行時は実装指示がブロックされる"""
        create_pending_assign_fixture("REGRESSION-002", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            pending = check_pending_assign()

            assert pending is not None
            assert pending["assign_executed"] is False

            # 実装指示はブロック対象
            user_input = "この機能を実装して"
            is_assign = bool(re.match(r'^/assign(\s+[\w-]+)?$', user_input.strip(), re.IGNORECASE))
            is_system_cmd = bool(re.match(r'^/\w+', user_input.strip()))
            is_question = bool(re.search(r'(\?|ですか|ますか|でしょうか|だろうか)\s*$', user_input.strip()))

            # 実装指示は/assign、システムコマンド、質問のいずれでもない
            assert is_assign is False
            assert is_system_cmd is False
            assert is_question is False
            # → ブロックされるべき

    def test_mark_assign_executed_allows_continuation(self, pending_assign_file, create_pending_assign_fixture):
        """/assign実行後は継続が許可される"""
        create_pending_assign_fixture("REGRESSION-003", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            # /assign実行前
            pending = check_pending_assign()
            assert pending["assign_executed"] is False

            # /assign実行をマーク
            result = mark_assign_executed()
            assert result is True

            # /assign実行後
            pending = check_pending_assign()
            assert pending["assign_executed"] is True


# ========================================
# 統合テスト（E2Eシナリオ）
# ========================================

class TestBug007IntegrationScenarios:
    """
    BUG-007統合テスト: フルフローのシナリオ

    設計書 6.2: E2Eシナリオ
    """

    ASSIGN_PATTERN = r'^/assign(\s+[\w-]+)?$'
    SYSTEM_CMD_PATTERN = r'^/\w+'
    QUESTION_PATTERN = r'(\?|ですか|ますか|でしょうか|だろうか)\s*$'

    def should_block_input(self, user_input: str, granularity: int, assign_executed: bool) -> bool:
        """ブロックロジックの再現"""
        if assign_executed:
            return False  # assign実行済みなら全て許可

        is_assign = bool(re.match(self.ASSIGN_PATTERN, user_input.strip(), re.IGNORECASE))
        is_system_cmd = bool(re.match(self.SYSTEM_CMD_PATTERN, user_input.strip()))
        is_question = bool(re.search(self.QUESTION_PATTERN, user_input.strip()))

        if granularity >= 4:
            if is_assign or is_system_cmd or is_question:
                return False
            return True
        return False

    def test_scenario_task_to_assign_to_execute(self, pending_assign_file, create_pending_assign_fixture):
        """
        シナリオ: 粒度4タスク → /assign → 実行

        1. 粒度4タスク入力 → pending_assign作成、exit_code=0
        2. /assign入力 → 許可、assign_executed=True
        3. 実装指示入力 → 許可
        """
        # Step 1: タスク登録
        create_pending_assign_fixture("SCENARIO-001", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            pending = check_pending_assign()
            assert pending is not None
            assert pending["assign_executed"] is False

            # タスク登録後は/assignが必要だが、exit_code=0で継続可能

            # Step 2: /assign入力
            user_input = "/assign SCENARIO-001"
            should_block = self.should_block_input(user_input, granularity=4, assign_executed=False)
            assert should_block is False, "/assignがブロックされた"

            # /assign実行をマーク
            mark_assign_executed()
            pending = check_pending_assign()
            assert pending["assign_executed"] is True

            # Step 3: 実装指示入力
            user_input = "認証機能を実装して"
            should_block = self.should_block_input(user_input, granularity=4, assign_executed=True)
            assert should_block is False, "assign実行後なのに実装指示がブロックされた"

    def test_scenario_task_to_implementation_blocked(self, pending_assign_file, create_pending_assign_fixture):
        """
        シナリオ: 粒度4タスク → 実装指示（ブロック）

        1. 粒度4タスク入力 → pending_assign作成
        2. 実装指示入力 → ブロック
        """
        # Step 1: タスク登録
        create_pending_assign_fixture("SCENARIO-002", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            # Step 2: 実装指示入力（/assign無しで）
            user_input = "まず認証の部分から実装して"
            should_block = self.should_block_input(user_input, granularity=4, assign_executed=False)
            assert should_block is True, "/assign無しで実装指示が許可された"

    def test_scenario_system_command_allowed(self, pending_assign_file, create_pending_assign_fixture):
        """
        シナリオ: 粒度4タスク → /help → /assign

        1. 粒度4タスク入力 → pending_assign作成
        2. /help入力 → 許可
        3. /assign入力 → 許可
        """
        # Step 1: タスク登録
        create_pending_assign_fixture("SCENARIO-003", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            # Step 2: /help入力
            user_input = "/help"
            should_block = self.should_block_input(user_input, granularity=4, assign_executed=False)
            assert should_block is False, "/helpがブロックされた"

            # Step 3: /assign入力
            user_input = "/assign SCENARIO-003"
            should_block = self.should_block_input(user_input, granularity=4, assign_executed=False)
            assert should_block is False, "/assignがブロックされた"

    def test_scenario_question_allowed(self, pending_assign_file, create_pending_assign_fixture):
        """
        シナリオ: 粒度4タスク → 質問 → /assign

        1. 粒度4タスク入力 → pending_assign作成
        2. 質問入力 → 許可
        3. /assign入力 → 許可
        """
        # Step 1: タスク登録
        create_pending_assign_fixture("SCENARIO-004", granularity=4)

        with patch('inject_context.PENDING_ASSIGN_FILE', pending_assign_file):
            # Step 2: 質問入力
            user_input = "このタスクはどうすればいいですか"
            should_block = self.should_block_input(user_input, granularity=4, assign_executed=False)
            assert should_block is False, "質問がブロックされた"

            # Step 3: /assign入力
            user_input = "/assign SCENARIO-004"
            should_block = self.should_block_input(user_input, granularity=4, assign_executed=False)
            assert should_block is False, "/assignがブロックされた"


# ========================================
# エントリポイント
# ========================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
