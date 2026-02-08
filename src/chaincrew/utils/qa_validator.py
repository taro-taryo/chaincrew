"""
ChainCrew v3.3 - 独立Claude検証
"""

from typing import List

from claude_agent_sdk import query, ClaudeAgentOptions

from .models import CompletionCondition, QAValidationResult


class QAValidator:
    """
    独立Claudeによる出力検証

    作業Claudeとは別のClaude呼び出しで検証を行う
    → コンテキスト分離、客観的チェック
    """

    VALIDATION_PROMPT = """
あなたは品質検証担当です。以下の出力を検証してください。

【タスク】
{task}

【完了条件】
{conditions}

【出力】
{output}

【検証項目】
1. タスクの要求を満たしているか
2. 完了条件を満たしているか
3. Markdownテーブルを使用していないか（違反）
4. AI臭いフレーズを使用していないか（違反）
5. 具体的な内容が含まれているか

【出力形式】
必ず以下の形式で出力してください:

PASS/FAIL: [PASSまたはFAIL]
FEEDBACK: [フィードバック内容]
VIOLATIONS: [違反があれば列挙、なければ「なし」]
SUGGESTIONS: [改善提案があれば列挙、なければ「なし」]
"""

    async def validate(
        self,
        task: str,
        output: str,
        conditions: List[CompletionCondition]
    ) -> QAValidationResult:
        """
        独立Claudeで出力を検証

        Note:
            作業Claudeとは別のClaude呼び出し
            → コンテキスト共有なし
            → 客観的な検証が可能

        Args:
            task: 元のタスク
            output: 検証対象の出力
            conditions: 完了条件

        Returns:
            QAValidationResult: 検証結果
        """
        prompt = self.VALIDATION_PROMPT.format(
            task=task,
            conditions=self._format_conditions(conditions),
            output=output[:5000]  # 長すぎる場合は切り詰め
        )

        # 独立したClaude呼び出し（ツールなし、検証専用）
        options = ClaudeAgentOptions(
            tools=None,  # ツールなし
            permission_mode="bypassPermissions",
            max_turns=3,  # 検証は短く
            system_prompt="あなたは厳格な品質検証担当です。指定された形式で出力してください。"
        )

        result_text = ""
        async for msg in query(prompt=prompt, options=options):
            if hasattr(msg, 'content'):
                for block in msg.content:
                    if hasattr(block, 'text'):
                        result_text += block.text

        return self._parse_result(result_text)

    def _format_conditions(self, conditions: List[CompletionCondition]) -> str:
        """完了条件をフォーマット"""
        if not conditions:
            return "- 特になし"
        return "\n".join([f"- {c.description}" for c in conditions])

    def _parse_result(self, result_text: str) -> QAValidationResult:
        """検証結果をパース"""
        lines = result_text.strip().split('\n')

        passed = None  # 明示的に判定されるまでNone
        feedback = ""
        violations = []
        suggestions = []

        for line in lines:
            line = line.strip()
            # 複数の形式に対応
            if line.startswith("PASS/FAIL:") or line.startswith("判定:"):
                passed = "PASS" in line.upper()
            elif "PASS" in line.upper() and ("判定" in line or "結果" in line):
                passed = True
            elif "FAIL" in line.upper() and ("判定" in line or "結果" in line):
                passed = False
            elif line.startswith("FEEDBACK:") or line.startswith("フィードバック:"):
                feedback = line.replace("FEEDBACK:", "").replace("フィードバック:", "").strip()
            elif line.startswith("VIOLATIONS:") or line.startswith("違反:"):
                content = line.replace("VIOLATIONS:", "").replace("違反:", "").strip()
                if content.lower() != "なし" and content != "":
                    violations = [v.strip() for v in content.split(",") if v.strip()]
            elif line.startswith("SUGGESTIONS:") or line.startswith("提案:"):
                content = line.replace("SUGGESTIONS:", "").replace("提案:", "").strip()
                if content.lower() != "なし" and content != "":
                    suggestions = [s.strip() for s in content.split(",") if s.strip()]

        # 形式が正しく検出されなかった場合、テキスト全体から判断
        if passed is None:
            upper_text = result_text.upper()
            if "PASS" in upper_text and "FAIL" not in upper_text:
                passed = True
            elif "FAIL" in upper_text:
                passed = False
            else:
                # 判定できない場合はデフォルトでFAIL（再検証を促す）
                passed = False
                feedback = "QA検証の形式が不正のため、再検証が必要"

        return QAValidationResult(
            passed=passed,
            feedback=feedback,
            violations=violations,
            suggestions=suggestions
        )

    async def quick_check(self, output: str) -> bool:
        """
        簡易チェック（PASS/FAILのみ）

        Args:
            output: 検証対象

        Returns:
            bool: PASSならTrue
        """
        result = await self.validate(
            task="出力の品質チェック",
            output=output,
            conditions=[]
        )
        return result.passed
