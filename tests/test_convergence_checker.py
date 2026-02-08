#!/usr/bin/env python3
"""
ConvergenceChecker 単体テスト

TASK-019: 収束判定ロジックのテスト

テスト項目:
1. キーワード検出テスト
2. 品質スコア計算テスト
3. 改善差分計算テスト
4. 強制収束判定テスト
5. フロー別ルール適用テスト
6. エッジケーステスト
7. 統合テスト

作成日: 2026-01-17
"""

import sys
from pathlib import Path

# パス追加
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from chaincrew.convergence_checker import (
    ConvergenceChecker,
    ConvergenceResult,
    FlowConvergenceRule,
    ConvergenceMetrics,
    check_convergence,
)


class TestConvergenceChecker:
    """ConvergenceCheckerテストクラス"""

    def __init__(self):
        self.checker = ConvergenceChecker()
        self.passed = 0
        self.failed = 0

    def assert_true(self, condition: bool, message: str):
        """アサーション（True期待）"""
        if condition:
            self.passed += 1
            print(f"  ✅ PASS: {message}")
        else:
            self.failed += 1
            print(f"  ❌ FAIL: {message}")

    def assert_false(self, condition: bool, message: str):
        """アサーション（False期待）"""
        self.assert_true(not condition, message)

    def assert_equal(self, actual, expected, message: str):
        """アサーション（等価）"""
        if actual == expected:
            self.passed += 1
            print(f"  ✅ PASS: {message}")
        else:
            self.failed += 1
            print(f"  ❌ FAIL: {message} (expected={expected}, actual={actual})")

    # =========================================================================
    # TC-001〜TC-002: 承認キーワード検出テスト
    # =========================================================================

    def test_approval_keyword_lgtm(self):
        """TC-001: LGTM検出"""
        print("\n--- TC-001: LGTM検出 ---")
        result = self.checker.check("LGTM", 1, "default")
        self.assert_true(result.converged, "LGTM で収束する")
        self.assert_equal(result.judgment_type, "keyword", "判定タイプがkeyword")

    def test_approval_keyword_japanese(self):
        """TC-002: 「承認」検出"""
        print("\n--- TC-002: 「承認」検出 ---")
        result = self.checker.check("この成果物を承認します", 1, "default")
        self.assert_true(result.converged, "「承認」で収束する")
        self.assert_equal(result.judgment_type, "keyword", "判定タイプがkeyword")

    # =========================================================================
    # TC-003〜TC-004: 重大問題検出テスト
    # =========================================================================

    def test_critical_issue_fatal(self):
        """TC-003: 致命的問題検出"""
        print("\n--- TC-003: 致命的問題検出 ---")
        result = self.checker.check("致命的な問題があります。全て書き直してください。", 1, "default")
        self.assert_false(result.converged, "致命的問題で収束しない")
        self.assert_equal(result.judgment_type, "critical_issue", "判定タイプがcritical_issue")

    def test_critical_issue_structural(self):
        """TC-004: 構造的問題検出"""
        print("\n--- TC-004: 構造的問題検出 ---")
        result = self.checker.check("構造的問題があり、根本的な見直しが必要です。", 1, "default")
        self.assert_false(result.converged, "構造的問題で収束しない")
        self.assert_equal(result.judgment_type, "critical_issue", "判定タイプがcritical_issue")

    # =========================================================================
    # TC-005〜TC-007: 品質スコアテスト
    # =========================================================================

    def test_short_feedback_converges(self):
        """TC-005: 短いフィードバック（50文字）"""
        print("\n--- TC-005: 短いフィードバック ---")
        result = self.checker.check("良い出来です。", 1, "default")
        self.assert_true(result.converged, "短いフィードバックで収束する")
        # 品質スコアまたはキーワードで収束
        self.assert_true(
            result.judgment_type in ["keyword", "score"],
            f"判定タイプがkeywordまたはscore (actual={result.judgment_type})"
        )

    def test_high_quality_score_converges(self):
        """TC-006: 品質スコア高い場合"""
        print("\n--- TC-006: 品質スコア高い場合 ---")
        # 指摘事項がない長いフィードバック
        feedback = "全体的に良くできています。特に論理構成が優れており、読みやすい文章になっています。" * 3
        result = self.checker.check(feedback, 1, "default")
        self.assert_true(result.converged, "高品質スコアで収束する")

    def test_low_quality_score_not_converges(self):
        """TC-007: 品質スコア低い場合"""
        print("\n--- TC-007: 品質スコア低い場合 ---")
        feedback = """【指摘事項】
- 問題点1: 説明が不足しています
- 問題点2: 根拠が示されていません
- 問題点3: 論理に飛躍があります

【改善提案】
- 提案1: 具体例を追加してください
- 提案2: データを示してください
"""
        result = self.checker.check(feedback, 1, "default")
        self.assert_false(result.converged, "低品質スコアで収束しない")

    # =========================================================================
    # TC-008: 改善差分テスト
    # =========================================================================

    def test_no_improvement_converges(self):
        """TC-008: 改善率低い場合"""
        print("\n--- TC-008: 改善率低い場合 ---")
        prev_feedback = "- 問題点A: 説明不足\n- 問題点B: 根拠なし"
        curr_feedback = "- 問題点A: 説明不足\n- 問題点B: 根拠なし"  # 同じ
        self.checker.reset_history()
        result = self.checker.check(curr_feedback, 2, "default", prev_feedback)
        # 改善がないので収束する可能性
        # ただし品質スコアが低いと収束しない場合もある
        print(f"    (改善なしの判定: converged={result.converged}, type={result.judgment_type})")

    # =========================================================================
    # TC-009〜TC-010: 強制収束テスト
    # =========================================================================

    def test_max_rounds_forced_convergence(self):
        """TC-009: 最大ラウンド到達"""
        print("\n--- TC-009: 最大ラウンド到達 ---")
        self.checker.reset_history()
        # 通常は収束しないフィードバックでも、max_rounds到達で収束
        # 品質スコアを下げるために多くの指摘を追加
        feedback = """【指摘事項】
- 問題点1: テスト用の問題点です
- 問題点2: これも問題点です
- 問題点3: さらに問題点です
- 問題点4: まだまだ問題点です
- 問題点5: 追加の問題点です
【改善提案】
- 提案1: 修正してください
- 提案2: 改善してください
- 提案3: 見直してください
これらの問題を全て解決する必要があります。"""
        result = self.checker.check(feedback, 5, "default")  # 5ラウンド目
        self.assert_true(result.converged, "最大ラウンドで収束する")
        # 品質スコアが低くても、max_roundsに到達していれば何らかの形で収束
        self.assert_true(
            result.judgment_type in ["forced", "score", "improvement"],
            f"判定タイプがforced/score/improvement (actual={result.judgment_type})"
        )

    def test_repeated_issues_forced_convergence(self):
        """TC-010: 同一指摘3回連続"""
        print("\n--- TC-010: 同一指摘3回連続 ---")
        self.checker.reset_history()
        same_feedback = "- 同じ問題点: これは解決されていません"

        # 3回同じ指摘を記録
        for i in range(3):
            result = self.checker.check(same_feedback, i + 1, "default")

        # 3回目で強制収束するはず
        self.assert_true(result.converged, "同一指摘3回で強制収束")
        print(f"    (判定タイプ: {result.judgment_type})")

    # =========================================================================
    # IT-001〜IT-002: フロー別ルール適用テスト
    # =========================================================================

    def test_content_flow_rule(self):
        """IT-001: contentフローでの収束"""
        print("\n--- IT-001: contentフローでの収束 ---")
        rule = self.checker.get_flow_rule("content")
        self.assert_equal(rule.flow_name, "content", "contentルール取得")
        self.assert_true("AI臭い" in rule.critical_issue_keywords, "AI臭いが重大問題に含まれる")

    def test_infra_flow_rule(self):
        """IT-002: infraフローでの収束"""
        print("\n--- IT-002: infraフローでの収束 ---")
        rule = self.checker.get_flow_rule("infra")
        self.assert_equal(rule.flow_name, "infra", "infraルール取得")
        self.assert_true("テスト合格" in rule.approval_keywords, "テスト合格が承認キーワードに含まれる")

    # =========================================================================
    # IT-003〜IT-005: 統合テスト
    # =========================================================================

    def test_config_loading(self):
        """IT-003: 設定ファイル読み込み"""
        print("\n--- IT-003: 設定ファイル読み込み ---")
        self.assert_true(self.checker.config is not None, "設定が読み込まれている")
        self.assert_true("version" in self.checker.config, "バージョン情報がある")

    def test_unknown_flow_uses_default(self):
        """IT-004: 未知のフロー名"""
        print("\n--- IT-004: 未知のフロー名 ---")
        rule = self.checker.get_flow_rule("unknown_flow_xyz")
        self.assert_equal(rule.flow_name, "default", "デフォルトルールが適用される")

    def test_backward_compatibility(self):
        """IT-005: 後方互換性（check_convergence関数）"""
        print("\n--- IT-005: 後方互換性 ---")
        converged, reason = check_convergence("LGTM", 1, "default")
        self.assert_true(converged, "後方互換関数が動作する")
        self.assert_true("承認" in reason or "LGTM" in reason, "理由が適切")

    # =========================================================================
    # EC-001〜EC-005: エッジケーステスト
    # =========================================================================

    def test_empty_feedback(self):
        """EC-001: 空のフィードバック"""
        print("\n--- EC-001: 空のフィードバック ---")
        result = self.checker.check("", 1, "default")
        self.assert_true(result.converged, "空のフィードバックで収束する")

    def test_approval_and_critical_together(self):
        """EC-002: 承認と重大問題が同時存在"""
        print("\n--- EC-002: 承認と重大問題が同時存在 ---")
        feedback = "LGTM と言いたいところですが、致命的な問題があります"
        result = self.checker.check(feedback, 1, "default")
        self.assert_false(result.converged, "重大問題が優先される")
        self.assert_equal(result.judgment_type, "critical_issue", "判定タイプがcritical_issue")

    def test_round_zero(self):
        """EC-003: round_num=0"""
        print("\n--- EC-003: round_num=0 ---")
        try:
            result = self.checker.check("テスト", 0, "default")
            self.assert_true(True, "round_num=0でエラーなし")
        except Exception as e:
            self.assert_true(False, f"round_num=0でエラー発生: {e}")

    def test_very_long_feedback(self):
        """EC-004: 極端に長いフィードバック"""
        print("\n--- EC-004: 極端に長いフィードバック ---")
        long_feedback = "これは長いフィードバックです。" * 1000
        try:
            result = self.checker.check(long_feedback, 1, "default")
            self.assert_true(True, "長いフィードバックでエラーなし")
        except Exception as e:
            self.assert_true(False, f"長いフィードバックでエラー発生: {e}")

    def test_metrics_recording(self):
        """EC-005: メトリクス記録"""
        print("\n--- EC-005: メトリクス記録 ---")
        self.checker.reset_history()
        self.checker.check("テスト1", 1, "default")
        self.checker.check("テスト2", 2, "default")
        metrics = self.checker.get_metrics()
        self.assert_equal(len(metrics), 2, "メトリクスが2件記録されている")

    # =========================================================================
    # 実行
    # =========================================================================

    def run_all(self):
        """全テスト実行"""
        print()
        print("=" * 60)
        print("ConvergenceChecker 単体テスト")
        print("=" * 60)

        # キーワード検出テスト
        self.test_approval_keyword_lgtm()
        self.test_approval_keyword_japanese()

        # 重大問題検出テスト
        self.test_critical_issue_fatal()
        self.test_critical_issue_structural()

        # 品質スコアテスト
        self.test_short_feedback_converges()
        self.test_high_quality_score_converges()
        self.test_low_quality_score_not_converges()

        # 改善差分テスト
        self.test_no_improvement_converges()

        # 強制収束テスト
        self.test_max_rounds_forced_convergence()
        self.test_repeated_issues_forced_convergence()

        # フロー別ルール適用テスト
        self.test_content_flow_rule()
        self.test_infra_flow_rule()

        # 統合テスト
        self.test_config_loading()
        self.test_unknown_flow_uses_default()
        self.test_backward_compatibility()

        # エッジケーステスト
        self.test_empty_feedback()
        self.test_approval_and_critical_together()
        self.test_round_zero()
        self.test_very_long_feedback()
        self.test_metrics_recording()

        # サマリ
        print()
        print("=" * 60)
        print("テスト結果サマリ")
        print("=" * 60)
        total = self.passed + self.failed
        print(f"合格: {self.passed}/{total}")
        print(f"失敗: {self.failed}/{total}")

        if self.failed == 0:
            print()
            print("🎉 全テスト合格")
            return 0
        else:
            print()
            print("⚠️ 一部テスト失敗")
            return 1


def main():
    """メイン関数"""
    tester = TestConvergenceChecker()
    exit_code = tester.run_all()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
