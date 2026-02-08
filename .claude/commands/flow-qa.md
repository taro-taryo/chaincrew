---
description: QAフローを強制実行（Content QA → Legal Compliance → Fact Check → Final Review）
allowed-tools: Read, Edit, Write, Glob, Grep, Task
argument-hint: [対象ファイルパス]
---

# QAフロー強制実行

**絶対ルール：QAなしで公開するな。**

## 入力
対象ファイル: $ARGUMENTS

## 対象ファイル読込
@$ARGUMENTS

## 強制フロー

### Step 1: Content QA Specialist
```
Read /agents/content-qa-specialist.md
Task(prompt="あなたはContent QA Specialistです。[定義内容を含める]\n\n今回のタスク：以下のコンテンツの品質チェック\n\n[対象ファイル内容]")
```
→ 品質チェック結果を受け取る

### Step 2: Legal Compliance Checker
```
Read /agents/legal-compliance-checker.md
Task(prompt="あなたはLegal Compliance Checkerです。[定義内容を含める]\n\n今回のタスク：以下のコンテンツの法的リスクチェック\n\n[対象ファイル内容]")
```
→ 法的リスクチェック結果を受け取る

### Step 3: Fact Checker
```
Read /agents/fact-checker.md
Task(prompt="あなたはFact Checkerです。[定義内容を含める]\n\n今回のタスク：以下のコンテンツの事実確認\n\n[対象ファイル内容]")
```
→ 事実確認結果を受け取る

### Step 4: Final Review Specialist
```
Read /agents/final-review-specialist.md
Task(prompt="あなたはFinal Review Specialistです。[定義内容を含める]\n\n今回のタスク：Gate 3最終審査\n\n対象ファイル: [対象ファイル内容]\nStep1結果: [品質チェック結果]\nStep2結果: [法的リスクチェック結果]\nStep3結果: [事実確認結果]")
```
→ 最終審査結果（PASS/FAIL）を受け取る

## 完了条件
- 全チェックでPASS
- FAILがあれば修正指示を出力

## 禁止事項
- チェックをスキップする
- FAILを無視して進める
