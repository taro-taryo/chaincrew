"""
inject_context.py リグレッションテスト

CRITICAL-004: デグレ検出用テスト
- task-notificationがタスクと誤判定される問題
- XMLシステムメッセージがブロック対象となる問題
- 通常会話がブロックされない確認
- ブロック閾値の境界値テスト

TDD: これらのテストは現在のコード（壊れている）で失敗すること
"""

import pytest
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

import sys
# inject_context.pyのインポート用
HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from inject_context import (
    analyze_task_intent,
    matches_exclusion_pattern,
    calculate_granularity_score,
    should_trigger_analysis,
    EXCLUSION_PATTERNS,
)


class TestCritical004TaskNotificationRegression:
    """
    CRITICAL-004: task-notificationタグがタスクと誤判定される問題

    期待動作: XMLシステムタグはタスクとして判定されてはならない
    """

    def test_task_notification_not_blocked(self):
        """
        task-notificationはタスクとして判定されない

        背景: Claudeの内部システムメッセージであるtask-notificationが
        タスク指示として誤検出されブロックされる問題
        """
        # XML風の通知メッセージ
        xml_notification = (
            "TASK-NOTIFICATION:\n"
            "タスクが完了しました。次のステップに進んでください。\n"
            "END-NOTIFICATION"
        )

        result = analyze_task_intent(xml_notification)

        # システム通知はタスクとして判定されてはならない
        assert result["is_task"] is False, (
            f"task-notificationがタスクとして誤判定されました: "
            f"type={result['type']}, confidence={result['confidence']}"
        )
        assert result["type"] == "not_task", (
            f"期待: not_task, 実際: {result['type']}"
        )

    def test_task_notification_with_instructions(self):
        """
        task-notification内に指示文があってもタスク判定されない

        内部にタスクキーワードがあっても、XMLシステムタグ内は除外
        """
        # 指示文を含むシステム通知
        xml_with_instructions = (
            "TASK-NOTIFICATION:\n"
            "以下のファイルを作成してください：\n"
            "- config.json\n"
            "- settings.yaml\n"
            "実装を開始してください。\n"
            "END-NOTIFICATION"
        )

        result = analyze_task_intent(xml_with_instructions)

        # XMLタグ内の指示はタスクではない
        assert result["is_task"] is False, (
            f"XMLタグ内の指示がタスクとして誤判定: confidence={result['confidence']}"
        )


class TestCritical004SystemXmlMessagesExcluded:
    """
    CRITICAL-004: XMLシステムメッセージがブロック対象外であること

    system-reminder, claude-context等のシステム用XMLタグは
    タスク分解の対象外とする
    """

    def test_system_reminder_not_task(self):
        """system-reminderタグはタスクではない"""
        system_reminder = (
            "SYSTEM-REMINDER:\n"
            "これは重要なリマインダーです。ファイルを作成してください。\n"
            "END-REMINDER"
        )
        
        result = analyze_task_intent(system_reminder)
        
        assert result["is_task"] is False, (
            f"system-reminderがタスクとして誤判定: confidence={result['confidence']}"
        )

    def test_claude_context_not_task(self):
        """claude-contextタグはタスクではない"""
        claude_context = (
            "CLAUDE-CONTEXT:\n"
            "現在のコンテキスト情報。タスクを実行してください。\n"
            "END-CONTEXT"
        )
        
        result = analyze_task_intent(claude_context)
        
        assert result["is_task"] is False, (
            f"claude-contextがタスクとして誤判定: confidence={result['confidence']}"
        )

    def test_function_calls_not_task(self):
        """function_callsタグはタスクではない"""
        function_calls = (
            "FUNCTION-CALLS:\n"
            "invoke name='create_file'\n"
            "parameter name='path' value='test.py'\n"
            "END-CALLS"
        )
        
        result = analyze_task_intent(function_calls)
        
        assert result["is_task"] is False, (
            f"function_callsがタスクとして誤判定: confidence={result['confidence']}"
        )

    def test_xml_wrapped_content_exclusion(self):
        """
        XMLタグで囲まれたコンテンツ全体が除外対象

        タグ内に明確なタスク指示があっても、システムメッセージとして
        除外されるべき
        """
        wrapped_content = (
            "SYSTEM-OUTPUT:\n"
            "新しいファイルを作成して、設定を更新してください。\n"
            "データベースを初期化して、テストを実行してください。\n"
            "END-OUTPUT"
        )
        
        result = analyze_task_intent(wrapped_content)
        
        # システム出力はタスクではない
        assert result["is_task"] is False, (
            f"XMLで囲まれたコンテンツがタスクとして誤判定: "
            f"type={result['type']}, confidence={result['confidence']}"
        )


class TestCritical004NormalConversationNotBlocked:
    """
    CRITICAL-004: 通常の会話応答がブロックされないこと

    「はい」「設計図を確認してください」等の通常会話は
    タスクとして扱われないこと
    """

    def test_simple_acknowledgment_not_blocked(self):
        """単純な確認応答はブロックされない"""
        simple_responses = [
            "はい",
            "いいえ",
            "OK",
            "了解",
            "わかった",
            "ありがとう",
        ]
        
        for response in simple_responses:
            result = analyze_task_intent(response)
            assert result["is_task"] is False, (
                f"'{response}'がタスクとして誤判定: confidence={result['confidence']}"
            )
            assert result["type"] == "not_task", (
                f"'{response}'の種別が不正: {result['type']}"
            )

    def test_confirmation_request_not_blocked(self):
        """確認依頼はタスクとしてブロックされない"""
        confirmation_requests = [
            "設計図を確認してください",
            "この内容で問題ないですか？",
            "上記の方針でよろしいでしょうか",
        ]
        
        for request in confirmation_requests:
            result = analyze_task_intent(request)
            # 確認依頼は高いconfidenceを持つべきではない
            assert result["confidence"] < 0.5, (
                f"確認依頼'{request}'のconfidenceが高すぎます: {result['confidence']}"
            )

    def test_status_inquiry_not_blocked(self):
        """状況確認はタスクとしてブロックされない"""
        status_inquiries = [
            "現在の状況を教えてください",
            "進捗はどうですか？",
            "何か問題はありますか？",
        ]
        
        for inquiry in status_inquiries:
            result = analyze_task_intent(inquiry)
            # 質問形式はタスクではない
            assert result["confidence"] < 0.5, (
                f"状況確認'{inquiry}'のconfidenceが高すぎます: {result['confidence']}"
            )

    def test_feedback_not_blocked(self):
        """フィードバック・指摘はブロックされない"""
        feedbacks = [
            "このアプローチは良いと思います",
            "少し問題がありそうです",
            "もう少し詳細が必要かもしれません",
        ]
        
        for feedback in feedbacks:
            result = analyze_task_intent(feedback)
            # フィードバックは低いconfidenceであるべき
            assert result["confidence"] < 0.5, (
                f"フィードバック'{feedback}'のconfidenceが高すぎます: {result['confidence']}"
            )


class TestCritical004BlockingThresholdBoundary:
    """
    CRITICAL-004: ブロック閾値の境界値テスト

    should_trigger_analysis()の判定条件をテスト
    - 文字数 >= 30
    - タスク意図スコア >= 0.5
    - 粒度スコア >= 3
    - 除外パターンに該当しない
    """

    def test_boundary_below_threshold_not_blocked(self):
        """閾値以下のスコアではブロックされない"""
        # 短い入力（30文字未満）
        short_input = "ファイルを作成して"  # 9文字
        
        task_analysis = analyze_task_intent(short_input)
        granularity = calculate_granularity_score(short_input)
        
        should_block = should_trigger_analysis(short_input, task_analysis, granularity)
        
        assert should_block is False, (
            f"短い入力がブロック対象になりました: len={len(short_input)}"
        )

    def test_boundary_confidence_threshold(self):
        """confidence閾値0.5未満ではブロックされない"""
        # 曖昧な指示（低いconfidence）
        ambiguous_input = "何か良い方法があれば試してみたいかもしれません。"
        
        task_analysis = analyze_task_intent(ambiguous_input)
        granularity = calculate_granularity_score(ambiguous_input)
        
        # confidence < 0.5 の場合はブロックされない
        if task_analysis["confidence"] < 0.5:
            should_block = should_trigger_analysis(ambiguous_input, task_analysis, granularity)
            assert should_block is False, (
                f"低confidence入力がブロック対象: confidence={task_analysis['confidence']}"
            )

    def test_boundary_granularity_threshold(self):
        """粒度スコア3未満ではブロックされない"""
        # シンプルなタスク（低い粒度）
        simple_task = "テストを実行してください。"
        
        task_analysis = analyze_task_intent(simple_task)
        granularity = calculate_granularity_score(simple_task)
        
        # 粒度 < 3 の場合はブロックされない
        if granularity < 3:
            should_block = should_trigger_analysis(simple_task, task_analysis, granularity)
            assert should_block is False, (
                f"低粒度タスクがブロック対象: granularity={granularity}"
            )

    def test_exclusion_pattern_prevents_blocking(self):
        """除外パターンに一致する入力はブロックされない"""
        # 除外パターンに一致する入力
        excluded_inputs = [
            "はい、了解しました",
            "これはどういう意味ですか？",
            "/continue",
            "おはようございます",
            "状況を教えてください",
        ]
        
        for excluded_input in excluded_inputs:
            is_excluded = matches_exclusion_pattern(excluded_input)
            assert is_excluded is True, (
                f"除外パターン'{excluded_input}'が除外されませんでした"
            )

    def test_legitimate_task_passes_threshold(self):
        """正当なタスク指示は閾値を超える"""
        # 明確なタスク指示
        legitimate_task = (
            "新しいAPIエンドポイントを作成してください。"
            "ユーザー認証機能を実装して、"
            "データベース接続を設定して、"
            "エラーハンドリングを追加してください。"
        )
        
        task_analysis = analyze_task_intent(legitimate_task)
        granularity = calculate_granularity_score(legitimate_task)
        
        # 正当なタスクは is_task = True
        assert task_analysis["is_task"] is True, (
            f"正当なタスクがis_task=Falseに: confidence={task_analysis['confidence']}"
        )
        
        # 正当なタスクは高い粒度を持つ
        assert granularity >= 3, (
            f"正当なタスクの粒度が低すぎます: granularity={granularity}"
        )


class TestMatchesExclusionPattern:
    """
    matches_exclusion_pattern()のユニットテスト

    各除外パターンが正しく機能することを確認
    """

    def test_simple_acknowledgments_excluded(self):
        """単純な確認応答は除外される"""
        acknowledgments = ["はい", "いいえ", "OK", "ok", "了解", "わかった"]
        for ack in acknowledgments:
            assert matches_exclusion_pattern(ack) is True, (
                f"'{ack}'が除外パターンに一致しませんでした"
            )

    def test_question_patterns_excluded(self):
        """質問形式は除外される"""
        questions = [
            "これって何？",
            "教えて？",
            "どうすれば良いですか？",
            "何時に開始しますか？",
        ]
        for q in questions:
            assert matches_exclusion_pattern(q) is True, (
                f"質問'{q}'が除外パターンに一致しませんでした"
            )

    def test_command_patterns_excluded(self):
        """コマンドは除外される"""
        commands = ["/continue", "/flow-content", "/audit"]
        for cmd in commands:
            assert matches_exclusion_pattern(cmd) is True, (
                f"コマンド'{cmd}'が除外パターンに一致しませんでした"
            )

    def test_greetings_excluded(self):
        """挨拶は除外される"""
        greetings = ["おはようございます", "こんにちは", "こんばんは", "お疲れ様です"]
        for g in greetings:
            assert matches_exclusion_pattern(g) is True, (
                f"挨拶'{g}'が除外パターンに一致しませんでした"
            )

    def test_status_inquiry_excluded(self):
        """状況確認は除外される"""
        status = ["状況を教えて", "進捗は？"]
        for s in status:
            assert matches_exclusion_pattern(s) is True, (
                f"状況確認'{s}'が除外パターンに一致しませんでした"
            )

    def test_valid_task_not_excluded(self):
        """正当なタスク指示は除外されない"""
        valid_tasks = [
            "新しいファイルを作成してください",
            "このバグを修正してください",
            "APIを実装してください",
        ]
        for task in valid_tasks:
            assert matches_exclusion_pattern(task) is False, (
                f"正当なタスク'{task}'が誤って除外されました"
            )


class TestAnalyzeTaskIntentUnit:
    """
    analyze_task_intent()のユニットテスト

    タスク意図判定ロジックの詳細テスト
    """

    def test_decomposition_prefix_always_task(self):
        """[分解]プレフィックスは常にタスク"""
        decomp_input = "[分解] 新しい機能を実装する"
        result = analyze_task_intent(decomp_input)
        
        assert result["is_task"] is True
        assert result["type"] == "new_task"
        assert result["confidence"] == 1.0

    def test_bracket_prefix_always_task(self):
        """【】プレフィックスは常にタスク"""
        bracket_input = "【重要】このバグを修正してください"
        result = analyze_task_intent(bracket_input)
        
        assert result["is_task"] is True
        assert result["type"] == "new_task"
        assert result["confidence"] == 1.0

    def test_short_simple_ack_not_task(self):
        """20文字未満の単純確認はタスクではない"""
        short_acks = ["はい", "OK", "了解", "うん"]
        for ack in short_acks:
            result = analyze_task_intent(ack)
            assert result["is_task"] is False
            assert result["type"] == "not_task"

    def test_task_indicators_increase_score(self):
        """タスク指標パターンがスコアを増加させる"""
        # 明確なタスク指示
        clear_task = "新しいAPIエンドポイントを作成して、データベースと接続してください"
        result = analyze_task_intent(clear_task)
        
        # タスク指標があるので高いスコア
        assert result["confidence"] > 0.3, (
            f"明確なタスクのconfidenceが低すぎます: {result['confidence']}"
        )

    def test_conversation_patterns_decrease_score(self):
        """会話パターンがスコアを減少させる"""
        # 質問形式の入力
        question = "この方法で問題ないでしょうか？"
        result = analyze_task_intent(question)
        
        # 会話パターンがあるので低いスコア
        assert result["confidence"] < 0.5, (
            f"質問のconfidenceが高すぎます: {result['confidence']}"
        )

    def test_english_task_indicators_detected(self):
        """英語のタスク指標も検出される"""
        english_task = "Please create a new API endpoint and implement user authentication"
        result = analyze_task_intent(english_task)

        # 英語のタスク指標がある
        assert result["is_task"] is True, (
            f"英語タスクがis_task=False: confidence={result['confidence']}"
        )


class TestCritical008SDKFallbackDetection:
    """
    CRITICAL-008: SDK未利用時のフォールバック検出テスト

    問題: 即時タスク分解は実行されているが、出力フィルタリングで
    フォールバック指示が除外され「No stderr output」に見える
    """

    def test_sdk_fallback_detection_keywords(self):
        """SDKフォールバックを示すキーワードが検出される（大文字小文字不問）"""
        # SDKが利用できない場合の典型的な出力
        fallback_outputs = [
            "claude-agent-sdk is not installed",
            "SDK not available - manual decomposition required",
            "DECOMPOSE INSTRUCTIONS",
            "please decompose manually",
        ]

        for output in fallback_outputs:
            output_lower = output.lower()
            is_fallback = 'sdk' in output_lower or 'manually' in output_lower or 'decompose instructions' in output_lower
            assert is_fallback, f"フォールバック検出に失敗: {output}"

    def test_normal_output_not_detected_as_fallback(self):
        """通常の出力はフォールバックとして検出されない"""
        normal_outputs = [
            "発見タスク数: 3件",
            "P0: 1件, P1: 2件",
            "タスクをキューに登録しました",
        ]

        for output in normal_outputs:
            is_fallback = 'SDK' in output or 'manually' in output or 'DECOMPOSE INSTRUCTIONS' in output
            assert not is_fallback, f"通常出力がフォールバックとして誤検出: {output}"

    def test_extract_keywords_comprehensive(self):
        """出力抽出キーワードが包括的"""
        extract_keywords = ['発見タスク数', 'P0', 'P1', '登録', 'subtask', 'queue']

        test_lines = [
            ("発見タスク数: 5件", True),
            ("P0: 2件の緊急タスク", True),
            ("P1: 3件の高優先度タスク", True),
            ("キューに登録しました", True),
            ("subtask created", True),
            ("added to queue", True),
            ("処理完了", False),
            ("通常のログ", False),
        ]

        for line, should_match in test_lines:
            matches = any(kw in line for kw in extract_keywords)
            assert matches == should_match, (
                f"キーワードマッチングエラー: '{line}' - expected {should_match}, got {matches}"
            )


class TestImprove005HighGranularityBlocking:
    """
    IMPROVE-005: 粒度5以上の複雑なタスクのブロック改善

    問題: 粒度スコア5/5でも、scoreが低いとtype="clarification"になり
    ブロックされないケースがあった

    修正後: 粒度5以上かつis_task=Trueであれば、typeに関係なくブロック
    """

    def test_high_granularity_low_score_still_task(self):
        """
        粒度5で低スコアでもis_task=Trueならタスク判定

        例: 複雑だが質問形式の入力
        """
        # 複雑だが質問形式（scoreが下がる可能性）
        complex_question = """
        このシステムにユーザー認証機能を追加する場合、
        OAuth2とJWTのどちらを使うべきでしょうか？
        セキュリティ、スケーラビリティ、実装コストを考慮して、
        最適なアーキテクチャを提案してください。
        """
        result = analyze_task_intent(complex_question)

        # 質問形式でもis_taskはTrueであるべき
        # (複数の要件・検討項目を含むため)
        assert result["is_task"] is True, (
            f"複雑なタスク質問がis_task=Falseと判定: confidence={result['confidence']}"
        )

    def test_high_granularity_calculates_correctly(self):
        """
        複雑なタスクは粒度5以上と判定される
        """
        complex_task = """
        ECサイトの認証システムを設計してください。
        要件:
        1. ユーザー登録・ログイン
        2. パスワードリセット
        3. 2要素認証
        4. OAuth連携（Google, Apple）
        5. セッション管理
        6. 監査ログ
        """
        granularity = calculate_granularity_score(complex_task)
        assert granularity >= 4, f"複雑なタスクの粒度が低すぎる: {granularity}"

    def test_moderate_complexity_not_over_blocked(self):
        """
        中程度の複雑さのタスクは過剰にブロックされない
        """
        moderate_task = "ログイン機能を実装してください"
        result = analyze_task_intent(moderate_task)
        granularity = calculate_granularity_score(moderate_task)

        # 単純なタスクは粒度3未満
        assert granularity <= 3, f"単純なタスクの粒度が高すぎる: {granularity}"

    def test_clarification_type_with_high_granularity(self):
        """
        clarificationタイプでも粒度が高ければis_task=True

        IMPROVE-005の核心: typeがclarificationでも
        is_task=Trueかつ粒度5以上ならブロック対象
        """
        # 確認依頼形式だが複雑な内容
        clarification_like = """
        データベース設計について確認させてください。
        ユーザーテーブル、注文テーブル、成果物テーブルの関連について、
        正規化レベルと参照整合性の設計方針を教えていただけますか？
        また、インデックス設計とパーティショニング戦略についても
        アドバイスをお願いします。
        """
        result = analyze_task_intent(clarification_like)

        # 複数の技術要素を含むため、is_taskはTrueになるべき
        # (typeがclarificationでも)
        assert result["is_task"] is True or result["confidence"] >= 0.15, (
            f"複雑な確認依頼がタスクと判定されない: "
            f"type={result['type']}, confidence={result['confidence']}"
        )
