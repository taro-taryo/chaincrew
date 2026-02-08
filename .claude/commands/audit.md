---
description: 組織監査を実行（5名の専門家が独立して検査）
allowed-tools: Read, Edit, Write, Glob, Grep, Task
argument-hint: [省略可: 対象ファイルパス]
---

# 組織監査コマンド

**目的:** 組織が正常に機能しているか、複数の専門家が独立して検査する。

---

## 監査対象の収集

### 必須読込（監査前に必ず実行）
```
Read /CLAUDE.md                    # 違反履歴セクション
Read /status/current.md            # 現在の状態
Read /status/completed.md          # 完了タスク
Read /status/queue.md              # 待機タスク
```

### 対象ファイル指定時
```
$ARGUMENTS が指定されていれば、そのファイルも読み込む
```

---

## 監査チーム（5名・並列実行）

### 1. Process Auditor（プロセス監査）
```
Read /agents/process-auditor.md
Task(prompt="あなたはProcess Auditorです。

[process-auditor.mdの内容を全文含める]

今回の監査対象:
- CLAUDE.md違反履歴: [読み込んだ内容]
- completed.md: [読み込んだ内容]
- current.md: [読み込んだ内容]

以下を検査せよ:
1. サブエージェント使用ルールは守られているか
2. 記録ルールは守られているか
3. 同じ違反を繰り返していないか
4. 違反履歴から学習しているか

監査レポートを出力せよ。")
```

### 2. Deliverable Checker（成果物検査）
```
Read /agents/deliverable-checker.md
Task(prompt="あなたはDeliverable Checkerです。

[deliverable-checker.mdの内容を全文含める]

今回の監査対象:
- completed.md: [完了した成果物リスト]
- 対象ファイル: [指定があれば]

以下を検査せよ:
1. 公開済み成果物にMarkdownテーブルが残っていないか
2. 必須成果物（本編、公開原稿、サムネイル仕様）は揃っているか
3. Human Voice Checker通過記録があるか

成果物チェックレポートを出力せよ。")
```

### 3. Human Voice Checker（AI臭検査）
```
Read /agents/human-voice-checker.md
Task(prompt="あなたはHuman Voice Checkerです。

[human-voice-checker.mdの内容を全文含める]

今回の監査対象:
- 直近で作成/公開されたコンテンツ

以下を検査せよ:
1. AI臭い表現が残っていないか
2. 特に価格言及部分
3. 「〜と言えるでしょう」「〜ではないでしょうか」等

AI臭検査レポートを出力せよ。")
```

### 4. QA Lead（品質総括）
```
Read /agents/qa-lead.md
Task(prompt="あなたはQA Leadです。

[qa-lead.mdの内容を全文含める]

今回の監査対象:
- 過去の違反履歴
- 直近の完了タスク

以下を検査せよ:
1. QAプロセスは機能しているか
2. Gate審査はスキップされていないか
3. 品質問題が繰り返されていないか

品質監査レポートを出力せよ。")
```

### 5. Operations Lead（運用検査）
```
Read /agents/operations-lead.md
Task(prompt="あなたはOperations Leadです。

[operations-lead.mdの内容を全文含める]

今回の監査対象:
- current.md（進行中タスク）
- queue.md（待機タスク）
- プラットフォーム公開状況

以下を検査せよ:
1. タスク管理は適切か
2. ステータス更新は漏れていないか
3. プラットフォーム連携に問題はないか

運用監査レポートを出力せよ。")
```

---

## 統合レポート作成

5名の監査結果を統合し、以下の形式で出力:

```markdown
# 組織監査レポート

**監査日時:** [日時]
**監査員:** Process Auditor, Deliverable Checker, Human Voice Checker, QA Lead, Operations Lead

---

## 総合評価

| 評価項目 | 結果 | 担当 |
|----------|------|------|
| プロセス遵守 | ✅/⚠️/❌ | Process Auditor |
| 成果物完全性 | ✅/⚠️/❌ | Deliverable Checker |
| AI臭排除 | ✅/⚠️/❌ | Human Voice Checker |
| 品質管理 | ✅/⚠️/❌ | QA Lead |
| 運用状況 | ✅/⚠️/❌ | Operations Lead |

**総合判定:** PASS / WARN / FAIL

---

## 検出された問題

### 重大（即時対応）
[各監査員からの重大問題]

### 警告（要改善）
[各監査員からの警告]

### 注意（観察継続）
[各監査員からの注意事項]

---

## 繰り返し違反パターン

[CLAUDE.md違反履歴との照合結果]

---

## 改善勧告

1. [具体的アクション]
2. [具体的アクション]
3. [具体的アクション]

---

## 次回監査までのチェックポイント

- [ ] [アクション項目]
- [ ] [アクション項目]
```

---

## 監査後の必須アクション

1. 重大問題があれば即時修正
2. CLAUDE.md違反履歴に新規違反を追記
3. 改善勧告をqueue.mdに追加

---

## 禁止事項

- 監査結果を無視して進める
- 「問題なし」で済ませる（必ず具体的に検査せよ）
- 監査員の意見を統合せずに報告する
