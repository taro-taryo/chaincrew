# 要件抽出結果

## メタ情報

- **抽出日時**: {{extraction_datetime}}
- **フローバージョン**: {{flow_version}}
- **入力文字数**: {{input_char_count}}
- **処理時間**: {{processing_time_sec}}秒

---

## サマリ

- **抽出件数**: {{total_count}}件
- **カテゴリ別内訳**:
  - 機能要件: {{functional_count}}件
  - 非機能要件: {{non_functional_count}}件
  - 制約: {{constraint_count}}件
  - 前提条件: {{assumption_count}}件
  - 決定事項: {{decision_count}}件
  - 未決事項: {{pending_count}}件

- **検証ステータス**: {{validation_status}}
- **レビュー判定**: {{review_result}}

---

## 機能要件

{{#each functional_requirements}}
### [{{id}}] {{title}}

- **優先度**: {{priority}}
- **内容**: {{description}}
- **根拠**: {{source_quote}}
{{#if dependencies}}
- **依存**: {{dependencies}}
{{/if}}
{{#if validation_flags}}
- **検証フラグ**: {{validation_flags}}
{{/if}}

{{/each}}

---

## 非機能要件

{{#each non_functional_requirements}}
### [{{id}}] {{title}}

- **優先度**: {{priority}}
- **内容**: {{description}}
- **根拠**: {{source_quote}}
{{#if validation_flags}}
- **検証フラグ**: {{validation_flags}}
{{/if}}

{{/each}}

---

## 制約

{{#each constraints}}
### [{{id}}] {{title}}

- **内容**: {{description}}
- **根拠**: {{source_quote}}
{{#if validation_flags}}
- **検証フラグ**: {{validation_flags}}
{{/if}}

{{/each}}

---

## 前提条件

{{#each assumptions}}
### [{{id}}] {{title}}

- **内容**: {{description}}
- **根拠**: {{source_quote}}
{{#if is_inferred}}
- **注記**: [推測による補完]
{{/if}}

{{/each}}

---

## 決定事項

{{#each decisions}}
### [{{id}}] {{title}}

- **内容**: {{description}}
- **根拠**: {{source_quote}}

{{/each}}

---

## 未決事項

{{#each pending_items}}
### [{{id}}] {{title}}

- **内容**: {{description}}
- **必要なアクション**: {{required_action}}

{{/each}}

---

## 検証結果

### 検出された問題

{{#each validation_issues}}
#### [{{severity}}] {{issue_id}}: {{title}}

- **対象**: {{target_ids}}
- **説明**: {{description}}
{{#if recommendation}}
- **推奨対応**: {{recommendation}}
{{/if}}

{{/each}}

---

## レビュー結果

### レビュワー評価

{{#each reviewers}}
#### {{role}}（{{perspective}}）

- **判定**: {{verdict}}
- **コメント**:
{{#each comments}}
  - {{this}}
{{/each}}

{{/each}}

### 指摘事項

#### 重大（要対応）
{{#each critical_issues}}
- {{this}}
{{/each}}

#### 軽微（参考）
{{#each minor_issues}}
- {{this}}
{{/each}}

---

## 処理ログ

{{#each processing_stages}}
### {{stage_name}}

- **開始時刻**: {{start_time}}
- **終了時刻**: {{end_time}}
- **ステータス**: {{status}}

{{/each}}

---

*このドキュメントは requirements-extraction フローによって自動生成されました*
