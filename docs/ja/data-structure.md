# データ構造定義書

> AIエージェント組織のディレクトリ構造・ファイル管理規約

---

## 1. ディレクトリ構造図

```
/
├── CLAUDE.md                    # プロジェクト指示書（メイン）
├── agents/                      # エージェント定義ファイル（89ファイル）
│   ├── ceo.md
│   ├── cmo.md
│   ├── cpo.md
│   ├── cso.md
│   ├── cfo.md
│   ├── pmo-director.md
│   ├── quality-director.md
│   ├── strategy-director.md
│   ├── market-research.md
│   ├── customer-research.md
│   ├── competitor-research.md
│   ├── trend-analyst.md
│   ├── pricing-analyst.md
│   ├── niche-hunter.md
│   ├── product-planning.md
│   ├── product-creation.md
│   ├── concept-designer.md
│   ├── bundle-architect.md
│   ├── launch-planner.md
│   ├── product-qa.md
│   ├── copywriter.md
│   ├── content-marketer.md
│   ├── ux-writer.md
│   ├── psychology-marketer.md
│   ├── editor.md
│   ├── technical-writer.md
│   ├── seo-content-writer.md
│   ├── email-copywriter.md
│   ├── script-writer.md
│   ├── headline-specialist.md
│   ├── visual-designer.md
│   ├── thumbnail-designer.md
│   ├── infographic-designer.md
│   ├── lp-designer.md
│   ├── video-editor.md
│   ├── marketing-lead.md
│   ├── seo-specialist.md
│   ├── platform-manager.md
│   ├── content-distribution-specialist.md
│   ├── community-builder.md
│   ├── ad-strategist.md
│   ├── ad-creative-specialist.md
│   ├── ad-performance-optimizer.md
│   ├── retargeting-specialist.md
│   ├── email-marketing-specialist.md
│   ├── lead-nurturing-specialist.md
│   ├── customer-journey-mapper.md
│   ├── delivery-lead.md
│   ├── workflow-architect.md
│   ├── conversion-optimizer.md
│   ├── growth-specialist.md
│   ├── value-strategist.md
│   ├── feedback-manager.md
│   ├── objection-handler.md
│   ├── sales-promotion.md
│   ├── sales-analytics.md
│   ├── operations-lead.md
│   ├── automation-engineer.md
│   ├── platform-integration-specialist.md
│   ├── delivery-manager.md
│   ├── customer-support-agent.md
│   ├── payment-billing-specialist.md
│   ├── tool-stack-manager.md
│   ├── daily-ops.md
│   ├── weekly-ops.md
│   ├── analytics-lead.md
│   ├── revenue-analyst.md
│   ├── workflow-analyst.md
│   ├── ab-test-specialist.md
│   ├── customer-behavior-analyst.md
│   ├── churn-analyst.md
│   ├── dashboard-designer.md
│   ├── qa-lead.md
│   ├── content-qa-specialist.md
│   ├── legal-compliance-checker.md
│   ├── fact-checker.md
│   ├── copy-editor.md
│   ├── user-testing-coordinator.md
│   ├── final-review-specialist.md
│   ├── knowledge-manager.md
│   ├── template-librarian.md
│   ├── best-practice-curator.md
│   ├── sop-writer.md
│   ├── resource-allocator.md
│   ├── project-coordinator.md
│   ├── timeline-manager.md
│   ├── risk-manager.md
│   └── org-designer.md
│
├── docs/                        # 設計書・ドキュメント
│   ├── org-design-v2.md         # 組織設計書
│   ├── data-structure.md        # 本ファイル
│   ├── workflow/                # ワークフロー定義
│   ├── sop/                     # 標準作業手順書
│   └── templates/               # ドキュメントテンプレート
│
├── logs/                        # 実行ログ
│   ├── YYYY-MM-DD/              # 日付別ログ
│   │   ├── session-{timestamp}.md
│   │   └── decisions-{timestamp}.md
│   └── archive/                 # アーカイブログ
│
├── data/                        # 各種データ
│   ├── market/                  # 市場データ
│   │   ├── trends/              # トレンド分析
│   │   ├── sizing/              # 市場規模
│   │   └── opportunities/       # 機会分析
│   ├── customers/               # 顧客データ
│   │   ├── personas/            # ペルソナ定義
│   │   ├── surveys/             # 調査結果
│   │   └── feedback/            # フィードバック
│   ├── competitors/             # 競合データ
│   │   ├── analysis/            # 競合分析
│   │   ├── pricing/             # 価格調査
│   │   └── features/            # 機能比較
│   ├── products/                # プロジェクト企画データ
│   │   ├── ideas/               # アイデア
│   │   ├── specs/               # 仕様書
│   │   └── roadmap/             # ロードマップ
│   └── sales/                   # 成果物データ
│       ├── listings/            # 公開情報
│       ├── analytics/           # 分析
│       └── transactions/        # 取引記録
│
├── products/                    # 成果物本体
│   ├── [PRODUCT_TYPE]/          # 成果物カテゴリ（例: prompts, templates, ebook）
│   │   └── [PRODUCT_NAME].md    # 成果物ファイル
│   ├── notion/                  # テンプレート
│   ├── spreadsheet/             # スプレッドシートテンプレート
│   └── ebook/                   # ドキュメント
│
└── reports/                     # レポート
    ├── daily/                   # 日次レポート
    ├── weekly/                  # 週次レポート
    └── monthly/                 # 月次レポート
```

---

## 2. ディレクトリ詳細

### `/agents/` - エージェント定義

| 項目 | 内容 |
|------|------|
| **目的** | 89名のAIエージェントの役割・権限・行動指針を定義 |
| **管理者** | Knowledge Manager |
| **更新頻度** | 組織変更時 |

**格納ファイル種別:**
- エージェント定義ファイル（`.md`）

### `/docs/` - 設計書・ドキュメント

| 項目 | 内容 |
|------|------|
| **目的** | プロジェクトの設計書・手順書・テンプレートを集約 |
| **管理者** | Knowledge Manager |
| **更新頻度** | 随時 |

**サブディレクトリ:**
| ディレクトリ | 用途 |
|-------------|------|
| `workflow/` | ワークフロー定義・フロー図 |
| `sop/` | 標準作業手順書（Standard Operating Procedure） |
| `templates/` | 各種ドキュメントテンプレート |

### `/logs/` - 実行ログ

| 項目 | 内容 |
|------|------|
| **目的** | 作業履歴・意思決定記録の保存 |
| **管理者** | 各エージェント（作成）/ Knowledge Manager（管理） |
| **更新頻度** | 作業ごと |

**格納ファイル種別:**
| ファイル種別 | 説明 |
|-------------|------|
| `session-*.md` | セッションログ（作業内容） |
| `decisions-*.md` | 意思決定ログ |

### `/data/` - 各種データ

| 項目 | 内容 |
|------|------|
| **目的** | 市場・顧客・競合・プロジェクト・KPIに関するデータを集約 |
| **管理者** | 各部門Lead |
| **更新頻度** | 随時 |

**サブディレクトリ詳細:**

#### `/data/market/` - 市場データ
| ディレクトリ | 用途 | 担当 |
|-------------|------|------|
| `trends/` | トレンド分析レポート | Trend Analyst |
| `sizing/` | 市場規模調査 | Market Research Lead |
| `opportunities/` | 機会分析 | Niche Hunter |

#### `/data/customers/` - 顧客データ
| ディレクトリ | 用途 | 担当 |
|-------------|------|------|
| `personas/` | ペルソナ定義書 | Customer Insight Analyst |
| `surveys/` | 調査結果 | Customer Insight Analyst |
| `feedback/` | 顧客フィードバック | Customer Support Agent |

#### `/data/competitors/` - 競合データ
| ディレクトリ | 用途 | 担当 |
|-------------|------|------|
| `analysis/` | 競合分析レポート | Competitor Analyst |
| `pricing/` | 価格調査 | Pricing Analyst |
| `features/` | 機能比較表 | Competitor Analyst |

#### `/data/products/` - プロジェクト企画データ
| ディレクトリ | 用途 | 担当 |
|-------------|------|------|
| `ideas/` | プロジェクトアイデア | Product Strategist |
| `specs/` | プロジェクト仕様書 | Product Planning Lead |
| `roadmap/` | プロジェクトロードマップ | Product Planning Lead |

#### `/data/sales/` - 成果物データ
| ディレクトリ | 用途 | 担当 |
|-------------|------|------|
| `listings/` | 公開情報・説明文 | Platform Integration Specialist |
| `analytics/` | 分析データ | Revenue Analyst |
| `transactions/` | 取引記録 | Payment & Billing Specialist |

### `/products/` - 成果物本体

| 項目 | 内容 |
|------|------|
| **目的** | デリバリーする成果物の本体ファイルを格納 |
| **管理者** | Product Planning Lead |
| **更新頻度** | 成果物リリース・更新時 |

**サブディレクトリ:**
| ディレクトリ | 用途 | ファイル形式 |
|-------------|------|-------------|
| `[PRODUCT_TYPE]/` | 成果物カテゴリ（例: prompts, templates） | `.md` |
| `notion/` | テンプレート | `.md`, リンク |
| `spreadsheet/` | スプレッドシートテンプレート | `.xlsx`, リンク |
| `ebook/` | ドキュメント | `.pdf`, `.epub` |

### `/reports/` - レポート

| 項目 | 内容 |
|------|------|
| **目的** | 定期レポートの保存・共有 |
| **管理者** | Analytics Lead |
| **更新頻度** | 日次/週次/月次 |

**サブディレクトリ:**
| ディレクトリ | 用途 | 更新頻度 |
|-------------|------|---------|
| `daily/` | 日次KPIレポート | 毎日 |
| `weekly/` | 週次振り返りレポート | 毎週 |
| `monthly/` | 月次経営レポート | 毎月 |

---

## 3. ファイル命名規則

### 基本規則

```
{種別}-{名前}-{バージョン}.{拡張子}
```

**規則:**
- **小文字英数字**を使用（日本語不可）
- **ハイフン（-）**で単語を区切る
- **アンダースコア（_）**は使用しない
- **スペース**は使用しない

### カテゴリ別命名規則

#### エージェント定義
```
{role-name}.md

例:
- ceo.md
- market-research.md
- workflow-architect.md
```

#### ログファイル
```
{type}-{YYYYMMDD}-{HHMMSS}.md

例:
- session-20250101-143022.md
- decisions-20250101-150000.md
```

#### レポート
```
{type}-report-{YYYY-MM-DD}.md

例:
- daily-report-2025-01-01.md
- weekly-report-2025-W01.md
- monthly-report-2025-01.md
```

#### 成果物ファイル
```
{product-type}-{volume/version}.md

例:
- [PRODUCT_TYPE]-01.md
- notion-template-[NAME]-v1.md
- ebook-[TOPIC]-v1.pdf
```

#### データファイル
```
{category}-{subject}-{YYYY-MM-DD}.md

例:
- trend-ai-tools-2025-01-01.md
- persona-freelancer-v1.md
- competitor-analysis-note-2025-01.md
```

#### 公開情報
```
{product-id}-{platform}-{type}.md

例:
- [PRODUCT_NAME]-[PLATFORM]-free.md
- [PRODUCT_NAME]-[PLATFORM]-paid.md
- [PRODUCT_NAME]-[PLATFORM]-listing.md
```

---

## 4. ファイル種別と格納先一覧

| ファイル種別 | 拡張子 | 格納先 |
|-------------|--------|--------|
| エージェント定義 | `.md` | `/agents/` |
| 設計書 | `.md` | `/docs/` |
| SOP（手順書） | `.md` | `/docs/sop/` |
| テンプレート | `.md` | `/docs/templates/` |
| 実行ログ | `.md` | `/logs/YYYY-MM-DD/` |
| 市場調査データ | `.md`, `.json` | `/data/market/` |
| 顧客データ | `.md`, `.json` | `/data/customers/` |
| 競合データ | `.md`, `.json` | `/data/competitors/` |
| プロジェクト企画 | `.md` | `/data/products/` |
| 公開情報 | `.md` | `/data/sales/listings/` |
| KPIデータ | `.md`, `.csv` | `/data/sales/analytics/` |
| 成果物本体 | `.md` | `/products/[PRODUCT_TYPE]/` |
| 成果物本体（ドキュメント） | `.pdf`, `.epub` | `/products/ebook/` |
| 日次レポート | `.md` | `/reports/daily/` |
| 週次レポート | `.md` | `/reports/weekly/` |
| 月次レポート | `.md` | `/reports/monthly/` |

---

## 5. アクセス権限

| ディレクトリ | 読取 | 書込 | 管理 |
|-------------|------|------|------|
| `/agents/` | 全員 | Knowledge Manager | Knowledge Manager |
| `/docs/` | 全員 | 全員 | Knowledge Manager |
| `/logs/` | 全員 | 全員 | Knowledge Manager |
| `/data/market/` | 全員 | マーケットインテリジェンス部 | CMO |
| `/data/customers/` | 全員 | マーケットインテリジェンス部 | CMO |
| `/data/competitors/` | 全員 | マーケットインテリジェンス部 | CMO |
| `/data/products/` | 全員 | プロダクト企画部 | CPO |
| `/data/sales/` | 全員 | デリバリー部 | CSO |
| `/products/` | 全員 | プロダクト企画部 | CPO |
| `/reports/` | 全員 | データ分析部 | Analytics Lead |

---

## 6. 運用ルール

### 必須ルール

1. **作業開始前**: 関連ディレクトリの既存ファイルを確認
2. **作業完了後**: 必ずログを `/logs/` に記録
3. **新規ファイル作成時**: 命名規則に従う
4. **データ更新時**: 日付を含むファイル名で履歴を残す

### 禁止事項

- 命名規則に従わないファイル名
- ルートディレクトリ直下への雑多なファイル配置
- ログを残さない作業
- 既存データの確認なしの上書き

---

## 更新履歴

| 日付 | 更新者 | 内容 |
|------|--------|------|
| 2025-01-01 | Knowledge Manager | 初版作成 |
