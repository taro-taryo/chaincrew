"""
ChainCrew v3.22.0 - タスクオーケストレーター

v3.22.0更新（2026-01-19）:
- 運用ルール注入機能追加（OperationalRulesInjector）
- docs作成タスクにキーワードマッピング更新ルール自動注入
- CLAUDE.md肥大化回避のためタスク内容ベースで注入

v3.11.0更新（2026-01-15）:
- キャラクター注入機能追加（CharacterInjector統合）
- content/qaフロー実行時にキャラクター定義を自動注入
- Copywriter/Human Voice Checkerがキャラクター一貫性を保持

v3.10.0更新（2026-01-14）:
- 成果物空検知→自動修正フロー追加
- EmptyOutputHandlerで空出力を検知
- 空検知時はchaincrew_fix.pyを自動呼び出し
- 修正上限: 24時間で同一フローに対して3回まで

v3.9.1修正（2026-01-13）:
- feasibilityフロー等で出力が空になる問題を修正
- 問題: QA NG → decompose判定 → 出力なしで失敗
- 修正1: 分析系フロー（feasibility, quick, qa）は分解を試みない
- 修正2: 分解しない場合で出力があれば成功扱いにする

v3.9修正（2026-01-13）:
- quickフロー指定時はタスク分解をスキップ（判断タスクの分解は無意味）
- 問題: CEO判断タスクが分解されて「サブタスクの出力がありません」エラー
- 修正: flow_name != "auto" の場合は分解判定をスキップ

v3.8.2修正（2026-01-13）:
- pmo_integrator.pyのcontent_contains条件生成ロジックを修正
- 問題: ファイル作成タスクでcontent_containsが出力に一致せず失敗判定
- 修正: ファイル作成タスクはfile_exists条件のみで判定（pmo_integrator参照）

v3.8.1修正（2026-01-13）:
- _execute_subtasks()の出力統合ロジックを修正
- 問題: 成功したサブタスクでもoutputが空だとsuccessful_outputsに含まれなかった
- 修正: outputが空でも成功なら含める（data["success"]のみで判定）
- 追加: ファイル作成タスクの場合、作成されたファイル一覧をoutputに含める
- 追加: 空出力だが成功したケースのサマリーメッセージ

v3.7.2修正（2026-01-12）:
- _execute_subtasks()に成果物最終検証を追加
- サブタスク完了後もfile_exists条件を再チェック
- 不足ファイルがあれば失敗として返す（Vol.5問題の修正）

v3.7.1修正（2026-01-12）:
- _execute_subtasks()でサブタスク出力を統合して返すように修正
- 以前は「サブタスク N件完了」という文字列だけを返していたバグを修正

v3.5更新（依存関係チェック追加）:
- 依存関係レジストリを統合
- _extract_conditions()で依存先コードの更新チェックを追加
- エージェント定義作成時に関連Pythonコードの更新漏れを検出
"""

import uuid
import re
from pathlib import Path
from typing import List, Optional

from chaincrew.utils.constants import BASE_PATH, FLOWS
from chaincrew.utils.models import TaskConfig, TaskResult, CompletionCondition
from chaincrew.engine.execution import ExecutionLoop
from chaincrew.engine.flow_router import FlowRouter
from chaincrew.utils.pmo_integrator import PMOTaskIntegrator
from chaincrew.utils.dependency_registry import DependencyRegistry, ImpactAnalysis
from chaincrew.utils.empty_output_handler import EmptyOutputHandler
from chaincrew.agents.character_injector import CharacterInjector
from chaincrew.utils.operational_rules_injector import OperationalRulesInjector


class TaskOrchestrator:
    """タスク全体を統括"""

    def __init__(self, base_path: Path = None):
        self.base_path = base_path or BASE_PATH
        self.execution_loop = ExecutionLoop(self.base_path)
        self.pmo_integrator = PMOTaskIntegrator(self.base_path)
        self.flow_router = FlowRouter()
        self.dependency_registry = DependencyRegistry(self.base_path)
        self.empty_output_handler = EmptyOutputHandler()
        # v3.11: キャラクター注入
        self.character_injector = CharacterInjector(self.base_path)
        # v3.22: 運用ルール注入
        self.rules_injector = OperationalRulesInjector(self.base_path)

    async def execute(
        self,
        task: str,
        flow_name: str = "auto",
        completion_conditions: Optional[List[CompletionCondition]] = None
    ) -> TaskResult:
        """
        タスク実行のエントリーポイント

        Args:
            task: タスク内容
            flow_name: フロー名（"auto"なら自動選択）
            completion_conditions: 完了条件（オプション）

        Returns:
            TaskResult: 実行結果
        """
        # v3.9: フローが明示指定されている場合は分解をスキップ
        # quickフロー（CEO判断）等の判断タスクを分解するのは無意味
        decomposition_level = 1  # デフォルト: 分解不要

        if flow_name == "auto":
            # 1. タスク分析（分解が必要か判定）- autoの場合のみ
            decomposition_level = await self._analyze_task(task)

            # 2. 分解度数が4以上ならPMO Taskに分解依頼
            if decomposition_level >= 4:
                subtasks = await self.pmo_integrator.decompose(task)
                if subtasks:
                    return await self._execute_subtasks(subtasks, task)

            # 3. フロー決定（autoなら自動選択）
            flow_name = self.flow_router.select_flow(task)

        # フローが存在するか確認
        if flow_name not in FLOWS:
            flow_name = "content"  # デフォルト

        # v3.11: キャラクター注入
        # content/qaフローの場合、タスクにキャラクター定義を自動注入
        # v3.11.1: 技術文書はキャラクター適用除外（task引数追加）
        if self.character_injector.should_inject(flow_name, task):
            task = self.character_injector.inject(task, flow_name)

        # v3.22: 運用ルール注入
        # タスク内容に応じて必要な運用ルールを自動注入
        rules_injection = self.rules_injector.get_injection(task)
        if rules_injection:
            task = task + rules_injection

        # 4. 完了条件
        conditions = completion_conditions or self._extract_conditions(task)

        # 5. 実行ループ開始
        config = TaskConfig(
            task_id=str(uuid.uuid4())[:8],
            task=task,
            flow_name=flow_name,
            completion_conditions=conditions,
            decomposition_level=decomposition_level,
            max_retries=FLOWS[flow_name].get("max_retries", 3)
        )

        result = await self.execution_loop.run(config)

        # 分解が必要と判断された場合
        # v3.9.1: 分析系フロー（feasibility, quick, qa）は分解しない
        # これらのフローは判断・分析が目的であり、分解は不適切
        no_decompose_flows = ["feasibility", "quick", "qa"]
        if result.needs_decomposition and flow_name not in no_decompose_flows:
            subtasks = await self.pmo_integrator.decompose(task)
            if subtasks:
                return await self._execute_subtasks(subtasks, task)

        # v3.9.1: 分解しない場合、出力があればそのまま返す
        # needs_decomposition=Trueでも出力がある場合は成功扱いにする
        if result.needs_decomposition and result.output:
            result.success = True
            result.needs_decomposition = False

        # v3.10: 空出力検知→自動修正フロー
        empty_check = self.empty_output_handler.check(
            output=result.output,
            success=result.success,
            task_id=config.task_id
        )
        if empty_check.is_empty:
            # 空検知ログ＆自動修正試行
            fix_success, fix_message = self.empty_output_handler.handle_empty(
                task=task,
                task_id=config.task_id,
                flow_name=flow_name,
                error_info=result.error or ""
            )
            # 修正結果をresultに付加（再実行はしない、ログと通知のみ）
            result.error = (result.error or "") + f"\n[空出力検知] {empty_check.reason}"
            if fix_success:
                result.error += f"\n[自動修正試行] {fix_message}"
            else:
                result.error += f"\n[自動修正失敗] {fix_message}"

        return result

    async def _analyze_task(self, task: str) -> int:
        """
        タスクの分解度数を判定（1-5）

        Args:
            task: タスク内容

        Returns:
            int: 分解度数
        """
        return await self.pmo_integrator.estimate_decomposition_level(task)

    def _extract_conditions(self, task: str) -> List[CompletionCondition]:
        """
        タスクから完了条件を抽出

        v3.5: 依存関係チェック条件を追加
        - エージェント定義作成時は依存先Pythonコードの更新チェックを追加
        - ファイル作成時は影響範囲分析を実施

        Args:
            task: タスク内容

        Returns:
            List[CompletionCondition]: 完了条件リスト
        """
        conditions = []

        # デフォルト条件: Markdownテーブルなし
        conditions.append(CompletionCondition(
            description="Markdownテーブルなし",
            check_type="no_table",
            params={}
        ))

        # 「〜を作成」「〜を生成」のパターンから条件抽出
        create_patterns = [
            r"(.+?)を作成",
            r"(.+?)を生成",
            r"(.+?)を書け",
        ]
        for pattern in create_patterns:
            match = re.search(pattern, task)
            if match:
                target = match.group(1)
                conditions.append(CompletionCondition(
                    description=f"{target}が含まれている",
                    check_type="word_count",
                    params={"min": 100}  # 最低100文字
                ))
                break

        # ファイルパス指定があれば
        file_match = re.search(r'/[^\s]+\.(md|txt|json|py)', task)
        if file_match:
            relative_path = file_match.group()
            # プロジェクト相対パス（/data/...）を絶対パスに変換
            if relative_path.startswith('/'):
                full_path = str(self.base_path) + relative_path
            else:
                full_path = str(self.base_path / relative_path)
            conditions.append(CompletionCondition(
                description=f"ファイル {file_match.group()} が存在",
                check_type="file_exists",
                params={"path": full_path}
            ))

            # v3.5: 依存関係チェック条件を追加
            dependency_conditions = self._extract_dependency_conditions(full_path, task)
            conditions.extend(dependency_conditions)

        # v3.5: エージェント定義パターンの検出
        agent_patterns = [
            r"エージェント.*?定義.*?作成",
            r"エージェント.*?を作成",
            r"\.md.*?作成",
            r"agents/.*?\.md",
        ]
        for pattern in agent_patterns:
            if re.search(pattern, task):
                conditions.append(CompletionCondition(
                    description="依存先コードの更新チェック完了",
                    check_type="dependency_check",
                    params={"task": task}
                ))
                break

        return conditions

    def _extract_dependency_conditions(
        self,
        file_path: str,
        task: str
    ) -> List[CompletionCondition]:
        """
        依存関係に基づく完了条件を抽出

        エージェント定義を作成/更新する場合、関連するPythonコードの
        更新チェック条件を自動追加する。

        Args:
            file_path: 作成/更新されるファイルパス
            task: タスク内容

        Returns:
            List[CompletionCondition]: 依存関係チェック条件
        """
        conditions = []

        # エージェント定義ファイルの場合
        if "/agents/" in file_path and file_path.endswith(".md"):
            # 影響範囲を分析
            impact = self.dependency_registry.analyze_impact(file_path)

            # 更新が必要なファイルがあれば条件追加
            if impact.requires_update:
                for target_file in impact.requires_update:
                    suggestion = impact.update_suggestions.get(target_file, "")
                    conditions.append(CompletionCondition(
                        description=f"依存先更新: {Path(target_file).name}",
                        check_type="dependency_updated",
                        params={
                            "target_file": target_file,
                            "source_file": file_path,
                            "suggestion": suggestion
                        }
                    ))

            # 影響を受けるファイルの整合性チェック
            if impact.affected_files:
                for affected_file in impact.affected_files:
                    conditions.append(CompletionCondition(
                        description=f"整合性確認: {Path(affected_file).name}",
                        check_type="consistency_check",
                        params={
                            "affected_file": affected_file,
                            "source_file": file_path
                        }
                    ))

        return conditions

    def check_dependencies(self) -> dict:
        """
        依存関係の整合性チェックを実行

        Returns:
            dict: 問題カテゴリ→問題リスト
        """
        return self.dependency_registry.check_consistency()

    async def _execute_subtasks(
        self,
        subtasks: list,
        parent_task: str
    ) -> TaskResult:
        """
        サブタスクを順次実行

        v3.7.2修正:
        - サブタスク完了後に成果物の最終検証を追加
        - 期待されるファイル数が不足している場合は失敗として返す

        v3.7.1修正: サブタスク出力を統合して返す

        Args:
            subtasks: サブタスクリスト
            parent_task: 親タスク

        Returns:
            TaskResult: 統合された結果
        """
        parent_task_id = str(uuid.uuid4())[:8]
        configs = self.pmo_integrator.subtasks_to_configs(subtasks, parent_task_id)

        all_outputs = {}
        total_retry = 0
        total_duration = 0
        failed = False
        failed_reason = None

        for i, config in enumerate(configs):
            result = await self.execution_loop.run(config)
            all_outputs[f"subtask_{i+1}_{config.task_id}"] = {
                "task": config.task,
                "output": result.output,
                "success": result.success
            }
            total_retry += result.retry_count
            total_duration += result.duration_seconds

            if not result.success:
                failed = True
                failed_reason = result.error or result.qa_feedback or "サブタスク失敗"
                break

        # v3.7.2: サブタスク全成功後、成果物の最終検証
        if not failed:
            missing_files = self._verify_deliverables(parent_task, configs)
            if missing_files:
                failed = True
                failed_reason = f"成果物不足: {', '.join(missing_files)}"

        # v3.8.1: 成功したサブタスクの出力を統合（空出力も許容）
        successful_outputs = [
            data["output"]
            for data in all_outputs.values()
            if data["success"]  # outputが空でも成功なら含める
        ]

        # v3.8.1: 作成されたファイル一覧を収集
        created_files = []
        for config in configs:
            for cond in config.completion_conditions:
                if cond.check_type == "file_exists":
                    file_path = cond.params.get("path", "")
                    if file_path and Path(file_path).exists():
                        created_files.append(Path(file_path).name)

        # 統合された成果物を生成
        non_empty_outputs = [o for o in successful_outputs if o and o.strip()]
        if non_empty_outputs:
            integrated_output = "\n\n---\n\n".join(non_empty_outputs)
        elif created_files:
            # 出力は空だがファイルが作成された場合
            integrated_output = f"作成されたファイル: {', '.join(created_files)}"
        elif successful_outputs:
            # 全成功だが出力が空の場合
            integrated_output = f"全{len(successful_outputs)}件のサブタスクが成功しました"
        else:
            integrated_output = "サブタスクの出力がありません"

        return TaskResult(
            success=not failed,
            output=integrated_output,
            agent_outputs=all_outputs,
            retry_count=total_retry,
            task_id=parent_task_id,
            duration_seconds=total_duration,
            error=failed_reason if failed else None
        )

    def _verify_deliverables(self, parent_task: str, configs: list) -> List[str]:
        """
        成果物の最終検証

        v3.7.2追加: 親タスクから期待される成果物を抽出し、存在確認

        Args:
            parent_task: 親タスク
            configs: サブタスク設定リスト

        Returns:
            List[str]: 不足しているファイルのリスト
        """
        missing = []

        # 全サブタスクのfile_exists条件からパスを収集
        for config in configs:
            for cond in config.completion_conditions:
                if cond.check_type == "file_exists":
                    file_path = cond.params.get("path", "")
                    if file_path and not Path(file_path).exists():
                        missing.append(Path(file_path).name)

        return missing

    def list_flows(self) -> dict:
        """
        利用可能なフロー一覧を返す

        Returns:
            dict: フロー定義
        """
        return FLOWS
