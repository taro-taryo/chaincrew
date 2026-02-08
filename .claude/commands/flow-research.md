---
description: 市場調査フローを強制実行（Market Research → Niche Hunter → Competitor Research → Strategy Director → CEO）
allowed-tools: Read, Edit, Write, Glob, Grep, Task, WebSearch, WebFetch
argument-hint: [調査テーマ]
---

# 市場調査フロー強制実行

**絶対ルール：調査なしで成果物を作るな。**

## 入力
調査テーマ: $ARGUMENTS

## 強制フロー

### Step 1: Market Research
```
Read /agents/market-research.md
Task(prompt="あなたはMarket Researchです。[定義内容を含める]\n\n今回のタスク：$ARGUMENTS の市場調査")
```
→ 市場調査レポートを受け取る

### Step 2: Niche Hunter
```
Read /agents/niche-hunter.md
Task(prompt="あなたはNiche Hunterです。[定義内容を含める]\n\n今回のタスク：以下の市場調査結果からニッチを特定\n\n[Step1のレポート]")
```
→ ニッチ特定レポートを受け取る

### Step 3: Competitor Research
```
Read /agents/competitor-research.md
Task(prompt="あなたはCompetitor Researchです。[定義内容を含める]\n\n今回のタスク：以下のニッチにおける競合分析\n\n[Step2のレポート]")
```
→ 競合分析レポートを受け取る

### Step 4: Strategy Director
```
Read /agents/strategy-director.md
Task(prompt="あなたはStrategy Directorです。[定義内容を含める]\n\n今回のタスク：以下の調査結果を統合して戦略提言\n\n[Step1-3のレポート]")
```
→ 戦略提言を受け取る

### Step 5: CEO（Gate 1審査）
```
Read /agents/ceo.md
Task(prompt="あなたはCEOです。[定義内容を含める]\n\n今回のタスク：Gate 1審査 - 以下の戦略提言を承認するか判断\n\n[Step4の戦略提言]")
```
→ GO/NO-GO判定を受け取る

## 完了条件
- Gate 1審査でGO判定
- 調査結果が `/data/market/` に保存されている

## 出力先
- `/data/market/research/[日付]-[テーマ].md`
