# 統合機能カタログ

> 最終更新: 2026-02-03
> 用途: 結合テスト設計（モジュール間連携）

---

## 概要

複数モジュールが連携する統合機能の仕様を定義する。

| 項目 | 数値 |
|------|------|
| 統合機能数 | 6 |
| テストファイル存在 | 3 |
| テストファイル未存在 | 3 |

---

## 統合機能一覧

### 1. タスク実行パイプライン

| 項目 | 内容 |
|------|------|
| **説明** | タスク受付から完了までの基本パイプライン |
| **構成モジュール** | `orchestrator.py` → `flow_router.py` → `execution.py` → `agent_runner.py` → `completion.py` |
| **トリガー** | `TaskOrchestrator.execute()` 呼び出し |
| **完了条件** | `TaskResult.success = True` |
| **テスト** | `tests/chaincrew/test_execution.py` ✅ |

**データフロー**:
```
TaskOrchestrator.execute(task, flow_name)
    │
    ├── flow_router.select_flow(task)  # フロー決定
    │       └── FLOW_KEYWORDSマッチング
    │
    ├── _analyze_task(task)  # 分解度数判定
    │       └── pmo_integrator.estimate_decomposition_level()
    │
    ├── character_injector.inject()  # キャラクター注入（content/qa時）
    │
    ├── rules_injector.get_injection()  # 運用ルール注入
    │
    └── execution_loop.run(config)  # 実行ループ
            │
            ├── agent_runner.run()  # エージェント実行
            │       └── Claude CLI呼び出し
            │
            └── completion_checker.check()  # 完了判定
                    └── 各種条件チェック
```

**結合テスト観点**:
- 正常系: タスク→フロー選択→実行→完了
- 異常系: フロー選択失敗、実行タイムアウト、完了条件未達
- 境界値: 空タスク、超長文タスク

---

### 2. 2インスタンス掛け合い

| 項目 | 内容 |
|------|------|
| **説明** | Producer/Reviewerによる自己バイアス排除レビュー |
| **構成モジュール** | `dual_instance_executor.py` → `convergence_checker.py` |
| **トリガー** | `flow_name = "dual-instance"` または掛け合いキーワード |
| **完了条件** | 収束達成 または `max_rounds` 到達 |
| **テスト** | `tests/test_dual_instance_executor.py` ✅ |

**データフロー**:
```
DualInstanceExecutor.execute(task)
    │
    ├── Round 1
    │   ├── Producer.run(task)  # 初稿作成
    │   │       └── output: 初稿
    │   │
    │   ├── Reviewer.run(initial_output)  # レビュー
    │   │       └── output: レビュー結果
    │   │
    │   └── convergence_checker.check(outputs)  # 収束判定
    │           └── 収束: 終了 / 非収束: 次ラウンド
    │
    ├── Round 2...N (max_rounds まで)
    │
    └── 最終出力
```

**結合テスト観点**:
- 正常系: Producer→Reviewer→収束
- 異常系: Producer失敗、Reviewer失敗
- 境界値: 1ラウンドで収束、max_rounds到達

---

### 3. 3人レビュー体制

| 項目 | 内容 |
|------|------|
| **説明** | Producer/Reviewer/Meta-Reviewerによる多角的品質保証 |
| **構成モジュール** | `triple_instance_executor.py` → `convergence_checker.py` → `meta_review_evaluator.py` |
| **トリガー** | `FLOWS[flow].triple_review = True` |
| **完了条件** | 8軸評価スコアが品質閾値以上 |
| **テスト** | `tests/test_triple_instance_executor.py` ✅, `tests/integration/test_meta_review_evaluator.py` ✅ |

**データフロー**:
```
TripleInstanceExecutor.execute(task)
    │
    ├── Phase 1: Producer
    │   └── output: 初稿
    │
    ├── Phase 2: Reviewer
    │   └── output: レビュー結果（指摘事項）
    │
    ├── Phase 3: Meta-Reviewer
    │   └── meta_review_evaluator.evaluate()
    │           │
    │           ├── 8軸評価スコア算出
    │           │   ├── specificity
    │           │   ├── evidence_based
    │           │   ├── prioritization
    │           │   ├── constructiveness
    │           │   ├── scope_fit
    │           │   ├── feasibility
    │           │   ├── consistency
    │           │   └── completeness
    │           │
    │           └── 品質判定（閾値比較）
    │
    └── 最終出力 + 品質スコア
```

**フロー別設定**（TRIPLE_INSTANCE_CONFIG）:

| フロー | Producer | Reviewer | Meta-Reviewer | 閾値 |
|--------|----------|----------|---------------|------|
| content | copywriter | human-voice-checker | editor | 13 |
| research | trend-analyst | strategy-director | ceo | 11 |
| infra | component-developer | code-reviewer | software-architect | 12 |
| launch | operations-lead | qa-lead | ceo | 14 |

**結合テスト観点**:
- 正常系: 3フェーズ完了→品質閾値達成
- 異常系: 各フェーズ失敗、品質閾値未達
- 境界値: 閾値ギリギリのスコア

---

### 4. PMOタスク分解

| 項目 | 内容 |
|------|------|
| **説明** | 複雑タスクを分解してサブタスク化 |
| **構成モジュール** | `orchestrator.py` → `pmo_integrator.py` → `status_updater.py` |
| **トリガー** | `decomposition_level >= 4` |
| **完了条件** | 全サブタスク成功 |
| **テスト** | ❌ 未存在 |

**データフロー**:
```
orchestrator._analyze_task(task)
    │
    └── pmo_integrator.estimate_decomposition_level(task)
            └── level >= 4 の場合
                    │
                    └── pmo_integrator.decompose(task)
                            │
                            ├── サブタスク1生成
                            ├── サブタスク2生成
                            └── ...
                            │
                            └── orchestrator._execute_subtasks(subtasks)
                                    │
                                    ├── サブタスク1実行
                                    ├── サブタスク2実行
                                    └── ...
                                    │
                                    └── _verify_deliverables()  # 成果物検証
```

**結合テスト観点**:
- 正常系: 分解→サブタスク実行→統合
- 異常系: 分解失敗、サブタスク失敗
- 境界値: 1サブタスク、多数サブタスク

---

### 5. 空出力検知・自動修正

| 項目 | 内容 |
|------|------|
| **説明** | エージェント出力が空の場合の検知と自動修正試行 |
| **構成モジュール** | `orchestrator.py` → `empty_output_handler.py` |
| **トリガー** | `result.output` が空 |
| **完了条件** | 修正試行完了（成功/失敗問わず） |
| **テスト** | ❌ 未存在 |

**データフロー**:
```
orchestrator.execute()
    │
    └── execution_loop.run(config)
            │
            └── result = TaskResult(...)
                    │
                    └── empty_output_handler.check(output, success, task_id)
                            │
                            ├── is_empty = True の場合
                            │       │
                            │       └── empty_output_handler.handle_empty()
                            │               │
                            │               ├── ログ記録
                            │               └── 自動修正試行（chaincrew_fix.py）
                            │
                            └── is_empty = False の場合
                                    └── 通常フロー継続
```

**結合テスト観点**:
- 正常系: 空出力検知→修正試行成功
- 異常系: 修正試行失敗、修正上限到達
- 境界値: 24時間で3回の修正上限

---

### 6. モニタリング・リアルタイム更新

| 項目 | 内容 |
|------|------|
| **説明** | タスク進捗のリアルタイム監視とUI更新 |
| **構成モジュール** | `monitor_app.py` → `websocket_server.py` → `event_emitter.py` |
| **トリガー** | モニターアプリ起動 |
| **完了条件** | アプリ終了 |
| **テスト** | `tests/chaincrew/test_websocket_server.py` ✅ |

**データフロー**:
```
monitor_app.py（PyWebViewウィンドウ）
    │
    ├── websocket_server.start()
    │       │
    │       └── WebSocket接続待機
    │
    └── event_emitter.emit(event)
            │
            └── ProgressEvent
                    │
                    ├── task_id
                    ├── status
                    ├── progress
                    └── message
                    │
                    └── WebSocket経由でUIに送信
```

**結合テスト観点**:
- 正常系: イベント発生→WebSocket送信→UI更新
- 異常系: WebSocket切断、再接続
- 境界値: 高頻度イベント

---

## テスト状況マトリクス

| 統合機能 | 単体テスト | 結合テスト | E2Eテスト |
|---------|-----------|-----------|----------|
| タスク実行パイプライン | ✅ | ❌ | ❌ |
| 2インスタンス掛け合い | ✅ | ❌ | ❌ |
| 3人レビュー体制 | ✅ | ✅ | ❌ |
| PMOタスク分解 | ❌ | ❌ | ❌ |
| 空出力検知・自動修正 | ❌ | ❌ | ❌ |
| モニタリング | ✅ | ❌ | ❌ |

---

## 必要な結合テスト（未作成）

| テストファイル | 対象統合機能 | 優先度 |
|---------------|-------------|--------|
| `tests/integration/test_task_pipeline.py` | タスク実行パイプライン | P0 |
| `tests/integration/test_dual_instance_flow.py` | 2インスタンス掛け合いE2E | P1 |
| `tests/integration/test_triple_instance_flow.py` | 3人レビュー体制E2E | P1 |
| `tests/integration/test_pmo_decomposition.py` | PMOタスク分解 | P1 |
| `tests/integration/test_empty_output_recovery.py` | 空出力検知・自動修正 | P2 |
| `tests/integration/test_monitoring_realtime.py` | モニタリングE2E | P2 |

---

## 更新履歴

| 日付 | 変更内容 |
|------|----------|
| 2026-02-03 | 初版作成（CRITICAL-002対応） |
