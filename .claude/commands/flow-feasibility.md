---
description: 技術実現可能性チェック（Gate 0）- 15分ルール適用
allowed-tools: Read, Task, Bash
argument-hint: [MCP/API/ツール名]
---

# 技術実現可能性チェック（Gate 0）

**絶対ルール：15分で動かなければ撤退。**

## 入力
検証対象: $ARGUMENTS

## 強制フロー

### Step 1: Technical Feasibility Analyst（事前調査）
```
Read /agents/technical-feasibility-analyst.md
Task(prompt="あなたはTechnical Feasibility Analystです。[定義内容を含める]\n\n今回のタスク：以下の技術の事前調査（5分以内）\n\n対象: $ARGUMENTS\n\n確認項目:\n1. 公式ドキュメントで自動化の可否\n2. 利用規約でのbot/自動化制限\n3. Rate Limit制限\n4. 認証方式\n5. 既知のブロック事例")
```
→ 事前調査結果を受け取る

### Step 2: Rapid Prototyper（15分検証）
```
Read /agents/rapid-prototyper.md
Task(prompt="あなたはRapid Prototyperです。[定義内容を含める]\n\n今回のタスク：15分以内にプロトタイプ検証\n\n対象: $ARGUMENTS\n事前調査結果: [Step1の結果]\n\nタイムボックス:\n0-3分: 環境準備・認証設定\n3-10分: 最小限の動作テスト\n10-13分: エラー分析・ログ収集\n13-15分: 結果報告準備\n\n15分でタイムアップ。延長禁止。")
```
→ 検証結果を受け取る

### Step 3: Technical Feasibility Analyst（GO/NO-GO判定）
```
Read /agents/technical-feasibility-analyst.md
Task(prompt="あなたはTechnical Feasibility Analystです。[定義内容を含める]\n\n今回のタスク：GO/NO-GO判定\n\n検証結果: [Step2の結果]\n\n判定基準:\n- 15分以内に動作確認OK → GO\n- 15分以内に動作確認NG → NO-GO\n- タイムアウト → NO-GO")
```
→ GO/NO-GO判定を受け取る

### Step 4: 分岐
- **GO**: Automation Engineerに本実装を依頼
- **NO-GO**: Fallback Coordinatorに代替案を依頼

## 禁止事項
- 15分を超えて検証を続ける
- NO-GOを無視して進める
- 事前調査をスキップする
