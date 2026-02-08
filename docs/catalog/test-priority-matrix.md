# テスト優先度マトリクス

> 最終更新: 2026-02-03
> 担当: Test Engineer + ChainCrew Lead

---

## 優先度判定基準

| 優先度 | 基準 | 説明 |
|--------|------|------|
| P0 | 障害時にシステム全体が停止 | コア実行系、即座にテスト作成必須 |
| P1 | 障害時に特定フローが停止 | 重要機能、今週中にテスト作成 |
| P2 | 障害時の影響が限定的 | 補助機能、余裕があれば作成 |

---

## P0 - 最優先（3モジュール）

> **目標**: 本日中にテスト設計完了、明日中にテストコード作成

| # | モジュール | 責務 | 障害時の影響 | 推定工数 |
|---|-----------|------|-------------|---------|
| 1 | `orchestrator.py` | タスク統括、フロー制御 | 全タスク実行不能 | 中 |
| 2 | `flow_router.py` | フロー選択 | 誤フロー実行、無限ループ | 小 |
| 3 | `completion.py` | 完了判定 | 早期終了/無限ループ | 小 |

### テスト観点（P0共通）

- 正常系: 基本フロー動作
- 異常系: 例外処理、タイムアウト
- 境界値: 空入力、最大値
- 依存関係: モック化可能か

---

## P1 - 高優先（6モジュール）

> **目標**: 今週中にテスト設計・コード作成完了

| # | モジュール | 責務 | 障害時の影響 | 推定工数 |
|---|-----------|------|-------------|---------|
| 1 | `retry_handler.py` | リトライ制御 | 障害復旧不能 | 小 |
| 2 | `pmo_integrator.py` | PMO連携 | タスク分解失敗 | 中 |
| 3 | `status_updater.py` | 状態更新 | 状態不整合 | 中 |
| 4 | `empty_output_handler.py` | 空出力対処 | エラー継続 | 小 |
| 5 | `character_injector.py` | キャラクター注入 | 品質低下 | 小 |
| 6 | `operational_rules_injector.py` | ルール注入 | ルール違反 | 小 |

### テスト観点（P1共通）

- 正常系: 基本動作確認
- 異常系: エラーハンドリング
- 統合: 他モジュールとの連携

---

## P2 - 通常（16モジュール）

> **目標**: 来週以降、余裕があれば作成

| # | モジュール | 責務 | 推定工数 |
|---|-----------|------|---------|
| 1 | `article_handler.py` | 記事処理 | 中 |
| 2 | `human_work_handler.py` | 人間作業依頼 | 中 |
| 3 | `output_manager.py` | 出力管理 | 小 |
| 4 | `copypilot_enforcer.py` | コピー検証 | 小 |
| 5 | `ui_review_enforcer.py` | UIレビュー | 小 |
| 6 | `frontmatter_parser.py` | Frontmatter解析 | 小 |
| 7 | `health_check.py` | ヘルスチェック | 小 |
| 8 | `event_emitter.py` | イベント送出 | 小 |
| 9 | `screenshot_capture.py` | スクリーンショット | 小 |
| 10 | `screenshot_trigger.py` | スクリーンショット | 小 |
| 11 | `stats.py` | 統計 | 小 |
| 12 | `architecture_decisions.py` | 設計判断 | 小 |
| 13 | `app_dev_workflow.py` | ワークフロー | 中 |
| 14 | `autonomous_runner.py` | 自律実行 | 中 |
| 15 | `safe_kill.py` | 安全停止 | 小 |
| 16 | `constants.py` | 定数 | 最小（テスト不要の可能性） |

---

## 実行計画

### Phase 1: P0テスト作成（本日〜明日）

```
1. orchestrator.py テスト設計 → テストコード
2. flow_router.py テスト設計 → テストコード
3. completion.py テスト設計 → テストコード
4. pytest実行 → 結果確認
```

### Phase 2: P1テスト作成（今週中）

```
1. retry_handler.py
2. pmo_integrator.py
3. status_updater.py
4. empty_output_handler.py
5. character_injector.py
6. operational_rules_injector.py
```

### Phase 3: P2テスト作成（来週以降）

```
残り16モジュール（優先度順）
```

---

## リスク評価マトリクス

```
         高 ┃ P1:retry    P0:orchestrator
    影   ┃ P1:pmo      P0:flow_router
    響   ┃ P1:status   P0:completion
    度   ┃
         ┃ P2:article  P1:empty_output
    低 ┃ P2:stats    P1:character
         ┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━
            低        発生頻度        高
```

---

## 更新履歴

| 日付 | 変更内容 |
|------|----------|
| 2026-02-03 | 初版作成（QA-003完了） |
