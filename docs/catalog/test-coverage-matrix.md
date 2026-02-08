# テストカバレッジマトリクス

> 最終更新: 2026-02-03
> 担当: Test Engineer

---

## サマリー

| 指標 | 数値 |
|------|------|
| 総モジュール数 | 43 |
| テスト済みモジュール | 18 |
| 未テストモジュール | 25 |
| **モジュールカバー率** | **42%** |
| 総テストファイル数 | 38 |

---

## カバレッジマトリクス

### scripts/chaincrew/ モジュール vs テストファイル

| # | モジュール | テストファイル | 種別 | 状態 |
|---|-----------|---------------|------|------|
| 1 | `__init__.py` | - | - | N/A |
| 2 | `agent_config_loader.py` | `test_agent_config_loader.py` | Integration | ✅ |
| 3 | `agent_runner.py` | `test_agent_runner_v324.py` | Unit | ✅ |
| 4 | `app_dev_workflow.py` | - | - | ❌ |
| 5 | `architecture_decisions.py` | - | - | ❌ |
| 6 | `article_handler.py` | - | - | ❌ |
| 7 | `autonomous_runner.py` | - | - | ❌ |
| 8 | `character_injector.py` | - | - | ❌ |
| 9 | `completion.py` | - | - | ❌ |
| 10 | `constants.py` | - | - | ❌ (低優先) |
| 11 | `convergence_checker.py` | `test_convergence_checker.py` | Unit | ✅ |
| 12 | `copypilot_enforcer.py` | - | - | ❌ |
| 13 | `dependency_registry.py` | `test_dependency_check.py` | Unit | ✅ |
| 14 | `dual_instance_executor.py` | `test_dual_instance_executor.py` | Unit | ✅ |
| 15 | `empty_output_handler.py` | - | - | ❌ |
| 16 | `event_emitter.py` | - | - | ❌ |
| 17 | `execution.py` | `test_execution.py` | Unit | ✅ |
| 18 | `feedback_manager.py` | `test_feedback_manager.py` | Unit | ✅ |
| 19 | `flow_router.py` | - | - | ❌ |
| 20 | `frontmatter_parser.py` | - | - | ❌ |
| 21 | `git_handler.py` | `test_git_handler_v322.py` | Unit | ✅ |
| 22 | `health_check.py` | - | - | ❌ |
| 23 | `human_work_handler.py` | - | - | ❌ |
| 24 | `meta_review_evaluator.py` | `test_meta_review_evaluator.py` | Unit | ✅ |
| 25 | `models.py` | `test_audit_models.py` | Unit | ✅ |
| 26 | `monitor_app.py` | `test_monitor_*.py` | Unit | ✅ |
| 27 | `operational_rules_injector.py` | - | - | ❌ |
| 28 | `orchestrator.py` | - | - | ❌ |
| 29 | `output_manager.py` | - | - | ❌ |
| 30 | `over_engineering_detector.py` | `test_over_engineering_detector.py` | Integration | ✅ |
| 31 | `pmo_integrator.py` | - | - | ❌ |
| 32 | `problem_detector.py` | `test_problem_detector.py` | Unit | ✅ |
| 33 | `process_checker.py` | `test_process_checker.py` | Unit | ✅ |
| 34 | `qa_validator.py` | `test_qa_search.py` | Unit | ✅ |
| 35 | `retry_handler.py` | - | - | ❌ |
| 36 | `safe_kill.py` | - | - | ❌ |
| 37 | `screenshot_capture.py` | - | - | ❌ |
| 38 | `screenshot_trigger.py` | - | - | ❌ |
| 39 | `stats.py` | - | - | ❌ |
| 40 | `status_updater.py` | - | - | ❌ |
| 41 | `triple_instance_executor.py` | `test_triple_instance_executor.py` | Unit | ✅ |
| 42 | `ui_review_enforcer.py` | - | - | ❌ |
| 43 | `websocket_server.py` | `test_websocket_server.py` | Unit | ✅ |

---

## テストファイル一覧（38ファイル）

### tests/ (ルート: 19ファイル)

| テストファイル | 対象モジュール | 種別 |
|---------------|---------------|------|
| `test_chaincrew_integrity.py` | システム全体 | Integration |
| `test_convergence_checker.py` | convergence_checker.py | Unit |
| `test_dependency_check.py` | dependency_registry.py | Unit |
| `test_dual_instance_executor.py` | dual_instance_executor.py | Unit |
| `test_feedback_manager.py` | feedback_manager.py | Unit |
| `test_git_handler_v322.py` | git_handler.py | Unit |
| `test_hooks.py` | hooks全般 | Unit |
| `test_infra_flow_agents.py` | インフラフロー | Integration |
| `test_post_task_hook.py` | フック | Unit |
| `test_problem_detector.py` | problem_detector.py | Unit |
| `test_process_checker.py` | process_checker.py | Unit |
| `test_process_pending_analysis.py` | process_pending_analysis.py | Unit |
| `test_process_tracking.py` | プロセス追跡 | Unit |
| `test_qa_search.py` | qa_validator.py | Unit |
| `test_test_policy.py` | テストポリシー | Unit |
| `test_triple_instance_executor.py` | triple_instance_executor.py | Unit |
| `test_monitor_*.py` (3件) | monitor_app.py | Unit |

### tests/chaincrew/ (5ファイル)

| テストファイル | 対象モジュール | 種別 |
|---------------|---------------|------|
| `test_audit_models.py` | models.py | Unit |
| `test_execution.py` | execution.py | Unit |
| `test_websocket_server.py` | websocket_server.py | Unit |

### tests/integration/ (6ファイル)

| テストファイル | 対象モジュール | 種別 |
|---------------|---------------|------|
| `test_agent_config_loader.py` | agent_config_loader.py | Integration |
| `test_chaincrew_audit_integration.py` | 監査システム | Integration |
| `test_meta_review_evaluator.py` | meta_review_evaluator.py | Integration |
| `test_over_engineering_detector.py` | over_engineering_detector.py | Integration |
| `test_setup_flow.py` | セットアップフロー | Integration |

### tests/hooks/ (4ファイル)

| テストファイル | 対象 | 種別 |
|---------------|------|------|
| `test_post_edit.py` | post_edit フック | Unit |
| `test_session_start.py` | session_start フック | Unit |
| `test_post_bash.py` | post_bash フック | Unit |
| `test_session_end.py` | session_end フック | Unit |

### tests/audit/ (2ファイル)

| テストファイル | 対象 | 種別 |
|---------------|------|------|
| `test_reference_checker.py` | reference_checker.py | Unit |
| `test_static_analyzer.py` | static_analyzer.py | Unit |

---

## ギャップ分析

### 未テストモジュール（優先度順）

#### P0 - 最優先（コア機能）

| モジュール | 理由 | 影響範囲 |
|-----------|------|---------|
| `orchestrator.py` | 全フローの統括、障害時の影響大 | 全機能 |
| `flow_router.py` | フロー選択の要、誤選択で全体障害 | 全フロー |
| `completion.py` | 完了判定、誤判定で無限ループ/早期終了 | 全タスク |

#### P1 - 高優先（重要機能）

| モジュール | 理由 | 影響範囲 |
|-----------|------|---------|
| `retry_handler.py` | 障害復旧、リトライ失敗で復旧不能 | 障害対応 |
| `pmo_integrator.py` | PMO連携、タスク分解 | PMOフロー |
| `status_updater.py` | 状態管理、状態不整合 | 全状態 |
| `empty_output_handler.py` | 空出力対処、エラー継続 | 出力処理 |
| `character_injector.py` | キャラクター注入、品質 | 全エージェント |
| `operational_rules_injector.py` | ルール適用、ルール違反 | 全フロー |

#### P2 - 通常（補助機能）

| モジュール | 理由 |
|-----------|------|
| `article_handler.py` | 記事処理、限定的影響 |
| `human_work_handler.py` | User Ops連携 |
| `output_manager.py` | 出力管理 |
| `copypilot_enforcer.py` | コピー検証 |
| `ui_review_enforcer.py` | UIレビュー |
| `frontmatter_parser.py` | 設定解析 |
| `health_check.py` | ヘルスチェック |
| `event_emitter.py` | イベント送出 |
| `screenshot_*.py` | スクリーンショット |
| `stats.py` | 統計 |
| `architecture_decisions.py` | 設計判断 |
| `app_dev_workflow.py` | ワークフロー |
| `autonomous_runner.py` | 自律実行 |
| `safe_kill.py` | 安全停止 |

---

## 目標カバレッジ

| フェーズ | 目標カバー率 | 追加テスト数 |
|---------|------------|-------------|
| Phase 1 | 60% | +8 (P0+P1の一部) |
| Phase 2 | 80% | +9 (P1残り+P2の一部) |
| Phase 3 | 95% | +8 (P2残り) |

---

## 更新履歴

| 日付 | 変更内容 |
|------|----------|
| 2026-02-03 | 初版作成（QA-002完了） |
