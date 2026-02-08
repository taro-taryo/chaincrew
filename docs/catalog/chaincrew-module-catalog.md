# ChainCrew モジュールカタログ

> 自動生成: 2026-02-03 16:42
> 生成元: scripts/catalog_generator.py

---

## 概要

| 項目 | 数値 |
|------|------|
| モジュール数 | 47 |
| クラス数 | 107 |
| 関数数 | 91 |
| 総行数 | 19,132 |

---

## モジュール一覧

### 1. chaincrew.__init__

**説明**: ChainCrew v3.21 - 組織実行エンジン

**ファイル**: `scripts/chaincrew/__init__.py`
**行数**: 171

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `is_sdk_available` | claude-agent-sdkが利用可能かどうかを返す |  |
| `require_sdk` | SDKが必要な機能を使おうとした時のエラーメッセージを生成 | func_name: str |

---

### 2. chaincrew.agent_config_loader

**説明**: ChainCrew v3.23.0 - Agent Config Loader

**ファイル**: `scripts/chaincrew/agent_config_loader.py`
**行数**: 377

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `RuleDefinition` | 個別ルール定義 | 0 |
| `LoadedAgentConfig` | ロードされたエージェント設定 | 0 |
| `AgentConfigLoader` | エージェント設定ロードクラス | 11 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_agent_config_loader` | グローバルローダーインスタンスを取得 |  |
| `load_agent_config` | エージェント設定をロード（ショートカット関数） | agent_id: str |
| `reset_agent_config_loader` | グローバルローダーをリセット（テスト用） |  |

---

### 3. chaincrew.agent_runner

**説明**: ChainCrew v3.24 - エージェント実行

**ファイル**: `scripts/chaincrew/agent_runner.py`
**行数**: 752

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `InstanceRole` | インスタンスの役割 | 0 |
| `InstanceContext` | インスタンス間のコンテキスト情報 | 3 |
| `RunResult` | 実行結果 | 0 |
| `AgentRunner` | エージェント実行クラス | 17 |

---

### 4. chaincrew.app_dev_workflow

**説明**: アプリ開発ワークフロー強制システム

**ファイル**: `scripts/chaincrew/app_dev_workflow.py`
**行数**: 225

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `detect_component` | タスク内容からコンポーネントを推定 | task: str |
| `get_owner_info` | コンポーネントの担当者情報を取得 | component: str |
| `check_architecture_requirements` | アーキテクチャ要件をチェック | component: str |
| `start_app_dev_workflow` | アプリ開発ワークフローを開始 | task: str |
| `print_workflow_result` | ワークフロー結果を表示 | result: dict |

---

### 5. chaincrew.architecture_decisions

**説明**: アーキテクチャ判断記録・強制参照システム

**ファイル**: `scripts/chaincrew/architecture_decisions.py`
**行数**: 205

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `ensure_data_dir` | データディレクトリ作成 |  |
| `load_decisions` | 判断記録を読み込み |  |
| `save_decisions` | 判断記録を保存 | decisions: dict |
| `check_component` | コンポーネントに関する過去の判断を確認 | component: str |
| `add_decision` | 新しいアーキテクチャ判断を追加 | component: str, decision: str, reason: str, ... |
| `list_decisions` | 全判断を一覧表示 |  |
| `must_check_before_development` | 開発前の強制チェック | component: str |

---

### 6. chaincrew.article_handler

**説明**: ChainCrew - 記事管理ハンドラー

**ファイル**: `scripts/chaincrew/article_handler.py`
**行数**: 215

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `ArticleUpdateResult` | 記事更新結果 | 0 |
| `ArticleHandler` | 記事管理ハンドラー | 4 |

---

### 7. chaincrew.autonomous_runner

**説明**: ChainCrew v3.24 - 自律実行ランナー

**ファイル**: `scripts/chaincrew/autonomous_runner.py`
**行数**: 607

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `log` | ログ出力 | message: str, level: str |
| `save_pid` | PIDファイルを保存 |  |
| `cleanup_pid` | PIDファイルを削除 |  |
| `signal_handler` | シグナルハンドラ | signum, frame |
| `is_chaincrew_worker_running` | chaincrew_worker.py が起動中かどうかをチェック |  |
| `check_dependencies_satisfied` | タスクの依存関係が満たされているかチェック | task: dict, stack: list |
| `get_next_task_from_queue` | キューから次のタスクを取得（依存関係をチェック） |  |
| `update_task_status` | タスクステータスを更新 | task_id: str, status: str, result: str |
| `run_problem_detector` | 問題検出を実行してタスクを自動生成 |  |
| `generate_autonomous_task` | 自律的に次のタスクを決定・生成 |  |
| `run_claude_cli` | Claude CLIを実行 | task: str, max_turns: int, dry_run: bool |
| `run_autonomous` | 自律実行メイン | task: str, from_queue: bool, max_turns: int, ... |
| `main` | メインエントリ |  |

---

### 8. chaincrew.character_injector

**説明**: ChainCrew v3.12.1 - キャラクター注入（汎用化対応版）

**ファイル**: `scripts/chaincrew/character_injector.py`
**行数**: 440

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `CharacterConfig` | キャラクター設定（後方互換用） | 0 |
| `CharacterInjector` | キャラクター定義の自動注入 | 12 |

---

### 9. chaincrew.completion

**説明**: ChainCrew v3.5 - Python完了条件チェック

**ファイル**: `scripts/chaincrew/completion.py`
**行数**: 315

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `CompletionChecker` | Pythonによる完了条件チェック | 9 |

---

### 10. chaincrew.constants

**説明**: ChainCrew v3.24 - 定数定義

**ファイル**: `scripts/chaincrew/constants.py`
**行数**: 481

---

### 11. chaincrew.convergence_checker

**説明**: ConvergenceChecker - 収束判定ロジック

**ファイル**: `scripts/chaincrew/convergence_checker.py`
**行数**: 526

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `ConvergenceResult` | 収束判定結果 | 0 |
| `FlowConvergenceRule` | フロー別収束ルール | 1 |
| `ConvergenceMetrics` | 収束メトリクス | 0 |
| `ConvergenceChecker` | 収束判定チェッカー | 18 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_convergence_checker` | グローバルConvergenceCheckerを取得 | config_path: Optional[Path] |
| `check_convergence` | 収束判定（後方互換性用関数） | feedback: str, round_num: int, flow: str, ... |

---

### 12. chaincrew.copypilot_enforcer

**説明**: ChainCrew - CopyPilot検証モジュール

**ファイル**: `scripts/chaincrew/copypilot_enforcer.py`
**行数**: 344

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `EnforcementResult` | 自動検証結果 | 0 |
| `CopyPilotEnforcer` | CopyPilot自動検証クラス | 7 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_enforcer` | CopyPilotEnforcerのシングルトンインスタンス取得 | base_path: Optional[Path] |

---

### 13. chaincrew.dependency_registry

**説明**: ChainCrew v3.5 - 依存関係レジストリ

**ファイル**: `scripts/chaincrew/dependency_registry.py`
**行数**: 269

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `DependencyInfo` | 依存関係情報 | 0 |
| `ImpactAnalysis` | 影響範囲分析結果 | 0 |
| `DependencyRegistry` | 依存関係レジストリ | 8 |

---

### 14. chaincrew.dual_instance_executor

**説明**: ChainCrew v3.17.0 - 2インスタンス掛け合いシステム

**ファイル**: `scripts/chaincrew/dual_instance_executor.py`
**行数**: 572

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `RoundResult` | 1ラウンドの結果 | 0 |
| `DualInstanceResult` | 掛け合い全体の結果 | 0 |
| `DualInstanceExecutor` | 2インスタンス掛け合いシステム | 13 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_dual_instance_executor` | グローバルDualInstanceExecutorを取得 |  |

---

### 15. chaincrew.empty_output_handler

**説明**: Empty Output Handler v1.0

**ファイル**: `scripts/chaincrew/empty_output_handler.py`
**行数**: 321

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `EmptyOutputResult` | 空検知結果 | 0 |
| `EmptyOutputHandler` | 成果物空検知→自動修正ハンドラー | 9 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `test_empty_handler` | テスト |  |

---

### 16. chaincrew.event_emitter

**説明**: ChainCrew Event Emitter - 進捗イベント発行

**ファイル**: `scripts/chaincrew/event_emitter.py`
**行数**: 417

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `ProgressEvent` | 進捗イベントデータ（UIフォーマット準拠） | 1 |
| `EventEmitter` | イベント発行クラス | 27 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_emitter` | グローバルEventEmitterを取得 |  |
| `reset_emitter` | グローバルEventEmitterをリセット（テスト用） |  |

---

### 17. chaincrew.execution

**説明**: ChainCrew v3.21.0 - 実行ループ制御

**ファイル**: `scripts/chaincrew/execution.py`
**行数**: 1102

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `ExecutionLoop` | 実行ループ制御 | 7 |

---

### 18. chaincrew.failure_analyzer

**説明**: Failure Analyzer - テスト失敗の原因診断

**ファイル**: `scripts/chaincrew/failure_analyzer.py`
**行数**: 338

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `FailureCategory` | 失敗カテゴリ | 0 |
| `Diagnosis` | 診断結果 | 1 |
| `TestResult` | テスト結果 | 0 |
| `FailureAnalyzer` | テスト失敗の原因を診断するコンポーネント | 9 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_analyzer` | FailureAnalyzerインスタンスを取得 |  |

---

### 19. chaincrew.feedback_manager

**説明**: ChainCrew v3.22.0 - フィードバック構造化管理

**ファイル**: `scripts/chaincrew/feedback_manager.py`
**行数**: 701

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `Issue` | 指摘事項 | 1 |
| `ReviewFeedback` | Reviewer → Producer へのフィードバック | 2 |
| `FeedbackHistoryEntry` | フィードバック履歴エントリ | 0 |
| `FeedbackHistory` | タスクの全フィードバック履歴 | 1 |
| `FeedbackManager` | フィードバックの構造化・管理・記録 | 22 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_feedback_manager` | グローバルFeedbackManagerを取得 |  |
| `reset_feedback_manager` | グローバルFeedbackManagerをリセット（テスト用） |  |

---

### 20. chaincrew.flow_router

**説明**: ChainCrew v3.3 - 動的フロー決定

**ファイル**: `scripts/chaincrew/flow_router.py`
**行数**: 85

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `FlowRouter` | 動的フロー決定 | 3 |

---

### 21. chaincrew.frontmatter_parser

**説明**: ChainCrew v3.23.0 - Frontmatter Parser

**ファイル**: `scripts/chaincrew/frontmatter_parser.py`
**行数**: 338

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `AgentRules` | エージェントに適用されるルール設定 | 0 |
| `AgentHooks` | エージェント固有のフック設定 | 0 |
| `IOConstraints` | 入出力制約 | 0 |
| `TimeBox` | タイムボックス設定 | 0 |
| `ReviewConfig` | レビュー設定 | 0 |
| `AgentFrontmatter` | エージェント定義のFrontmatter | 0 |
| `FrontmatterParser` | Markdownファイルからフロントマターを解析するパーサー | 6 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `extract_body_without_frontmatter` | フロントマターを除いた本文を取得 | content: str |
| `has_frontmatter` | フロントマターが存在するか確認 | content: str |
| `get_frontmatter_parser` | グローバルパーサーインスタンスを取得 | agents_path: Path |
| `reset_frontmatter_parser` | グローバルパーサーをリセット（テスト用） |  |

---

### 22. chaincrew.gate_auditor

**説明**: Gate Auditor - Critical Quality Auditor Gate統合

**ファイル**: `scripts/chaincrew/gate_auditor.py`
**行数**: 458

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `AuditFinding` | 監査で検出された問題 | 0 |
| `AuditResult` | 監査結果 | 2 |
| `GateAuditor` | Gate Auditor - フロー完了時の品質監査 | 13 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_auditor` | GateAuditorインスタンスを取得 | base_path: Path |

---

### 23. chaincrew.git_handler

**説明**: ChainCrew v3.22.0 - Git操作ハンドラー

**ファイル**: `scripts/chaincrew/git_handler.py`
**行数**: 488

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `CommitGranularity` | コミット粒度 | 0 |
| `CommitDecision` | コミット判断結果 | 0 |
| `GitHandler` | Git操作ハンドラー | 13 |

---

### 24. chaincrew.heal_engine

**説明**: Heal Engine - 自己修復エンジン

**ファイル**: `scripts/chaincrew/heal_engine.py`
**行数**: 354

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `HealStatus` | 修復ステータス | 0 |
| `HealConfig` | 自己修復設定 | 0 |
| `HealContext` | 修復コンテキスト | 0 |
| `HealResult` | 修復結果 | 1 |
| `HealEngine` | 自己修復エンジン | 7 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_heal_engine` | HealEngineインスタンスを取得 | config: HealConfig, base_path: Path |

---

### 25. chaincrew.health_check

**説明**: ChainCrew Health Check - モニターシステムのヘルスチェック

**ファイル**: `scripts/chaincrew/health_check.py`
**行数**: 348

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `HealthCheckResult` | ヘルスチェック結果 | 4 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_current_port` | 現在使用中のWebSocketポートを取得 |  |
| `get_monitor_pid` | モニターのPIDを取得 |  |
| `check_process` | ChainCrewモニターのプロセス存在チェック |  |
| `check_websocket` | WebSocket接続確認（ポート接続テスト） |  |
| `check_task_execution` | タスク実行テスト（簡単なタスクを投げて結果確認） |  |
| `run_health_check` | 全ヘルスチェックを実行 |  |
| `main` | CLI実行用エントリーポイント |  |

---

### 26. chaincrew.human_work_handler

**説明**: ChainCrew - 人間作業ハンドラー

**ファイル**: `scripts/chaincrew/human_work_handler.py`
**行数**: 638

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `CopyPilotEnforcementError` | CopyPilot強制違反エラー | 1 |
| `HumanWorkTask` | 人間作業タスク | 0 |
| `HumanWorkHandler` | 人間作業ハンドラー | 14 |

---

### 27. chaincrew.meta_review_evaluator

**説明**: ChainCrew v3.23.0 - Meta-Review Evaluator

**ファイル**: `scripts/chaincrew/meta_review_evaluator.py`
**行数**: 1068

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `QualityScore` | レビュー品質スコア | 0 |
| `ExcessiveDetection` | 過剰指摘検出結果 | 0 |
| `InsufficientDetection` | 不十分指摘検出結果 | 0 |
| `ConvergenceDecision` | 収束判定結果 | 0 |
| `MetaEvaluationResult` | Meta-Review評価結果 | 0 |
| `MetaReviewEvaluator` | 8軸評価システムを提供するMeta-Review評価クラス | 11 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `score_specificity` | 具体性スコア | feedback: str |
| `score_evidence_based` | 根拠性スコア | feedback: str |
| `score_prioritization` | 優先度付けスコア | feedback: str |
| `score_constructiveness` | 建設性スコア | feedback: str |
| `score_scope_fit` | スコープ適合性スコア | feedback: str, task_requirements: List[str] |
| `score_feasibility` | 実現可能性スコア | feedback: str |
| `score_consistency` | 一貫性スコア | current_feedback: str, previous_feedbacks: List[str] |
| `score_completeness` | 完結性スコア | current_issues: Set[str], previous_issues: Set[str], round_number: int |
| `get_meta_review_evaluator` | グローバル評価インスタンスを取得 |  |
| `reset_meta_review_evaluator` | グローバル評価インスタンスをリセット（テスト用） |  |

---

### 28. chaincrew.models

**説明**: ChainCrew v3.3 - データモデル定義

**ファイル**: `scripts/chaincrew/models.py`
**行数**: 112

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `CompletionCondition` | 完了条件 | 0 |
| `CompletionResult` | 完了チェック結果 | 0 |
| `QAValidationResult` | QA検証結果 | 0 |
| `RetryDecision` | リトライ判断結果 | 0 |
| `SubTask` | 分解されたサブタスク | 0 |
| `TaskConfig` | タスク設定 | 0 |
| `TaskResult` | タスク実行結果 | 0 |
| `FlowResult` | フロー実行結果（v3.2互換） | 0 |
| `DualInstanceRound` | 掛け合い1ラウンドの結果 | 0 |
| `DualInstanceConfig` | 掛け合い設定 | 0 |

---

### 29. chaincrew.monitor_app

**説明**: ChainCrew Monitor - ネイティブウィンドウアプリケーション

**ファイル**: `scripts/chaincrew/monitor_app.py`
**行数**: 176

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_current_port` | 現在使用中のWebSocketポートを取得 |  |
| `launch_monitor_window` | モニターをネイティブウィンドウで起動 | port: Optional[int], width: int, height: int, ... |
| `launch_monitor_window_async` | モニターをネイティブウィンドウで非同期起動（別スレッド） | port: Optional[int], width: int, height: int, ... |

---

### 30. chaincrew.operational_rules_injector

**説明**: ChainCrew - 運用ルール注入

**ファイル**: `scripts/chaincrew/operational_rules_injector.py`
**行数**: 80

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `OperationalRulesInjector` | タスク内容に応じた運用ルール注入 | 4 |

---

### 31. chaincrew.orchestrator

**説明**: ChainCrew v3.22.0 - タスクオーケストレーター

**ファイル**: `scripts/chaincrew/orchestrator.py`
**行数**: 466

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `TaskOrchestrator` | タスク全体を統括 | 9 |

---

### 32. chaincrew.output_manager

**説明**: ChainCrew v3.3 - 中間出力ファイル管理

**ファイル**: `scripts/chaincrew/output_manager.py`
**行数**: 133

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `OutputFileManager` | 中間出力のファイル保存 | 7 |

---

### 33. chaincrew.over_engineering_detector

**説明**: ChainCrew v3.23.0 - Over-Engineering Detector

**ファイル**: `scripts/chaincrew/over_engineering_detector.py`
**行数**: 699

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `Detection` | 検知結果 | 0 |
| `OverEngineeringReport` | 過剰設計検知レポート | 0 |
| `TimeBoxStatus` | タイムボックス状態 | 0 |
| `OverEngineeringDetector` | 過剰設計検知クラス | 15 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_over_engineering_detector` | グローバル検知インスタンスを取得 |  |
| `reset_over_engineering_detector` | グローバル検知インスタンスをリセット（テスト用） |  |

---

### 34. chaincrew.patch_generator

**説明**: Patch Generator - 修復パッチ生成

**ファイル**: `scripts/chaincrew/patch_generator.py`
**行数**: 553

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `PatchType` | パッチ種別 | 0 |
| `Patch` | 修復パッチ | 1 |
| `PatchResult` | パッチ適用結果 | 0 |
| `PatchGenerator` | 修復パッチ生成器 | 16 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_generator` | PatchGeneratorインスタンスを取得 | base_path: Path |

---

### 35. chaincrew.pmo_integrator

**説明**: ChainCrew v3.8.2 - タスク分解専門家連携

**ファイル**: `scripts/chaincrew/pmo_integrator.py`
**行数**: 329

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `PMOTaskIntegrator` | タスク分解専門家との連携 | 8 |

---

### 36. chaincrew.problem_detector

**説明**: ChainCrew Problem Detector - 自己問題発見・タスク自動生成

**ファイル**: `scripts/chaincrew/problem_detector.py`
**行数**: 928

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `DetectionCategory` | - | 0 |
| `Severity` | - | 0 |
| `Problem` | 検出された問題 | 0 |
| `DetectionResult` | 検出結果全体 | 0 |
| `ProblemDetector` | 問題検出のメインクラス | 22 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `generate_tasks_from_problems` | 検出した問題からタスクを生成 | problems: List[Problem], auto_queue: bool |
| `main` | - |  |

---

### 37. chaincrew.process_checker

**説明**: ChainCrew プロセス稼働確認ユーティリティ

**ファイル**: `scripts/chaincrew/process_checker.py`
**行数**: 195

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `is_task_running` | 特定のタスクが実行中かどうかを確認 | task_id: str |
| `is_chaincrew_running` | いずれかのChainCrewタスクが実行中かどうかを確認 |  |
| `get_running_tasks` | 実行中の全タスク情報を取得 |  |
| `cleanup_stale_files` | 古い（プロセスが存在しない）追跡ファイルを削除 |  |
| `main` | コマンドライン実行 |  |

---

### 38. chaincrew.qa_validator

**説明**: ChainCrew v3.3 - 独立Claude検証

**ファイル**: `scripts/chaincrew/qa_validator.py`
**行数**: 162

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `QAValidator` | 独立Claudeによる出力検証 | 4 |

---

### 39. chaincrew.retry_handler

**説明**: ChainCrew v3.3 - リトライ・改善ロジック

**ファイル**: `scripts/chaincrew/retry_handler.py`
**行数**: 116

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `RetryHandler` | QA NG時のリトライ・改善ロジック | 3 |

---

### 40. chaincrew.safe_kill

**説明**: 安全なプロセス終了ヘルパー

**ファイル**: `scripts/chaincrew/safe_kill.py`
**行数**: 62

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `safe_kill` | PIDファイルを使って安全にプロセスを終了 | component: str |
| `safe_kill_all` | 全ChainCrewプロセスを安全に終了 |  |

---

### 41. chaincrew.screenshot_capture

**説明**: ChainCrew - スクリーンショットキャプチャユーティリティ

**ファイル**: `scripts/chaincrew/screenshot_capture.py`
**行数**: 372

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `CaptureResult` | キャプチャ結果 | 0 |
| `ScreenshotCapture` | スクリーンショットキャプチャユーティリティ | 8 |

---

### 42. chaincrew.screenshot_trigger

**説明**: ChainCrew Monitor スクリーンショットトリガー

**ファイル**: `scripts/chaincrew/screenshot_trigger.py`
**行数**: 169

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `request_screenshot` | スクリーンショットリクエストを送信し、結果を返す | port: int, output_path: str, timeout: float |
| `take_screenshot` | スクリーンショットを取得（同期API） | port: int, output_path: str, timeout: float |
| `main` | - |  |

---

### 43. chaincrew.stats

**説明**: ChainCrewタスク統計モジュール

**ファイル**: `scripts/chaincrew/stats.py`
**行数**: 111

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_today_stats` | 今日のタスク統計を取得する。 | target_date: BinOp |
| `main` | CLI実行時のエントリポイント。 |  |

---

### 44. chaincrew.status_updater

**説明**: ChainCrew v3.3 - current.md/completed.md自動更新

**ファイル**: `scripts/chaincrew/status_updater.py`
**行数**: 161

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `StatusUpdater` | current.md/completed.md自動更新 | 5 |

---

### 45. chaincrew.triple_instance_executor

**説明**: ChainCrew v3.23.0 - 3インスタンスレビューシステム

**ファイル**: `scripts/chaincrew/triple_instance_executor.py`
**行数**: 1040

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `MetaReviewResult` | Meta-Reviewerの評価結果 | 0 |
| `TripleRoundResult` | 1ラウンドの結果 | 0 |
| `TripleInstanceResult` | 掛け合い全体の結果 | 0 |
| `TripleInstanceExecutor` | 3インスタンスレビューシステム | 17 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_triple_instance_executor` | グローバルTripleInstanceExecutorを取得 |  |
| `reset_triple_instance_executor` | グローバルTripleInstanceExecutorをリセット（テスト用） |  |

---

### 46. chaincrew.ui_review_enforcer

**説明**: ChainCrew - UI/UXレビュー自動チェッカー

**ファイル**: `scripts/chaincrew/ui_review_enforcer.py`
**行数**: 655

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `UIReviewResult` | UIレビュー結果 | 1 |
| `ScreenshotResult` | スクリーンショット取得結果 | 0 |
| `UIReviewEnforcer` | UI/UXレビュー自動チェッカー | 13 |

---

### 47. chaincrew.websocket_server

**説明**: ChainCrew WebSocket Server - 進捗可視化用WebSocketサーバー

**ファイル**: `scripts/chaincrew/websocket_server.py`
**行数**: 458

#### クラス

| クラス名 | 説明 | メソッド数 |
|----------|------|-----------|
| `WebSocketServer` | WebSocketサーバー | 15 |

#### 関数

| 関数名 | 説明 | 引数 |
|--------|------|------|
| `get_server` | グローバルWebSocketServerを取得 |  |
| `start_monitor_server` | モニターサーバーを起動 | open_browser: bool |
| `stop_monitor_server` | モニターサーバーを停止 |  |

---

## 依存関係マップ

```
chaincrew.__init__
  └─ models
  └─ constants
  └─ event_emitter
chaincrew.agent_config_loader
  └─ pathlib
  └─ typing
  └─ dataclasses
  └─ frontmatter_parser
chaincrew.agent_runner
  └─ datetime
  └─ pathlib
  └─ typing
  └─ dataclasses
  └─ claude_agent_sdk
chaincrew.app_dev_workflow
  └─ pathlib
  └─ typing
  └─ architecture_decisions
chaincrew.architecture_decisions
  └─ datetime
  └─ pathlib
  └─ typing
chaincrew.article_handler
  └─ pathlib
  └─ typing
  └─ dataclasses
  └─ constants
  └─ pre_publish_check
chaincrew.autonomous_runner
  └─ datetime
  └─ pathlib
  └─ typing
  └─ python_env
chaincrew.character_injector
  └─ pathlib
  └─ typing
  └─ dataclasses
chaincrew.completion
  └─ pathlib
  └─ typing
  └─ models
chaincrew.constants
  └─ pathlib
chaincrew.convergence_checker
  └─ dataclasses
  └─ datetime
  └─ pathlib
  └─ typing
chaincrew.copypilot_enforcer
  └─ datetime
  └─ pathlib
  └─ dataclasses
  └─ typing
chaincrew.dependency_registry
  └─ pathlib
  └─ dataclasses
  └─ typing
chaincrew.dual_instance_executor
  └─ datetime
  └─ pathlib
  └─ typing
  └─ dataclasses
  └─ constants
chaincrew.empty_output_handler
  └─ datetime
  └─ pathlib
  └─ typing
  └─ dataclasses
chaincrew.event_emitter
  └─ datetime
  └─ typing
  └─ dataclasses
chaincrew.execution
  └─ datetime
  └─ pathlib
  └─ constants
  └─ models
  └─ agent_runner
chaincrew.failure_analyzer
  └─ dataclasses
  └─ enum
  └─ typing
  └─ pathlib
chaincrew.feedback_manager
  └─ dataclasses
  └─ datetime
  └─ pathlib
  └─ typing
  └─ constants
chaincrew.flow_router
  └─ typing
  └─ constants
chaincrew.frontmatter_parser
  └─ pathlib
  └─ typing
  └─ dataclasses
chaincrew.gate_auditor
  └─ datetime
  └─ pathlib
  └─ typing
  └─ dataclasses
  └─ constants
chaincrew.git_handler
  └─ datetime
  └─ enum
  └─ dataclasses
  └─ pathlib
  └─ typing
chaincrew.heal_engine
  └─ dataclasses
  └─ datetime
  └─ enum
  └─ typing
  └─ pathlib
chaincrew.health_check
  └─ datetime
  └─ pathlib
  └─ typing
chaincrew.human_work_handler
  └─ datetime
  └─ pathlib
  └─ typing
  └─ dataclasses
  └─ constants
chaincrew.meta_review_evaluator
  └─ pathlib
  └─ datetime
  └─ typing
  └─ dataclasses
  └─ collections
chaincrew.models
  └─ dataclasses
  └─ typing
chaincrew.monitor_app
  └─ pathlib
  └─ typing
chaincrew.operational_rules_injector
  └─ pathlib
  └─ typing
chaincrew.orchestrator
  └─ pathlib
  └─ typing
  └─ constants
  └─ models
  └─ execution
chaincrew.output_manager
  └─ datetime
  └─ pathlib
  └─ constants
chaincrew.over_engineering_detector
  └─ datetime
  └─ pathlib
  └─ typing
  └─ dataclasses
chaincrew.patch_generator
  └─ dataclasses
  └─ enum
  └─ typing
  └─ pathlib
  └─ failure_analyzer
chaincrew.pmo_integrator
  └─ typing
  └─ constants
  └─ models
  └─ agent_runner
chaincrew.problem_detector
  └─ dataclasses
  └─ datetime
  └─ enum
  └─ pathlib
  └─ typing
chaincrew.process_checker
  └─ datetime
  └─ pathlib
  └─ typing
chaincrew.qa_validator
  └─ typing
  └─ claude_agent_sdk
  └─ models
chaincrew.retry_handler
  └─ constants
  └─ models
chaincrew.safe_kill
  └─ pathlib
chaincrew.screenshot_capture
  └─ datetime
  └─ pathlib
  └─ typing
  └─ dataclasses
chaincrew.screenshot_trigger
  └─ datetime
  └─ pathlib
chaincrew.stats
  └─ datetime
  └─ pathlib
  └─ typing
chaincrew.status_updater
  └─ datetime
  └─ pathlib
  └─ constants
  └─ models
  └─ status_hook
chaincrew.triple_instance_executor
  └─ datetime
  └─ pathlib
  └─ typing
  └─ dataclasses
  └─ constants
chaincrew.ui_review_enforcer
  └─ datetime
  └─ pathlib
  └─ typing
  └─ dataclasses
  └─ constants
chaincrew.websocket_server
  └─ pathlib
  └─ typing
  └─ datetime
```

---

*自動生成: scripts/catalog_generator.py*