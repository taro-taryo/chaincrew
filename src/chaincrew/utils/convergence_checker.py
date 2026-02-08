#!/usr/bin/env python3
"""
ConvergenceChecker - 収束判定ロジック

TASK-019: レビューサイクルの収束判定を体系化

機能:
1. フロー別の収束条件判定
2. 多段階判定（キーワード → スコア → 改善差分 → 強制収束）
3. メトリクス記録
4. 設定外部化（config/convergence-rules.json）

作成日: 2026-01-17
"""

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


# =============================================================================
# データクラス定義
# =============================================================================

@dataclass
class ConvergenceResult:
    """収束判定結果"""
    converged: bool
    reason: str
    confidence: float  # 0.0-1.0
    judgment_type: str  # "keyword" | "score" | "improvement" | "forced" | "critical_issue"
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class FlowConvergenceRule:
    """フロー別収束ルール"""
    flow_name: str
    approval_keywords: List[str]
    critical_issue_keywords: List[str]
    quality_threshold: float = 0.7
    min_feedback_length: int = 100
    max_rounds: int = 5
    repeated_issue_threshold: int = 3
    improvement_threshold: float = 0.1
    weights: Dict[str, float] = field(default_factory=lambda: {
        "keyword": 1.0,
        "score": 0.5,
        "improvement": 0.3,
    })
    additional_checks: Dict[str, bool] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, flow_name: str, data: Dict[str, Any]) -> "FlowConvergenceRule":
        """辞書からFlowConvergenceRuleを生成"""
        return cls(
            flow_name=flow_name,
            approval_keywords=data.get("approval_keywords", []),
            critical_issue_keywords=data.get("critical_issue_keywords", []),
            quality_threshold=data.get("quality_threshold", 0.7),
            min_feedback_length=data.get("min_feedback_length", 100),
            max_rounds=data.get("max_rounds", 5),
            repeated_issue_threshold=data.get("repeated_issue_threshold", 3),
            improvement_threshold=data.get("improvement_threshold", 0.1),
            weights=data.get("weights", {"keyword": 1.0, "score": 0.5, "improvement": 0.3}),
            additional_checks=data.get("additional_checks", {}),
        )


@dataclass
class ConvergenceMetrics:
    """収束メトリクス"""
    round_number: int
    feedback: str
    feedback_length: int
    quality_score: float
    improvement_score: float
    repeated_issues: int
    judgment_type: str
    converged: bool
    timestamp: str


# =============================================================================
# メインクラス
# =============================================================================

class ConvergenceChecker:
    """
    収束判定チェッカー

    レビューサイクルの収束判定を行う。
    フロー別に最適化された判定ルールを適用し、
    多段階の判定プロセスを経て収束/非収束を決定する。

    判定順序:
    1. 重大問題検出 → 収束しない
    2. 承認キーワード検出 → 収束
    3. 品質スコア計算 → 閾値超過で収束
    4. 改善差分チェック → 改善なしで収束
    5. 強制収束判定 → max_rounds or repeated_issue
    """

    def __init__(self, config_path: Optional[Path] = None):
        """
        初期化

        Args:
            config_path: 設定ファイルパス（省略時はデフォルトパス）
        """
        self.config_path = config_path or self._get_default_config_path()
        self.config = self._load_config()
        self.flow_rules: Dict[str, FlowConvergenceRule] = {}
        self.history: List[ConvergenceMetrics] = []
        self._init_flow_rules()

    def _get_default_config_path(self) -> Path:
        """デフォルト設定ファイルパスを取得"""
        return Path(__file__).parent.parent.parent / "config" / "convergence-rules.json"

    def _load_config(self) -> Dict[str, Any]:
        """設定ファイルを読み込む"""
        if self.config_path.exists():
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"設定ファイル読み込み失敗: {e}、デフォルト設定を使用")
        return self._get_default_config()

    def _get_default_config(self) -> Dict[str, Any]:
        """デフォルト設定を返す"""
        return {
            "version": "1.0.0",
            "default": {
                "approval_keywords": ["LGTM", "承認", "問題なし", "修正不要", "完成", "OK"],
                "critical_issue_keywords": ["致命的", "構造的問題", "全面的に書き直し", "根本的に間違い", "要件を満たしていない"],
                "quality_threshold": 0.7,
                "min_feedback_length": 100,
                "max_rounds": 5,
                "repeated_issue_threshold": 3,
                "improvement_threshold": 0.1,
                "weights": {"keyword": 1.0, "score": 0.5, "improvement": 0.3},
            },
            "flows": {},
        }

    def _init_flow_rules(self) -> None:
        """フロー別ルールを初期化"""
        # デフォルトルール
        default_data = self.config.get("default", {})
        self.default_rule = FlowConvergenceRule.from_dict("default", default_data)

        # フロー別ルール
        flows_data = self.config.get("flows", {})
        for flow_name, flow_data in flows_data.items():
            # デフォルトをベースにフロー固有設定をマージ
            merged_data = {**default_data, **flow_data}
            self.flow_rules[flow_name] = FlowConvergenceRule.from_dict(flow_name, merged_data)

    def get_flow_rule(self, flow: str) -> FlowConvergenceRule:
        """フロー別ルールを取得"""
        return self.flow_rules.get(flow, self.default_rule)

    def check(
        self,
        feedback: str,
        round_num: int,
        flow: str = "default",
        prev_feedback: Optional[str] = None,
    ) -> ConvergenceResult:
        """
        収束判定を実行

        Args:
            feedback: レビュアーのフィードバック
            round_num: 現在のラウンド番号
            flow: フロー名
            prev_feedback: 前回のフィードバック（改善差分計算用）

        Returns:
            ConvergenceResult: 判定結果
        """
        rule = self.get_flow_rule(flow)

        # Step 1: 重大問題検出
        has_critical = self._check_critical_issues(feedback, rule)
        if has_critical:
            result = ConvergenceResult(
                converged=False,
                reason=f"重大な問題検出",
                confidence=1.0,
                judgment_type="critical_issue",
                details={"critical_keyword_found": True},
            )
            self._record_metrics(feedback, round_num, 0.0, 0.0, 0, result)
            return result

        # Step 2: 承認キーワードチェック
        approved, approval_keyword = self._check_approval_keywords(feedback, rule)
        if approved:
            result = ConvergenceResult(
                converged=True,
                reason=f"Reviewer承認: {approval_keyword}",
                confidence=1.0,
                judgment_type="keyword",
                details={"approval_keyword": approval_keyword},
            )
            self._record_metrics(feedback, round_num, 1.0, 1.0, 0, result)
            return result

        # Step 3: 品質スコア計算
        quality_score = self._calculate_quality_score(feedback, rule)
        if quality_score >= rule.quality_threshold:
            result = ConvergenceResult(
                converged=True,
                reason=f"品質スコア達成: {quality_score:.2f}",
                confidence=quality_score,
                judgment_type="score",
                details={"quality_score": quality_score, "threshold": rule.quality_threshold},
            )
            self._record_metrics(feedback, round_num, quality_score, 0.0, 0, result)
            return result

        # Step 4: 改善差分チェック
        improvement_score = self._calculate_improvement_score(prev_feedback, feedback)
        if improvement_score < rule.improvement_threshold:
            result = ConvergenceResult(
                converged=True,
                reason=f"改善余地なし: 改善率{improvement_score:.2f}",
                confidence=0.6,
                judgment_type="improvement",
                details={"improvement_score": improvement_score, "threshold": rule.improvement_threshold},
            )
            self._record_metrics(feedback, round_num, quality_score, improvement_score, 0, result)
            return result

        # Step 5: 強制収束判定
        forced, force_reason = self._check_forced_convergence(round_num, rule)
        if forced:
            # QAフローは強制収束なし（additional_checksで制御）
            if rule.additional_checks.get("no_forced_convergence", False):
                pass  # 強制収束しない
            else:
                result = ConvergenceResult(
                    converged=True,
                    reason=force_reason,
                    confidence=0.4,
                    judgment_type="forced",
                    details={"force_reason": force_reason, "round_num": round_num},
                )
                repeated = self._count_repeated_issues()
                self._record_metrics(feedback, round_num, quality_score, improvement_score, repeated, result)
                return result

        # 収束しない
        result = ConvergenceResult(
            converged=False,
            reason="改善点あり",
            confidence=0.0,
            judgment_type="none",
            details={
                "quality_score": quality_score,
                "improvement_score": improvement_score,
                "round_num": round_num,
            },
        )
        self._record_metrics(feedback, round_num, quality_score, improvement_score, 0, result)
        return result

    def _check_critical_issues(self, feedback: str, rule: FlowConvergenceRule) -> bool:
        """重大問題キーワードの検出"""
        for keyword in rule.critical_issue_keywords:
            if keyword in feedback:
                logger.info(f"[ConvergenceChecker] 重大問題検出: {keyword}")
                return True
        return False

    def _check_approval_keywords(
        self, feedback: str, rule: FlowConvergenceRule
    ) -> Tuple[bool, str]:
        """承認キーワードの検出"""
        feedback_lower = feedback.lower()
        for keyword in rule.approval_keywords:
            if keyword.lower() in feedback_lower:
                return True, keyword
        return False, ""

    def _calculate_quality_score(self, feedback: str, rule: FlowConvergenceRule) -> float:
        """
        Calculate quality score from feedback content

        Score calculation logic:
        - Base score: 1.0
        - Deduct for issue count (cap score at 0.5 if any issue found)
        - Deduct for improvement suggestions
        - Bonus for short feedback (only if no issues detected)
        """
        score = 1.0
        feedback_lower = feedback.lower()
        has_issues = False

        # Issue patterns - deduct points (both Japanese and English)
        issue_patterns = [
            r"【指摘事項】",
            r"- 問題点\d*:",
            r"・.+が不足",
            r"修正が必要",
            r"改善すべき",
            r"不十分",
            # English patterns
            r"please fix",
            r"needs? (to be )?(fix|change|update|improve|revis)",
            r"issue[s]?",
            r"problem[s]?",
            r"error[s]?",
            r"incorrect",
            r"missing",
            r"should be",
            r"must be",
            r"not (correct|right|good|proper)",
        ]
        for pattern in issue_patterns:
            matches = re.findall(pattern, feedback_lower, re.IGNORECASE)
            if matches:
                has_issues = True
                score -= len(matches) * 0.2

        # Improvement suggestion patterns - deduct points
        improvement_patterns = [
            r"【改善提案】",
            r"- 提案\d*:",
            r"〜すべき",
            r"〜してください",
            r"検討してください",
            # English patterns
            r"suggest(ion)?",
            r"recommend",
            r"consider",
            r"please (add|remove|change|update)",
            r"would be better",
            r"should (add|remove|change|consider)",
        ]
        for pattern in improvement_patterns:
            matches = re.findall(pattern, feedback_lower, re.IGNORECASE)
            if matches:
                has_issues = True
                score -= len(matches) * 0.1

        # If any issues detected, cap score below threshold
        if has_issues:
            score = min(score, 0.5)

        # Short feedback bonus (only if no issues detected)
        if len(feedback.strip()) < rule.min_feedback_length and not has_issues:
            score += 0.3

        return max(0.0, min(1.0, score))

    def _calculate_improvement_score(
        self, prev_feedback: Optional[str], curr_feedback: str
    ) -> float:
        """
        前回からの改善率を計算

        Returns:
            float: 改善率（0.0-1.0）
                   1.0 = 完全に改善（または初回）
                   0.0 = 全く改善なし
        """
        if not prev_feedback:
            return 1.0  # 初回は最大改善

        prev_issues = self._extract_issues(prev_feedback)
        curr_issues = self._extract_issues(curr_feedback)

        if not prev_issues:
            return 1.0

        # 解決された指摘の割合
        resolved = prev_issues - curr_issues
        improvement_rate = len(resolved) / len(prev_issues) if prev_issues else 1.0

        return improvement_rate

    def _extract_issues(self, feedback: str) -> Set[str]:
        """フィードバックから指摘事項を抽出"""
        issues = set()

        # 箇条書きの指摘を抽出
        patterns = [
            r"- (.+?)(?:\n|$)",
            r"・(.+?)(?:\n|$)",
            r"\d+\. (.+?)(?:\n|$)",
        ]
        for pattern in patterns:
            matches = re.findall(pattern, feedback)
            for match in matches:
                # 正規化して追加（小文字化、前後空白除去）
                normalized = match.strip().lower()[:50]  # 最初の50文字で比較
                if normalized:
                    issues.add(normalized)

        return issues

    def _check_forced_convergence(
        self, round_num: int, rule: FlowConvergenceRule
    ) -> Tuple[bool, str]:
        """強制収束条件のチェック"""
        # 最大ラウンド到達
        if round_num >= rule.max_rounds:
            return True, f"最大ラウンド数({rule.max_rounds})到達"

        # 同一指摘の繰り返し検出
        if len(self.history) >= rule.repeated_issue_threshold:
            recent = self.history[-rule.repeated_issue_threshold:]
            main_issues = [self._extract_main_issue(h.feedback) for h in recent]
            if len(set(main_issues)) == 1 and main_issues[0]:  # 全て同じ指摘
                return True, f"同一指摘{rule.repeated_issue_threshold}回連続（過剰設計防止）"

        return False, ""

    def _extract_main_issue(self, feedback: str) -> str:
        """フィードバックから主要な指摘を抽出"""
        issues = self._extract_issues(feedback)
        if issues:
            return sorted(issues)[0]  # 最初の指摘を主要とする
        return ""

    def _count_repeated_issues(self) -> int:
        """同一指摘の連続回数をカウント"""
        if len(self.history) < 2:
            return 0

        current_issue = self._extract_main_issue(self.history[-1].feedback) if self.history else ""
        count = 0

        for h in reversed(self.history):
            if self._extract_main_issue(h.feedback) == current_issue:
                count += 1
            else:
                break

        return count

    def _record_metrics(
        self,
        feedback: str,
        round_num: int,
        quality_score: float,
        improvement_score: float,
        repeated_issues: int,
        result: ConvergenceResult,
    ) -> None:
        """メトリクスを記録"""
        metrics = ConvergenceMetrics(
            round_number=round_num,
            feedback=feedback,
            feedback_length=len(feedback),
            quality_score=quality_score,
            improvement_score=improvement_score,
            repeated_issues=repeated_issues,
            judgment_type=result.judgment_type,
            converged=result.converged,
            timestamp=datetime.now().isoformat(),
        )
        self.history.append(metrics)
        logger.debug(f"[ConvergenceChecker] メトリクス記録: round={round_num}, converged={result.converged}")

    def get_metrics(self) -> List[ConvergenceMetrics]:
        """メトリクス履歴を取得"""
        return self.history.copy()

    def reset_history(self) -> None:
        """履歴をリセット"""
        self.history.clear()


# =============================================================================
# シングルトンインスタンス
# =============================================================================

_global_checker: Optional[ConvergenceChecker] = None


def get_convergence_checker(config_path: Optional[Path] = None) -> ConvergenceChecker:
    """グローバルConvergenceCheckerを取得"""
    global _global_checker
    if _global_checker is None:
        _global_checker = ConvergenceChecker(config_path)
    return _global_checker


# =============================================================================
# 後方互換性のためのユーティリティ関数
# =============================================================================

def check_convergence(
    feedback: str,
    round_num: int = 1,
    flow: str = "default",
    prev_feedback: Optional[str] = None,
) -> Tuple[bool, str]:
    """
    収束判定（後方互換性用関数）

    既存のDualInstanceExecutor._check_convergence()と同じインターフェースを提供

    Args:
        feedback: レビュアーのフィードバック
        round_num: 現在のラウンド番号
        flow: フロー名
        prev_feedback: 前回のフィードバック

    Returns:
        tuple[bool, str]: (収束したか, 理由)
    """
    checker = get_convergence_checker()
    result = checker.check(feedback, round_num, flow, prev_feedback)
    return result.converged, result.reason


# =============================================================================
# テスト用メイン
# =============================================================================

if __name__ == "__main__":
    # 簡易テスト
    print("ConvergenceChecker 簡易テスト")
    print("=" * 60)

    checker = ConvergenceChecker()

    test_cases = [
        ("LGTM", 1, "default"),
        ("承認します。問題ありません。", 1, "content"),
        ("致命的な問題があります。", 1, "infra"),
        ("短い", 1, "default"),
        ("【指摘事項】\n- 問題点1: 説明が不足\n- 問題点2: 根拠がない", 1, "research"),
    ]

    for feedback, round_num, flow in test_cases:
        result = checker.check(feedback, round_num, flow)
        status = "✅ 収束" if result.converged else "❌ 非収束"
        print(f"{status} | {feedback[:30]}... | {result.reason} | conf={result.confidence:.2f}")

    print()
    print("テスト完了")
