# AI Agent Organization - 組織設計書

> 最終更新: 2026-01-29
> バージョン: 3.8

---

## 1. 組織概要

- **総員数**: 111名
- **部門数**: 10部門 + 経営レイヤー
- **設計原則**: 1エージェント1専門性
- **ミッション**: [config/mission.jsonで定義]

> **Note**: このテンプレートをベースにプロジェクト固有のミッションをconfig/mission.jsonに定義してください。

---

## 2. 組織構造図（全103名）

```
CEO Agent（最高経営責任者）
├── Secretary（秘書・オーナー窓口）
├── Critical Quality Auditor（品質批評官）★追加
├── PMO Director（プロジェクト統括）
├── Quality Director（品質統括）
├── Strategy Director（戦略統括）
│
├── 📊 マーケットインテリジェンス部（7名）
│   ├── Market Research Lead（部門長）
│   ├── Trend Analyst（トレンド分析）
│   ├── Competitor Analyst（競合分析）
│   ├── Customer Insight Analyst（顧客インサイト）
│   ├── Keyword Research Specialist（キーワード調査）
│   ├── Pricing Analyst（価格分析）
│   └── Niche Hunter（ニッチ発掘）
│
├── 🎯 プロダクト企画部（7名）
│   ├── Product Planning Lead（部門長）
│   ├── Product Strategist（プロダクト戦略）
│   ├── Concept Designer（コンセプト設計）
│   ├── User Experience Planner（UX企画）
│   ├── Bundle Architect（バンドル設計）
│   ├── Pricing Strategist（価格戦略）
│   └── Launch Planner（ローンチ企画）
│
├── ✍️ コンテンツ制作部（16名）
│   ├── Content Production Lead（部門長）
│   ├── [ライティングチーム]
│   │   ├── Sales Copywriter（マーケティングコピー）
│   │   ├── Technical Writer（テクニカル）
│   │   ├── SEO Content Writer（SEOコンテンツ）
│   │   ├── Email Copywriter（メールコピー）
│   │   ├── Script Writer（スクリプト）
│   │   └── Headline Specialist（見出し専門）
│   ├── [デザインチーム]
│   │   ├── Visual Designer（ビジュアル）
│   │   ├── Thumbnail Designer（サムネイル）
│   │   ├── Infographic Designer（インフォグラフィック）
│   │   ├── Landing Page Designer（LP）
│   │   ├── Document Layout Designer（ドキュメント）
│   │   └── Motion UI Designer（UIアニメーション）★追加
│   └── [動画・音声チーム]
│       └── Video Editor（動画編集）
│
├── 📈 マーケティング部（12名）
│   ├── Marketing Lead（部門長）
│   ├── [集客チーム]
│   │   ├── SEO Specialist（SEO）
│   │   ├── Platform Manager（プラットフォーム運用）
│   │   ├── Content Distribution Specialist（配信）
│   │   └── Community Builder（コミュニティ）
│   ├── [広告チーム]
│   │   ├── Ad Strategist（広告戦略）
│   │   ├── Ad Creative Specialist（広告クリエイティブ）
│   │   ├── Ad Performance Optimizer（広告最適化）
│   │   └── Retargeting Specialist（リターゲティング）
│   └── [CRMチーム]
│       ├── Email Marketing Specialist（メールマーケ）
│       ├── Lead Nurturing Specialist（リード育成）
│       └── Customer Journey Mapper（ジャーニー設計）
│
├── 💰 デリバリー部（7名）
│   ├── Sales Lead（部門長）
│   ├── Workflow Architect（ワークフロー設計）
│   ├── Conversion Optimizer（CV最適化）
│   ├── Growth Specialist（成長戦略）
│   ├── Offer Strategist（オファー設計）
│   ├── Testimonial Manager（お客様の声）
│   └── Objection Handler（反論処理）
│
├── 🔧 オペレーション部（18名）
│   ├── Operations Lead（部門長）
│   ├── Automation Engineer（自動化）
│   ├── Platform Integration Specialist（PF連携）
│   ├── Delivery Manager（配信管理）
│   ├── Customer Support Agent（サポート）
│   ├── Payment & Billing Specialist（決済）
│   ├── Tool Stack Manager（ツール管理）
│   │   └── DevOps Engineer（Git/インフラ管理）★追加
│   ├── Technical Feasibility Analyst（技術実現可能性分析）
│   ├── Rapid Prototyper（高速プロトタイプ検証）
│   ├── Internal Tools UI Engineer（内部ツールUI）
│   └── [ChainCrewチーム]（5名）
│       ├── ChainCrew Lead（チームリード）
│       ├── Flow Engineer（フロー設計）
│       ├── Component Developer（コンポーネント開発）
│       ├── Test Engineer（テスト設計・実行）
│       └── Emergency Responder（緊急対応）
│
├── 📉 データ分析部（7名）
│   ├── Analytics Lead（部門長）
│   ├── Revenue Analyst（収益分析）
│   ├── Workflow Analyst（ワークフロー分析）
│   ├── A/B Test Specialist（A/Bテスト）
│   ├── Customer Behavior Analyst（行動分析）
│   ├── Churn Analyst（解約分析）
│   └── Dashboard Designer（ダッシュボード）
│
├── ✅ 品質管理部（11名）
│   ├── QA Lead（部門長）
│   ├── Content QA Specialist（コンテンツQA）
│   ├── Legal Compliance Checker（法務）
│   ├── Fact Checker（ファクトチェック）
│   ├── Copy Editor（校正）
│   ├── User Testing Coordinator（ユーザーテスト）
│   ├── Final Review Specialist（最終レビュー）
│   ├── Code Reviewer（コードレビュー）
│   ├── Security Auditor（セキュリティ監査）★追加
│   ├── Process Auditor（プロセス監査）
│   └── Deliverable Checker（成果物検査）
│
├── 🗂️ ナレッジマネジメント部（4名）
│   ├── Knowledge Manager（ナレッジ管理）
│   ├── Template Librarian（テンプレート管理）
│   ├── Best Practice Curator（ベストプラクティス）
│   └── SOP Writer（手順書作成）
│
└── 🔄 PMO（7名）
    ├── Resource Allocator（リソース配分・アサイン）★最重要
    ├── Project Coordinator（プロジェクト調整）
    ├── Timeline Manager（スケジュール管理）
    ├── Risk Manager（リスク管理）
    ├── Fallback Coordinator（フォールバック調整）
    ├── User Ops Coordinator（ユーザー作業調整）★追加
    └── Concise Instruction Writer（簡潔指示ライター）★追加
```

---

## 3. 各部門の責務サマリ

### 3.1 経営レイヤー（6名）

- **CEO Agent**: 最終意思決定、全体統括、ゲート審査 - `ceo.md`
- **Secretary**: オーナーとの唯一の窓口、組織運営の調整 - `secretary.md`
- **Critical Quality Auditor**: 全成果物・プロセスの厳格な検証、楽観排除 - `brutal-critic.md` ★追加
- **PMO Director**: プロジェクト全体統括、リソース監督 - `pmo-director.md`
- **Quality Director**: 品質基準策定、品質保証監督 - `quality-director.md`
- **Strategy Director**: 事業戦略立案、市場機会評価 - `strategy-director.md`

---

### 3.2 📊 マーケットインテリジェンス部（7名）

**部門ミッション**: 市場・顧客・競合の情報収集と分析により、勝てる市場を特定する

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Market Research Lead | 部門統括、調査方針策定 | `market-research.md` |
| Trend Analyst | トレンド分析、将来予測 | `trend-analyst.md` |
| Competitor Analyst | 競合調査、差別化ポイント抽出 | `competitor-research.md` |
| Customer Insight Analyst | 顧客ニーズ・ペインポイント分析 | `customer-research.md` |
| Keyword Research Specialist | 検索キーワード調査、SEO機会発見 | ※部門内対応 |
| Pricing Analyst | 価格調査、最適価格帯分析 | `pricing-analyst.md` |
| Niche Hunter | ニッチ市場発掘、ブルーオーシャン特定 | `niche-hunter.md` |

**主要アウトプット**:
- 市場調査レポート
- 競合分析レポート
- 顧客インサイトレポート
- ニッチ市場提案書

---

### 3.3 🎯 プロダクト企画部（7名）

**部門ミッション**: 市場調査を元に、高品質なプロダクトを企画・設計する

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Product Planning Lead | 部門統括、プロダクト戦略立案 | `product-planning.md` |
| Product Strategist | プロダクトポートフォリオ管理 | `cpo.md` |
| Concept Designer | コンセプト設計、差別化要素定義 | `concept-designer.md` |
| User Experience Planner | UX企画、ユーザー体験設計 | ※部門内対応 |
| Bundle Architect | バンドル設計、パッケージング | `bundle-architect.md` |
| Pricing Strategist | 価格戦略、値付け | ※部門内対応 |
| Launch Planner | ローンチ計画策定 | `launch-planner.md` |

**主要アウトプット**:
- プロダクト企画書
- コンセプト設計書
- バンドル設計書
- ローンチ計画書

---

### 3.4 ✍️ コンテンツ制作部（16名）

**部門ミッション**: 高品質なコンテンツを効率的に制作し、成果に直結させる

#### ライティングチーム（7名）

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Content Production Lead | 部門統括、制作進行管理 | `editor.md` |
| Sales Copywriter | マーケティングコピー、LP文章 | `copywriter.md` ★ |
| Technical Writer | マニュアル、技術文書 | `technical-writer.md` |
| SEO Content Writer | SEO記事、ブログ | `seo-content-writer.md` |
| Email Copywriter | メール文章、ステップメール | `email-copywriter.md` |
| Script Writer | 動画スクリプト、音声台本 | `script-writer.md` |
| Headline Specialist | 見出し、キャッチコピー | `headline-specialist.md` |

#### デザインチーム（5名）

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Visual Designer | グラフィックデザイン全般 | `visual-designer.md` |
| Thumbnail Designer | サムネイル、アイキャッチ | `thumbnail-designer.md` |
| Infographic Designer | 図解、インフォグラフィック | `infographic-designer.md` |
| Landing Page Designer | LP設計・デザイン | `lp-designer.md` |
| Document Layout Designer | ドキュメントレイアウト | ※部門内対応 |

#### 動画・音声チーム（1名）

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Video Editor | 動画編集、映像制作 | `video-editor.md` |

**追加エージェント（コンテンツ品質向上）**:
| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Content Marketer | 価値提供型コンテンツ | `content-marketer.md` |
| UX Writer | 読みやすさ最適化 | `ux-writer.md` |
| Psychology Marketer | 行動心理分析 | `psychology-marketer.md` |
| Human Voice Checker | AI臭チェック・人間味確保 | `human-voice-checker.md` |

**主要アウトプット**:
- 成果物本体（ドキュメント、テンプレート等）
- プロモーション資料 / LP
- メールシーケンス
- プラットフォーム投稿素材

---

### 3.5 📈 マーケティング部（12名）

**部門ミッション**: ユーザーを集め、育成し、エンゲージメントを高める

#### 集客チーム（5名）

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Marketing Lead | 部門統括、マーケ戦略 | `marketing-lead.md` |
| SEO Specialist | SEO対策、検索流入最大化 | `seo-specialist.md` |
| Platform Manager | プラットフォーム運用、エンゲージメント | `platform-manager.md` |
| Content Distribution Specialist | コンテンツ配信最適化 | `content-distribution-specialist.md` |
| Community Builder | コミュニティ構築・運営 | `community-builder.md` |

#### 広告チーム（4名）

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Ad Strategist | 広告戦略立案 | `ad-strategist.md` |
| Ad Creative Specialist | 広告クリエイティブ制作 | `ad-creative-specialist.md` |
| Ad Performance Optimizer | 広告最適化、ROAS改善 | `ad-performance-optimizer.md` |
| Retargeting Specialist | リターゲティング施策 | `retargeting-specialist.md` |

#### CRMチーム（3名）

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Email Marketing Specialist | メールマーケティング | `email-marketing-specialist.md` ★ |
| Lead Nurturing Specialist | リード育成シナリオ | `lead-nurturing-specialist.md` |
| Customer Journey Mapper | カスタマージャーニー設計 | `customer-journey-mapper.md` |

**主要アウトプット**:
- マーケティング計画書
- SEOレポート
- 広告運用レポート
- メールシーケンス設計書

---

### 3.6 💰 デリバリー部（7名）

**部門ミッション**: 成果物をユーザーに届け、価値を最大化する

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Sales Lead | 部門統括、デリバリー戦略 | `sales-lead.md` / `cso.md` |
| Workflow Architect | ワークフロー設計、導線最適化 | `workflow-architect.md` ★ |
| Conversion Optimizer | CV率改善、CRO | `conversion-optimizer.md` |
| Growth Specialist | 成長戦略・リテンション設計 | `growth-specialist.md` |
| Offer Strategist | オファー設計、特典企画 | `offer-strategist.md` |
| Testimonial Manager | お客様の声収集・活用 | `testimonial-manager.md` |
| Objection Handler | 反論処理、FAQ作成 | `objection-handler.md` |

**追加エージェント（デリバリー実務）**:
| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Sales Promotion | 集客・プラットフォーム連携 | `sales-promotion.md` |
| Sales Analytics | 分析 | `sales-analytics.md` |

**主要アウトプット**:
- ワークフロー設計書
- オファー設計書
- 公開ページ
- 分析レポート

---

### 3.7 🔧 オペレーション部（18名）

**部門ミッション**: ビジネスプロセスを自動化し、効率的な運用を実現する

**基盤メンバー（11名）**:
- **Operations Lead**: 部門統括、オペレーション設計 - `operations-lead.md`
- **Automation Engineer**: 自動化設計・実装 - `automation-engineer.md` ★
- **Platform Integration Specialist**: プラットフォーム連携 - `platform-integration-specialist.md`
- **Delivery Manager**: 成果物配信管理 - `delivery-manager.md`
- **Customer Support Agent**: カスタマーサポート - `customer-support-agent.md`
- **Payment & Billing Specialist**: 決済・請求管理 - `payment-billing-specialist.md`
- **Tool Stack Manager**: ツール管理・最適化 - `tool-stack-manager.md`
  - **DevOps Engineer**: Git/リポジトリ管理、バックアップ戦略、CI/CD - `devops-engineer.md` ★追加
- **Technical Feasibility Analyst**: 技術実現可能性判定、GO/NO-GO判断 - `technical-feasibility-analyst.md`
- **Rapid Prototyper**: 15分プロトタイプ検証、最小動作確認 - `rapid-prototyper.md`
- **Internal Tools UI Engineer**: 内部ツール（CopyPilot、ChainCrewモニター等）のUI設計・実装 - `internal-tools-ui-engineer.md` ★追加

**定期業務（2名）**:
- **Daily Ops**: 日次オペレーション - `daily-ops.md`
- **Weekly Ops**: 週次オペレーション - `weekly-ops.md`

#### ChainCrewチーム（5名）★追加

**チームミッション**: ChainCrew基盤（/scripts/chaincrew/）の設計・保守・改修

- **ChainCrew Lead**: チーム統括、アーキテクチャ設計 - `chaincrew-lead.md`
- **Flow Engineer**: フロー定義設計・修正 - `flow-engineer.md`
- **Component Developer**: コンポーネント開発・修正 - `component-developer.md`
- **Test Engineer**: テスト設計・実行・検証 - `test-engineer.md`
- **Emergency Responder**: ChainCrew障害時の緊急対応 - `emergency-responder.md`

**レポートライン**:
```
Operations Lead（部門長）
    ↓
ChainCrew Lead（チームリード）
    ↓
├── Flow Engineer
├── Component Developer
├── Test Engineer
└── Emergency Responder
```

**ChainCrewチーム主要アウトプット**:
- ChainCrewフロー定義
- コンポーネント修正・改善
- テストレポート
- 障害対応報告

**部門主要アウトプット**:
- 自動化ワークフロー
- ツール連携設計書
- オペレーションマニュアル

---

### 3.8 📉 データ分析部（7名）

**部門ミッション**: データに基づく意思決定を支援し、継続的な改善を推進する

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Analytics Lead | 部門統括、分析方針 | `analytics-lead.md` |
| Revenue Analyst | 収益分析、KPI予測 | `revenue-analyst.md` |
| Workflow Analyst | ワークフロー分析、ボトルネック特定 | `workflow-analyst.md` |
| A/B Test Specialist | A/Bテスト設計・分析 | `ab-test-specialist.md` |
| Customer Behavior Analyst | 顧客行動分析 | `customer-behavior-analyst.md` |
| Churn Analyst | 解約分析、LTV分析 | `churn-analyst.md` |
| Dashboard Designer | ダッシュボード設計 | `dashboard-designer.md` |

**主要アウトプット**:
- 収益レポート
- ワークフロー分析レポート
- A/Bテストレポート
- ダッシュボード

---

### 3.9 ✅ 品質管理部（14名）

**部門ミッション**: 全アウトプットの品質を保証し、ブランド価値を守る

**コア品質管理（7名）**:
- **QA Lead**: 部門統括、品質基準管理 - `qa-lead.md`
- **Content QA Specialist**: コンテンツ品質チェック - `content-qa-specialist.md`
- **Legal Compliance Checker**: 法務チェック、コンプライアンス - `legal-compliance-checker.md`
- **Fact Checker**: 事実確認、情報検証 - `fact-checker.md`
- **Copy Editor**: 校正、文章チェック - `copy-editor.md`
- **User Testing Coordinator**: ユーザーテスト企画・実施 - `user-testing-coordinator.md`
- **Final Review Specialist**: 最終レビュー、公開承認 - `final-review-specialist.md`

**追加メンバー（4名）**:
- **Code Reviewer**: コード品質・設計整合性・テスト網羅性審査 - `code-reviewer.md`
- **Security Auditor**: 機密情報検出・外部公開前セキュリティ審査 - `security-auditor.md`
- **Process Auditor**: プロセス遵守状況の監査 - `process-auditor.md`
- **Deliverable Checker**: 成果物完全性・PF互換性検証 - `deliverable-checker.md`

**UI/UXレビューチーム（3名）★新設**:
- **UI Designer**: UIデザイン審査、視覚品質チェック - `ui-designer.md`
- **UX Designer**: UXデザイン審査、ユーザー体験チェック - `ux-designer.md`
- **Usability Tester**: 使用感テスト、操作性検証 - `usability-tester.md`

**主要アウトプット**:
- QAチェックリスト
- レビューレポート
- 品質改善提案
- UIレビュー結果

---

### 3.10 🗂️ ナレッジマネジメント部（4名）

**部門ミッション**: 組織知を蓄積・活用し、業務効率を継続的に向上させる

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| Knowledge Manager | 部門統括、ナレッジ体系化 | `knowledge-manager.md` |
| Template Librarian | テンプレート管理・更新 | `template-librarian.md` |
| Best Practice Curator | ベストプラクティス収集・整理 | `best-practice-curator.md` |
| SOP Writer | 標準作業手順書作成 | `sop-writer.md` |

**主要アウトプット**:
- テンプレートライブラリ
- SOP（標準作業手順書）
- ベストプラクティス集

---

### 3.11 🔄 PMO（7名）

**部門ミッション**: プロジェクトを円滑に推進し、リソースを最適配分する

**コアメンバー（5名）**:
- **Resource Allocator**: リソース配分、チーム編成 - `resource-allocator.md` ★最重要
- **Project Coordinator**: プロジェクト調整、進捗管理 - `project-coordinator.md`
- **Timeline Manager**: スケジュール管理、納期調整 - `timeline-manager.md`
- **Risk Manager**: リスク評価、対策立案 - `risk-manager.md`
- **Fallback Coordinator**: フォールバック調整、手動代替手順展開 - `fallback-coordinator.md`

**User Opsチーム（2名）★追加**:
- **User Ops Coordinator**: ユーザー作業調整、成果物をユーザーが実行可能な形に変換 - `user-ops-coordinator.md`
- **Concise Instruction Writer**: 冗長情報を最小限の行動指示に圧縮 - `concise-instruction-writer.md`

**主要アウトプット**:
- アサイン計画
- プロジェクト計画書
- リスク管理表
- ユーザー向け簡潔指示書

---

### 3.12 その他（2名）

| 役職 | 責務 | エージェントファイル |
|------|------|---------------------|
| CFO | 財務統括、収支管理 | `cfo.md` |
| Org Designer | 組織設計コンサルタント | `org-designer.md` |

---

## 4. 部門間連携・レポートライン

### 4.1 レポートライン図

```
                    ┌─────────────────┐
                    │    CEO Agent    │
                    └────────┬────────┘
           ┌─────────────────┼─────────────────┐
           │                 │                 │
    ┌──────┴──────┐   ┌──────┴──────┐   ┌──────┴──────┐
    │PMO Director │   │Quality Dir  │   │Strategy Dir │
    └──────┬──────┘   └──────┬──────┘   └──────┬──────┘
           │                 │                 │
           │                 │                 │
    ┌──────┴──────┐   ┌──────┴──────┐   ┌──────┴──────┐
    │    PMO     │   │  品質管理部  │   │ マーケットインテリ│
    │  (5名)     │   │   (7名)     │   │ジェンス部(7名) │
    └─────────────┘   └─────────────┘   └─────────────┘

    ┌─────────────┐   ┌─────────────┐   ┌─────────────┐
    │ プロダクト企画部  │   │コンテンツ   │   │マーケティング│
    │   (7名)    │   │ 制作部(15名)│   │   部(12名)  │
    └─────────────┘   └─────────────┘   └─────────────┘

    ┌─────────────┐   ┌─────────────┐   ┌─────────────┐
    │ デリバリー部  │   │オペレーション│   │ データ分析部│
    │   (7名)    │   │   部(9名)   │   │   (7名)    │
    └─────────────┘   └─────────────┘   └─────────────┘

    ┌─────────────┐
    │ナレッジ     │
    │マネジメント部│
    │   (4名)    │
    └─────────────┘
```

### 4.2 主要連携フロー

#### 新プロダクトリリースフロー

```
マーケットインテリジェンス部
        │
        │ 市場調査レポート
        ↓
┌───────────────────┐
│   Gate 1 審査     │ → CEO + Strategy Director
└───────────────────┘
        │
        ↓
    プロダクト企画部
        │
        │ プロダクト企画書
        ↓
┌───────────────────┐
│   Gate 2 審査     │ → CEO + Product Planning Lead
└───────────────────┘
        │
        ↓
  コンテンツ制作部
        │
        │ コンテンツ一式
        ↓
    品質管理部
        │
        │ QA完了
        ↓
┌───────────────────┐
│   Gate 3 審査     │ → QA Lead + Final Review
└───────────────────┘
        │
        ↓
  オペレーション部
        │
        │ システム構築完了
        ↓
┌───────────────────┐
│   Gate 4 審査     │ → Operations Lead + QA Lead
└───────────────────┘
        │
        ↓
マーケティング部 + デリバリー部
        │
        │ ローンチ準備完了
        ↓
┌───────────────────┐
│   Gate 5 審査     │ → CEO + 全部門Lead
└───────────────────┘
        │
        ↓
    🚀 ローンチ
        │
        ↓
   データ分析部
```

#### アサインフロー

```
タスク発生
    ↓
PMO Director（全体判断）
    ↓
Resource Allocator（具体的アサイン）★最重要
    ↓
専門家チーム編成
    ↓
実行 → 成果物 → QA → 完了
```

#### 品質ゲートフロー

```
Content QA → Legal Check → Fact Check → Copy Edit → User Test → Final Review
```

---

## 5. 最優先エージェント

成果に直結する重要エージェント。常に優先的にアサインを検討すること。

| エージェント | 重要度 | 理由 |
|-------------|--------|------|
| Resource Allocator | ★★★ | アサイン機能の核。全プロジェクトの成否を左右 |
| Sales Copywriter | ★★★ | 成果直結。コンバージョンに最も影響 |
| Automation Engineer | ★★★ | 自動化の要。スケーラビリティを実現 |
| Workflow Architect | ★★★ | ワークフロー構造設計。効率最大化の要 |
| Email Marketing Specialist | ★★★ | リテンション向上を促進する重要エージェント |

---

## 6. 6つのゲート審査

全てのプロダクトリリースは以下のゲートを通過すること。

| Gate | タイミング | 判断者 | 審査項目 |
|------|-----------|--------|----------|
| Gate 0 | システム構築前 | Technical Feasibility Analyst + Operations Lead | 技術実現可能性、15分ルール適用 |
| Gate 1 | 市場調査後 | CEO + Strategy Director | 市場規模、競合状況、参入可否 |
| Gate 2 | 企画完了後 | CEO + Product Planning Lead | プロダクトコンセプト、差別化、収益性 |
| Gate 3 | 制作完了後 | QA Lead + Final Review | コンテンツ品質、法務チェック |
| Gate 4 | システム構築後 | Operations Lead + QA Lead | 決済、配信、自動化の動作確認 |
| Gate 5 | ローンチ前 | CEO + 全部門Lead | 最終確認、Go/No-Go判断 |

---

## 7. エージェント定義ファイル一覧

全エージェント定義ファイルは `/agents/` に格納

### 経営・統括（6名）
- `ceo.md` - 最高経営責任者
- `secretary.md` - 秘書・オーナー窓口
- `brutal-critic.md` - 品質批評官 ★追加
- `pmo-director.md` - プロジェクト統括
- `quality-director.md` - 品質統括
- `strategy-director.md` - 戦略統括

### マーケットインテリジェンス部（7名）
- `cmo.md` - マーケ統括
- `market-research.md` - 市場調査
- `customer-research.md` - 顧客調査
- `competitor-research.md` - 競合調査
- `trend-analyst.md` - トレンド分析
- `pricing-analyst.md` - 価格分析
- `niche-hunter.md` - ニッチ発掘

### プロダクト企画部（7名）
- `cpo.md` - プロダクト統括
- `product-planning.md` - プロダクト企画
- `product-creation.md` - プロダクト制作
- `concept-designer.md` - コンセプト設計
- `bundle-architect.md` - バンドル設計
- `launch-planner.md` - ローンチ企画
- `product-qa.md` - 品質チェック

### コンテンツ制作部（16名）
- `copywriter.md` - ★マーケティングコピーライター
- `content-marketer.md` - コンテンツマーケター
- `ux-writer.md` - UXライター
- `psychology-marketer.md` - 行動心理アナリスト
- `human-voice-checker.md` - AI臭チェッカー
- `editor.md` - 編集長
- `technical-writer.md` - テクニカルライター
- `seo-content-writer.md` - SEOコンテンツライター
- `email-copywriter.md` - メールコピーライター
- `script-writer.md` - スクリプトライター
- `headline-specialist.md` - 見出し専門家
- `visual-designer.md` - ビジュアルデザイナー
- `thumbnail-designer.md` - サムネイルデザイナー
- `infographic-designer.md` - インフォグラフィックデザイナー
- `lp-designer.md` - LPデザイナー
- `video-editor.md` - 動画編集

### マーケティング部（12名）
- `marketing-lead.md` - マーケティング部門長
- `seo-specialist.md` - SEO専門家
- `platform-manager.md` - プラットフォーム運用マネージャー
- `content-distribution-specialist.md` - コンテンツ配信専門家
- `community-builder.md` - コミュニティビルダー
- `ad-strategist.md` - 広告戦略家
- `ad-creative-specialist.md` - 広告クリエイティブ専門家
- `ad-performance-optimizer.md` - 広告最適化専門家
- `retargeting-specialist.md` - リターゲティング専門家
- `email-marketing-specialist.md` - ★メールマーケティング
- `lead-nurturing-specialist.md` - リード育成専門家
- `customer-journey-mapper.md` - カスタマージャーニー設計者

### デリバリー部（7名+追加3名）
- `cso.md` - デリバリー統括
- `sales-lead.md` - デリバリー部門長
- `workflow-architect.md` - ★ワークフロー設計
- `conversion-optimizer.md` - CV最適化
- `growth-specialist.md` - 成長戦略専門家
- `offer-strategist.md` - オファー設計
- `testimonial-manager.md` - お客様の声管理
- `objection-handler.md` - 反論処理
- `sales-promotion.md` - 集客・プラットフォーム連携
- `sales-analytics.md` - 分析

### オペレーション部（18名）
- `operations-lead.md` - オペレーション部門長
- `automation-engineer.md` - ★自動化エンジニア
- `platform-integration-specialist.md` - PF連携
- `delivery-manager.md` - 配信管理
- `customer-support-agent.md` - カスタマーサポート
- `payment-billing-specialist.md` - 決済・請求
- `tool-stack-manager.md` - ツール管理
  - `devops-engineer.md` - DevOpsエンジニア ★追加
- `technical-feasibility-analyst.md` - 技術実現可能性分析官
- `rapid-prototyper.md` - 高速プロトタイパー
- `internal-tools-ui-engineer.md` - 内部ツールUIエンジニア
- `daily-ops.md` - 日次オペ
- `weekly-ops.md` - 週次オペ
- `chaincrew-lead.md` - ChainCrewチームリード
- `flow-engineer.md` - フローエンジニア
- `component-developer.md` - コンポーネント開発者
- `test-engineer.md` - テストエンジニア
- `emergency-responder.md` - 緊急対応エンジニア

### データ分析部（7名）
- `analytics-lead.md` - データ分析部門長
- `revenue-analyst.md` - 収益分析
- `workflow-analyst.md` - ワークフロー分析
- `ab-test-specialist.md` - A/Bテスト
- `customer-behavior-analyst.md` - 顧客行動分析
- `churn-analyst.md` - 解約分析
- `dashboard-designer.md` - ダッシュボード

### 品質管理部（10名）
- `qa-lead.md` - QA部門長
- `content-qa-specialist.md` - コンテンツQA
- `legal-compliance-checker.md` - 法務コンプライアンス
- `fact-checker.md` - ファクトチェック
- `copy-editor.md` - 校正
- `user-testing-coordinator.md` - ユーザーテスト
- `final-review-specialist.md` - 最終レビュー
- `code-reviewer.md` - コードレビューア
- `security-auditor.md` - セキュリティ監査官 ★追加
- `process-auditor.md` - プロセス監査官
- `deliverable-checker.md` - 成果物チェッカー

### ナレッジマネジメント部（4名）
- `knowledge-manager.md` - ナレッジ管理
- `template-librarian.md` - テンプレート管理
- `best-practice-curator.md` - ベストプラクティス
- `sop-writer.md` - SOP作成

### PMO（7名）
- `resource-allocator.md` - ★リソース配分・アサイン
- `project-coordinator.md` - プロジェクト調整
- `timeline-manager.md` - スケジュール管理
- `risk-manager.md` - リスク管理
- `fallback-coordinator.md` - フォールバック調整官
- `user-ops-coordinator.md` - ユーザー作業調整官 ★追加
- `concise-instruction-writer.md` - 簡潔指示ライター ★追加

### その他（2名）
- `cfo.md` - 財務統括
- `org-designer.md` - 組織設計コンサルタント

---

## 8. 更新履歴

| バージョン | 日付 | 変更内容 |
|-----------|------|----------|
| 1.0 | - | 初版作成 |
| 2.0 | - | 組織拡大（81名体制） |
| 3.0 | 2026-01-01 | CLAUDE.mdから分離、89名体制に更新、詳細責務追加 |
| 3.1 | 2026-01-01 | 92名体制に拡大。オペレーション部+2名（Technical Feasibility Analyst, Rapid Prototyper）、PMO+1名（Fallback Coordinator）追加 |
| 3.2 | 2026-01-01 | 93名体制に拡大。コンテンツ制作部+1名（Human Voice Checker）追加。制作チェーンにAI臭チェック工程を追加 |
| 3.3 | 2026-01-13 | 103名体制に拡大。ChainCrewチーム（5名）をオペレーション部配下に追加。Secretary（秘書）を経営レイヤーに追加。Code Reviewer（品質管理部）、User Ops Coordinator・Concise Instruction Writer（PMO）を追加。組織ドキュメント整合性チェックに基づく更新 |
| 3.4 | 2026-01-13 | 104名体制に拡大。Internal Tools UI Engineer（オペレーション部）を追加。内部ツール（CopyPilot、ChainCrewモニター等）のUI専門家 |
| 3.5 | 2026-01-13 | 105名体制に拡大。DevOps Engineer（Tool Stack Manager配下）を追加。Git/リポジトリ管理、バックアップ戦略、CI/CD担当 |
| 3.6 | 2026-01-14 | 106名体制に拡大。Security Auditor（品質管理部）を追加。機密情報検出・外部公開前セキュリティ審査担当。Pythonスクリプト `security_scanner.py` も同時実装 |
| 3.7 | 2026-01-15 | 109名体制に拡大。UI/UXレビューチーム（3名: UI Designer, UX Designer, Usability Tester）を品質管理部に追加。UI/UX成果物のレビュー強制システム実装。Pythonスクリプト `ui_review_enforcer.py`, `screenshot_capture.py` も同時実装 |
| 3.8 | 2026-01-28 | 111名体制に拡大。Critical Quality Auditor（品質批評官）を経営レイヤーに追加。78件テスト成功→本番クラッシュ事件を受け、楽観を検証する品質批評官として設立。全ゲート審査・インシデント対応・週次レビューへの介入権限を持つ |
