# /flow-rollback - フェーズを差戻し

## 概要

現在のフローを指定フェーズまで差戻します。
差戻し先から現在までの中間フェーズは`rolled_back`状態にリセットされます。

## コマンド形式

```
/flow-rollback <phase_name>
```

### 引数

| 引数 | 必須 | 説明 |
|------|------|------|
| `phase_name` | 必須 | 差戻し先のフェーズ名 |

## 使用例

### 設計フェーズへ差戻し
```
/flow-rollback design
```

## 処理フロー

1. 差戻し先フェーズの存在確認
2. 中間フェーズを`rolled_back`状態に設定
3. 差戻し先フェーズを`in_progress`に設定
4. リトライカウンタをリセット
5. 履歴にロールバックイベントを記録

## 出力例

```
[FLOW-ROLLBACK] implementation → design へ差戻し

## 影響を受けるフェーズ
- implementation: in_progress → rolled_back

## 差戻し先
- design: completed → in_progress

設計フェーズを再実行してください。
完了後、`/flow-next` で次フェーズへ進んでください。
```

## エラー時

### 無効なフェーズ名
```
[FLOW-ERROR] フェーズ "invalid" は存在しません
有効なフェーズ: research, design, implementation, review, test
```

### 前方へのロールバック不可
```
[FLOW-ERROR] 現在のフェーズより後のフェーズへは差戻しできません
現在: design → 指定: implementation
```

## 関連コマンド

| コマンド | 説明 |
|----------|------|
| `/flow-status` | フロー状態を表示 |
| `/flow-next` | 次フェーズへ進む |
| `/flow-cancel` | フローをキャンセル |

## 参照

- 仕様書: `docs/specs/SPEC-002-mandatory-flow.md`
- Flow Orchestrator: `src/chaincrew/hooks/flow_orchestrator.py`
