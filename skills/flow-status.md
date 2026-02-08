# /flow-status - フロー状態を表示

## 概要

現在アクティブなフローの状態を表示します。

## コマンド形式

```
/flow-status
```

## 処理フロー

1. `data/state/pending_flow.json`からフロー状態を読み込み
2. 各フェーズの状態を整形して表示
3. 次に必要なアクションを提示

## 出力例

```
[FLOW-STATUS] タスク: IMPROVE-011

## フェーズ状態

| # | フェーズ | 状態 | リトライ |
|---|----------|------|----------|
| 1 | research | ✅ completed | 0/2 |
| 2 | design | ✅ completed | 0/2 |
| 3 | implementation | 🔄 in_progress | 0/3 |
| 4 | review | ⏳ pending | 0/2 |
| 5 | test | ⏳ pending | 0/2 |

## 現在のフェーズ
- 名前: implementation
- 状態: in_progress
- 開始時刻: 2026-02-05 14:30:00

## 次のアクション
実装フェーズを完了し、`/flow-next` を実行してください。
```

## フローがない場合

```
[FLOW-STATUS] アクティブなフローはありません
/assign でフローを開始してください
```

## 関連コマンド

| コマンド | 説明 |
|----------|------|
| `/assign` | フローを開始 |
| `/flow-next` | 次フェーズへ進む |
| `/flow-rollback` | 前フェーズへ差戻し |

## 参照

- Flow Orchestrator: `src/chaincrew/hooks/flow_orchestrator.py`
- フロー状態: `data/state/pending_flow.json`
