# /assign - チーム編成コマンド

## 概要

タスクに対して専門家チームを編成し、Flow Orchestratorを起動してフローを開始するコマンド。
粒度4以上の複雑なタスクに対して、適切なエージェントチームを自動編成し、強制誘導フローを開始する。

## コマンド形式

```
/assign <task_id> [options]
```

### 引数

| 引数 | 必須 | 説明 |
|------|------|------|
| task_id | Yes | 対象タスクID (例: TASK-20260205-001) |

### オプション

| オプション | デフォルト | 説明 |
|------------|------------|------|
| `--allocation <file>` | auto | 使用するAllocation YAMLファイル名 |
| `--skip-research` | false | Researchフェーズをスキップ（既存調査がある場合） |
| `--urgent` | false | 緊急モード（タイムアウト短縮） |
| `--dry-run` | false | 実行せず計画のみ表示 |

## 使用例

### 基本使用

```bash
# タスクIDを指定してチーム編成・フロー開始
/assign TASK-20260205-001
```

### Allocation指定

```bash
# 特定のAllocation YAMLを使用
/assign TASK-20260205-001 --allocation=bugfix

# 緊急対応モード
/assign TASK-20260205-001 --urgent
```

### 計画確認のみ

```bash
# 実行せずにチーム編成計画を確認
/assign TASK-20260205-001 --dry-run
```

## 処理フロー

```
/assign 実行
    |
    v
[1. タスク情報読み込み]
    - data/task_contexts/ からタスク文脈を読み込み
    - 粒度・タスクタイプを確認
    |
    v
[2. Allocation選択]
    - --allocation 指定があればそれを使用
    - なければタスクタイプから自動選択
    - config/allocations/ から読み込み
    |
    v
[3. Resource Allocator呼び出し]
    - チーム編成提案を生成
    - 利用可能エージェントを確認
    - Critic役の強制追加（critic_required: true の場合）
    |
    v
[4. Flow Orchestrator起動]
    - pending_flow.json を作成
    - 最初のフェーズ（通常research）を開始
    |
    v
[5. 状態更新]
    - pending_assign.json を更新（assign_executed = true）
    - status/current.md にフロー開始を記録
```

## **【必須】実行時の状態更新**

**重要**: /assign実行時、**必ず最初に**以下を実行すること:

```python
# data/state/pending_assign.json の assign_executed を true に設定
# これを行わないと、次のユーザー入力がブロックされる
```

具体的には、Editツールで `data/state/pending_assign.json` の `"assign_executed": false` を `"assign_executed": true` に変更すること。

**これは必須であり、省略不可。**

## 出力例

```
[ASSIGN STARTED] TASK-20260205-001

Allocation: complex-feature.yaml
Team:
  - researcher: market-researcher
  - software-architect: system-architect
  - component-developer: backend-developer
  - code-reviewer: senior-reviewer + design-critic
  - test-engineer: qa-engineer

Flow:
  1. [->] research -> 2. design -> 3. implementation -> 4. review -> 5. test

[PHASE 1: research STARTED]
担当: market-researcher
タイムアウト: 30分
出力先: data/research/TASK-20260205-001.md

[NEXT ACTION]
/flow-next research を実行してください
```

## フロー連携

### Flow Orchestratorとの連携

`/assign`はFlow Orchestratorを初期化し、強制誘導フローを開始する。

1. **状態ファイル作成**: `data/state/pending_flow.json`を作成
2. **コンテキスト注入**: 次回プロンプトで`/flow-next {phase}`の実行を強制
3. **ツールブロック**: `/flow-next`以外のツール使用をexit_code=2でブロック

### pending_assign連携

`/assign`実行後、`data/state/pending_assign.json`が更新される:

```json
{
  "task_id": "TASK-20260205-001",
  "assign_executed": true,
  "executed_at": "2026-02-05T09:00:00+09:00",
  "flow_id": "FLOW-20260205-001"
}
```

### Resource Allocator連携

`/assign`はResource Allocatorエージェントを内部で呼び出し、以下を実行:

- タスク要件に基づくロール提案
- 利用可能エージェントとのマッチング
- Critic役（Design Critic）の強制追加

## 必須ロール（粒度4以上）

**重要**: 粒度4以上のタスクには、以下のロールが**システムによって強制**される。

| ロール | エージェント | 責務 |
|--------|-------------|------|
| Flow Manager | `flow-manager` | フロー全体の進行管理・判断 |
| Design Critic | `design-critic` | 設計の批判的レビュー |

これらのロールが欠落したallocationは**ブロック**される。

### 必須フェーズ順序

粒度4以上のタスクは、以下のフェーズを**必ず**含める:

```
research → design → implementation → review → test
```

フェーズの省略・順序変更は`--skip-research`オプション等で明示的に指定した場合のみ許可。

## エラーハンドリング

| エラー | 対応 |
|--------|------|
| タスクIDが存在しない | エラーメッセージ + 利用可能タスク一覧表示 |
| Allocationが見つからない | デフォルトallocation使用 + 警告表示 |
| 必要なエージェントが不足 | エスカレーション（[ESCALATION REQUIRED]表示） |
| 既にフローが進行中 | エラー + 現在のフロー状態表示 |
| **粒度4+でflow-manager欠落** | **ブロック + 必須ロール追加を要求** |
| **粒度4+でdesign-critic欠落** | **ブロック + 必須ロール追加を要求** |

## 関連コマンド

| コマンド | 説明 |
|----------|------|
| `/flow-next <phase>` | 指定フェーズを実行（強制誘導先） |
| `/flow-status` | 現在のフロー状態を表示 |
| `/flow-advance` | 次フェーズに強制進行（緊急時のみ） |
| `/flow-rollback <phase>` | 指定フェーズに差戻し |
| `/flow-cancel` | フローをキャンセル |

## 参照

- 仕様書: `docs/specs/SPEC-002-mandatory-flow.md`
- Flow Orchestrator: `src/chaincrew/hooks/flow_orchestrator.py`
- Allocation Schema: `config/schemas/allocation-schema.yaml`
- サンプルAllocation: `config/allocations/complex-feature.yaml`
- Flow Manager Agent: `agents/flow-manager.md`
- Design Critic Agent: `agents/design-critic.md`
