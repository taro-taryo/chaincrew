# 仕様カタログ (Specification Catalog)

**作成日**: 2026-02-07
**担当**: Requirements Analyst
**バージョン**: 2.0.0
**目的**: ChainCrewプロジェクトの全仕様書・設計書を一元管理

---

## 仕様ID体系 (SPEC-ID Naming Convention)

### フォーマット
```
SPEC-{CATEGORY}-{NUMBER}
```

### カテゴリ一覧
| カテゴリコード | 説明 | 例 |
|--------------|------|-----|
| META | メタ仕様（カタログ自体の仕様） | SPEC-001 |
| ARCH | アーキテクチャ設計 | SPEC-ARCH-001 |
| HOOK | フックシステム仕様 | SPEC-HOOK-001 |
| DATA | データ構造・スキーマ | SPEC-DATA-001 |
| RULE | ルール・ポリシー | SPEC-RULE-001 |
| ORG | 組織・エージェント | SPEC-ORG-001 |
| UTIL | ユーティリティ・ツール | SPEC-UTIL-001 |

---

## 仕様書一覧

### アーキテクチャ設計 (ARCH)

| SPEC-ID | タイトル | ファイル | 状態 | 関連機能 | 最終更新 |
|---------|---------|---------|------|---------|---------|
| SPEC-ARCH-003 | Hook-Driven Architecture 設計原則 | docs/designs/DESIGN-PRINCIPLES.md | ACTIVE | フックベース実行、ルール強制 | 2026-02-05 |
| SPEC-ARCH-004 | 設計原則クイックリファレンス | docs/designs/DESIGN-PRINCIPLES-QUICK-REFERENCE.md | ACTIVE | 設計ガイドライン | - |
| SPEC-ARCH-005 | 実行順序仕様 | docs/designs/DESIGN-002-execution-order.md | ACTIVE | フック実行順序、依存関係 | - |

### フックシステム (HOOK)

| SPEC-ID | タイトル | ファイル | 状態 | 関連機能 | 最終更新 |
|---------|---------|---------|------|---------|---------|
| SPEC-HOOK-002 | Exit Code仕様 | docs/designs/exit-code-specification.md | ACTIVE | exit_code 0/1/2/3/4の定義 | 2026-02-03 |

### データ構造・スキーマ (DATA)

| SPEC-ID | タイトル | ファイル | 状態 | 関連機能 | 最終更新 |
|---------|---------|---------|------|---------|---------|
| SPEC-DATA-001 | データ構造定義書 | docs/ja/data-structure.md | ACTIVE | ディレクトリ構造、ファイル命名規則 | 2025-01-01 |

### ルール・ポリシー (RULE)

| SPEC-ID | タイトル | ファイル | 状態 | 関連機能 | 最終更新 |
|---------|---------|---------|------|---------|---------|
| SPEC-RULE-001 | ディレクトリ構造仕様 | docs/specs/RULE-001-directory-structure.md | ACTIVE | ディレクトリ配置ルール | 2026-02-07 |

### 組織・エージェント (ORG)

| SPEC-ID | タイトル | ファイル | 状態 | 関連機能 | 最終更新 |
|---------|---------|---------|------|---------|---------|
| SPEC-ORG-003 | Agent Template | docs/ja/agent-template.md | ACTIVE | エージェント定義テンプレート | - |
| SPEC-ORG-004 | Agent Connections | docs/ja/agent-connections.md | ACTIVE | エージェント間連携 | - |
| SPEC-ORG-006 | Organization定義 | docs/ja/organization.md | ACTIVE | 組織構造定義 | - |

### ユーティリティ・ツール (UTIL)

| SPEC-ID | タイトル | ファイル | 状態 | 関連機能 | 最終更新 |
|---------|---------|---------|------|---------|---------|
| SPEC-UTIL-001 | コマンドリファレンス | docs/ja/commands.md | ACTIVE | 全コマンド一覧 | - |
| SPEC-UTIL-002 | Git Safety | docs/ja/git-safety.md | ACTIVE | Git安全運用 | - |
| SPEC-UTIL-012 | Claude CLI Hooks | docs/ja/claude-code-hooks.md | ACTIVE | Claude CLIフック仕様 | - |
| SPEC-UTIL-014 | Logging Guidelines | docs/ja/logging-guidelines.md | ACTIVE | ログ記録ガイドライン | - |
| SPEC-UTIL-016 | Release Checklist | docs/ja/release-checklist.md | ACTIVE | リリースチェックリスト | - |
| SPEC-UTIL-017 | Pre-Work Checklist | docs/ja/pre-work-checklist.md | ACTIVE | 作業前チェックリスト | - |
| SPEC-UTIL-019 | 用語集 (日英) | docs/ja/glossary-ja-en.md | ACTIVE | 用語対訳表 | - |

### メタ仕様 (META)

| SPEC-ID | タイトル | ファイル | 状態 | 関連機能 | 最終更新 |
|---------|---------|---------|------|---------|---------|
| SPEC-001 | 仕様カタログ | docs/specs/catalog.md | ACTIVE | 全仕様書の一元管理 | 2026-02-07 |
| SPEC-002 | フロー強制仕様 | docs/specs/SPEC-002-mandatory-flow.md | ACTIVE | フロー強制実行 | 2026-02-07 |
| SPEC-003 | カタログメンテナンス強制・自動参照 | docs/specs/SPEC-003-catalog-maintenance.md | DRAFT | カタログ更新強制、自動参照 | 2026-02-07 |

### その他仕様 (MISC)

| SPEC-ID | タイトル | ファイル | 状態 | 関連機能 | 最終更新 |
|---------|---------|---------|------|---------|---------|
| SPEC-MISC-001 | ChainCrew Fallback | docs/ja/chaincrew-fallback.md | ACTIVE | フォールバック機構 | - |

---

## 状態定義 (Document Status)

| 状態 | 説明 | 対応 |
|------|------|------|
| **ACTIVE** | 現在有効な仕様・実装済み | 参照・更新可能 |
| **DEPRECATED** | 廃止済み・旧バージョン | 参照のみ・更新不可 |
| **DRAFT** | 未完成・未実装 | 検討中・実装待ち |
| **ARCHIVE** | アーカイブ（履歴保存） | 参照のみ |

---

## 実装との整合性チェック

### 実装済み（ACTIVE）仕様

以下の仕様は実装コードと整合している:

- **SPEC-ARCH-003**: Hook-Driven Architecture → 実装: `scripts/hooks/`
- **SPEC-HOOK-002**: Exit Code仕様 → 実装: 各フック内のexit code処理
- **SPEC-DATA-001**: データ構造 → 実装: ディレクトリ構造

---

## カタログメンテナンス

### 更新トリガー

以下の場合、カタログを更新する:

1. 新規仕様書の作成
2. 既存仕様書の廃止
3. 仕様書の状態変更（DRAFT → ACTIVE等）
4. 重大な仕様変更

### 更新手順

1. 仕様書を作成/更新
2. 本カタログに対応するエントリを追加/更新
3. SPEC-IDを採番（カテゴリ内で連番）
4. 状態を設定（ACTIVE/DRAFT/DEPRECATED等）
5. 実装との整合性を確認
6. 変更履歴に記録

### 担当者

- **作成**: Requirements Analyst
- **レビュー**: Software Architect, Organization Designer
- **承認**: CEO

---

## 変更履歴

| 日付 | バージョン | 変更内容 | 担当者 |
|------|-----------|---------|--------|
| 2026-02-07 | 1.0.0 | 初版作成: 全仕様書の棚卸しとカタログ化 | Requirements Analyst |
| 2026-02-07 | 2.0.0 | OSS公開準備: 削除済みファイル参照を除去、存在するファイルのみに整理 | - |

---

## 関連ドキュメント

- [CLAUDE.md](../../CLAUDE.md) - プロジェクト指示書
- [docs/ja/data-structure.md](../ja/data-structure.md) - データ構造定義書
- [docs/designs/DESIGN-PRINCIPLES.md](../designs/DESIGN-PRINCIPLES.md) - 設計原則

---

**End of Specification Catalog**
