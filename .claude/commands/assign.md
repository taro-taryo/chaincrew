---
description: Resource Allocatorにチーム編成を依頼
allowed-tools: Read, Task
argument-hint: [タスク内容]
---

# Resource Allocator チーム編成

**複雑なタスクは専門家チームを編成しろ。**

## 入力
タスク内容: $ARGUMENTS

## 実行

```
Read /agents/resource-allocator.md
Read /docs/agent-connections.md
Task(prompt="あなたはResource Allocatorです。[定義内容を含める]\n\n利用可能なエージェント連携情報:\n[agent-connections.mdの内容]\n\n今回のタスク：以下のタスクに最適なチームを編成し、フロー順序を提案せよ\n\nタスク: $ARGUMENTS")
```

## 出力形式
Resource Allocatorは以下を出力する：
1. 必要なエージェントリスト
2. 実行順序（フロー図）
3. 各エージェントへの指示内容
4. 完了条件

## 次のアクション
Resource Allocatorの提案に従って、フローを実行せよ。
