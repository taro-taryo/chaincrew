# エージェント定義 Frontmatter 標準テンプレート

このテンプレートは `/agents/*.md` ファイルに追加するFrontmatterの標準形式を定義する。

---

## 基本テンプレート（最小構成）

```yaml
---
# エージェント基本情報
agent_id: agent-name-here
version: "1.0"
category: content_creation  # content_creation | qa | research | operations | executive

# 適用ルール設定
rules:
  inherit:
    - base
---
```

---

## コンテンツ制作エージェント用テンプレート

```yaml
---
# エージェント基本情報
agent_id: copywriter
version: "1.0"
category: content_creation

# 適用ルール設定
rules:
  # 継承するルールセット
  inherit:
    - base                    # 全エージェント共通ルール
    - content_quality         # コンテンツ品質ルール

  # このエージェント固有のルール
  specific:
    - character_consistency   # キャラクター整合性チェック

  # ルールの上書き・無効化
  overrides:
    - rule_id: code_quality_check
      enabled: false          # コード品質チェック不要

# フック設定
hooks:
  pre_execution:
    - check_character_loaded  # キャラクター設定読み込み確認

  post_execution:
    - character_consistency_check  # キャラクター整合性
    - ai_voice_audit          # AI臭監査

# 入出力制約
io_constraints:
  output:
    format: markdown
    validators:
      - no_markdown_tables    # テーブル禁止
      - no_ai_smell           # AI臭禁止

# タイムボックス設定
time_box:
  warning_minutes: 30
  error_minutes: 60
  action_on_timeout: escalate
---
```

---

## QAエージェント用テンプレート

```yaml
---
# エージェント基本情報
agent_id: qa-lead
version: "1.0"
category: qa

# 適用ルール設定
rules:
  inherit:
    - base
    - qa_strict

  specific: []

# フック設定
hooks:
  pre_execution:
    - validate_input_format

  post_execution:
    - explicit_judgment_check  # PASS/FAIL明示確認
    - evidence_check          # 根拠記載確認

# 入出力制約
io_constraints:
  output:
    required_fields:
      - judgment              # PASS or FAIL
      - evidence              # 判定根拠
      - recommendations       # 推奨事項（任意）
    format: structured

# タイムボックス設定
time_box:
  warning_minutes: 15
  error_minutes: 30
  action_on_timeout: warn
---
```

---

## 開発・運用エージェント用テンプレート

```yaml
---
# エージェント基本情報
agent_id: component-developer
version: "1.0"
category: operations

# 適用ルール設定
rules:
  inherit:
    - base
    - code_quality

  specific: []

  overrides:
    - rule_id: over_engineering_check
      severity: warning       # 重要度を下げる（開発時は許容）

# フック設定
hooks:
  pre_execution:
    - validate_task_scope     # タスクスコープ検証

  post_execution:
    - code_quality_check      # コード品質チェック
    - security_scan           # セキュリティスキャン

# 入出力制約
io_constraints:
  output:
    required_fields:
      - files_modified        # 変更ファイル一覧
      - test_status           # テスト実行結果
    format: structured

# タイムボックス設定
time_box:
  warning_minutes: 60
  error_minutes: 120
  action_on_timeout: escalate
---
```

---

## リサーチエージェント用テンプレート

```yaml
---
# エージェント基本情報
agent_id: market-research
version: "1.0"
category: research

# 適用ルール設定
rules:
  inherit:
    - base

  specific:
    - citation_required       # 引用元記載必須
    - data_freshness_check    # データ鮮度チェック

# フック設定
hooks:
  post_execution:
    - citation_validation     # 引用元検証
    - factual_accuracy_check  # 事実確認

# 入出力制約
io_constraints:
  output:
    required_fields:
      - findings              # 調査結果
      - sources               # 情報源
      - confidence_level      # 信頼度
    format: markdown

# タイムボックス設定
time_box:
  warning_minutes: 45
  error_minutes: 90
  action_on_timeout: warn
---
```

---

## エグゼクティブエージェント用テンプレート

```yaml
---
# エージェント基本情報
agent_id: ceo
version: "1.0"
category: executive

# 適用ルール設定
rules:
  inherit:
    - base

  specific:
    - strategic_alignment     # 戦略整合性チェック
    - resource_impact_check   # リソース影響確認

  overrides:
    - rule_id: time_box_strict
      enabled: false          # エグゼクティブは時間制限緩和

# フック設定
hooks:
  post_execution:
    - decision_logging        # 判断ログ記録
    - impact_assessment       # 影響評価

# 入出力制約
io_constraints:
  output:
    required_fields:
      - decision              # 判断内容
      - rationale             # 根拠
      - next_actions          # 次のアクション
    format: structured

# タイムボックス設定
time_box:
  warning_minutes: 120
  error_minutes: 240
  action_on_timeout: warn
---
```

---

## フィールド詳細説明

### agent_id
- 型: string
- 必須: Yes
- 説明: エージェントの一意識別子。ファイル名（拡張子なし）と一致させる

### version
- 型: string
- 必須: Yes
- 説明: セマンティックバージョニング形式

### category
- 型: enum
- 必須: Yes
- 値: `content_creation` | `qa` | `research` | `operations` | `executive`

### rules.inherit
- 型: array of string
- 必須: No
- 説明: 継承するルールセットID。agent-rules.jsonのrule_setsキーに対応

### rules.specific
- 型: array of string
- 必須: No
- 説明: このエージェント固有のルールID

### rules.overrides
- 型: array of object
- 必須: No
- 説明: ルールの上書き設定
  - `rule_id`: 対象ルールID
  - `enabled`: true/false
  - `severity`: critical/error/warning/info

### hooks.pre_execution
- 型: array of string
- 必須: No
- 説明: エージェント実行前に呼び出すフックID

### hooks.post_execution
- 型: array of string
- 必須: No
- 説明: エージェント実行後に呼び出すフックID

### hooks.on_error
- 型: array of string
- 必須: No
- 説明: エラー時に呼び出すフックID

### io_constraints.input
- 型: object
- 必須: No
- 説明: 入力制約
  - `required_fields`: 必須フィールド
  - `max_length`: 最大文字数

### io_constraints.output
- 型: object
- 必須: No
- 説明: 出力制約
  - `required_fields`: 必須フィールド
  - `format`: markdown/structured/json
  - `validators`: 適用するバリデータID

### time_box
- 型: object
- 必須: No
- 説明: タイムボックス設定
  - `warning_minutes`: 警告閾値（分）
  - `error_minutes`: エラー閾値（分）
  - `action_on_timeout`: escalate/warn/abort

---

## 使用例: 既存エージェント定義への適用

### 変更前（copywriter.md）

```markdown
# Copywriter エージェント定義

## 役割
記事・コンテンツの執筆を担当
...
```

### 変更後（copywriter.md）

```markdown
---
agent_id: copywriter
version: "1.0"
category: content_creation
rules:
  inherit:
    - base
    - content_quality
  specific:
    - character_consistency
hooks:
  post_execution:
    - character_consistency_check
    - ai_voice_audit
io_constraints:
  output:
    validators:
      - no_markdown_tables
      - no_ai_smell
time_box:
  warning_minutes: 30
  error_minutes: 60
  action_on_timeout: escalate
---

# Copywriter エージェント定義

## 役割
記事・コンテンツの執筆を担当
...
```

---

## 注意事項

1. **YAML構文**: Frontmatterは正しいYAML形式で記述すること
2. **区切り**: 開始と終了は `---` で区切る
3. **インデント**: スペース2文字を推奨
4. **互換性**: Frontmatterがない既存ファイルも動作する（デフォルト設定が適用される）
5. **バリデーション**: 不正なFrontmatterはエラーログに記録され、デフォルト設定にフォールバック
