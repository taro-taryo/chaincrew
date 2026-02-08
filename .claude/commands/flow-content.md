---
description: 記事制作フローを強制実行（Copywriter → Copy Editor → Human Voice Checker → Editor → QA）
allowed-tools: Read, Edit, Write, Glob, Grep, Task
argument-hint: [テーマまたはファイルパス]
---

# 記事制作フロー強制実行

**絶対ルール：1人で完結させるな。フローを回せ。**

## 入力
テーマまたは既存ファイル: $ARGUMENTS

## 強制フロー

以下の順序でサブエージェントを起動し、出力を次に渡せ：

### Step 1: Copywriter
```
Read /agents/copywriter.md
Task(prompt="あなたはCopywriterです。[定義内容を含める]\n\n今回のタスク：$ARGUMENTS について原稿を作成")
```
→ 原稿を受け取る

### Step 2: Copy Editor
```
Read /agents/copy-editor.md
Task(prompt="あなたはCopy Editorです。[定義内容を含める]\n\n今回のタスク：以下の原稿を校正\n\n[Step1の原稿]")
```
→ 校正稿を受け取る

### Step 3: Human Voice Checker
```
Read /agents/human-voice-checker.md
Task(prompt="あなたはHuman Voice Checkerです。[定義内容を含める]\n\n今回のタスク：以下の校正稿のAI臭をチェック\n\n[Step2の校正稿]")
```
→ AI臭チェック結果を受け取る
→ FAILなら修正指示を出してStep1に戻る

### Step 4: Editor
```
Read /agents/editor.md
Task(prompt="あなたはEditorです。[定義内容を含める]\n\n今回のタスク：以下の原稿を最終判定\n\n[Step3でPASSした原稿]")
```
→ 最終稿を受け取る

### Step 5: QA Lead（Gate 3審査）
```
Read /agents/qa-lead.md
Task(prompt="あなたはQA Leadです。[定義内容を含める]\n\n今回のタスク：Gate 3審査\n\n[Step4の最終稿]")
```
→ PASS/FAILを受け取る

## 完了条件
- Gate 3審査でPASS
- 最終稿が `/products/` に保存されている

## 禁止事項
- 途中のステップを飛ばす
- 1人のエージェントで複数ステップを処理する
- AI臭チェックをスキップする
