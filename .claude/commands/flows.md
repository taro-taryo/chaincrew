---
description: 利用可能なフローコマンド一覧を表示
---

# 利用可能なフローコマンド

## 最重要
| コマンド | 説明 |
|---------|------|
| `/continue` | **状態を読み込み、中断したタスクの続きを実行** |

## 調査フロー
| コマンド | 説明 |
|---------|------|
| `/flow-research [テーマ]` | 市場調査フロー（Gate 1まで） |
| `/flow-feasibility [技術名]` | 技術実現可能性チェック（Gate 0） |

## 制作フロー
| コマンド | 説明 |
|---------|------|
| `/flow-content [テーマ]` | 記事制作フロー（Gate 3まで） |
| `/flow-qa [ファイルパス]` | QAフロー（Gate 3） |

## ローンチフロー
| コマンド | 説明 |
|---------|------|
| `/flow-launch [プロジェクト名]` | ローンチフロー（Gate 4-5 → 公開） |

## チーム編成
| コマンド | 説明 |
|---------|------|
| `/assign [タスク内容]` | Resource Allocatorにチーム編成を依頼 |

## 監査（定期実行推奨）
| コマンド | 説明 |
|---------|------|
| `/audit` | **組織監査（5名の専門家が独立検査）** |

### /audit の検査内容
- **Process Auditor**: サブエージェント使用ルール、記録ルール、違反繰り返し
- **Deliverable Checker**: テーブル残存、必須成果物、プラットフォーム互換性
- **Human Voice Checker**: AI臭い表現、特に価格言及部分
- **QA Lead**: QAプロセス機能、Gate審査スキップ
- **Operations Lead**: タスク管理、ステータス更新、公開状況

## ゲート一覧
| Gate | タイミング | 判断者 | 関連コマンド |
|------|-----------|--------|-------------|
| Gate 0 | システム構築前 | Technical Feasibility Analyst | `/flow-feasibility` |
| Gate 1 | 市場調査後 | CEO + Strategy Director | `/flow-research` |
| Gate 2 | 企画完了後 | CEO + Product Planning | `/assign` |
| Gate 3 | 制作完了後 | QA Lead + Final Review | `/flow-content`, `/flow-qa` |
| Gate 4 | システム構築後 | Operations Lead + QA Lead | `/flow-launch` |
| Gate 5 | ローンチ前 | CEO + 全部門Lead | `/flow-launch` |

## 使い方
1. やりたいことに対応するコマンドを実行
2. フローが自動で回る
3. 各ゲートでPASS/FAILが出る
4. FAILなら修正して再実行

**必要なのは「コマンドを打つ」だけ。あとは組織が回る。**
