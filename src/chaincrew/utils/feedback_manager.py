"""
ChainCrew v3.22.0 - フィードバック構造化管理

目的: 3人レビュー体制におけるフィードバックの構造化・管理・記録

設計書参照: /docs/designs/feedback-loop-design.md

TASK-035: フィードバックループ構造化実装

機能:
- フィードバックの構造化（形式・必須項目）
- フィードバック履歴の記録
- Producer向けフォーマット変換
- 改善トラッキング
"""

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any

from .constants import BASE_PATH

logger = logging.getLogger(__name__)


# =============================================================================
# データクラス定義
# =============================================================================

@dataclass
class Issue:
    """指摘事項"""
    issue_id: str
    severity: str  # "critical", "major", "minor", "suggestion"
    description: str
    affected_area: str
    rationale: str
    suggestion: str = ""
    category: str = "other"  # "requirement_gap", "logic_error", "quality_issue", etc.

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ReviewFeedback:
    """Reviewer → Producer へのフィードバック"""
    feedback_id: str
    task_id: str
    round_number: int
    verdict: str  # "lgtm", "conditional_lgtm", "revision_required"
    summary: str
    issues: List[Issue] = field(default_factory=list)
    suggestions: List[str] = field(default_factory=list)
    next_round_focus: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feedback_id": self.feedback_id,
            "task_id": self.task_id,
            "round_number": self.round_number,
            "verdict": self.verdict,
            "summary": self.summary,
            "issues": [issue.to_dict() for issue in self.issues],
            "suggestions": self.suggestions,
            "next_round_focus": self.next_round_focus,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ReviewFeedback":
        issues = [Issue(**issue) for issue in data.get("issues", [])]
        return cls(
            feedback_id=data["feedback_id"],
            task_id=data["task_id"],
            round_number=data["round_number"],
            verdict=data["verdict"],
            summary=data["summary"],
            issues=issues,
            suggestions=data.get("suggestions", []),
            next_round_focus=data.get("next_round_focus", ""),
            timestamp=data.get("timestamp", datetime.now().isoformat()),
        )


@dataclass
class FeedbackHistoryEntry:
    """フィードバック履歴エントリ"""
    round_number: int
    timestamp: str
    producer_output_length: int
    addressed_issues: List[str]  # 対応した指摘ID
    feedback: ReviewFeedback
    meta_review_decision: str


@dataclass
class FeedbackHistory:
    """タスクの全フィードバック履歴"""
    task_id: str
    total_rounds: int
    created_at: str
    completed_at: Optional[str]
    convergence_type: str  # "explicit_approval", "force_converged", "max_rounds"
    entries: List[FeedbackHistoryEntry] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "total_rounds": self.total_rounds,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "convergence_type": self.convergence_type,
            "entries": [
                {
                    "round_number": e.round_number,
                    "timestamp": e.timestamp,
                    "producer_output_length": e.producer_output_length,
                    "addressed_issues": e.addressed_issues,
                    "feedback": e.feedback.to_dict(),
                    "meta_review_decision": e.meta_review_decision,
                }
                for e in self.entries
            ],
        }


# =============================================================================
# FeedbackManager クラス
# =============================================================================

class FeedbackManager:
    """フィードバックの構造化・管理・記録"""

    # 判定キーワード
    VERDICT_KEYWORDS = {
        "lgtm": ["LGTM", "承認", "問題なし", "良好"],
        "conditional_lgtm": ["条件付き", "軽微な修正", "推奨"],
        "revision_required": ["差戻し", "修正必須", "要修正", "指摘事項"],
    }

    # 重大度キーワード
    SEVERITY_KEYWORDS = {
        "critical": ["重大", "致命的", "差戻し必須", "critical", "必須"],
        "major": ["中程度", "対応推奨", "major", "重要"],
        "minor": ["軽微", "任意", "minor", "些細"],
        "suggestion": ["提案", "参考", "suggestion", "好み"],
    }

    # カテゴリキーワード
    CATEGORY_KEYWORDS = {
        "requirement_gap": ["要件", "未充足", "漏れ", "不足"],
        "logic_error": ["論理", "矛盾", "誤り", "整合性"],
        "quality_issue": ["品質", "可読性", "構造", "保守性"],
        "consistency": ["一貫性", "統一", "表記ゆれ"],
        "completeness": ["完全性", "網羅", "欠落"],
        "style": ["スタイル", "表現", "文体", "フォーマット"],
        "scope_creep": ["スコープ", "範囲外", "過剰"],
    }

    def __init__(self, base_path: Path = None):
        self.base_path = base_path or BASE_PATH
        self.outputs_path = self.base_path / "outputs" / "tasks"
        self._issue_counter = 0

    # =========================================================================
    # ID生成
    # =========================================================================

    def generate_feedback_id(self) -> str:
        """一意のfeedback_idを生成"""
        timestamp = datetime.now().isoformat()
        hash_input = f"{timestamp}-{id(self)}"
        hash_hex = hashlib.md5(hash_input.encode()).hexdigest()[:8]
        return f"fb-{hash_hex}"

    def _generate_issue_id(self) -> str:
        """一意のissue_idを生成"""
        self._issue_counter += 1
        timestamp = datetime.now().strftime("%H%M%S")
        return f"issue-{timestamp}-{self._issue_counter:03d}"

    # =========================================================================
    # 判定・分類
    # =========================================================================

    def _detect_verdict(self, output: str) -> str:
        """Reviewer出力から判定を検出"""
        output_lower = output.lower()

        # 明示的な判定を優先
        if "revision_required" in output_lower or "差戻し" in output:
            return "revision_required"
        if "conditional_lgtm" in output_lower or "条件付き" in output:
            return "conditional_lgtm"
        if "lgtm" in output_lower:
            return "lgtm"

        # キーワードベースの判定
        for verdict, keywords in self.VERDICT_KEYWORDS.items():
            for keyword in keywords:
                if keyword.lower() in output_lower or keyword in output:
                    return verdict

        # 指摘事項があれば差戻し
        if "指摘" in output or "問題点" in output or "改善" in output:
            return "revision_required"

        return "lgtm"

    def _detect_severity(self, text: str) -> str:
        """テキストから重大度を検出"""
        for severity, keywords in self.SEVERITY_KEYWORDS.items():
            for keyword in keywords:
                if keyword in text.lower() or keyword in text:
                    return severity
        return "minor"

    def _detect_category(self, text: str) -> str:
        """テキストからカテゴリを検出"""
        for category, keywords in self.CATEGORY_KEYWORDS.items():
            for keyword in keywords:
                if keyword in text:
                    return category
        return "other"

    # =========================================================================
    # パース処理
    # =========================================================================

    def parse_reviewer_output(
        self,
        output: str,
        task_id: str,
        round_number: int
    ) -> ReviewFeedback:
        """
        Reviewer出力をReviewFeedback構造に変換

        Args:
            output: Reviewerの出力テキスト
            task_id: タスクID
            round_number: ラウンド番号

        Returns:
            ReviewFeedback: 構造化されたフィードバック
        """
        feedback_id = self.generate_feedback_id()
        verdict = self._detect_verdict(output)
        issues = self._extract_issues(output)
        suggestions = self._extract_suggestions(output)
        summary = self._extract_summary(output)
        next_round_focus = self._extract_next_round_focus(output)

        return ReviewFeedback(
            feedback_id=feedback_id,
            task_id=task_id,
            round_number=round_number,
            verdict=verdict,
            summary=summary,
            issues=issues,
            suggestions=suggestions,
            next_round_focus=next_round_focus,
        )

    def _extract_issues(self, output: str) -> List[Issue]:
        """出力から指摘事項を抽出"""
        issues = []

        # パターン1: 【指摘事項】セクション
        issue_section_match = re.search(
            r'【指摘事項】(.*?)(?=【|$)',
            output,
            re.DOTALL
        )

        if issue_section_match:
            issue_text = issue_section_match.group(1)
            issues.extend(self._parse_issue_section(issue_text))

        # パターン2: 「■ 重大」「■ 中程度」「■ 軽微」セクション
        for severity_label, severity_value in [
            ("■ 重大", "critical"),
            ("■ 中程度", "major"),
            ("■ 軽微", "minor"),
        ]:
            section_match = re.search(
                rf'{re.escape(severity_label)}[^\n]*\n(.*?)(?=■|【|$)',
                output,
                re.DOTALL
            )
            if section_match:
                section_text = section_match.group(1)
                section_issues = self._parse_issue_section(
                    section_text,
                    default_severity=severity_value
                )
                issues.extend(section_issues)

        # パターン3: 箇条書きの問題点
        if not issues:
            bullet_points = re.findall(
                r'[-・*]\s*(?:問題点\d*[:：]?\s*)?(.+?)(?=\n[-・*]|\n\n|$)',
                output,
                re.DOTALL
            )
            for point in bullet_points:
                if len(point.strip()) > 10:  # 短すぎるものは除外
                    issue = Issue(
                        issue_id=self._generate_issue_id(),
                        severity=self._detect_severity(point),
                        description=point.strip()[:200],
                        affected_area="",
                        rationale="",
                        category=self._detect_category(point),
                    )
                    issues.append(issue)

        return issues

    def _parse_issue_section(
        self,
        text: str,
        default_severity: str = "minor"
    ) -> List[Issue]:
        """指摘セクションをパース"""
        issues = []

        # 番号付き指摘（1. [issue_id] 説明）
        numbered_issues = re.findall(
            r'\d+\.\s*(?:\[([^\]]+)\])?\s*(.+?)(?=\n\d+\.|\n\n|$)',
            text,
            re.DOTALL
        )

        for match in numbered_issues:
            issue_id_hint, description = match
            description = description.strip()

            if len(description) < 5:
                continue

            # 影響範囲を抽出
            affected_match = re.search(
                r'影響範囲[:：]\s*(.+?)(?=\n|$)',
                description
            )
            affected_area = affected_match.group(1).strip() if affected_match else ""

            # 根拠を抽出
            rationale_match = re.search(
                r'根拠[:：]\s*(.+?)(?=\n|$)',
                description
            )
            rationale = rationale_match.group(1).strip() if rationale_match else ""

            # 説明本文を抽出（影響範囲・根拠を除く）
            main_desc = description.split('\n')[0].strip()

            issue = Issue(
                issue_id=issue_id_hint or self._generate_issue_id(),
                severity=self._detect_severity(description) or default_severity,
                description=main_desc[:200],
                affected_area=affected_area,
                rationale=rationale,
                category=self._detect_category(description),
            )
            issues.append(issue)

        return issues

    def _extract_suggestions(self, output: str) -> List[str]:
        """出力から改善提案を抽出"""
        suggestions = []

        # 【改善提案】セクション
        suggestion_section_match = re.search(
            r'【改善提案】(.*?)(?=【|$)',
            output,
            re.DOTALL
        )

        if suggestion_section_match:
            section_text = suggestion_section_match.group(1)
            bullet_points = re.findall(r'[-・*]\s*(.+?)(?=\n[-・*]|\n\n|$)', section_text)
            suggestions.extend([p.strip() for p in bullet_points if p.strip()])

        return suggestions

    def _extract_summary(self, output: str) -> str:
        """出力から要約を抽出"""
        # 【要約】セクション
        summary_match = re.search(
            r'【要約】(.*?)(?=【|$)',
            output,
            re.DOTALL
        )

        if summary_match:
            return summary_match.group(1).strip()[:200]

        # 最初の段落を要約として使用
        first_para = output.split('\n\n')[0]
        if len(first_para) > 20:
            return first_para[:200]

        return "フィードバック内容を確認してください"

    def _extract_next_round_focus(self, output: str) -> str:
        """出力から次ラウンドの焦点を抽出"""
        # 【次ラウンドへの期待】セクション
        focus_match = re.search(
            r'【次ラウンドへの期待】(.*?)(?=【|$)',
            output,
            re.DOTALL
        )

        if focus_match:
            return focus_match.group(1).strip()[:300]

        return ""

    # =========================================================================
    # フォーマット変換
    # =========================================================================

    def format_for_producer(self, feedback: ReviewFeedback) -> str:
        """
        Producerに渡す形式にフォーマット

        Args:
            feedback: ReviewFeedback構造

        Returns:
            str: Producer向けフォーマットされたテキスト
        """
        lines = []

        lines.append(f"【レビュー結果】")
        lines.append(f"判定: {self._verdict_to_japanese(feedback.verdict)}")
        lines.append(f"ラウンド: {feedback.round_number}")
        lines.append("")
        lines.append(f"【要約】")
        lines.append(feedback.summary)
        lines.append("")

        if feedback.issues:
            lines.append("【指摘事項】")
            lines.append("")

            # 重大度別に分類
            critical = [i for i in feedback.issues if i.severity == "critical"]
            major = [i for i in feedback.issues if i.severity == "major"]
            minor = [i for i in feedback.issues if i.severity in ["minor", "suggestion"]]

            if critical:
                lines.append("■ 重大（差戻し必須）")
                for i, issue in enumerate(critical, 1):
                    lines.append(f"{i}. [{issue.issue_id}] {issue.description}")
                    if issue.affected_area:
                        lines.append(f"   - 影響範囲: {issue.affected_area}")
                    if issue.rationale:
                        lines.append(f"   - 根拠: {issue.rationale}")
                lines.append("")

            if major:
                lines.append("■ 中程度（対応推奨）")
                for i, issue in enumerate(major, len(critical) + 1):
                    lines.append(f"{i}. [{issue.issue_id}] {issue.description}")
                    if issue.affected_area:
                        lines.append(f"   - 影響範囲: {issue.affected_area}")
                    if issue.rationale:
                        lines.append(f"   - 根拠: {issue.rationale}")
                lines.append("")

            if minor:
                lines.append("■ 軽微（任意対応）")
                for i, issue in enumerate(minor, len(critical) + len(major) + 1):
                    lines.append(f"{i}. [{issue.issue_id}] {issue.description}")
                    lines.append(f"   - 対応有無はProducer判断")
                lines.append("")

        if feedback.suggestions:
            lines.append("【改善提案】")
            for suggestion in feedback.suggestions:
                lines.append(f"- {suggestion}")
            lines.append("")

        if feedback.next_round_focus:
            lines.append("【次ラウンドへの期待】")
            lines.append(feedback.next_round_focus)

        return "\n".join(lines)

    def _verdict_to_japanese(self, verdict: str) -> str:
        """判定を日本語に変換"""
        mapping = {
            "lgtm": "LGTM",
            "conditional_lgtm": "条件付きLGTM",
            "revision_required": "差戻し",
        }
        return mapping.get(verdict, verdict)

    # =========================================================================
    # ファイル操作
    # =========================================================================

    def _get_task_dir(self, task_id: str) -> Path:
        """タスクディレクトリを取得"""
        return self.outputs_path / task_id / "triple_instance"

    def _get_round_dir(self, task_id: str, round_number: int) -> Path:
        """ラウンドディレクトリを取得"""
        return self._get_task_dir(task_id) / f"round_{round_number:03d}"

    def save_feedback(self, feedback: ReviewFeedback, task_dir: Path = None) -> Path:
        """
        フィードバックをJSONで保存

        Args:
            feedback: ReviewFeedback構造
            task_dir: 保存先ディレクトリ（省略時は自動決定）

        Returns:
            Path: 保存したファイルのパス
        """
        if task_dir is None:
            task_dir = self._get_round_dir(feedback.task_id, feedback.round_number)

        task_dir.mkdir(parents=True, exist_ok=True)

        # JSON形式で保存
        json_path = task_dir / "reviewer_feedback.json"
        json_path.write_text(
            json.dumps(feedback.to_dict(), ensure_ascii=False, indent=2),
            encoding='utf-8'
        )

        logger.info(f"[FeedbackManager] Feedback saved: {json_path}")
        return json_path

    def load_feedback(self, task_id: str, round_number: int) -> Optional[ReviewFeedback]:
        """
        フィードバックを読み込む

        Args:
            task_id: タスクID
            round_number: ラウンド番号

        Returns:
            ReviewFeedback or None: 読み込んだフィードバック
        """
        json_path = self._get_round_dir(task_id, round_number) / "reviewer_feedback.json"

        if not json_path.exists():
            return None

        data = json.loads(json_path.read_text(encoding='utf-8'))
        return ReviewFeedback.from_dict(data)

    def get_feedback_history(self, task_id: str) -> List[ReviewFeedback]:
        """
        タスクの全フィードバック履歴を取得

        Args:
            task_id: タスクID

        Returns:
            List[ReviewFeedback]: 全ラウンドのフィードバックリスト
        """
        task_dir = self._get_task_dir(task_id)
        feedbacks = []

        if not task_dir.exists():
            return feedbacks

        # round_XXXディレクトリを走査
        round_dirs = sorted(task_dir.glob("round_*"))
        for round_dir in round_dirs:
            json_path = round_dir / "reviewer_feedback.json"
            if json_path.exists():
                data = json.loads(json_path.read_text(encoding='utf-8'))
                feedbacks.append(ReviewFeedback.from_dict(data))

        return feedbacks

    def save_feedback_history(
        self,
        task_id: str,
        convergence_type: str,
        entries: List[Dict[str, Any]]
    ) -> Path:
        """
        全ラウンドの履歴を保存

        Args:
            task_id: タスクID
            convergence_type: 収束タイプ
            entries: ラウンドエントリのリスト

        Returns:
            Path: 保存したファイルのパス
        """
        task_dir = self._get_task_dir(task_id)
        task_dir.mkdir(parents=True, exist_ok=True)

        history = {
            "task_id": task_id,
            "total_rounds": len(entries),
            "created_at": entries[0]["timestamp"] if entries else datetime.now().isoformat(),
            "completed_at": datetime.now().isoformat(),
            "convergence_type": convergence_type,
            "entries": entries,
        }

        history_path = task_dir / "feedback_history.json"
        history_path.write_text(
            json.dumps(history, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )

        logger.info(f"[FeedbackManager] History saved: {history_path}")
        return history_path

    def load_feedback_history_file(self, task_id: str) -> Optional[Dict[str, Any]]:
        """
        フィードバック履歴ファイルを読み込む

        Args:
            task_id: タスクID

        Returns:
            Dict or None: 履歴データ
        """
        history_path = self._get_task_dir(task_id) / "feedback_history.json"

        if not history_path.exists():
            return None

        return json.loads(history_path.read_text(encoding='utf-8'))

    # =========================================================================
    # 分析・統計
    # =========================================================================

    def get_issue_statistics(self, task_id: str) -> Dict[str, Any]:
        """
        タスクの指摘統計を取得

        Args:
            task_id: タスクID

        Returns:
            Dict: 統計情報
        """
        feedbacks = self.get_feedback_history(task_id)

        total_issues = 0
        by_severity = {"critical": 0, "major": 0, "minor": 0, "suggestion": 0}
        by_category = {}

        for fb in feedbacks:
            for issue in fb.issues:
                total_issues += 1
                by_severity[issue.severity] = by_severity.get(issue.severity, 0) + 1
                by_category[issue.category] = by_category.get(issue.category, 0) + 1

        return {
            "task_id": task_id,
            "total_issues": total_issues,
            "by_severity": by_severity,
            "by_category": by_category,
            "total_rounds": len(feedbacks),
        }


# =============================================================================
# シングルトンインスタンス
# =============================================================================

_global_feedback_manager: Optional[FeedbackManager] = None


def get_feedback_manager() -> FeedbackManager:
    """グローバルFeedbackManagerを取得"""
    global _global_feedback_manager
    if _global_feedback_manager is None:
        _global_feedback_manager = FeedbackManager()
    return _global_feedback_manager


def reset_feedback_manager():
    """グローバルFeedbackManagerをリセット（テスト用）"""
    global _global_feedback_manager
    _global_feedback_manager = None
