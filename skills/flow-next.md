# /flow-next - 次フェーズへ進む

## 概要

アクティブなフローの次フェーズへ進むコマンドです。
Flow Orchestratorと連携して、フェーズ間の遷移を管理します。

## コマンド形式

```
/flow-next [phase_name]
```

### 引数

| 引数 | 必須 | 説明 |
|------|------|------|
| `phase_name` | オプション | 進むフェーズ名（省略時は次フェーズ） |

## 使用例

### 基本（次フェーズへ自動進行）
```
/flow-next
```

### 特定フェーズを指定
```
/flow-next implementation
```

## 処理フロー

1. `data/state/pending_flow.json`から現在のフロー状態を読み込み
2. 現在のフェーズが完了済みか確認
3. 次フェーズの依存関係を確認
4. フェーズを進行し、状態を更新
5. 次フェーズのエントリープロンプトを出力

## 実行条件

- アクティブなフローが存在すること
- 現在のフェーズが`completed`状態であること
- 次フェーズの依存関係が満たされていること

## 出力例

```
[FLOW] フェーズ "design" → "implementation" へ進行
[FLOW] 実装フェーズを開始します

## 実装フェーズ タスク

設計書に基づいて以下を実装してください:
- [設計書の実装項目リスト]

完了後、`/flow-next` を実行して次フェーズへ進んでください。
```

## エラー時

### フローが存在しない
```
[FLOW-ERROR] アクティブなフローがありません
/assign でフローを開始してください
```

### フェーズが未完了
```
[FLOW-ERROR] 現在のフェーズ "design" が完了していません
フェーズを完了してから /flow-next を実行してください
```

## 関連コマンド

| コマンド | 説明 |
|----------|------|
| `/assign` | フローを開始 |
| `/flow-status` | フロー状態を表示 |
| `/flow-rollback` | 前フェーズへ差戻し |
| `/flow-cancel` | フローをキャンセル |

## 参照

- 仕様書: `docs/specs/SPEC-002-mandatory-flow.md`
- Flow Orchestrator: `src/chaincrew/hooks/flow_orchestrator.py`
- フロー状態: `data/state/pending_flow.json`
