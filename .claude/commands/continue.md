---
description: 状態を読み込み、中断したタスクの続きを実行
allowed-tools: Read, Edit, Write, Glob, Grep, Task, Bash
---

# 続きを実行

**絶対ルール：状態を読んでから動け。**

## Step 1: 状態確認

```
Read /status/current.md
Read /status/queue.md
Read /status/queue/p0.md
Read /status/queue/p1.md
```

## Step 1.5: 未分解タスクの検出・分解 (IMPROVE-009)

キューファイル（p0.md, p1.md）で「分解状態: pending」のタスクを検出した場合：

1. **文脈ファイルを読み込み**
   ```
   Read /data/task_contexts/ctx-XXXXXXXX.json
   ```

2. **タスクを分解**
   ```
   Bash: python3 scripts/task_decomp.py "<user_input>" --register --context-file ctx-xxx.json
   ```

3. **分解状態を更新**
   - `分解状態: pending` → `分解状態: decomposed`
   - 文脈の「why」を分解されたサブタスクに引き継ぐ

4. **分解結果を確認**
   ```
   Read /status/queue.md
   ```

**注意**: 文脈情報（なぜやるのか）を確認してから分解すること。

## Step 2: 判断

1. **current.mdに進行中タスクがある場合**
   → そのタスクの続きを実行

2. **current.mdが空でqueue.mdにP0タスクがある場合**
   → P0タスクを開始（未分解なら先に分解）

3. **P0が空でP1タスクがある場合**
   → P1タスクを開始（未分解なら先に分解）

4. **両方空の場合**
   → Market Intelligenceに市場調査を依頼

## Step 3: 実行

判断結果に基づき、適切なフローコマンドを実行：
- タスク分解が必要 → `/assign` で専門家チームを編成
- 市場調査 → `/flow-research`
- 技術検証 → `/flow-feasibility`
- 記事制作 → `/flow-content`
- QA → `/flow-qa`
- ローンチ → `/flow-launch`

**重要**: 粒度4以上のタスクは必ず `/assign` でチーム編成してから実行

## Step 4: 状態更新

作業終了時に必ず：
```
Edit /status/current.md  ← 進行状況を記録
Edit /status/queue.md    ← 次のアクションを更新
```

## 禁止事項
- 状態を読まずに作業開始
- 状態を更新せずに終了
- 「何をしますか？」とユーザーに聞く
- 未分解タスクを分解せずに実行開始
- 文脈（なぜやるのか）を確認せずに分解
