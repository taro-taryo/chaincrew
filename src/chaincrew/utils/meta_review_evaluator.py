"""
ChainCrew v3.23.0 - Meta-Review Evaluator

8軸評価システムによるレビュー品質スコアリング機能。
設計書: /docs/designs/meta-reviewer-evaluation-criteria.md

タスクID: TASK-041
作成日: 2026-01-17

機能:
- 8軸評価スコアリング
- 過剰指摘検出
- 不十分指摘検出
- 収束判定決定木
"""

import re
import json
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict, Any, Set, Tuple
from dataclasses import dataclass, field
from collections import Counter

from chaincrew.paths import get_project_root

logger = logging.getLogger(__name__)


# =============================================================================
# 定数
# =============================================================================

BASE_PATH = get_project_root()
CONFIG_PATH = BASE_PATH / "config" / "rules" / "meta-reviewer.json"


# =============================================================================
# データクラス
# =============================================================================

@dataclass
class QualityScore:
    """レビュー品質スコア"""
    total: int
    max: int = 16
    breakdown: Dict[str, int] = field(default_factory=dict)
    weighted_score: float = 0.0  # 0.0-1.0


@dataclass
class ExcessiveDetection:
    """過剰指摘検出結果"""
    detected: bool
    pattern: Optional[str] = None
    affected_issues: List[Dict[str, Any]] = field(default_factory=list)
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class InsufficientDetection:
    """不十分指摘検出結果"""
    detected: bool
    pattern: Optional[str] = None
    missing_perspectives: List[str] = field(default_factory=list)
    required_checks: List[str] = field(default_factory=list)
    action: Optional[str] = None


@dataclass
class ConvergenceDecision:
    """収束判定結果"""
    decision: str  # "converged" | "continue" | "force_converged"
    convergence_type: Optional[str] = None
    reason: str = ""
    remaining_issues: List[Any] = field(default_factory=list)
    filtered_issues: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class MetaEvaluationResult:
    """Meta-Review評価結果"""
    quality_score: QualityScore
    excessive_detection: ExcessiveDetection
    insufficient_detection: InsufficientDetection
    convergence_decision: ConvergenceDecision
    reviewer_evaluation: str  # "adequate" | "excessive" | "insufficient"
    timestamp: str = ""


# =============================================================================
# パターン定義
# =============================================================================

# スコープ逸脱パターン
SCOPE_DEVIATION_PATTERNS = {
    'future_proofing': {
        'patterns': [
            r'将来的に.*追加',
            r'今後の拡張.*考え',
            r'いつか.*使う',
        ],
        'severity': 'high',
        'message': '将来の仮定的要件への対応要求',
    },
    'unnecessary_generalization': {
        'patterns': [
            r'汎用(的)?に',
            r'他のケースにも対応',
            r'拡張性.*考え',
        ],
        'severity': 'high',
        'message': '不要な汎用化要求',
    },
    'scope_expansion': {
        'patterns': [
            r'ついでに',
            r'せっかくなので',
            r'〜も追加',
        ],
        'severity': 'medium',
        'message': 'スコープ外機能の追加要求',
    },
    'perfectionism': {
        'patterns': [
            r'完璧',
            r'全パターン.*カバー',
            r'念のため',
            r'100%',
        ],
        'severity': 'medium',
        'message': '完璧主義的指摘',
    },
}

# 主観的好みパターン
SUBJECTIVE_PREFERENCE_PATTERNS = {
    'style_preference': {
        'patterns': [
            r'変数名.*〜の方が',
            r'命名.*好み',
            r'こう書いた方が',
        ],
        'severity': 'medium',
        'message': '個人的なスタイルの強制',
    },
    'structure_preference': {
        'patterns': [
            r'この書き方より',
            r'こちらの構造.*良い',
            r'個人的には',
        ],
        'severity': 'medium',
        'message': '構造への主観的好み',
    },
    'verbosity_sensitivity': {
        'patterns': [
            r'長すぎる',
            r'冗長',
            r'もっと短く',
        ],
        'severity': 'low',
        'message': '冗長性への過敏',
    },
}

# 安易な承認パターン
HASTY_APPROVAL_PATTERNS = {
    'formal_review': {
        'patterns': [
            r'^特に問題(なし|ありません)$',
            r'^LGTM$',
            r'^OK$',
        ],
        'severity': 'medium',
    },
}


# =============================================================================
# 8軸スコアリング関数
# =============================================================================

def score_specificity(feedback: str) -> int:
    """
    具体性スコア
    2点: 問題箇所特定+具体的修正案
    1点: 問題箇所特定のみ
    0点: 曖昧な指摘
    """
    specific_patterns = [
        r'「.+」を「.+」に',
        r'セクション.+の.+を.+に変更',
        r'行\d+.+修正',
        r'具体的には.+すべき',
    ]

    vague_patterns = [
        r'全体的に',
        r'もう少し',
        r'改善が必要$',
        r'見直すべき$',
    ]

    specific_count = sum(1 for p in specific_patterns if re.search(p, feedback))
    vague_count = sum(1 for p in vague_patterns if re.search(p, feedback))

    if specific_count >= 2 and vague_count == 0:
        return 2
    elif specific_count >= 1 or vague_count <= 1:
        return 1
    else:
        return 0


def score_evidence_based(feedback: str) -> int:
    """
    根拠性スコア
    2点: 要件/仕様を明示的に引用
    1点: 暗黙的根拠
    0点: 個人の好み
    """
    explicit_evidence = [
        r'要件(定義書|仕様)',
        r'条項\d',
        r'ベストプラクティス',
        r'CLAUDE\.md',
        r'設計書',
        r'規約',
    ]

    subjective_patterns = [
        r'個人的には',
        r'好みですが',
        r'私は.*思う',
        r'なんとなく',
    ]

    explicit_count = sum(1 for p in explicit_evidence if re.search(p, feedback, re.IGNORECASE))
    subjective_count = sum(1 for p in subjective_patterns if re.search(p, feedback))

    if explicit_count >= 1 and subjective_count == 0:
        return 2
    elif subjective_count >= 2:
        return 0
    else:
        return 1


def score_prioritization(feedback: str) -> int:
    """
    優先度付けスコア
    2点: 重大/中程度/軽微を明確に分類
    1点: 部分的に優先度を示す
    0点: 全ての指摘を同等に扱う
    """
    priority_markers = {
        'critical': [r'■\s*重大', r'致命的', r'critical', r'必須対応'],
        'major': [r'■\s*中程度', r'major', r'推奨'],
        'minor': [r'■\s*軽微', r'minor', r'任意', r'あれば良い'],
    }

    found_levels = set()
    for level, patterns in priority_markers.items():
        if any(re.search(p, feedback, re.IGNORECASE) for p in patterns):
            found_levels.add(level)

    if len(found_levels) >= 2:
        return 2
    elif len(found_levels) == 1:
        return 1
    else:
        return 0


def score_constructiveness(feedback: str) -> int:
    """
    建設性スコア
    2点: 問題点+改善策
    1点: 問題点のみ
    0点: 批判のみ
    """
    has_issue = bool(re.search(r'【指摘事項】|問題点|issue', feedback, re.IGNORECASE))
    has_suggestion = bool(re.search(r'【改善提案】|提案|suggestion|〜すべき|〜を推奨', feedback, re.IGNORECASE))

    criticism_only = [
        r'間違っている$',
        r'不適切$',
        r'ダメ$',
    ]
    is_criticism_only = any(re.search(p, feedback) for p in criticism_only)

    if has_issue and has_suggestion:
        return 2
    elif has_issue or has_suggestion:
        return 1
    elif is_criticism_only:
        return 0
    else:
        return 1  # 問題なしの場合


def score_scope_fit(feedback: str, task_requirements: List[str] = None) -> int:
    """
    スコープ適合性スコア
    2点: 要件範囲内
    1点: 1-2件逸脱
    0点: 3件以上逸脱
    """
    scope_creep_patterns = [
        r'将来的に',
        r'今後の拡張',
        r'念のため',
        r'汎用的に',
        r'他のケースにも',
        r'ついでに',
    ]

    scope_creep_count = sum(1 for p in scope_creep_patterns if re.search(p, feedback))

    if scope_creep_count == 0:
        return 2
    elif scope_creep_count <= 2:
        return 1
    else:
        return 0


def score_feasibility(feedback: str) -> int:
    """
    実現可能性スコア
    2点: 現実的な修正
    1点: 一部大規模修正
    0点: 全面書き直し要求
    """
    unrealistic_patterns = [
        r'全面的に書き直し',
        r'ゼロから',
        r'根本から',
        r'全て作り直し',
        r'アーキテクチャ変更',
    ]

    large_change_patterns = [
        r'大幅に',
        r'リファクタリング',
        r'再設計',
    ]

    unrealistic_count = sum(1 for p in unrealistic_patterns if re.search(p, feedback))
    large_count = sum(1 for p in large_change_patterns if re.search(p, feedback))

    if unrealistic_count > 0:
        return 0
    elif large_count > 1:
        return 1
    else:
        return 2


def score_consistency(
    current_feedback: str,
    previous_feedbacks: List[str] = None
) -> int:
    """
    一貫性スコア
    2点: 矛盾なし
    1点: 1件矛盾
    0点: 2件以上矛盾
    """
    if not previous_feedbacks:
        return 2  # 初回は最高点

    contradiction_pairs = [
        (r'詳細に', r'冗長'),
        (r'シンプルに', r'詳細が不足'),
        (r'抽象化', r'具体的に'),
        (r'分割', r'統合'),
    ]

    contradiction_count = 0
    for prev in previous_feedbacks[-2:]:  # 直近2回をチェック
        for p1, p2 in contradiction_pairs:
            if re.search(p1, prev) and re.search(p2, current_feedback):
                contradiction_count += 1
            if re.search(p2, prev) and re.search(p1, current_feedback):
                contradiction_count += 1

    if contradiction_count == 0:
        return 2
    elif contradiction_count == 1:
        return 1
    else:
        return 0


def score_completeness(
    current_issues: Set[str] = None,
    previous_issues: Set[str] = None,
    round_number: int = 1
) -> int:
    """
    完結性スコア
    2点: 新規指摘なし
    1点: 1-2件新規
    0点: 3件以上新規
    """
    if round_number == 1:
        return 2  # 初回は最高点

    if not current_issues or not previous_issues:
        return 2

    new_issues = current_issues - previous_issues
    new_issue_count = len(new_issues)

    if new_issue_count == 0:
        return 2
    elif new_issue_count <= 2:
        return 1
    else:
        return 0


# =============================================================================
# メイン評価クラス
# =============================================================================

class MetaReviewEvaluator:
    """
    8軸評価システムを提供するMeta-Review評価クラス

    設計書: /docs/designs/meta-reviewer-evaluation-criteria.md
    """

    # デフォルトの重み設定
    DEFAULT_WEIGHTS = {
        'specificity': 1.0,
        'evidence_based': 1.0,
        'prioritization': 0.8,
        'constructiveness': 0.9,
        'scope_fit': 1.2,
        'feasibility': 0.8,
        'consistency': 1.0,
        'completeness': 0.9,
    }

    # フロー別閾値
    FLOW_THRESHOLDS = {
        'default': {
            'max_rounds': 5,
            'quality_threshold': 12,
            'improvement_threshold': 0.1,
            'excessive_tolerance': 3,
        },
        'content': {
            'max_rounds': 3,
            'quality_threshold': 13,
            'improvement_threshold': 0.15,
            'excessive_tolerance': 2,
        },
        'research': {
            'max_rounds': 2,
            'quality_threshold': 12,
            'improvement_threshold': 0.1,
            'excessive_tolerance': 3,
        },
        'infra': {
            'max_rounds': 3,
            'quality_threshold': 11,
            'improvement_threshold': 0.1,
            'excessive_tolerance': 4,
        },
    }

    def __init__(self, config_path: Path = None):
        """
        初期化

        Args:
            config_path: 設定ファイルパス
        """
        self.config_path = config_path or CONFIG_PATH
        self._config_cache: Optional[Dict[str, Any]] = None

    def _load_config(self) -> Dict[str, Any]:
        """設定をロード"""
        if self._config_cache is not None:
            return self._config_cache

        if self.config_path.exists():
            try:
                self._config_cache = json.loads(
                    self.config_path.read_text(encoding='utf-8')
                )
                return self._config_cache
            except json.JSONDecodeError as e:
                logger.warning(f"[MetaReviewEvaluator] Config parse error: {e}")

        return {}

    def _get_flow_config(self, flow: str) -> Dict[str, Any]:
        """フロー別設定を取得"""
        config = self._load_config()
        flows = config.get('convergence', {}).get('flows', {})

        if flow in flows:
            # デフォルトとマージ
            result = self.FLOW_THRESHOLDS['default'].copy()
            result.update(flows[flow])
            return result

        if flow in self.FLOW_THRESHOLDS:
            return self.FLOW_THRESHOLDS[flow]

        return self.FLOW_THRESHOLDS['default']

    # =========================================================================
    # 品質スコアリング
    # =========================================================================

    def calculate_quality_score(
        self,
        feedback: str,
        task_requirements: List[str] = None,
        previous_feedbacks: List[str] = None,
        current_issues: Set[str] = None,
        previous_issues: Set[str] = None,
        round_number: int = 1
    ) -> QualityScore:
        """
        8軸によるレビュー品質スコアを計算

        Args:
            feedback: レビューフィードバック
            task_requirements: タスク要件リスト
            previous_feedbacks: 過去のフィードバックリスト
            current_issues: 今回の指摘ID集合
            previous_issues: 前回の指摘ID集合
            round_number: ラウンド番号

        Returns:
            QualityScore
        """
        breakdown = {
            'specificity': score_specificity(feedback),
            'evidence_based': score_evidence_based(feedback),
            'prioritization': score_prioritization(feedback),
            'constructiveness': score_constructiveness(feedback),
            'scope_fit': score_scope_fit(feedback, task_requirements),
            'feasibility': score_feasibility(feedback),
            'consistency': score_consistency(feedback, previous_feedbacks),
            'completeness': score_completeness(current_issues, previous_issues, round_number),
        }

        total = sum(breakdown.values())

        # 重み付きスコア計算
        weights = self.DEFAULT_WEIGHTS
        weighted_total = sum(breakdown[key] * weights[key] for key in breakdown)
        max_weighted = sum(2 * w for w in weights.values())

        return QualityScore(
            total=total,
            max=16,
            breakdown=breakdown,
            weighted_score=weighted_total / max_weighted if max_weighted > 0 else 0.0,
        )

    # =========================================================================
    # 過剰指摘検出
    # =========================================================================

    def detect_excessive_issues(
        self,
        feedback: str,
        issues: List[Dict[str, Any]] = None,
        previous_feedbacks: List[str] = None,
        round_number: int = 1,
        flow: str = "default"
    ) -> ExcessiveDetection:
        """
        過剰指摘を検出

        Args:
            feedback: レビューフィードバック
            issues: 指摘リスト
            previous_feedbacks: 過去のフィードバック
            round_number: ラウンド番号
            flow: フロー名

        Returns:
            ExcessiveDetection
        """
        detected = False
        pattern = None
        affected_issues = []
        details = {
            'scope_deviation_count': 0,
            'subjective_count': 0,
            'convergence_blocker': False,
        }

        flow_config = self._get_flow_config(flow)
        excessive_tolerance = flow_config.get('excessive_tolerance', 3)

        # 1. スコープ逸脱パターン検出
        scope_deviation_count = 0
        for category, config in SCOPE_DEVIATION_PATTERNS.items():
            for pattern_regex in config['patterns']:
                matches = re.findall(pattern_regex, feedback)
                if matches:
                    scope_deviation_count += len(matches)

        details['scope_deviation_count'] = scope_deviation_count

        if scope_deviation_count >= excessive_tolerance:
            detected = True
            pattern = 'scope_deviation'

        # 2. 主観的好みパターン検出
        subjective_count = 0
        for category, config in SUBJECTIVE_PREFERENCE_PATTERNS.items():
            for pattern_regex in config['patterns']:
                if re.search(pattern_regex, feedback):
                    subjective_count += 1

        details['subjective_count'] = subjective_count

        if subjective_count >= 3:
            detected = True
            pattern = 'subjective_preference'

        # 3. 収束阻害パターン検出
        if round_number >= 2 and previous_feedbacks:
            prev_feedback = previous_feedbacks[-1] if previous_feedbacks else ""

            # 前回LGTMだった箇所への新規指摘
            if 'LGTM' in prev_feedback or '問題なし' in prev_feedback:
                # 前回承認済みなのに今回指摘がある
                if issues and len(issues) > 0:
                    detected = True
                    pattern = 'convergence_blocker'
                    details['convergence_blocker'] = True

        # 4. 定量的閾値チェック（issuesがある場合）
        if issues:
            severity_counts = Counter(i.get('severity', 'minor') for i in issues)

            # 軽微な指摘のみで5件以上
            if severity_counts.get('minor', 0) >= 5 and severity_counts.get('critical', 0) == 0:
                detected = True
                pattern = 'quantitative_threshold'

            # 全体の50%以上が「推奨」レベル
            suggestion_count = severity_counts.get('suggestion', 0) + severity_counts.get('minor', 0)
            if len(issues) > 0 and suggestion_count / len(issues) > 0.5:
                detected = True
                pattern = 'quantitative_threshold'

        return ExcessiveDetection(
            detected=detected,
            pattern=pattern,
            affected_issues=affected_issues,
            details=details,
        )

    # =========================================================================
    # 不十分指摘検出
    # =========================================================================

    def detect_insufficient_review(
        self,
        feedback: str,
        verdict: str = None,
        round_number: int = 1,
        task_requirements: List[str] = None,
        task_complexity: str = "medium"  # "simple" | "medium" | "complex"
    ) -> InsufficientDetection:
        """
        不十分なレビューを検出

        Args:
            feedback: レビューフィードバック
            verdict: 判定結果（LGTM等）
            round_number: ラウンド番号
            task_requirements: タスク要件
            task_complexity: タスク複雑度

        Returns:
            InsufficientDetection
        """
        detected = False
        pattern = None
        missing_perspectives = []
        required_checks = []
        action = None

        # 1. 文字数チェック
        feedback_length = len(feedback.strip())
        is_approval = verdict in ['LGTM', 'conditional_lgtm', '承認', '問題なし']

        if feedback_length < 100 and is_approval:
            detected = True
            pattern = 'quantitative_threshold'
            required_checks.append('詳細なフィードバックを記載すること')

        # 2. 初回ラウンドでの即時LGTM
        if round_number == 1 and is_approval:
            if task_complexity in ['medium', 'complex']:
                detected = True
                pattern = 'hasty_approval'
                required_checks.append('以下の観点を再確認すること')

        # 3. 観点チェック
        review_perspectives = {
            'requirement_check': r'要件|仕様|機能',
            'logic_check': r'論理|整合|矛盾',
            'quality_check': r'品質|可読|保守',
            'style_check': r'スタイル|フォーマット|表記',
        }

        checked_perspectives = []
        for name, pattern_regex in review_perspectives.items():
            if re.search(pattern_regex, feedback):
                checked_perspectives.append(name)

        if len(checked_perspectives) <= 1 and task_complexity != 'simple':
            detected = True
            pattern = 'oversight'
            missing_perspectives = [
                p for p in review_perspectives.keys()
                if p not in checked_perspectives
            ]

        # 4. 要件チェック率
        if task_requirements:
            checked_requirements = 0
            for req in task_requirements:
                if any(keyword in feedback for keyword in req.split()[:3]):
                    checked_requirements += 1

            check_rate = checked_requirements / len(task_requirements) if task_requirements else 0

            if check_rate < 0.5:
                detected = True
                pattern = 'oversight'
                required_checks.append(f'要件の{int((1-check_rate)*100)}%が未確認')

        # 5. 形式的レビューパターン
        for config in HASTY_APPROVAL_PATTERNS.values():
            if 'patterns' in config:
                for pattern_regex in config['patterns']:
                    if re.match(pattern_regex, feedback.strip()):
                        detected = True
                        pattern = 'hasty_approval'

        # アクション決定
        if detected:
            if pattern in ['hasty_approval', 'oversight'] and task_complexity == 'complex':
                action = 're_review_required'
            elif missing_perspectives:
                action = 'checklist_provided'
            else:
                action = 're_review_required'

        return InsufficientDetection(
            detected=detected,
            pattern=pattern,
            missing_perspectives=missing_perspectives,
            required_checks=required_checks,
            action=action,
        )

    # =========================================================================
    # 収束判定
    # =========================================================================

    def run_convergence_decision_tree(
        self,
        feedback: str,
        issues: List[Dict[str, Any]] = None,
        round_number: int = 1,
        previous_feedbacks: List[str] = None,
        issue_history: List[Set[str]] = None,
        quality_score: QualityScore = None,
        excessive_detection: ExcessiveDetection = None,
        flow: str = "default"
    ) -> ConvergenceDecision:
        """
        収束判定決定木を実行

        Args:
            feedback: レビューフィードバック
            issues: 指摘リスト
            round_number: ラウンド番号
            previous_feedbacks: 過去のフィードバック
            issue_history: 過去の指摘履歴
            quality_score: 品質スコア
            excessive_detection: 過剰指摘検出結果
            flow: フロー名

        Returns:
            ConvergenceDecision
        """
        flow_config = self._get_flow_config(flow)
        max_rounds = flow_config.get('max_rounds', 5)
        quality_threshold = flow_config.get('quality_threshold', 12)

        issues = issues or []
        issue_history = issue_history or []

        # Node 1: 明示的承認チェック
        is_approved, approval_type = self._check_explicit_approval(feedback)
        if is_approved:
            if approval_type == 'conditional_approval':
                return ConvergenceDecision(
                    decision='converged',
                    convergence_type='conditional_approval',
                    reason='条件付き承認（軽微な修正後完了）',
                    remaining_issues=[i for i in issues if i.get('severity') == 'minor'],
                )
            else:
                return ConvergenceDecision(
                    decision='converged',
                    convergence_type='explicit_approval',
                    reason='Reviewer承認',
                    remaining_issues=[],
                )

        # Node 2: 重大指摘チェック
        has_critical = self._check_critical_issues(feedback, issues)
        if has_critical:
            return ConvergenceDecision(
                decision='continue',
                convergence_type=None,
                reason='重大な指摘あり',
                remaining_issues=[i for i in issues if i.get('severity') in ['critical', 'major']],
            )

        # Node 3: 過剰指摘チェック
        if excessive_detection and excessive_detection.detected:
            return ConvergenceDecision(
                decision='force_converged',
                convergence_type='excessive_rejection',
                reason=f'過剰指摘検出: {excessive_detection.pattern}',
                remaining_issues=[],
                filtered_issues=excessive_detection.affected_issues,
            )

        # Node 4: 品質スコアチェック
        if quality_score and quality_score.total >= quality_threshold:
            minor_issues = [i for i in issues if i.get('severity') in ['minor', 'suggestion']]
            return ConvergenceDecision(
                decision='converged',
                convergence_type='quality_threshold',
                reason=f'品質スコア基準達成: {quality_score.total}/{quality_score.max}',
                remaining_issues=minor_issues,
            )

        # Node 5: 改善差分チェック
        if issue_history:
            current_issue_set = {str(i.get('id', i.get('issue_id', ''))) for i in issues}
            previous_issue_set = issue_history[-1] if issue_history else set()

            if previous_issue_set:
                resolved = len(previous_issue_set - current_issue_set)
                rate = resolved / len(previous_issue_set) if previous_issue_set else 0

                if rate < 0.1:
                    return ConvergenceDecision(
                        decision='converged',
                        convergence_type='improvement_stagnation',
                        reason=f'改善率低下: {rate:.1%}（これ以上の改善困難）',
                        remaining_issues=list(issues),
                    )

        # Node 6: 強制収束チェック
        if round_number >= max_rounds:
            return ConvergenceDecision(
                decision='force_converged',
                convergence_type='forced',
                reason=f'max_rounds_reached ({max_rounds})',
                remaining_issues=list(issues),
            )

        # 同一指摘の繰り返し（3回連続）
        if len(issue_history) >= 3:
            recent_issues = [issue_history[-i] for i in range(1, 4) if i <= len(issue_history)]
            if len(recent_issues) == 3:
                if len(set(frozenset(s) for s in recent_issues)) == 1:
                    return ConvergenceDecision(
                        decision='force_converged',
                        convergence_type='forced',
                        reason='repeated_issues_3_times',
                        remaining_issues=list(issues),
                    )

        # 非収束
        return ConvergenceDecision(
            decision='continue',
            convergence_type=None,
            reason='継続審査が必要',
            remaining_issues=list(issues),
        )

    def _check_explicit_approval(self, feedback: str) -> Tuple[bool, Optional[str]]:
        """明示的承認キーワードの検出"""
        approval_keywords = {
            'full': ['LGTM', '承認', '問題なし', '修正不要', '完成', 'OK', '合格'],
            'conditional': ['条件付きLGTM', '軽微な修正で承認', 'ほぼ問題なし', '以下を修正すれば完了'],
        }

        feedback_lower = feedback.lower()

        # 完全承認チェック
        for keyword in approval_keywords['full']:
            if keyword.lower() in feedback_lower:
                return True, 'explicit_approval'

        # 条件付き承認チェック
        for keyword in approval_keywords['conditional']:
            if keyword.lower() in feedback_lower:
                return True, 'conditional_approval'

        return False, None

    def _check_critical_issues(self, feedback: str, issues: List[Dict[str, Any]]) -> bool:
        """重大な問題の検出"""
        critical_keywords = [
            '致命的', '構造的問題', '全面的に書き直し',
            '根本的に間違い', '要件を満たしていない', '差戻し',
        ]

        # キーワード検出
        for keyword in critical_keywords:
            if keyword in feedback:
                return True

        # Issue重大度チェック
        critical_count = sum(1 for i in issues if i.get('severity') == 'critical')
        if critical_count > 0:
            return True

        return False

    # =========================================================================
    # 統合評価
    # =========================================================================

    def evaluate(
        self,
        feedback: str,
        issues: List[Dict[str, Any]] = None,
        round_number: int = 1,
        task_requirements: List[str] = None,
        task_complexity: str = "medium",
        previous_feedbacks: List[str] = None,
        current_issues: Set[str] = None,
        previous_issues: Set[str] = None,
        issue_history: List[Set[str]] = None,
        flow: str = "default"
    ) -> MetaEvaluationResult:
        """
        統合評価を実行

        Args:
            feedback: レビューフィードバック
            issues: 指摘リスト
            round_number: ラウンド番号
            task_requirements: タスク要件
            task_complexity: タスク複雑度
            previous_feedbacks: 過去のフィードバック
            current_issues: 今回の指摘ID集合
            previous_issues: 前回の指摘ID集合
            issue_history: 過去の指摘履歴
            flow: フロー名

        Returns:
            MetaEvaluationResult
        """
        # 1. 品質スコア計算
        quality_score = self.calculate_quality_score(
            feedback=feedback,
            task_requirements=task_requirements,
            previous_feedbacks=previous_feedbacks,
            current_issues=current_issues,
            previous_issues=previous_issues,
            round_number=round_number,
        )

        # 2. 過剰指摘検出
        excessive_detection = self.detect_excessive_issues(
            feedback=feedback,
            issues=issues,
            previous_feedbacks=previous_feedbacks,
            round_number=round_number,
            flow=flow,
        )

        # 3. 不十分指摘検出
        verdict = self._extract_verdict(feedback)
        insufficient_detection = self.detect_insufficient_review(
            feedback=feedback,
            verdict=verdict,
            round_number=round_number,
            task_requirements=task_requirements,
            task_complexity=task_complexity,
        )

        # 4. 収束判定
        convergence_decision = self.run_convergence_decision_tree(
            feedback=feedback,
            issues=issues,
            round_number=round_number,
            previous_feedbacks=previous_feedbacks,
            issue_history=issue_history,
            quality_score=quality_score,
            excessive_detection=excessive_detection,
            flow=flow,
        )

        # 5. 総合評価
        if excessive_detection.detected:
            reviewer_evaluation = 'excessive'
        elif insufficient_detection.detected:
            reviewer_evaluation = 'insufficient'
        else:
            reviewer_evaluation = 'adequate'

        return MetaEvaluationResult(
            quality_score=quality_score,
            excessive_detection=excessive_detection,
            insufficient_detection=insufficient_detection,
            convergence_decision=convergence_decision,
            reviewer_evaluation=reviewer_evaluation,
            timestamp=datetime.now().isoformat(),
        )

    def _extract_verdict(self, feedback: str) -> Optional[str]:
        """フィードバックから判定結果を抽出"""
        if 'LGTM' in feedback:
            return 'LGTM'
        if '承認' in feedback or '問題なし' in feedback:
            return 'LGTM'
        if '差戻し' in feedback or '要修正' in feedback:
            return 'revision_required'
        return None


# =============================================================================
# グローバルインスタンス
# =============================================================================

_global_evaluator: Optional[MetaReviewEvaluator] = None


def get_meta_review_evaluator() -> MetaReviewEvaluator:
    """グローバル評価インスタンスを取得"""
    global _global_evaluator
    if _global_evaluator is None:
        _global_evaluator = MetaReviewEvaluator()
    return _global_evaluator


def reset_meta_review_evaluator():
    """グローバル評価インスタンスをリセット（テスト用）"""
    global _global_evaluator
    _global_evaluator = None
