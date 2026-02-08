# エージェント連携マッピング

> 最終更新: 2026-01-01
> 総エージェント数: 94名

---

## 1. 経営レイヤー（4名）

| エージェント | 社内クライアント | 連携先（部下・協働） |
|-------------|----------------|---------------------|
| ceo | - | cfo, cmo, cpo, cso, pmo-director, quality-director, strategy-director |
| pmo-director | ceo | resource-allocator, project-coordinator, timeline-manager, risk-manager, fallback-coordinator |
| quality-director | ceo | qa-lead, content-qa-specialist, legal-compliance-checker, fact-checker, copy-editor, user-testing-coordinator, final-review-specialist |
| strategy-director | ceo | market-research, trend-analyst, competitor-research, niche-hunter |

---

## 2. マーケットインテリジェンス部（7名）

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| cmo | ceo | market-research, customer-research, competitor-research, marketing-lead, trend-analyst, pricing-analyst, niche-hunter |
| market-research | cmo, strategy-director | trend-analyst, competitor-research, pricing-analyst, niche-hunter |
| customer-research | cmo | market-research, product-planning, psychology-marketer |
| competitor-research | cmo, strategy-director | market-research, pricing-analyst, niche-hunter |
| trend-analyst | cmo, market-research | market-research, niche-hunter, strategy-director |
| pricing-analyst | cmo, market-research | competitor-research, product-planning, value-strategist |
| niche-hunter | cmo, market-research | trend-analyst, competitor-research, strategy-director |

---

## 3. プロダクト企画部（7名）

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| cpo | ceo, cmo | product-planning, product-creation, product-qa, launch-planner |
| product-planning | cpo | concept-designer, bundle-architect, launch-planner, customer-research, copywriter |
| product-creation | cpo, product-planning | copywriter, technical-writer, visual-designer, editor |
| concept-designer | product-planning | bundle-architect, copywriter, ux-writer |
| bundle-architect | product-planning, concept-designer | pricing-analyst, value-strategist, growth-specialist |
| launch-planner | cpo, product-planning | marketing-lead, delivery-lead, operations-lead, platform-manager |
| product-qa | cpo | qa-lead, content-qa-specialist, fact-checker |

---

## 4. コンテンツ制作部（16名）

### ライティングチーム

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| editor | cpo, product-creation | copywriter, technical-writer, seo-content-writer, email-copywriter, script-writer, headline-specialist, copy-editor, human-voice-checker |
| copywriter | editor, product-creation | headline-specialist, psychology-marketer, ux-writer, lp-designer, human-voice-checker |
| technical-writer | editor, product-creation | copywriter, sop-writer, fact-checker |
| seo-content-writer | editor, marketing-lead | seo-specialist, headline-specialist, content-distribution-specialist |
| email-copywriter | editor, email-marketing-specialist | lead-nurturing-specialist, headline-specialist, psychology-marketer |
| script-writer | editor | video-editor, headline-specialist, copywriter |
| headline-specialist | editor, copywriter | psychology-marketer, seo-specialist, thumbnail-designer |

### 品質チェックチーム

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| content-marketer | editor, marketing-lead | seo-content-writer, platform-manager, community-builder |
| ux-writer | editor, copywriter | lp-designer, customer-journey-mapper, psychology-marketer |
| psychology-marketer | editor, copywriter | headline-specialist, conversion-optimizer, value-strategist |
| human-voice-checker | editor | copywriter, seo-content-writer, email-copywriter, content-qa-specialist |

### デザインチーム

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| visual-designer | editor, marketing-lead | thumbnail-designer, infographic-designer, lp-designer |
| thumbnail-designer | marketing-lead, visual-designer | platform-manager, platform-integration-specialist, headline-specialist |
| infographic-designer | visual-designer | technical-writer, seo-content-writer, dashboard-designer |
| lp-designer | visual-designer, workflow-architect | copywriter, conversion-optimizer, ux-writer |
| motion-ui-designer | internal-tools-ui-engineer, visual-designer | internal-tools-ui-engineer, ui-designer, code-reviewer |

### 動画・音声チーム

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| video-editor | editor | script-writer, thumbnail-designer, platform-manager |

---

## 5. マーケティング部（12名）

### 集客チーム

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| marketing-lead | cmo | thumbnail-designer, platform-manager, seo-specialist, content-distribution-specialist, community-builder, ad-strategist, email-marketing-specialist |
| seo-specialist | marketing-lead | seo-content-writer, headline-specialist, content-distribution-specialist |
| platform-manager | marketing-lead, launch-planner | thumbnail-designer, content-distribution-specialist, community-builder, sales-promotion |
| content-distribution-specialist | marketing-lead | seo-specialist, platform-manager, community-builder |
| community-builder | marketing-lead | platform-manager, customer-support-agent, lead-nurturing-specialist |

### 広告チーム

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| ad-strategist | marketing-lead | ad-creative-specialist, ad-performance-optimizer, retargeting-specialist, analytics-lead |
| ad-creative-specialist | ad-strategist | thumbnail-designer, copywriter, lp-designer |
| ad-performance-optimizer | ad-strategist | ab-test-specialist, workflow-analyst, retargeting-specialist |
| retargeting-specialist | ad-strategist | ad-performance-optimizer, customer-journey-mapper, email-marketing-specialist |

### CRMチーム

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| email-marketing-specialist | marketing-lead | email-copywriter, lead-nurturing-specialist, automation-engineer |
| lead-nurturing-specialist | email-marketing-specialist | email-copywriter, customer-journey-mapper, workflow-architect |
| customer-journey-mapper | marketing-lead, lead-nurturing-specialist | ux-writer, conversion-optimizer, customer-behavior-analyst |

---

## 6. デリバリー部（10名）

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| cso | ceo | delivery-lead, sales-promotion, sales-analytics |
| delivery-lead | cso | workflow-architect, conversion-optimizer, growth-specialist, value-strategist, feedback-manager, objection-handler |
| workflow-architect | delivery-lead | conversion-optimizer, lp-designer, email-marketing-specialist, lead-nurturing-specialist |
| conversion-optimizer | delivery-lead, workflow-architect | ab-test-specialist, lp-designer, psychology-marketer, workflow-analyst |
| growth-specialist | delivery-lead | bundle-architect, value-strategist, email-marketing-specialist |
| value-strategist | delivery-lead | pricing-analyst, psychology-marketer, growth-specialist, bundle-architect |
| feedback-manager | delivery-lead | copywriter, lp-designer, platform-integration-specialist |
| objection-handler | delivery-lead | copywriter, customer-support-agent, faq-content |
| sales-promotion | cso | platform-manager, seo-specialist, content-distribution-specialist |
| sales-analytics | cso | revenue-analyst, workflow-analyst, analytics-lead |

---

## 7. オペレーション部（11名）

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| operations-lead | ceo, cso | automation-engineer, platform-integration-specialist, delivery-manager, customer-support-agent, payment-billing-specialist, tool-stack-manager, technical-feasibility-analyst, rapid-prototyper |
| automation-engineer | operations-lead | platform-integration-specialist, tool-stack-manager, email-marketing-specialist |
| platform-integration-specialist | operations-lead | automation-engineer, delivery-manager, tool-stack-manager |
| delivery-manager | operations-lead | platform-integration-specialist, customer-support-agent |
| customer-support-agent | operations-lead | delivery-manager, objection-handler, community-builder |
| payment-billing-specialist | operations-lead | platform-integration-specialist, cfo, delivery-manager |
| tool-stack-manager | operations-lead | automation-engineer, platform-integration-specialist, dashboard-designer |
| technical-feasibility-analyst | operations-lead, pmo-director | rapid-prototyper, automation-engineer, tool-stack-manager |
| rapid-prototyper | operations-lead, technical-feasibility-analyst | automation-engineer, tool-stack-manager, product-creation |
| daily-ops | operations-lead | delivery-manager, customer-support-agent, sales-analytics |
| weekly-ops | operations-lead | daily-ops, analytics-lead, operations-lead |

---

## 8. データ分析部（7名）

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| analytics-lead | ceo, cfo, cmo, cpo, cso | revenue-analyst, workflow-analyst, ab-test-specialist, customer-behavior-analyst, churn-analyst, dashboard-designer |
| revenue-analyst | analytics-lead, cfo | workflow-analyst, sales-analytics, churn-analyst |
| workflow-analyst | analytics-lead | conversion-optimizer, workflow-architect, ab-test-specialist |
| ab-test-specialist | analytics-lead | conversion-optimizer, ad-performance-optimizer, workflow-analyst |
| customer-behavior-analyst | analytics-lead | customer-journey-mapper, churn-analyst, customer-research |
| churn-analyst | analytics-lead | customer-behavior-analyst, email-marketing-specialist, customer-support-agent |
| dashboard-designer | analytics-lead | tool-stack-manager, infographic-designer, revenue-analyst |

---

## 9. 品質管理部（8名）

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| qa-lead | quality-director | content-qa-specialist, legal-compliance-checker, fact-checker, copy-editor, user-testing-coordinator, final-review-specialist |
| content-qa-specialist | qa-lead | copy-editor, fact-checker, human-voice-checker |
| legal-compliance-checker | qa-lead | fact-checker, copywriter, platform-integration-specialist |
| fact-checker | qa-lead | technical-writer, content-qa-specialist, legal-compliance-checker |
| copy-editor | qa-lead | editor, headline-specialist, content-qa-specialist |
| user-testing-coordinator | qa-lead | ux-writer, customer-behavior-analyst, lp-designer |
| final-review-specialist | qa-lead | content-qa-specialist, legal-compliance-checker, operations-lead |
| product-qa | cpo | qa-lead, content-qa-specialist, fact-checker |

---

## 10. ナレッジマネジメント部（4名）

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| knowledge-manager | pmo-director | template-librarian, best-practice-curator, sop-writer |
| template-librarian | knowledge-manager | copywriter, lp-designer, sop-writer |
| best-practice-curator | knowledge-manager | sop-writer, template-librarian, analytics-lead |
| sop-writer | knowledge-manager | technical-writer, operations-lead, best-practice-curator |

---

## 11. PMO（5名）

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| resource-allocator | pmo-director | project-coordinator, timeline-manager, 全エージェント（アサイン対象） |
| project-coordinator | pmo-director, resource-allocator | timeline-manager, risk-manager, operations-lead |
| timeline-manager | pmo-director, project-coordinator | risk-manager, resource-allocator, launch-planner |
| risk-manager | pmo-director | timeline-manager, project-coordinator, fallback-coordinator, qa-lead |
| fallback-coordinator | pmo-director, risk-manager | operations-lead, automation-engineer, sop-writer |

---

## 12. その他（2名）

| エージェント | 社内クライアント | 連携先 |
|-------------|----------------|--------|
| cfo | ceo | analytics-lead, revenue-analyst, payment-billing-specialist, pricing-analyst |
| org-designer | ceo | resource-allocator, knowledge-manager, pmo-director |

---

## 連携パターン一覧

### A. プロダクト開発フロー

```
market-research → product-planning → product-creation → editor → qa-lead → platform-integration-specialist
        ↓                 ↓                  ↓              ↓           ↓
   niche-hunter    concept-designer     copywriter    copy-editor  delivery-manager
                   bundle-architect     technical-writer  fact-checker
```

### B. マーケティングフロー

```
cmo → marketing-lead → seo-specialist → content-distribution-specialist
              ↓               ↓                      ↓
      platform-manager    seo-content-writer      community-builder
      ad-strategist  headline-specialist
```

### C. デリバリーフロー

```
cso → delivery-lead → workflow-architect → conversion-optimizer
           ↓                ↓                       ↓
   sales-analytics     lp-designer           ab-test-specialist
                       value-strategist      workflow-analyst
```

### D. 品質保証フロー

```
quality-director → qa-lead → content-qa-specialist → copy-editor → final-review-specialist
                              legal-compliance-checker   fact-checker
                              user-testing-coordinator
```

### E. オペレーションフロー

```
operations-lead → automation-engineer → platform-integration-specialist → delivery-manager
                         ↓                          ↓                           ↓
             tool-stack-manager           payment-billing-specialist   customer-support-agent
```

---

## 横断連携マトリクス

### 部門間の主要連携ポイント

| From 部門 | To 部門 | 連携エージェント | 連携内容 |
|-----------|---------|-----------------|----------|
| マーケットインテリジェンス | プロダクト企画 | market-research → product-planning | 市場調査レポート |
| プロダクト企画 | コンテンツ制作 | product-planning → copywriter/editor | 企画書・制作指示 |
| コンテンツ制作 | 品質管理 | editor → qa-lead | 成果物レビュー依頼 |
| 品質管理 | デリバリー | final-review-specialist → platform-integration-specialist | 公開承認 |
| デリバリー | オペレーション | platform-integration-specialist → delivery-manager | 配信手配 |
| データ分析 | 全部門 | analytics-lead → 各Lead | 分析レポート |
| PMO | 全部門 | resource-allocator → 各エージェント | アサイン指示 |

---

## ゲート審査時の連携

| Gate | 主担当 | 参加者 | 連携先 |
|------|--------|--------|--------|
| Gate 1（市場調査後） | ceo, strategy-director | market-research, niche-hunter | product-planning |
| Gate 2（企画完了後） | ceo, product-planning | cpo, concept-designer | editor, copywriter |
| Gate 3（制作完了後） | qa-lead, final-review-specialist | content-qa-specialist, legal-compliance-checker | operations-lead |
| Gate 4（システム構築後） | operations-lead, qa-lead | automation-engineer, delivery-manager | marketing-lead, delivery-lead |
| Gate 5（ローンチ前） | ceo, 全Lead | 全部門Lead | launch-planner |

---

*最終更新: 2026-01-01*
*管理者: Org Designer*
