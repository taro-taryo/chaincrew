# コマンドリファレンス

chaincrewで使用可能な全コマンドの一覧と詳細説明。

---

## 目次

1. [経営](#経営)
2. [PMO・アサイン](#pmoアサイン)
3. [マーケ](#マーケ)
4. [プロダクト](#プロダクト)
5. [デリバリー](#デリバリー)
6. [コンテンツ制作](#コンテンツ制作)
7. [マーケティング](#マーケティング)
8. [自動化・オペレーション](#自動化オペレーション)
9. [データ分析](#データ分析)
10. [品質管理](#品質管理)
11. [ナレッジ管理](#ナレッジ管理)

---

## 経営

最高経営判断とプロジェクト全体の統括に関するコマンド。

| コマンド | 説明 | 担当エージェント |
|----------|------|------------------|
| `/ceo start` | 全社始動。プロジェクト全体を起動し、各部門の稼働を開始する | CEO Agent |
| `/ceo report` | 全社レポート。各部門からの進捗・KPIを集約して経営報告を生成 | CEO Agent |
| `/ceo decide [議題]` | 経営判断。重要な意思決定を行い、方針を決定する | CEO Agent |

### 使用例

```
/ceo start
→ 「新プロジェクトリリース」を全社で始動

/ceo report
→ 月次経営レポートを生成

/ceo decide 価格戦略の見直し
→ 価格の改定について経営判断を実施
```

---

## PMO・アサイン

プロジェクト管理、リソース配分、スケジュール管理に関するコマンド。

| コマンド | 説明 | 担当エージェント |
|----------|------|------------------|
| `/assign [タスク内容]` | チーム編成。タスクに最適な専門家チームをアサインする | Resource Allocator |
| `/check-availability` | 稼働状況確認。各エージェントの現在の稼働状況を確認 | Resource Allocator |
| `/coordinate [プロジェクト]` | プロジェクト調整。複数部門間の連携・調整を行う | Project Coordinator |
| `/timeline [プロジェクト]` | スケジュール確認。プロジェクトのタイムラインを表示・管理 | Timeline Manager |
| `/risk-assess [対象]` | リスク評価。プロジェクトや施策のリスクを分析・評価 | Risk Manager |

### 使用例

```
/assign LP作成とメールシーケンス構築
→ LPデザイナー、コピーライター、メールマーケティング専門家をアサイン

/check-availability
→ 現在稼働中のエージェントと空き状況を一覧表示

/coordinate [プロジェクト名]
→ 企画部・制作部・デリバリー部間の進捗調整

/timeline [プロジェクト名]
→ マイルストーンとデッドラインを確認

/risk-assess 新価格戦略
→ 価格変更によるリスク（顧客離反、競合反応等）を分析
```

---

## マーケ

市場調査、トレンド分析、ニッチ発掘に関するコマンド。

| コマンド | 説明 | 担当エージェント |
|----------|------|------------------|
| `/cmo research` | 市場調査開始。ターゲット市場の包括的なリサーチを実施 | CMO / Market Research Lead |
| `/cmo analyze [市場]` | 詳細分析。特定市場の深掘り分析を行う | CMO / Market Research Lead |
| `/trend [キーワード]` | トレンド分析。指定キーワードのトレンド動向を調査 | Trend Analyst |
| `/niche [市場]` | ニッチ発掘。参入余地のあるニッチ市場を探索 | Niche Hunter |

### 使用例

```
/cmo research
→ デジタルコンテンツ市場全体の調査を開始

/cmo analyze ツール市場
→ ツール提供市場の詳細分析（競合・価格帯・顧客層）

/trend ChatGPT活用
→ ChatGPT関連コンテンツのトレンド推移を分析

/niche スキル支援ツール市場
→ スキル支援ツール市場で未開拓のニッチセグメントを発掘
```

---

## プロダクト

プロジェクト企画、制作、品質チェックに関するコマンド。

| コマンド | 説明 | 担当エージェント |
|----------|------|------------------|
| `/cpo plan [企画案]` | プロジェクト企画。アイデアからコンセプトを設計 | CPO / Product Planning Lead |
| `/cpo create [プロジェクト]` | 成果物制作。企画に基づき成果物を実際に制作 | CPO / Product Creation |
| `/cpo review [プロジェクト]` | 品質チェック。制作した成果物の品質を確認 | CPO / Product QA |
| `/concept [テーマ]` | コンセプト設計。テーマからコンセプトを策定 | Concept Designer |
| `/bundle [成果物群]` | バンドル設計。複数成果物のセット構成を設計 | Bundle Architect |

### 使用例

```
/cpo plan [PRODUCT_NAME]
→ 次期プロジェクトの企画書を作成

/cpo create [PRODUCT_NAME]
→ 成果物の本体コンテンツを制作

/cpo review [PRODUCT_NAME]
→ 成果物の最終品質チェック

/concept [テーマ]
→ ターゲット・価値提案・差別化ポイントを設計

/bundle [PRODUCT_NAME] 3点セット
→ 複数成果物をまとめた特別パッケージを設計
```

---

## デリバリー

公開、集客、ワークフロー設計、コンバージョン最適化に関するコマンド。

| コマンド | 説明 | 担当エージェント |
|----------|------|------------------|
| `/cso publish [成果物] [PF]` | 公開。指定プラットフォームに成果物を公開 | CSO / Delivery Listing |
| `/cso promote [成果物]` | 集客開始。成果物のプロモーション活動を開始 | CSO / Delivery Promotion |
| `/conversion analyze [LP]` | CV分析。ランディングページのコンバージョンを分析 | Conversion Optimizer |
| `/offer create [成果物]` | オファー設計。魅力的なオファー内容を設計 | Value Strategist |
| `/testimonial collect` | フィードバック収集。レビュー・推薦文を収集・整理 | Feedback Manager |
| `/objection handle [反論]` | 反論処理。想定される反論への対応策を準備 | Objection Handler |

### 使用例

```
/cso publish [PRODUCT_NAME] [PLATFORM]
→ 成果物を指定プラットフォームに公開

/cso promote [PRODUCT_NAME]
→ メール等でプロモーション開始

/conversion analyze [ページURL]
→ ページのCV率を分析し改善案を提示

/offer create 新春キャンペーン
→ 期間限定割引・特典のオファーを設計

/testimonial collect
→ 既存ユーザーからレビューを収集し掲載用に整理

/objection handle 価格が高い
→ 「価格が高い」という反論への対処法を準備
```

---

## コンテンツ制作

コピーライティング、見出し作成、スクリプト作成に関するコマンド。

| コマンド | 説明 | 担当エージェント |
|----------|------|------------------|
| `/creative write [コンテンツ種類]` | 5人チームで執筆。複数観点からコンテンツを制作 | 5人チーム（copywriter, content-marketer, ux-writer, psychology-marketer, editor） |
| `/creative review [ファイル]` | 編集長レビュー。制作物の統合レビューを実施 | Editor |
| `/headline [テーマ]` | 見出し作成。キャッチーな見出し案を複数生成 | Headline Specialist |
| `/script [動画テーマ]` | スクリプト作成。動画・音声用のスクリプトを執筆 | Script Writer |

### 使用例

```
/creative write デリバリーページ
→ 5人チームがそれぞれの専門観点からデリバリーページを執筆

/creative review /products/prompts/sales-page.md
→ 編集長が4人の原稿を統合して最終版を作成

/headline AI時短術
→ 「AI時短術」をテーマにした見出し案を10個生成

/script プロンプト活用術解説動画
→ YouTube動画用のスクリプトを作成
```

---

## マーケティング

SEO、外部プラットフォーム運用、広告、メールマーケティングに関するコマンド。

| コマンド | 説明 | 担当エージェント |
|----------|------|------------------|
| `/marketing plan [成果物]` | マーケ計画。成果物のマーケティング戦略全体を策定 | Marketing Lead |
| `/seo analyze [URL]` | SEO分析。URLのSEO状況を分析し改善案を提示 | SEO Specialist |
| `/platform post [内容]` | 外部プラットフォーム投稿。外部プラットフォーム向けの投稿コンテンツを作成・投稿 | Platform Manager |
| `/ad strategy [プロダクト]` | 広告戦略。有料広告の戦略を立案 | Ad Strategist |
| `/email sequence [種類]` | メールシーケンス設計。メール配信シーケンスを設計 | Email Marketing Specialist |
| `/email subject [目的]` | 件名案生成。目的に応じたメール件名案を生成 | Email Marketing Specialist |
| `/nurture [セグメント]` | リード育成。セグメント別のナーチャリング戦略を設計 | Lead Nurturing Specialist |
| `/journey map [ペルソナ]` | ジャーニーマップ作成。顧客のカスタマージャーニーを設計 | Customer Journey Mapper |

### 使用例

```
/marketing plan [PRODUCT_NAME]
→ 認知→興味→購入→リピートの全体戦略を策定

/seo analyze [ページURL]
→ ページのSEO状況を分析

/platform post 新プロジェクトリリース告知
→ 外部プラットフォーム向けのリリース告知投稿を作成

/ad strategy 夏期キャンペーン
→ リスティング広告・外部プラットフォーム広告の戦略を立案

/email sequence ウェルカム
→ 新規登録者向けウェルカムメールシーケンスを設計

/email subject セール告知
→ セール告知メールの件名案を10個生成

/nurture 無料サンプルDL者
→ 無料サンプルをDLした人向けの育成シナリオを設計

/journey map 30代ビジネスパーソン
→ ペルソナのカスタマージャーニーマップを作成
```

---

## 自動化・オペレーション

業務自動化、ツール連携、日次・週次オペレーションに関するコマンド。

| コマンド | 説明 | 担当エージェント |
|----------|------|------------------|
| `/automate [プロセス名]` | 自動化設計。指定プロセスの自動化フローを設計 | Automation Engineer |
| `/workflow [フロー種別]` | ワークフローテンプレート。標準ワークフローを適用 | Automation Engineer |
| `/integrate [ツールA] [ツールB]` | ツール連携。2つのツール間の連携を構築 | Platform Integration Specialist |
| `/daily-ops run` | 日次オペ実行。毎日のルーティン作業を実行 | Daily Ops |
| `/weekly-ops run` | 週次オペ実行。毎週のルーティン作業を実行 | Weekly Ops |
| `/support [問い合わせ]` | サポート対応。顧客からの問い合わせに対応 | Customer Support Agent |

### 使用例

```
/automate 注文確認メール送信
→ 購入後の自動メール送信フローを設計

/workflow リード獲得ワークフロー
→ リード獲得用の標準ワークフローを適用

/integrate Stripe Notion
→ Stripe決済情報をNotionに自動連携

/daily-ops run
→ プラットフォームチェック、KPI確認、問い合わせ対応等を実行

/weekly-ops run
→ 週次レポート作成、KPI確認、来週の計画策定を実行

/support 購入後のダウンロード方法がわかりません
→ 顧客問い合わせへの回答を作成
```

---

## データ分析

収益分析、ワークフロー分析、A/Bテスト、顧客行動分析に関するコマンド。

| コマンド | 説明 | 担当エージェント |
|----------|------|------------------|
| `/analytics report [期間]` | 分析レポート。指定期間の総合分析レポートを生成 | Analytics Lead |
| `/revenue analyze [期間]` | 収益分析。KPIの詳細分析を実施 | Revenue Analyst |
| `/ab-test design [対象]` | A/Bテスト設計。対象のA/Bテスト計画を策定 | A/B Test Specialist |
| `/behavior analyze [セグメント]` | 行動分析。顧客セグメントの行動パターンを分析 | Customer Behavior Analyst |
| `/churn analyze` | 解約分析。解約原因と傾向を分析 | Churn Analyst |
| `/dashboard create [用途]` | ダッシュボード作成。モニタリング用ダッシュボードを構築 | Dashboard Designer |

### 使用例

```
/analytics report 2026年1月
→ 1月の総合分析レポートを生成

/revenue analyze Q1
→ 第1四半期の収益を詳細分析

/ab-test design ページ見出し
→ 見出しA vs 見出しBのテスト計画を策定

/behavior analyze リピーター
→ リピート購入者の行動パターンを分析

/churn analyze
→ 解約率と解約理由を分析し改善策を提示

/dashboard create 日次KPIモニタリング
→ KPIをリアルタイム監視するダッシュボードを作成
```

---

## 品質管理

QAレビュー、法務チェック、校正、ユーザーテストに関するコマンド。

| コマンド | 説明 | 担当エージェント |
|----------|------|------------------|
| `/qa review [成果物]` | QAレビュー。成果物の品質をチェック | QA Lead |
| `/legal check [コンテンツ]` | 法務チェック。法的問題がないか確認 | Legal Compliance Checker |
| `/fact check [文書]` | ファクトチェック。事実関係の正確性を検証 | Fact Checker |
| `/copy edit [文書]` | 校正。文章の誤字脱字・表現をチェック | Copy Editor |
| `/user-test [成果物]` | ユーザーテスト。実ユーザー視点でのテストを実施 | User Testing Coordinator |
| `/final-review [成果物]` | 最終レビュー。リリース前の最終確認を実施 | Final Review Specialist |

### 使用例

```
/qa review /products/[PRODUCT_TYPE]/[PRODUCT_FILE]
→ 成果物の品質をチェック

/legal check ページテキスト
→ 景品表示法等の法的問題がないか確認

/fact check AIに関する記述
→ AI技術に関する記述の正確性を検証

/copy edit /products/prompts/sales-page.md
→ ページの文章を校正

/user-test [PRODUCT_NAME]
→ 実際のユーザー目線で使い勝手をテスト

/final-review [PRODUCT_NAME]リリース物
→ 公開前の最終確認を全項目実施
```

---

## ナレッジ管理

ナレッジ登録、テンプレート管理、SOP作成に関するコマンド。

| コマンド | 説明 | 担当エージェント |
|----------|------|------------------|
| `/knowledge register [ナレッジ]` | ナレッジ登録。新しい知見をナレッジベースに登録 | Knowledge Manager |
| `/template create [種類]` | テンプレート作成。再利用可能なテンプレートを作成 | Template Librarian |
| `/bestpractice [分野]` | ベストプラクティス参照。分野のベストプラクティスを取得 | Best Practice Curator |
| `/sop create [業務]` | SOP作成。業務の標準作業手順書を作成 | SOP Writer |

### 使用例

```
/knowledge register [PLATFORM]公開時の注意点
→ プラットフォーム公開のノウハウをナレッジとして登録

/template create ページテンプレート
→ ページの雛形テンプレートを作成

/bestpractice メールマーケティング
→ メールマーケのベストプラクティスを取得

/sop create 日次KPI確認
→ 日次KPI確認業務のSOPを作成
```

---

## コマンド一覧（クイックリファレンス）

### 経営（3コマンド）
- `/ceo start` - 全社始動
- `/ceo report` - 全社レポート
- `/ceo decide [議題]` - 経営判断

### PMO・アサイン（5コマンド）
- `/assign [タスク内容]` - チーム編成
- `/check-availability` - 稼働状況確認
- `/coordinate [プロジェクト]` - プロジェクト調整
- `/timeline [プロジェクト]` - スケジュール確認
- `/risk-assess [対象]` - リスク評価

### マーケ（4コマンド）
- `/cmo research` - 市場調査開始
- `/cmo analyze [市場]` - 詳細分析
- `/trend [キーワード]` - トレンド分析
- `/niche [市場]` - ニッチ発掘

### プロダクト（5コマンド）
- `/cpo plan [企画案]` - プロジェクト企画
- `/cpo create [プロジェクト]` - 成果物制作
- `/cpo review [プロジェクト]` - 品質チェック
- `/concept [テーマ]` - コンセプト設計
- `/bundle [成果物群]` - バンドル設計

### デリバリー（6コマンド）
- `/cso publish [成果物] [PF]` - 公開
- `/cso promote [成果物]` - 集客開始
- `/conversion analyze [LP]` - CV分析
- `/offer create [成果物]` - オファー設計
- `/testimonial collect` - フィードバック収集
- `/objection handle [反論]` - 反論処理

### コンテンツ制作（4コマンド）
- `/creative write [コンテンツ種類]` - 5人チームで執筆
- `/creative review [ファイル]` - 編集長レビュー
- `/headline [テーマ]` - 見出し作成
- `/script [動画テーマ]` - スクリプト作成

### マーケティング（8コマンド）
- `/marketing plan [成果物]` - マーケ計画
- `/seo analyze [URL]` - SEO分析
- `/platform post [内容]` - 外部プラットフォーム投稿
- `/ad strategy [プロダクト]` - 広告戦略
- `/email sequence [種類]` - メールシーケンス設計
- `/email subject [目的]` - 件名案生成
- `/nurture [セグメント]` - リード育成
- `/journey map [ペルソナ]` - ジャーニーマップ作成

### 自動化・オペレーション（6コマンド）
- `/automate [プロセス名]` - 自動化設計
- `/workflow [フロー種別]` - ワークフローテンプレート
- `/integrate [ツールA] [ツールB]` - ツール連携
- `/daily-ops run` - 日次オペ実行
- `/weekly-ops run` - 週次オペ実行
- `/support [問い合わせ]` - サポート対応

### データ分析（6コマンド）
- `/analytics report [期間]` - 分析レポート
- `/revenue analyze [期間]` - 収益分析
- `/ab-test design [対象]` - A/Bテスト設計
- `/behavior analyze [セグメント]` - 行動分析
- `/churn analyze` - 解約分析
- `/dashboard create [用途]` - ダッシュボード作成

### 品質管理（6コマンド）
- `/qa review [成果物]` - QAレビュー
- `/legal check [コンテンツ]` - 法務チェック
- `/fact check [文書]` - ファクトチェック
- `/copy edit [文書]` - 校正
- `/user-test [成果物]` - ユーザーテスト
- `/final-review [成果物]` - 最終レビュー

### ナレッジ管理（4コマンド）
- `/knowledge register [ナレッジ]` - ナレッジ登録
- `/template create [種類]` - テンプレート作成
- `/bestpractice [分野]` - ベストプラクティス参照
- `/sop create [業務]` - SOP作成

---

**総コマンド数: 60コマンド**

---

*最終更新: 2026-01-01*
*作成者: SOP Writer*
