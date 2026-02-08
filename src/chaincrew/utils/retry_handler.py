"""
ChainCrew v3.3 - リトライ・改善ロジック
"""

from .constants import CRITICAL_ERRORS
from .models import QAValidationResult, RetryDecision


class RetryHandler:
    """
    QA NG時のリトライ・改善ロジック

    オーナー指示（2026-01-12）:
    「同じ入力を与えたら次回もおそらくNGになる」
    「→ タスク分解などの対策が必要」

    つまり: QA NGが出たらリトライは無意味、即座にタスク分解へ
    """

    def __init__(self):
        self.previous_feedback = None  # 前回のフィードバックを記録

    async def decide(
        self,
        qa_result: QAValidationResult,
        retry_count: int,
        max_retries: int,
        decomposition_level: int
    ) -> RetryDecision:
        """
        リトライ/分解/失敗の判断

        オーナー指示に基づく Decision Tree:
        1. QA NG 1回目 → decompose（同じ入力では同じNGになるため）
        2. 分解度数4以上 → decompose
        3. 致命的エラー → decompose
        4. max_retries超過 → fail（ここまで来るべきではない）

        ※「retry」は基本的に選択しない。
          同じタスクをリトライしても結果は変わらない。
        """

        # 分解度数が高い場合は即分解
        if decomposition_level >= 4:
            return RetryDecision(
                action="decompose",
                reason=f"分解度数{decomposition_level}、タスクが大きすぎる"
            )

        # 致命的なエラーは即分解
        for error in CRITICAL_ERRORS:
            if error in qa_result.feedback:
                return RetryDecision(
                    action="decompose",
                    reason=f"致命的エラー: {error}"
                )

        # 違反がある場合は分解
        if qa_result.violations:
            return RetryDecision(
                action="decompose",
                reason=f"QA NG（違反{len(qa_result.violations)}件）、タスク分解が必要"
            )

        # QA NGが発生した時点でタスク分解へ
        # オーナー指示: 「同じ入力を与えたら次回もおそらくNGになる」
        if not qa_result.passed:
            return RetryDecision(
                action="decompose",
                reason="QA NG発生、同じ入力では改善しないためタスク分解へ"
            )

        # max_retries超過（ここまで来るべきではないが安全弁として残す）
        if retry_count >= max_retries:
            return RetryDecision(
                action="fail",
                reason=f"最大リトライ回数({max_retries})超過"
            )

        # PASSの場合（通常ここには来ない）
        return RetryDecision(
            action="retry",
            reason="予期しない状態"
        )

    def build_retry_prompt(
        self,
        original_task: str,
        qa_result: QAValidationResult
    ) -> str:
        """
        リトライ用のプロンプトを構築

        Args:
            original_task: 元のタスク
            qa_result: QA検証結果

        Returns:
            str: リトライ用プロンプト
        """
        feedback_section = f"""
【前回フィードバック】
{qa_result.feedback}

【検出された違反】
{chr(10).join(['- ' + v for v in qa_result.violations]) if qa_result.violations else '- なし'}

【改善提案】
{chr(10).join(['- ' + s for s in qa_result.suggestions]) if qa_result.suggestions else '- なし'}

【注意】
上記のフィードバックを踏まえて、改善した出力を生成してください。
同じミスを繰り返さないでください。
"""

        return f"{original_task}\n\n{feedback_section}"
