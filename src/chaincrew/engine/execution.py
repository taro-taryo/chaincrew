"""
ChainCrew v3.26.0 - 実行ループ制御

v3.26.0更新（2026-02-05）:
- Self-Healing Engine統合（IMPROVE-001 Phase 4）
- QA失敗時に自動修復を試行（applicable_flows対象）
- 修復成功→リトライ継続、失敗→従来のretry_handler処理

v3.21.0更新（2026-01-17）:
- 掛け合いモード（_run_dual_instance_mode）のプロセス追跡バグ修正
- 成功・失敗・例外の全ケースでrunning_file削除を実装

v3.19.0更新（2026-01-17）:
- グローバルテスト必須ポリシー適用
- コード変更を伴うフローはテスト合格必須
- テスト未実施・不合格時は完了報告ブロック
- プロセス稼働確認ロジック追加

v3.18.0更新（2026-01-17）:
- テストゲート強制検証（infraフロー等）

v3.17.0更新（2026-01-17）:
- 2インスタンス掛け合いシステム統合
- Producer/Reviewer相互チェックによる自己バイアス排除
- ファイルベース通信（WebSocket禁止）
- ChainCrewモニターで掛け合い可視化

v3.16.0更新（2026-01-17）:
- Post-Task Verification機能追加
- タスク完了後に自動でヘルスチェック実行
- キャプチャ存在確認をログ記録

v3.15.1修正（2026-01-17）:
- config.flow → config.flow_name に修正（AttributeErrorバグ修正）
- TaskConfigにはflow属性は存在せず、flow_nameが正しい

v3.15.0更新（2026-01-16）:
- ArticleHandler統合
- contentフロー完了時に記事バージョン自動更新
- CopyPilotタスク自動生成

v3.14.0更新（2026-01-15）:
- TaskStackManager統合
- タスク成功時にpop()で完了マーク
- エラー時にsuspend_current()でスナップショット保存

v3.13.0更新（2026-01-15）:
- UI/UXレビュー強制チェック機能追加
- UIReviewEnforcer統合
- UI成果物検知時に自動でレビューフローを実行

v3.12.0更新（2026-01-15）:
- タスク成功時の自動gitコミット機能追加
- GitHandler統合

v3.11.0更新（2026-01-15）:
- キャラクター一貫性チェック機能追加
- human-voice-checkerにキャラクター一貫性チェックプロンプトを自動注入
- CharacterInjector.get_consistency_check_prompt()を活用

v3.9.1修正（2026-01-13）:
- needs_decomposition=Trueで返す際に出力が空になる問題を修正
- 問題: feasibilityフロー等でQA NGやPython条件チェック失敗時、
        decompose判定で出力なしのTaskResultが返されていた
- 修正: decompose判定でもcontext（エージェント出力）を含めるよう変更

v3.8更新（2026-01-13）:
- 人間作業ハンドラー統合（HumanWorkHandler）
- CopyPilot自動起動機能

v3.7更新（2026-01-12）:
- 進捗可視化イベント発行を追加
- リアルタイムモニターとの連携

v3.6更新（2026-01-12）:
- Python完了条件チェック失敗時もretry_handlerを経由
- オーナー指示「同じ入力では同じNGになる」に従い分解判断へ誘導

v3.5: CompletionCheckerにbase_pathを渡して依存関係チェックを有効化
"""

import asyncio
import logging
import os
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

from chaincrew.utils.constants import BASE_PATH, FLOWS, DUAL_INSTANCE_CONFIG, TEST_POLICY, HEAL_CONFIG
from chaincrew.utils.models import TaskConfig, TaskResult
from chaincrew.agents.agent_runner import AgentRunner
from chaincrew.utils.status_updater import StatusUpdater
from chaincrew.utils.output_manager import OutputFileManager
from chaincrew.utils.qa_validator import QAValidator
from chaincrew.engine.completion import CompletionChecker
from chaincrew.utils.retry_handler import RetryHandler
from chaincrew.engine.flow_router import FlowRouter
from chaincrew.utils.event_emitter import get_emitter
from chaincrew.utils.human_work_handler import HumanWorkHandler
from chaincrew.agents.character_injector import CharacterInjector
from chaincrew.utils.git_handler import GitHandler
from chaincrew.utils.ui_review_enforcer import UIReviewEnforcer
from chaincrew.utils.article_handler import ArticleHandler
from chaincrew.utils.dual_instance_executor import DualInstanceExecutor
from chaincrew.utils.gate_auditor import GateAuditor, get_auditor
from chaincrew.utils.heal_engine import HealEngine, HealConfig, HealContext, HealStatus
from chaincrew.utils.failure_analyzer import TestResult

# v3.14: TaskStackManager統合
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from task_stack_manager import TaskStackManager


class ExecutionLoop:
    """実行ループ制御"""

    def __init__(self, base_path: Path = None):
        self.base_path = base_path or BASE_PATH
        self.agent_runner = AgentRunner(self.base_path)
        self.status_updater = StatusUpdater(self.base_path)
        self.output_manager = OutputFileManager(self.base_path)
        self.qa_validator = QAValidator()
        # v3.5: base_pathを渡して依存関係チェックを有効化
        self.completion_checker = CompletionChecker(base_path=self.base_path)
        self.retry_handler = RetryHandler()
        self.flow_router = FlowRouter()
        # v3.7: 進捗イベント発行
        self.emitter = get_emitter()
        # v3.8: 人間作業ハンドラー
        self.human_work_handler = HumanWorkHandler(self.base_path)
        # v3.11: キャラクター注入（human-voice-checker向け一貫性チェック）
        self.character_injector = CharacterInjector(self.base_path)
        # v3.12: Git自動コミット
        self.git_handler = GitHandler(self.base_path)
        # v3.13: UI/UXレビュー強制
        self.ui_review_enforcer = UIReviewEnforcer(self.base_path)
        # v3.14: TaskStackManager統合
        self.task_stack = TaskStackManager(self.base_path)
        # v3.15: 記事管理ハンドラー（contentフロー用）
        self.article_handler = ArticleHandler(self.base_path)
        # v3.17: 2インスタンス掛け合いシステム
        self.dual_instance_executor = DualInstanceExecutor(self.base_path)
        # v3.25: Critical Quality Auditor Gate統合（CRITICAL-001対応）
        self.gate_auditor = GateAuditor(self.base_path)
        # v3.26: Self-Healing Engine統合（IMPROVE-001 Phase 4対応）
        self.heal_engine = HealEngine(
            config=HealConfig.from_constants(),
            base_path=self.base_path
        )

    def _should_use_dual_instance(self, config: TaskConfig) -> bool:
        """
        掛け合いモードを使用すべきか判定

        v3.17追加

        Args:
            config: タスク設定

        Returns:
            bool: 掛け合いモードを使用すべきか
        """
        flow = FLOWS.get(config.flow_name, {})

        # フロー設定で明示的に指定されている場合
        if flow.get("dual_instance", False):
            return True

        # 特定のキーワードがタスクに含まれている場合
        dual_instance_keywords = [
            "掛け合い",
            "相互チェック",
            "バイアス排除",
            "dual instance",
            "producer/reviewer",
        ]
        task_lower = config.task.lower()
        for keyword in dual_instance_keywords:
            if keyword.lower() in task_lower:
                return True

        return False

    def _get_dual_instance_agents(self, config: TaskConfig) -> tuple[str, str]:
        """
        掛け合いに使用するエージェントを決定

        v3.17追加

        Args:
            config: タスク設定

        Returns:
            tuple[str, str]: (producer_agent, reviewer_agent)
        """
        flow = FLOWS.get(config.flow_name, {})

        # フロー設定から取得
        if flow.get("producer_agent") and flow.get("reviewer_agent"):
            return flow["producer_agent"], flow["reviewer_agent"]

        # フローマッピングから取得
        mapping = DUAL_INSTANCE_CONFIG.get("flow_mappings", {}).get(config.flow_name)
        if mapping:
            return mapping["producer"], mapping["reviewer"]

        # デフォルト
        return (
            DUAL_INSTANCE_CONFIG.get("default_producer", "copywriter"),
            DUAL_INSTANCE_CONFIG.get("default_reviewer", "qa-lead")
        )

    async def run(self, config: TaskConfig) -> TaskResult:
        """
        単一タスクの実行ループ

        実行フロー:
        1. current.md更新（タスク開始）
        2. v3.17: 掛け合いモード判定 → 掛け合い実行
        3. エージェント順次実行
        4. 各エージェント出力を中間ファイル保存
        5. 独立Claude検証
        6. Python完了条件チェック
        7. NG時→リトライ or 分解
        8. OK時→completed.md更新

        Args:
            config: タスク設定

        Returns:
            TaskResult: 実行結果
        """
        start_time = datetime.now()

        # v3.19: タスク実行状態ファイル作成（プロセス追跡用）
        running_file = Path("/tmp") / f"chaincrew_running_{config.task_id}"
        running_file.write_text(f"{os.getpid()}\n{config.task_id}\n{datetime.now().isoformat()}")
        logger.info(f"[v3.19] タスク実行状態ファイル作成: {running_file}")

        # 1. タスク開始をcurrent.mdに記録
        self.status_updater.start_task(config)

        # v3.17: 掛け合いモード判定
        if self._should_use_dual_instance(config):
            logger.info(f"[v3.17] 掛け合いモード開始: task_id={config.task_id}")
            return await self._run_dual_instance_mode(config, start_time)

        flow = FLOWS.get(config.flow_name, FLOWS["content"])
        agents = flow["agents"]
        max_turns = flow.get("max_turns", 20)
        agent_outputs = {}
        context = config.task
        retry_count = 0

        # v3.7: タスク開始イベント
        await self.emitter.task_started(
            task_id=config.task_id,
            task=config.task,
            flow_name=config.flow_name,
            agents=agents
        )

        while retry_count <= config.max_retries:
            try:
                # 2. エージェント順次実行
                for idx, agent_name in enumerate(agents):
                    # v3.7: エージェント開始イベント
                    agent_start = datetime.now()
                    await self.emitter.agent_started(
                        task_id=config.task_id,
                        agent_name=agent_name,
                        index=idx,
                        total=len(agents)
                    )

                    # v3.11: human-voice-checkerにはキャラクター一貫性チェック情報を追加
                    agent_context = context
                    if agent_name == "human-voice-checker":
                        consistency_prompt = self.character_injector.get_consistency_check_prompt(
                            config.flow_name
                        )
                        if consistency_prompt:
                            agent_context = f"{context}\n\n{consistency_prompt}"

                    output = await self.agent_runner.run(
                        agent_name=agent_name,
                        task=config.task,
                        context=agent_context,
                        max_turns=max_turns
                    )

                    # v3.7: エージェント完了イベント
                    agent_duration = (datetime.now() - agent_start).total_seconds()
                    await self.emitter.agent_completed(
                        task_id=config.task_id,
                        agent_name=agent_name,
                        duration=agent_duration,
                        output_preview=output[:100] if output else ""
                    )

                    # 3. 中間出力をファイル保存
                    output_path = self.output_manager.save(
                        task_id=config.task_id,
                        agent_name=agent_name,
                        output=output
                    )

                    agent_outputs[agent_name] = {
                        "output": output,
                        "file_path": str(output_path)
                    }
                    context = output  # 次のエージェントへ渡す

                    # フロー変更チェック
                    new_flow = self.flow_router.can_change_flow(
                        config.flow_name, output, config.task
                    )
                    if new_flow:
                        # フロー変更（残りのエージェントは新フローで）
                        config.flow_name = new_flow
                        flow = FLOWS.get(new_flow, FLOWS["content"])
                        agents = flow["agents"]
                        break

                # 4. 独立Claude検証（最終出力のみ）
                qa_result = await self.qa_validator.validate(
                    task=config.task,
                    output=context,
                    conditions=config.completion_conditions
                )

                # v3.7: QA結果イベント
                await self.emitter.qa_result(
                    task_id=config.task_id,
                    agent_name="QA Lead",
                    passed=qa_result.passed,
                    feedback=qa_result.feedback
                )

                if not qa_result.passed:
                    # QA NG
                    # v3.26: 自己修復を試行（IMPROVE-001 Phase 4）
                    if HEAL_CONFIG.get("enabled", True) and config.flow_name in HEAL_CONFIG.get("applicable_flows", []):
                        logger.info(f"[v3.26] 自己修復試行: task_id={config.task_id}")
                        test_result = TestResult(
                            passed=False,
                            output=context,
                            error=qa_result.feedback,
                            test_files=[]
                        )
                        heal_context = HealContext(
                            task=config.task,
                            flow=config.flow_name,
                            output=context,
                            test_command="pytest",
                            test_files=[]
                        )
                        heal_result = self.heal_engine.heal(test_result, heal_context)

                        if heal_result.status == HealStatus.HEALED:
                            # 修復成功 - 修復後のコードで再テスト（次のループ）
                            logger.info(f"[v3.26] 自己修復成功: {heal_result.attempts}回の試行")
                            retry_count += 1
                            context = self.retry_handler.build_retry_prompt(
                                config.task, qa_result
                            )
                            continue
                        elif heal_result.status == HealStatus.ESCALATED:
                            # エスカレーション - 人間に通知
                            logger.warning(f"[v3.26] 自己修復エスカレーション: {heal_result.message}")
                        else:
                            # 修復失敗
                            logger.warning(f"[v3.26] 自己修復失敗: {heal_result.message}")

                    retry_decision = await self.retry_handler.decide(
                        qa_result=qa_result,
                        retry_count=retry_count,
                        max_retries=config.max_retries,
                        decomposition_level=config.decomposition_level
                    )

                    if retry_decision.action == "retry":
                        retry_count += 1
                        # v3.7: リトライイベント
                        await self.emitter.retry(
                            task_id=config.task_id,
                            agent_name="QA Lead",
                            retry_count=retry_count,
                            reason=qa_result.feedback
                        )
                        context = self.retry_handler.build_retry_prompt(
                            config.task, qa_result
                        )
                        continue
                    elif retry_decision.action == "decompose":
                        # タスク分解が必要
                        # v3.9.1修正: 分解判定でもこれまでの出力を含める
                        # feasibilityフロー等で出力が空になる問題を修正
                        duration = (datetime.now() - start_time).total_seconds()
                        return TaskResult(
                            success=False,
                            output=context,  # v3.9.1: エージェント出力を含める
                            agent_outputs=agent_outputs,  # v3.9.1: 各エージェント出力も含める
                            needs_decomposition=True,
                            qa_feedback=qa_result.feedback,
                            task_id=config.task_id,
                            duration_seconds=duration,
                            retry_count=retry_count
                        )
                    else:
                        # fail
                        break

                # 5. Python完了条件チェック
                if config.completion_conditions:
                    completion_result = self.completion_checker.check(
                        output=context,
                        conditions=config.completion_conditions
                    )

                    if not completion_result.all_passed:
                        # 完了条件未達 - retry_handlerを経由させる
                        # v3.6: オーナー指示「同じ入力では同じNGになる」に従い分解判断
                        failed_conds = "\n".join([
                            f"- {c}" for c in completion_result.failed_conditions
                        ])

                        # QAValidationResultに変換してretry_handlerに渡す
                        from chaincrew.utils.models import QAValidationResult
                        pseudo_qa_result = QAValidationResult(
                            passed=False,
                            feedback=f"Python完了条件チェック失敗:\n{failed_conds}",
                            violations=completion_result.failed_conditions,
                            suggestions=["タスクを分解してより具体的な指示にする"]
                        )

                        retry_decision = await self.retry_handler.decide(
                            qa_result=pseudo_qa_result,
                            retry_count=retry_count,
                            max_retries=config.max_retries,
                            decomposition_level=config.decomposition_level
                        )

                        if retry_decision.action == "decompose":
                            # タスク分解が必要
                            # v3.9.1修正: 分解判定でもこれまでの出力を含める
                            duration = (datetime.now() - start_time).total_seconds()
                            return TaskResult(
                                success=False,
                                output=context,  # v3.9.1: エージェント出力を含める
                                agent_outputs=agent_outputs,  # v3.9.1: 各エージェント出力も含める
                                needs_decomposition=True,
                                qa_feedback=f"完了条件未達:\n{failed_conds}",
                                task_id=config.task_id,
                                duration_seconds=duration,
                                retry_count=retry_count
                            )
                        elif retry_decision.action == "retry":
                            # リトライ（基本的にここには来ない）
                            retry_count += 1
                            context = f"{config.task}\n\n【未達条件】\n{failed_conds}"
                            continue
                        else:
                            # fail
                            break

                # 5.5 v3.13: UI/UXレビュー強制チェック
                # UI成果物を検知したらレビューフローを強制実行
                created_files = self._extract_created_files(agent_outputs)
                if self.ui_review_enforcer.is_ui_deliverable(
                    config.task, context, created_files
                ):
                    logger.info(f"UI成果物を検知 - レビュー強制実行")

                    # v3.7: UIレビュー開始イベント
                    await self.emitter.agent_started(
                        task_id=config.task_id,
                        agent_name="ui-review-enforcer",
                        index=len(agents),
                        total=len(agents) + 1
                    )

                    ui_review_result = await self.ui_review_enforcer.enforce(
                        task=config.task,
                        output=context,
                        created_files=created_files,
                        task_id=config.task_id
                    )

                    if not ui_review_result.all_passed:
                        # UIレビューNG → リトライハンドラーへ
                        qa_result_from_ui = ui_review_result.to_qa_result()

                        # v3.7: UIレビューNG結果イベント
                        await self.emitter.qa_result(
                            task_id=config.task_id,
                            agent_name="UI Review",
                            passed=False,
                            feedback=qa_result_from_ui.feedback[:200]
                        )

                        retry_decision = await self.retry_handler.decide(
                            qa_result=qa_result_from_ui,
                            retry_count=retry_count,
                            max_retries=config.max_retries,
                            decomposition_level=config.decomposition_level
                        )

                        if retry_decision.action == "retry":
                            retry_count += 1
                            # v3.7: リトライイベント
                            await self.emitter.retry(
                                task_id=config.task_id,
                                agent_name="UI Review",
                                retry_count=retry_count,
                                reason=qa_result_from_ui.feedback[:100]
                            )
                            context = self.retry_handler.build_retry_prompt(
                                config.task, qa_result_from_ui
                            )
                            continue
                        elif retry_decision.action == "decompose":
                            duration = (datetime.now() - start_time).total_seconds()
                            return TaskResult(
                                success=False,
                                output=context,
                                agent_outputs=agent_outputs,
                                needs_decomposition=True,
                                qa_feedback=qa_result_from_ui.feedback,
                                task_id=config.task_id,
                                duration_seconds=duration,
                                retry_count=retry_count
                            )
                        else:
                            # fail
                            break

                    # v3.7: UIレビューPASS結果イベント
                    await self.emitter.qa_result(
                        task_id=config.task_id,
                        agent_name="UI Review",
                        passed=True,
                        feedback="UIレビュー通過"
                    )

                # 5.6 v3.18: テストゲート強制検証（infraフロー等）
                test_gate = flow.get("test_gate")
                if test_gate and test_gate.get("must_execute"):
                    test_agent = test_gate.get("agent", "test-engineer")
                    test_output = agent_outputs.get(test_agent, {}).get("output", "")

                    # テスト実行確認
                    if not test_output:
                        logger.error(f"[v3.18] テストゲート違反: {test_agent}が実行されていない")
                        if test_gate.get("block_on_skip"):
                            duration = (datetime.now() - start_time).total_seconds()
                            return TaskResult(
                                success=False,
                                output=context,
                                agent_outputs=agent_outputs,
                                qa_feedback=f"テストゲート違反: {test_agent}が実行されていません。テスト実行は必須です。",
                                task_id=config.task_id,
                                duration_seconds=duration,
                                retry_count=retry_count
                            )

                    # テスト合格確認
                    if test_gate.get("must_pass"):
                        test_pass_keywords = ["テスト合格", "PASS", "成功", "OK", "問題なし", "エラーなし"]
                        test_fail_keywords = ["テスト失敗", "FAIL", "エラー", "失敗", "NG"]

                        has_pass = any(kw in test_output for kw in test_pass_keywords)
                        has_fail = any(kw in test_output for kw in test_fail_keywords)

                        if has_fail or not has_pass:
                            logger.error(f"[v3.18] テストゲート違反: テスト不合格または未確認")
                            duration = (datetime.now() - start_time).total_seconds()
                            return TaskResult(
                                success=False,
                                output=context,
                                agent_outputs=agent_outputs,
                                qa_feedback=f"テストゲート違反: テストが不合格または合格確認できません。\nテスト出力: {test_output[:500]}",
                                task_id=config.task_id,
                                duration_seconds=duration,
                                retry_count=retry_count
                            )

                        logger.info(f"[v3.18] テストゲート通過: {test_agent}")

                # 5.7 v3.19: グローバルテストポリシー検証
                if TEST_POLICY.get("enabled") and config.flow_name in TEST_POLICY.get("code_change_flows", []):
                    logger.info(f"[v3.19] テストポリシー検証開始: flow={config.flow_name}")

                    # 全エージェント出力からテスト結果を検索
                    all_outputs = " ".join([
                        ao.get("output", "") for ao in agent_outputs.values()
                    ])

                    pass_keywords = TEST_POLICY.get("test_patterns", {}).get("pass_keywords", [])
                    fail_keywords = TEST_POLICY.get("test_patterns", {}).get("fail_keywords", [])

                    has_test_pass = any(kw in all_outputs for kw in pass_keywords)
                    has_test_fail = any(kw in all_outputs for kw in fail_keywords)

                    # テスト未実施チェック
                    if not has_test_pass and not has_test_fail:
                        logger.error(f"[v3.19] テストポリシー違反: テスト未実施")
                        duration = (datetime.now() - start_time).total_seconds()
                        return TaskResult(
                            success=False,
                            output=context,
                            agent_outputs=agent_outputs,
                            qa_feedback=TEST_POLICY.get("error_messages", {}).get(
                                "no_test",
                                "テスト未実施: 手を加えたコードに対するテストを書いてください"
                            ),
                            task_id=config.task_id,
                            duration_seconds=duration,
                            retry_count=retry_count
                        )

                    # テスト不合格チェック
                    if has_test_fail:
                        logger.error(f"[v3.19] テストポリシー違反: テスト不合格")
                        duration = (datetime.now() - start_time).total_seconds()
                        return TaskResult(
                            success=False,
                            output=context,
                            agent_outputs=agent_outputs,
                            qa_feedback=TEST_POLICY.get("error_messages", {}).get(
                                "test_failed",
                                "テスト不合格: 全てのテストに合格するまで完了できません"
                            ),
                            task_id=config.task_id,
                            duration_seconds=duration,
                            retry_count=retry_count
                        )

                    logger.info(f"[v3.19] テストポリシー通過: テスト合格確認")

                # 6. 成功 → 成功マーカー作成 + completed.md更新
                self.output_manager.mark_success(config.task_id)
                self.status_updater.complete_task(config, context)

                duration = (datetime.now() - start_time).total_seconds()

                # v3.7: タスク完了イベント
                await self.emitter.task_completed(
                    task_id=config.task_id,
                    success=True,
                    duration=duration,
                    output=context[:500] if context else ""
                )

                # v3.15: 記事管理（contentフローで記事編集時のバージョン管理）
                article_result = self.article_handler.handle(
                    task=config.task,
                    output=context,
                    flow=config.flow_name,  # v3.15.1修正: config.flow → config.flow_name
                    task_id=config.task_id
                )
                if article_result:
                    if article_result.updated:
                        logger.info(f"記事更新: {article_result.article_id} v{article_result.local_version}")
                        if article_result.copypilot_task:
                            logger.info(f"CopyPilotタスク生成: {article_result.copypilot_task}")
                    elif article_result.error:
                        logger.warning(f"記事更新エラー: {article_result.error}")

                # v3.8: 人間作業チェック + CopyPilot自動起動
                human_task = self.human_work_handler.handle(
                    output=context,
                    task=config.task,
                    task_id=config.task_id,
                    auto_launch=True
                )

                # v3.12: タスク成功時の自動コミット
                # エラーが発生してもタスク失敗にはしない
                task_result_for_commit = TaskResult(
                    success=True,
                    output=context,
                    agent_outputs=agent_outputs,
                    retry_count=retry_count,
                    task_id=config.task_id,
                    duration_seconds=duration
                )
                try:
                    commit_hash = self.git_handler.auto_commit_on_success(
                        task_result=task_result_for_commit,
                        task=config.task
                    )
                    if commit_hash:
                        logger.info(f"自動コミット完了: {commit_hash}")
                except Exception as e:
                    logger.warning(f"自動コミット失敗（タスクは成功扱い）: {e}")

                # v3.14: タスク成功時にスタックからpop
                try:
                    self.task_stack.pop()
                    logger.info(f"タスクスタックから完了: {config.task_id}")
                except Exception as e:
                    logger.warning(f"タスクスタックpop失敗（タスクは成功扱い）: {e}")

                # v3.16: タスク完了後の自動検証
                try:
                    verify_result = self._run_post_task_verification(config.task_id)
                    logger.info(f"[PostVerify] 完了: health={verify_result.get('health_check', 'N/A')[:50]}, capture={verify_result.get('capture_exists', False)}")
                except Exception as e:
                    logger.warning(f"[PostVerify] 自動検証失敗（タスクは成功扱い）: {e}")

                # v3.19: タスク実行状態ファイル削除（成功時）
                try:
                    running_file = Path("/tmp") / f"chaincrew_running_{config.task_id}"
                    if running_file.exists():
                        running_file.unlink()
                        logger.info(f"[v3.19] タスク実行状態ファイル削除: {running_file}")
                except Exception as e:
                    logger.warning(f"[v3.19] 実行状態ファイル削除失敗: {e}")

                # v3.25: Critical Quality Auditor Gate監査（CRITICAL-001対応）
                # QA完了後・テスト成功後にGate監査を実行
                try:
                    # トリガー種別を判定
                    trigger = "qa_complete"  # デフォルト
                    if config.flow_name == "feasibility":
                        trigger = "prototype_complete"
                    elif config.flow_name == "infra":
                        trigger = "test_success"
                    elif config.flow_name == "launch":
                        trigger = "final_approval"

                    if self.gate_auditor.should_audit(config.flow_name, config.task, trigger):
                        gate = self.gate_auditor.get_gate_for_flow(config.flow_name, trigger)
                        if gate:
                            task_result_temp = TaskResult(
                                success=True,
                                output=context,
                                task_id=config.task_id,
                                retry_count=retry_count,
                                duration_seconds=duration
                            )
                            audit_result = self.gate_auditor.audit(
                                gate=gate,
                                flow=config.flow_name,
                                task=config.task,
                                result=task_result_temp,
                                output=context
                            )
                            logger.info(f"[v3.25] Gate監査完了: gate={gate}, passed={audit_result.passed}")

                            if not audit_result.passed and audit_result.has_blocking_issues():
                                # 監査失敗 - ブロッキング問題あり
                                findings_summary = "\n".join([
                                    f"- [{f.severity}] {f.description}"
                                    for f in audit_result.findings
                                ])
                                logger.error(f"[v3.25] Gate監査失敗: {findings_summary}")

                                return TaskResult(
                                    success=False,
                                    output=context,
                                    agent_outputs=agent_outputs,
                                    qa_feedback=f"Gate監査失敗 ({gate}):\n{findings_summary}",
                                    task_id=config.task_id,
                                    duration_seconds=duration,
                                    retry_count=retry_count
                                )
                except Exception as audit_error:
                    logger.warning(f"[v3.25] Gate監査エラー（タスクは成功扱い）: {audit_error}")

                return TaskResult(
                    success=True,
                    output=context,
                    agent_outputs=agent_outputs,
                    retry_count=retry_count,
                    task_id=config.task_id,
                    duration_seconds=duration,
                    human_work_required=human_task is not None and human_task.approved
                )

            except Exception as e:
                retry_count += 1
                if retry_count > config.max_retries:
                    self.status_updater.fail_task(config, str(e))
                    duration = (datetime.now() - start_time).total_seconds()
                    # v3.7: タスク失敗イベント
                    await self.emitter.task_failed(
                        task_id=config.task_id,
                        error=str(e),
                        retry_count=retry_count
                    )

                    # v3.14: エラー時にスナップショット保存
                    try:
                        # 最後に実行していたエージェント情報を取得
                        last_agent = list(agent_outputs.keys())[-1] if agent_outputs else "unknown"
                        last_output_file = agent_outputs.get(last_agent, {}).get("file_path", "") if agent_outputs else ""

                        self.task_stack.suspend_current(
                            reason=f"エラー発生: {str(e)[:50]}",
                            snapshot={
                                'last_agent': last_agent,
                                'agent_index': len(agent_outputs) - 1 if agent_outputs else 0,
                                'last_output_file': last_output_file
                            }
                        )
                        logger.info(f"タスクスタック中断保存: {config.task_id}")
                    except Exception as stack_error:
                        logger.warning(f"タスクスタック中断保存失敗: {stack_error}")

                    # v3.19: タスク実行状態ファイル削除（失敗時）
                    try:
                        running_file = Path("/tmp") / f"chaincrew_running_{config.task_id}"
                        if running_file.exists():
                            running_file.unlink()
                            logger.info(f"[v3.19] タスク実行状態ファイル削除（失敗時）: {running_file}")
                    except Exception as cleanup_error:
                        logger.warning(f"[v3.19] 実行状態ファイル削除失敗: {cleanup_error}")

                    return TaskResult(
                        success=False,
                        output=context,
                        error=str(e),
                        retry_count=retry_count,
                        task_id=config.task_id,
                        duration_seconds=duration
                    )

        # 最大リトライ超過
        self.status_updater.fail_task(config, "max_retries_exceeded")
        duration = (datetime.now() - start_time).total_seconds()
        # v3.7: タスク失敗イベント
        await self.emitter.task_failed(
            task_id=config.task_id,
            error="max_retries_exceeded",
            retry_count=retry_count
        )

        # v3.19: タスク実行状態ファイル削除（最大リトライ超過時）
        try:
            running_file = Path("/tmp") / f"chaincrew_running_{config.task_id}"
            if running_file.exists():
                running_file.unlink()
                logger.info(f"[v3.19] タスク実行状態ファイル削除（最大リトライ超過）: {running_file}")
        except Exception as cleanup_error:
            logger.warning(f"[v3.19] 実行状態ファイル削除失敗: {cleanup_error}")

        return TaskResult(
            success=False,
            output=context,
            retry_count=retry_count,
            error="max_retries_exceeded",
            task_id=config.task_id,
            duration_seconds=duration
        )

    def _extract_created_files(self, agent_outputs: dict) -> list:
        """
        エージェント出力から作成されたファイルのリストを抽出

        v3.13追加: UIレビュー強制チェック用

        Args:
            agent_outputs: エージェント出力の辞書

        Returns:
            list: 作成されたファイルパスのリスト
        """
        created_files = []

        for agent_name, output_data in agent_outputs.items():
            output = output_data.get("output", "")
            file_path = output_data.get("file_path", "")

            # file_pathがあればそれを追加
            if file_path:
                created_files.append(file_path)

            # 出力からファイルパスを抽出
            # パターン: /path/to/file.ext または "作成: filename"
            import re
            patterns = [
                r'(/[^\s]+\.(html|py|js|jsx|tsx|vue|svelte))',
                r'作成[：:]\s*([^\s]+\.(html|py|js|jsx|tsx|vue|svelte))',
                r'ファイル[：:]\s*([^\s]+\.(html|py|js|jsx|tsx|vue|svelte))',
            ]

            for pattern in patterns:
                matches = re.findall(pattern, output)
                for match in matches:
                    if isinstance(match, tuple):
                        created_files.append(match[0])
                    else:
                        created_files.append(match)

        # 重複除去
        return list(set(created_files))

    def _run_post_task_verification(self, task_id: str) -> dict:
        """
        タスク完了後の自動検証

        v3.16.0追加: タスク成功後にヘルスチェックとキャプチャ確認を実行

        Args:
            task_id: タスクID

        Returns:
            dict: 検証結果
                - health_check: ヘルスチェック結果
                - capture_exists: キャプチャ存在フラグ
                - capture_mtime: キャプチャ更新時刻（存在時のみ）
        """
        import subprocess
        from datetime import datetime

        result = {
            'task_id': task_id,
            'timestamp': datetime.now().isoformat(),
            'health_check': None,
            'capture_exists': False,
            'capture_mtime': None
        }

        # ヘルスチェック実行
        health_check_path = self.base_path / 'scripts' / 'chaincrew' / 'health_check.py'
        if health_check_path.exists():
            try:
                proc_result = subprocess.run(
                    ['python3', str(health_check_path), '--json'],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    cwd=str(self.base_path)
                )
                result['health_check'] = proc_result.stdout.strip()[:500]
                logger.info(f"[PostVerify] Health: {result['health_check'][:100]}")
            except subprocess.TimeoutExpired:
                result['health_check'] = 'TIMEOUT'
                logger.warning("[PostVerify] Health check timed out")
            except Exception as e:
                result['health_check'] = f'ERROR: {str(e)}'
                logger.warning(f"[PostVerify] Health check failed: {e}")
        else:
            result['health_check'] = 'NOT_FOUND'
            logger.debug("[PostVerify] Health check script not found")

        # キャプチャ存在確認
        capture_path = self.base_path / 'outputs' / 'tasks' / 'monitor_auto_capture.png'
        if capture_path.exists():
            result['capture_exists'] = True
            result['capture_mtime'] = capture_path.stat().st_mtime
            logger.info(f"[PostVerify] Capture exists: mtime={result['capture_mtime']}")
        else:
            logger.debug("[PostVerify] No capture found at expected path")

        # タスク固有のキャプチャも確認
        task_capture_path = self.base_path / 'outputs' / 'tasks' / task_id / 'capture.png'
        if task_capture_path.exists():
            result['task_capture_exists'] = True
            result['task_capture_mtime'] = task_capture_path.stat().st_mtime
            logger.info(f"[PostVerify] Task capture exists: {task_capture_path}")

        # 検証結果をログファイルに保存
        log_dir = self.base_path / 'logs' / 'post_verify'
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / f'{task_id}.json'

        import json
        try:
            with open(log_file, 'w', encoding='utf-8') as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            logger.debug(f"[PostVerify] Log saved: {log_file}")
        except Exception as e:
            logger.warning(f"[PostVerify] Failed to save log: {e}")

        return result

    async def _run_dual_instance_mode(
        self,
        config: TaskConfig,
        start_time: datetime
    ) -> TaskResult:
        """
        v3.17: 掛け合いモード実行

        Producer/Reviewer相互チェックによる自己バイアス排除を実行。
        ファイルベース通信でWebSocketは使用しない。

        v3.21修正: プロセス追跡ファイルの削除処理追加

        Args:
            config: タスク設定
            start_time: 開始時刻

        Returns:
            TaskResult: 実行結果
        """
        # v3.21: 掛け合いモード用プロセス追跡ファイルパス
        running_file = Path("/tmp") / f"chaincrew_running_{config.task_id}"

        producer_agent, reviewer_agent = self._get_dual_instance_agents(config)
        flow = FLOWS.get(config.flow_name, {})
        max_rounds = flow.get("max_rounds", DUAL_INSTANCE_CONFIG.get("max_rounds", 5))

        logger.info(
            f"[DualInstance] producer={producer_agent}, reviewer={reviewer_agent}, "
            f"max_rounds={max_rounds}"
        )

        # タスク開始イベント（掛け合いモード）
        await self.emitter.task_started(
            task_id=config.task_id,
            task=config.task,
            flow_name=f"{config.flow_name} (dual-instance)",
            agents=[producer_agent, reviewer_agent]
        )

        try:
            # 掛け合い実行
            dual_result = await self.dual_instance_executor.execute(
                task=config.task,
                context=config.task,
                task_id=config.task_id,
                producer_agent=producer_agent,
                reviewer_agent=reviewer_agent,
                max_rounds=max_rounds
            )

            duration = (datetime.now() - start_time).total_seconds()

            if dual_result.success:
                # 成功処理
                self.output_manager.mark_success(config.task_id)
                self.status_updater.complete_task(config, dual_result.final_output)

                await self.emitter.task_completed(
                    task_id=config.task_id,
                    success=True,
                    duration=duration,
                    output=dual_result.final_output[:500] if dual_result.final_output else ""
                )

                # タスクスタックからpop
                try:
                    self.task_stack.pop()
                except Exception as e:
                    logger.warning(f"タスクスタックpop失敗: {e}")

                # Post-Task検証
                try:
                    self._run_post_task_verification(config.task_id)
                except Exception as e:
                    logger.warning(f"Post-Task検証失敗: {e}")

                # v3.21: プロセス追跡ファイル削除（成功時）
                try:
                    if running_file.exists():
                        running_file.unlink()
                        logger.info(f"[v3.21] 掛け合いモード実行状態ファイル削除（成功）: {running_file}")
                except Exception as e:
                    logger.warning(f"[v3.21] 実行状態ファイル削除失敗: {e}")

                return TaskResult(
                    success=True,
                    output=dual_result.final_output,
                    agent_outputs={
                        f"round_{r.round_number}_producer": {
                            "output": r.producer_output,
                            "agent": producer_agent
                        }
                        for r in dual_result.rounds
                    },
                    task_id=config.task_id,
                    duration_seconds=duration,
                    retry_count=dual_result.total_rounds - 1  # ラウンド数-1をリトライとみなす
                )
            else:
                # 失敗処理
                self.status_updater.fail_task(config, dual_result.convergence_reason)

                await self.emitter.task_failed(
                    task_id=config.task_id,
                    error=dual_result.convergence_reason,
                    retry_count=dual_result.total_rounds
                )

                # エラー時スナップショット保存
                try:
                    self.task_stack.suspend_current(
                        reason=f"掛け合い失敗: {dual_result.convergence_reason[:50]}",
                        snapshot={
                            'total_rounds': dual_result.total_rounds,
                            'last_output': dual_result.final_output[:200] if dual_result.final_output else ""
                        }
                    )
                except Exception as e:
                    logger.warning(f"タスクスタック中断保存失敗: {e}")

                # v3.21: プロセス追跡ファイル削除（失敗時）
                try:
                    if running_file.exists():
                        running_file.unlink()
                        logger.info(f"[v3.21] 掛け合いモード実行状態ファイル削除（失敗）: {running_file}")
                except Exception as cleanup_error:
                    logger.warning(f"[v3.21] 実行状態ファイル削除失敗: {cleanup_error}")

                return TaskResult(
                    success=False,
                    output=dual_result.final_output,
                    error=dual_result.convergence_reason,
                    task_id=config.task_id,
                    duration_seconds=duration,
                    retry_count=dual_result.total_rounds
                )

        except Exception as e:
            duration = (datetime.now() - start_time).total_seconds()
            logger.error(f"[DualInstance] 例外発生: {e}")

            self.status_updater.fail_task(config, str(e))

            await self.emitter.task_failed(
                task_id=config.task_id,
                error=str(e),
                retry_count=0
            )

            # v3.21: プロセス追跡ファイル削除（例外時）
            try:
                if running_file.exists():
                    running_file.unlink()
                    logger.info(f"[v3.21] 掛け合いモード実行状態ファイル削除（例外）: {running_file}")
            except Exception as cleanup_error:
                logger.warning(f"[v3.21] 実行状態ファイル削除失敗: {cleanup_error}")

            return TaskResult(
                success=False,
                output="",
                error=str(e),
                task_id=config.task_id,
                duration_seconds=duration
            )
