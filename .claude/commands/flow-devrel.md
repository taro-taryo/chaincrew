---
description: DevRelスタイル記事制作フローを実行（DevRel Writer → Copy Editor → DevRel Reviewer → Human Voice Checker → Editor）
allowed-tools: Read, Edit, Write, Glob, Grep, Task
argument-hint: [リライト対象ファイルパス]
---

# DevRelスタイル記事制作フロー

**絶対ルール：1人で完結させるな。フローを回せ。**

## 入力
リライト対象ファイル: $ARGUMENTS

## フロー概要

```
[原稿/下書き] ← 入力
      ↓
Step 1: DevRel Writer（リライト）
      ↓
Step 2: Copy Editor（校正）
      ↓
Step 3: DevRel Reviewer（DevRelスタイルチェック）
      ↓ ← FAILならStep 1に戻る
Step 4: Human Voice Checker（AI臭チェック）
      ↓ ← FAILならStep 1に戻る
Step 5: Editor（最終判定）
      ↓
[完成稿] → /products/
```

---

## 強制フロー

### Step 1: DevRel Writer（リライト）

```
Read /agents/devrel-writer.md
Task(prompt="あなたはDevRel Writerです。[定義内容を含める]

今回のタスク：
以下の技術記事をDevRelスタイルにリライトしてください。

【リライト対象】
$ARGUMENTS

【必須変換項目】
1. 「だ・である」調 → 「です・ます」調に統一
2. 見出しをカジュアル化（例：「セクション1: 結論」→「はじめに：今回作ったもの」）
3. 書き手の思考プロセス（NARRATIVE）を補完
4. 読者への呼びかけを適度に挿入
5. 絵文字を適度に使用（1セクション2〜3個）
6. 技術的な謙虚さを保った表現に変換

【禁止事項】
- 技術的な内容・事実の改変
- 絵文字の過剰使用
- 宣伝調の表現

リライト後の全文を出力してください。")
```
→ リライト稿を受け取る

### Step 2: Copy Editor（校正）

```
Read /agents/copy-editor.md
Task(prompt="あなたはCopy Editorです。[定義内容を含める]

今回のタスク：
以下のDevRelスタイル記事を校正してください。

【校正対象】
[Step 1のリライト稿]

【重点チェック項目】
- 誤字脱字
- 表記ゆれ（送り仮名、カタカナ表記など）
- 文法エラー
- 「です・ます」調の一貫性

校正済み原稿と校正レポートを出力してください。")
```
→ 校正稿を受け取る

### Step 3: DevRel Reviewer（DevRelスタイルチェック）

```
Read /agents/devrel-reviewer.md
Task(prompt="あなたはDevRel Reviewerです。[定義内容を含める]

今回のタスク：
以下の記事がDevRelスタイルガイドラインに準拠しているかレビューしてください。

【レビュー対象】
[Step 2の校正稿]

【チェック項目】
1. 「です・ます」調に統一されているか
2. 見出しがカジュアル化されているか
3. 書き手の顔が見える文章になっているか
4. 絵文字の使用量は適切か
5. 技術的な謙虚さが保たれているか

PASS/CONDITIONAL PASS/FAILの判定と、詳細レビューレポートを出力してください。")
```
→ レビュー結果を受け取る
→ **FAILなら修正指示を出してStep 1に戻る**

### Step 4: Human Voice Checker（AI臭チェック）

```
Read /agents/human-voice-checker.md
Task(prompt="あなたはHuman Voice Checkerです。[定義内容を含める]

今回のタスク：
以下のDevRelスタイル記事のAI臭をチェックしてください。

【チェック対象】
[Step 3でPASSした記事]

AI臭スコアとチェックレポートを出力してください。")
```
→ AI臭チェック結果を受け取る
→ **FAILなら修正指示を出してStep 1に戻る**

### Step 5: Editor（最終判定）

```
Read /agents/editor.md
Task(prompt="あなたはEditorです。[定義内容を含める]

今回のタスク：
以下の記事を最終判定してください。

【判定対象】
[Step 4でPASSした記事]

【これまでの審査結果】
- DevRel Reviewer: PASS
- Human Voice Checker: PASS

最終判定（承認/差戻し）と理由を出力してください。")
```
→ 最終稿を受け取る

---

## 完了条件

- Editor審査で承認
- 最終稿が `/products/techblog/` または `/output/techblog/` に保存されている

---

## リトライ上限

- Step 1 → Step 3 の差戻し: 最大2回
- Step 1 → Step 4 の差戻し: 最大2回
- 合計リトライ上限: 3回

上限に達した場合は、現状の稿と問題点レポートを出力して人間に判断を仰ぐ。

---

## 禁止事項

- 途中のステップを飛ばす
- 1人のエージェントで複数ステップを処理する
- DevRelスタイルチェック（Step 3）をスキップする
- AI臭チェック（Step 4）をスキップする

---

## バッチ処理モード

複数ファイルをリライトする場合：

```
$ARGUMENTS = "output/techblog/sections/*.md"
```

の形式で指定すると、各ファイルに対して順次フローを実行。
ファイル間で文体の一貫性を保つため、最初のファイルのリライト結果を参考として後続ファイルに渡す。
