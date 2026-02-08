# SPEC-002: 全作業フロー必須化ルール仕様

**ステータス**: DRAFT
**作成日**: 2026-02-07
**作成者**: Software Architect
**関連課題**: BUG-018 (フロー未使用による単独作業発生)

---

## 1. 背景と目的

### 1.1 問題の所在

**BUG-018**: ユーザー指示「専門家に依頼せよ」を無視して単独作業が行われた事例が発生。

現在のシステムでは:
- 粒度4以上のタスクは `/assign` による専門家チーム必須
- しかし、フロー未使用で直接作業を開始できてしまう
- 結果: 品質基準を満たさない成果物が生成される

### 1.2 ユーザー方針

> **「全ての作業にフロー必須化。フローなしの作業は存在しない」**

### 1.3 本仕様の目的

1. **フロー必須化ルールの明確な定義**: どのタスクに、どのフローを適用するか
2. **フロー未使用の検出・警告・是正の仕組み**: 既存の `pending_assign` + `[COMPLY]` タグによる誘導
3. **粒度別フロー定義の明確化**: Micro / Light / Full Flow の適用基準
4. **違反時のエスカレーションフロー**: 警告無視時の対応手順

---

## 2. 粒度別フロー定義

### 2.1 フロー分類

| フロー種別 | 適用粒度 | フェーズ数 | 特徴 |
|-----------|---------|-----------|------|
| **Micro Flow** | 1-2 | 1 | 単一エージェント、自己確認 |
| **Light Flow** | 3 | 2 | 実行+レビューの2ステップ |
| **Full Flow** | 4-5 | 6+ | 要件定義→調査→設計→実装→レビュー→テスト |

### 2.2 Micro Flow (粒度1-2)

**定義**: `flow_orchestrator.py` の `_get_micro_allocation()` で実装済み

**フェーズ構成**:
1. `execute_and_verify` - 実行と自己確認を同一エージェントが担当

**特徴**:
- `skip_verified_state: true` (BUG-016例外対応)
- QAへの完了通知あり（抜き打ちレビュー可能）
- 最短フロー（タスク完了まで15分以内目標）

**適用例**:
- 単純なファイル編集
- 軽微なバグ修正
- ドキュメント更新

### 2.3 Light Flow (粒度3)

**定義**: `flow_orchestrator.py` の `_get_light_allocation()` で実装済み

**フェーズ構成**:
1. `execute` - Component Developer が実装
2. `verify` - Code Reviewer がレビュー

**特徴**:
- Code Reviewer不在時は Micro Flow にフォールバック
- 最大30分程度で完了

**適用例**:
- 中程度の機能追加
- 複数ファイルにまたがる修正
- ロジック変更を伴うリファクタリング

### 2.4 Full Flow (粒度4-5)

**定義**: `flow_orchestrator.py` の `_get_default_allocation()` で実装済み

**フェーズ構成**:
1. `requirements` - Requirements Analyst による要件定義ヒアリング
2. `research` - Researcher による調査
3. `design` - Software Architect による設計
4. `implementation` - Component Developer による実装
5. `review` - Code Reviewer + Critic による批判的レビュー
6. `test` - Test Engineer による自動テスト
7. `user_test` (条件付き) - QA Engineer によるユーザーテスト

**特徴**:
- 最も厳格なフロー
- Critic役必須（批判的レビュー）
- 粒度5は `requirements` フェーズで必ずユーザーへの質問を実施
- Gate連携あり（Gate 1-5）

**適用例**:
- 新機能開発
- アーキテクチャ変更
- セキュリティ関連の修正
- 複雑なバグ修正

---

## 3. フロー強制機構

### 3.1 フロー選択の自動化

**実装箇所**: `flow_orchestrator.py` の `select_flow_by_granularity(granularity, task_type)`

```python
def select_flow_by_granularity(self, granularity: int, task_type: str = "feature") -> str:
    """
    粒度に基づいてフローテンプレートを選択

    Args:
        granularity: タスク粒度（1-5）
        task_type: タスク種別

    Returns:
        allocation_file: 使用するAllocationファイル名
    """
    if granularity <= 2:
        return "micro"
    elif granularity == 3:
        return "light"
    else:
        return "default"
```

### 3.2 フロー未使用の検出

**トリガーポイント**: `inject_context.py` の粒度判定後

**検出条件**:
1. `granularity >= 4` と判定された
2. `pending_assign.json` が存在しない、または `assign_executed = false`
3. ユーザーが `/assign` 以外の入力を行った

**実装箇所**: `inject_context.py` の `check_pending_assign()` 関数

### 3.3 誘導メカニズム

**方式**: `[COMPLY]` タグによる強制誘導（exit_code=0で継続、実装開始防止は別途 `[DO-NOT-PROCEED]` タグ）

**誘導フロー**:

```
粒度4タスク検出
    ↓
pending_assign.json 作成
    ↓
[COMPLY] タグ付き誘導メッセージ出力
    ↓
次回入力時にpending_assign状態をチェック
    ↓
/assign 未実行なら再度誘導
    ↓
/assign 実行後にassign_executed = true に更新
    ↓
フロー開始
```

**出力例** (inject_context.py L3426-3432):
```
============================================================
[COMPLY] 次のアクションを実行してください:
  /assign TASK-20260207-001
  粒度4タスクは専門家チームによる実行が必要です
============================================================

[DO-NOT-PROCEED] 実装を開始しないでください
  警告: 単独での実装開始は品質リスクを伴います
```

### 3.4 pending_assign 状態管理

**ファイル**: `data/state/pending_assign.json`

**スキーマ**:
```json
{
  "id": "TASK-20260207-001",
  "user_input": "タスクの説明（最初の200文字）",
  "granularity": 4,
  "confidence": 0.85,
  "context_file": "/path/to/task_context.json",
  "requires_assign": true,
  "assign_executed": false,
  "created_at": "2026-02-07T10:00:00+09:00",
  "auto_continue": false,
  "expires_at": "2026-02-07T11:00:00+09:00"
}
```

**状態遷移**:
1. **作成時**: `assign_executed = false`
2. **/assign実行**: `assign_executed = true`, `auto_continue = false`
3. **期限切れ**: 1時間経過後に自動削除

**関連関数**:
- `create_pending_assign()` - 状態ファイル作成
- `check_pending_assign()` - 状態確認（期限切れチェック含む）
- `mark_assign_executed()` - /assign実行後の状態更新
- `clear_pending_assign()` - 状態ファイル削除

---

## 4. 例外ケース

### 4.1 スキップ機構（緊急時のみ）

**許可条件**:
- `SKIP_DECOMPOSE_BLOCK=1` 環境変数設定、または
- `.skip_decompose` ファイル作成（1時間有効）

**制約**:
- スキップ回数制限あり（BUG-006 v1.1.0 H-3）
- 監査ログに記録される

**実装箇所**: `inject_context.py` の `check_skip_mechanisms()`

### 4.2 テストモード

**条件**: `TEST_MODE_AVAILABLE` かつ `test_mode_active = true`

**挙動**:
- 粒度4以下はブロックをスキップ
- 警告メッセージを表示（本番環境ではブロックされる旨）

**実装箇所**: inject_context.py L3345-3353

---

## 5. 違反検出とエスカレーション

### 5.1 違反パターン

| 違反タイプ | 検出方法 | 是正アクション |
|-----------|---------|---------------|
| **フロー未使用** | pending_assign.assign_executed = false のまま次入力 | `[COMPLY]` 再表示 |
| **フロー途中終了** | pending_flow.json 存在中に別タスク開始 | 警告 + 現在フローへの復帰誘導 |
| **フェーズスキップ** | flow_orchestrator が `/flow-next` 以外のツール使用を検出 | exit_code=2 でブロック |

### 5.2 誘導の段階的強化

**初回**: `[COMPLY]` タグ付き誘導（exit_code=0、セッション継続）

**2回目以降**:
- 同じ `[COMPLY]` メッセージを繰り返し表示
- `[DO-NOT-PROCEED]` タグで実装開始を抑止

**3回以上無視**:
- 現状の実装ではエスカレーション機構なし
- **今後の拡張候補**: 違反履歴記録 + 自動レポート生成

### 5.3 違反ログ

**記録先**: `logs/hooks/idea_flow/debug_YYYYMMDD.log`

**記録内容**:
- pending_assign 作成時刻
- `/assign` 未実行のまま次入力があったタイムスタンプ
- ユーザー入力内容（最初の200文字）

---

## 6. フロー実行の監視

### 6.1 Flow Orchestrator による監視

**監視ポイント**:

| フック | トリガー | 監視内容 |
|--------|---------|---------|
| UserPromptSubmit | 毎回入力 | `pending_flow.json` 存在確認、次フェーズ誘導 |
| PostToolUse(Task) | Task完了 | 結果記録、Flow Manager判断要求 |
| PostToolUse(TaskUpdate) | ステータス更新 | 失敗検出、on_failure処理 |

### 6.2 フェーズ進行の強制

**方式**: コンテキスト注入 + ツールブロック

**実装** (flow_orchestrator.py L802-809):
```python
def should_block_tool(self, user_prompt: str) -> Tuple[bool, Optional[str]]:
    """
    ツール使用をブロックすべきか判定
    """
    if self.state.next_phase_ready and self.state.next_phase:
        if not re.search(r'/flow-next\s+\w+', user_prompt):
            if not self.state.awaiting_decision:
                phase_name = self.state.next_phase
                return True, f"[BLOCKED] /flow-next {phase_name} を実行してください"
    return False, None
```

**注意**: BUG-009により、UserPromptSubmitでexit_code=2を返すとプロンプトが消去される問題あり。
現在の実装では警告表示のみ（exit_code=0で継続）。

---

## 7. 実装状況の確認

### 7.1 既存実装の所在

| コンポーネント | ファイル | ステータス |
|---------------|---------|-----------|
| Flow Orchestrator | `src/chaincrew/hooks/flow_orchestrator.py` | 実装済み |
| Micro Flow定義 | `_get_micro_allocation()` | 実装済み |
| Light Flow定義 | `_get_light_allocation()` | 実装済み |
| Full Flow定義 | `_get_default_allocation()` | 実装済み |
| 粒度別フロー選択 | `select_flow_by_granularity()` | 実装済み |
| pending_assign管理 | `inject_context.py` | 実装済み |
| [COMPLY]誘導 | `format_comply_directive()` | 実装済み |

### 7.2 未実装項目

| 項目 | 優先度 | 説明 |
|------|-------|------|
| 違反3回以上のエスカレーション | P2 | 現状は無限に誘導を繰り返す |
| フロー中断の検出 | P2 | pending_flow.json 存在中に別タスク開始を検出 |
| 違反統計レポート | P3 | 週次/月次での違反集計 |

---

## 8. 設計決定

### 8.1 なぜexit_code=0で継続するのか

**背景**: BUG-007, BUG-009の教訓
- exit_code=2を使うとstdoutがClaudeに届かない
- セッションが中断され、ユーザー体験が悪化

**決定**:
- 誘導はコンテキスト注入（`[COMPLY]` タグ）で行う
- ブロックは `/flow-next` 以外のツール使用時にのみ適用（flow_orchestrator.py内）
- pending_assign段階ではブロックせず、誘導を繰り返す

### 8.2 なぜpending_assignとpending_flowの2つの状態ファイルがあるのか

**pending_assign** (`data/state/pending_assign.json`):
- `/assign` 実行前の状態
- 「専門家チームを編成せよ」という誘導
- inject_context.py が管理

**pending_flow** (`data/state/pending_flow.json`):
- フロー実行中の状態
- 「次フェーズを実行せよ」という誘導
- flow_orchestrator.py が管理

**状態遷移**:
```
粒度4検出
    ↓
pending_assign作成 (inject_context.py)
    ↓
/assign実行
    ↓
pending_flow作成 (flow_orchestrator.py)
    ↓
フロー実行中
    ↓
フロー完了
    ↓
pending_flow削除
```

### 8.3 なぜフロー未使用を「ブロック」ではなく「誘導」で対応するのか

**理由**:
1. **柔軟性**: 緊急時にスキップ可能
2. **UX**: セッション中断を避ける
3. **学習**: AIが繰り返し誘導を受けることで、フロー必須を学習
4. **監査**: 違反は記録されるため、後から検証可能

**トレードオフ**:
- 誘導を無視し続けることは技術的に可能
- しかし、`[DO-NOT-PROCEED]` タグで実装開始は抑止される
- 結果: 作業は進まない（実質的なブロック）

---

## 9. 今後の拡張

### 9.1 違反エスカレーション機能

**Phase 1** (P2):
- 違反カウンターの導入（同一タスクで3回以上無視）
- 違反時に `[ESCALATION]` タグを表示
- ユーザーへの通知

**Phase 2** (P3):
- 違反履歴の長期保存
- 週次レポート自動生成
- 違反パターン分析

### 9.2 フロー中断検出

**Phase 1** (P2):
- pending_flow.json存在中に別タスクの粒度4判定
- 「現在のフローを完了してください」メッセージ
- 複数フロー並行実行の禁止

**Phase 2** (P3):
- フロー保存・再開機能
- フロースタック（中断→別タスク→復帰）

### 9.3 フロー統計

**Phase 1** (P3):
- フロー完了率の記録
- 平均完了時間の計測
- フェーズ別の成功率

**Phase 2** (P3):
- ダッシュボード表示
- 異常検出（通常より長いフロー実行時間など）

---

## 10. 検証方法

### 10.1 単体テスト

**テスト対象**:
- `select_flow_by_granularity()` - 粒度1-5で正しいフローを選択するか
- `check_pending_assign()` - 期限切れファイルを正しく削除するか
- `create_pending_assign()` - 正しいスキーマでファイル作成するか

### 10.2 統合テスト

**シナリオ1**: 粒度4タスクの正常フロー
1. 粒度4タスクを入力
2. `[COMPLY] /assign` メッセージを確認
3. `/assign` を実行
4. pending_flow.json が作成されることを確認
5. フロー実行

**シナリオ2**: フロー未使用の検出
1. 粒度4タスクを入力
2. `[COMPLY] /assign` メッセージを確認
3. `/assign` を**実行せず**に別の入力
4. 再度 `[COMPLY]` メッセージが表示されることを確認

**シナリオ3**: スキップ機構
1. `SKIP_DECOMPOSE_BLOCK=1` を設定
2. 粒度4タスクを入力
3. `[SKIP_USED]` メッセージを確認
4. 監査ログに記録されることを確認

### 10.3 E2Eテスト

**テストケース**:
- 粒度1-5の全パターンで正しいフローが選択される
- 各フローが最後まで正常に完了する
- フェーズスキップが検出・ブロックされる

---

## 11. 用語集

| 用語 | 定義 |
|------|------|
| **フロー** | タスク完了までの一連のフェーズ（調査→設計→実装→...） |
| **粒度** | タスクの複雑さ（1=単純、5=極めて複雑） |
| **Allocation** | フロー定義（フェーズ構成、エージェント割り当て） |
| **pending_assign** | /assign実行待ち状態 |
| **pending_flow** | フロー実行中状態 |
| **[COMPLY]** | AIへの強制誘導タグ |
| **[DO-NOT-PROCEED]** | 実装開始抑止タグ |
| **exit_code=0** | セッション継続（誘導のみ） |
| **exit_code=2** | セッションブロック（ツール使用拒否） |

---

## 12. 参照

**関連設計書**:
- `config/phase_requirements.yaml` - フェーズ要件定義
- `config/mappings/task-gate-mapping.yaml` - Gate定義

**関連実装**:
- `src/chaincrew/hooks/flow_orchestrator.py` - Flow Orchestrator本体
- `src/chaincrew/hooks/inject_context.py` - pending_assign管理
- `.claude/settings.json` - フック設定

**関連課題**:
- BUG-018 - フロー未使用による単独作業発生（本仕様の起源）
- BUG-007 - 粒度5タスクのセッション中断問題（exit_code=0採用の背景）
- BUG-009 - exit_code=2によるプロンプト消去問題
- BUG-019 - 粒度別フロー選択の実装

---

**ステータス**: DRAFT → REVIEW待ち
**次のアクション**: Component Developer / Test Engineer によるレビュー

---

*Document Version: 1.0.0*
*Last Updated: 2026-02-07*
*Author: Software Architect*
