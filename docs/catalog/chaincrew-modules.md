# ChainCrew モジュールカタログ

> 最終更新: 2026-02-03
> 担当: Test Engineer

---

## 概要

| 項目 | 数値 |
|------|------|
| 総モジュール数 | 43 |
| テスト済み | 21 |
| 未テスト | 22 |
| カバー率 | 49% |

> **注意**: Critical Quality Auditorによる検証済み（2026-02-03）

---

## カテゴリ別モジュール一覧

### 1. コア実行系（5モジュール）

| モジュール | 責務 | 主要クラス/関数 | テスト |
|-----------|------|----------------|--------|
| `execution.py` | 実行ループ制御、タスク実行の中核 | ExecutionLoop | ✅ test_execution.py |
| `orchestrator.py` | タスク統括、フロー制御 | TaskOrchestrator | ✅ test_orchestrator.py |
| `agent_runner.py` | エージェント実行、Claude CLI呼び出し | AgentRunner, InstanceRole, InstanceContext, RunResult | ✅ test_agent_runner_v324.py |
| `flow_router.py` | フロー選択、適切なフローへのルーティング | FlowRouter | ✅ test_flow_router.py |
| `completion.py` | 完了判定、タスク終了条件チェック | CompletionChecker | ✅ test_completion.py |

### 2. 掛け合いモード（4モジュール）

| モジュール | 責務 | 主要クラス/関数 | テスト |
|-----------|------|----------------|--------|
| `dual_instance_executor.py` | 2インスタンス掛け合い実行 | DualInstanceExecutor | ✅ test_dual_instance_executor.py |
| `triple_instance_executor.py` | 3人レビュー実行 | TripleInstanceExecutor | ✅ test_triple_instance_executor.py |
| `convergence_checker.py` | 収束判定、合意形成チェック | ConvergenceChecker | ✅ test_convergence_checker.py |
| `meta_review_evaluator.py` | 8軸評価、メタレビュー | MetaReviewEvaluator | ✅ test_meta_review_evaluator.py |

### 3. QA/検証系（4モジュール）

| モジュール | 責務 | 主要クラス/関数 | テスト |
|-----------|------|----------------|--------|
| `qa_validator.py` | QA検証、品質チェック | QAValidator | ✅ test_qa_search.py |
| `problem_detector.py` | 問題検知、エラー検出 | ProblemDetector | ✅ test_problem_detector.py |
| `over_engineering_detector.py` | 過剰設計検知 | OverEngineeringDetector | ✅ test_over_engineering_detector.py |
| `empty_output_handler.py` | 空出力検知・対処 | EmptyOutputHandler | ❌ |

### 4. PMO連携系（3モジュール）

| モジュール | 責務 | 主要クラス/関数 | テスト |
|-----------|------|----------------|--------|
| `pmo_integrator.py` | PMOタスク連携、チーム分解 | PMOTaskIntegrator | ❌ |
| `status_updater.py` | ステータス更新、current.md管理 | StatusUpdater | ❌ |
| `feedback_manager.py` | フィードバック管理、改善提案 | FeedbackManager | ✅ test_feedback_manager.py |

### 5. ハンドラ系（5モジュール）

| モジュール | 責務 | 主要クラス/関数 | テスト |
|-----------|------|----------------|--------|
| `retry_handler.py` | リトライ制御、失敗時再実行 | RetryHandler | ❌ |
| `article_handler.py` | 記事処理、公開前チェック | ArticleHandler | ❌ |
| `human_work_handler.py` | 人間作業依頼、User Ops連携 | HumanWorkHandler | ❌ |
| `git_handler.py` | Git操作、コミット・プッシュ | GitHandler | ✅ test_git_handler_v322.py |
| `output_manager.py` | 出力管理、ファイル書き出し | OutputFileManager | ❌ |

### 6. インジェクター系（4モジュール）

| モジュール | 責務 | 主要クラス/関数 | テスト |
|-----------|------|----------------|--------|
| `character_injector.py` | キャラクター注入、ペルソナ設定 | CharacterInjector | ❌ |
| `operational_rules_injector.py` | 運用ルール注入 | OperationalRulesInjector | ❌ |
| `copypilot_enforcer.py` | CopyPilot強制、コピー検証 | CopyPilotEnforcer, EnforcementResult | ❌ |
| `ui_review_enforcer.py` | UIレビュー強制 | UIReviewEnforcer | ❌ |

### 7. 設定/ユーティリティ（6モジュール）

| モジュール | 責務 | 主要クラス/関数 | テスト |
|-----------|------|----------------|--------|
| `__init__.py` | パッケージ初期化 | - | - |
| `constants.py` | 定数定義 | 各種定数 | ❌ |
| `models.py` | データモデル定義 | CompletionCondition, CompletionResult, QAValidationResult | ✅ test_audit_models.py |
| `agent_config_loader.py` | エージェント設定読込 | AgentConfigLoader | ✅ test_agent_config_loader.py |
| `frontmatter_parser.py` | Frontmatter解析 | FrontmatterParser, AgentRules | ❌ |
| `dependency_registry.py` | 依存関係管理 | DependencyRegistry, DependencyInfo, ImpactAnalysis | ✅ test_dependency_check.py |

### 8. 監視/モニタ（7モジュール）

| モジュール | 責務 | 主要クラス/関数 | テスト |
|-----------|------|----------------|--------|
| `monitor_app.py` | モニターアプリ、PyWebView UI | MonitorApp | ✅ test_monitor_*.py |
| `websocket_server.py` | WebSocket通信、リアルタイム更新 | WebSocketServer | ✅ test_websocket_server.py |
| `health_check.py` | ヘルスチェック、稼働確認 | HealthChecker | ❌ |
| `event_emitter.py` | イベント送出、進捗通知 | EventEmitter, ProgressEvent | ❌ |
| `screenshot_capture.py` | スクリーンショット取得 | ScreenshotCapture, CaptureResult | ❌ |
| `screenshot_trigger.py` | スクリーンショットトリガー | ScreenshotTrigger | ❌ |
| `stats.py` | タスク統計、実行履歴 | get_today_stats() | ❌ |

### 9. その他（5モジュール）

| モジュール | 責務 | 主要クラス/関数 | テスト |
|-----------|------|----------------|--------|
| `process_checker.py` | プロセス確認、実行状態チェック | is_task_running() | ✅ test_process_checker.py |
| `architecture_decisions.py` | アーキテクチャ決定、設計判断記録 | ArchitectureDecisions | ❌ |
| `app_dev_workflow.py` | アプリ開発ワークフロー | AppDevWorkflow | ❌ |
| `autonomous_runner.py` | 自律実行、無人運転 | AutonomousRunner | ❌ |
| `safe_kill.py` | 安全停止、プロセス終了 | safe_kill() | ❌ |

---

## テスト対応マトリクス

### テスト済みモジュール（18件）

| モジュール | テストファイル | テスト種別 |
|-----------|---------------|-----------|
| execution.py | test_execution.py | Unit |
| agent_runner.py | test_agent_runner_v324.py | Unit |
| dual_instance_executor.py | test_dual_instance_executor.py | Unit |
| triple_instance_executor.py | test_triple_instance_executor.py | Unit |
| convergence_checker.py | test_convergence_checker.py | Unit |
| meta_review_evaluator.py | test_meta_review_evaluator.py | Unit |
| qa_validator.py | test_qa_search.py | Unit |
| problem_detector.py | test_problem_detector.py | Unit |
| over_engineering_detector.py | test_over_engineering_detector.py | Integration |
| feedback_manager.py | test_feedback_manager.py | Unit |
| git_handler.py | test_git_handler_v322.py | Unit |
| models.py | test_audit_models.py | Unit |
| agent_config_loader.py | test_agent_config_loader.py | Integration |
| dependency_registry.py | test_dependency_check.py | Unit |
| monitor_app.py | test_monitor_*.py | Unit |
| websocket_server.py | test_websocket_server.py | Unit |
| process_checker.py | test_process_checker.py | Unit |
| (hooks関連) | test_hooks.py, test_post_task_hook.py | Unit |

### 未テストモジュール（22件）- 要テスト作成

| 優先度 | モジュール | 理由 |
|--------|-----------|------|
| P1 | retry_handler.py | 障害復旧に重要 |
| P1 | pmo_integrator.py | PMO連携の要 |
| P1 | status_updater.py | 状態管理の要 |
| P1 | empty_output_handler.py | エラー対処に重要 |
| P1 | character_injector.py | 品質に影響 |
| P1 | operational_rules_injector.py | ルール適用に重要 |
| P2 | article_handler.py | 記事処理 |
| P2 | human_work_handler.py | User Ops連携 |
| P2 | output_manager.py | 出力管理 |
| P2 | copypilot_enforcer.py | コピー検証 |
| P2 | ui_review_enforcer.py | UIレビュー |
| P2 | frontmatter_parser.py | 設定解析 |
| P2 | health_check.py | ヘルスチェック |
| P2 | event_emitter.py | イベント送出 |
| P2 | screenshot_capture.py | スクリーンショット |
| P2 | screenshot_trigger.py | スクリーンショット |
| P2 | stats.py | 統計 |
| P2 | architecture_decisions.py | 設計判断 |
| P2 | app_dev_workflow.py | ワークフロー |
| P2 | autonomous_runner.py | 自律実行 |
| P2 | safe_kill.py | 安全停止 |
| P2 | constants.py | 定数（テスト不要の可能性） |

---

## 依存関係グラフ（主要）

```
execution.py
    ├── orchestrator.py
    │       ├── agent_runner.py
    │       ├── flow_router.py
    │       └── completion.py
    ├── models.py
    └── constants.py

dual_instance_executor.py
    ├── convergence_checker.py
    └── meta_review_evaluator.py

pmo_integrator.py
    ├── status_updater.py
    └── feedback_manager.py

monitor_app.py
    ├── websocket_server.py
    └── event_emitter.py
```

---

## 更新履歴

| 日付 | 変更内容 |
|------|----------|
| 2026-02-03 | 初版作成（QA-001完了） |
| 2026-02-03 | Critical Quality Auditorレビュー後修正: テスト有無更新(18→21)、クラス名修正(PMOTaskIntegrator)、カバー率修正(42%→49%) |
