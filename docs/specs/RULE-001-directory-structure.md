# RULE-001: ディレクトリ構造ルール調査レポート

**作成日時:** 2026-02-07
**タスク:** ディレクトリ構造の既存ルール調査と逸脱チェック
**担当:** Process Auditor

---

## エグゼクティブサマリー

ChainCrewプロジェクトは2026-02-03にディレクトリ統合を実施し、OSS公開を見据えた構造へ移行を試みた。しかし、**移行が不完全**であり、複数の逸脱と構造不整合が発見された。

### 主要な問題点

1. **移行スクリプト未実行**: OSS移行スクリプトが作成されたが実行されていない
2. **シンボリックリンク依存**: 本来移動すべきディレクトリがsymlinkで運用中
3. **scripts/の混在**: ルートのscripts/とsrc/chaincrew/が混在
4. **monitor.sh誤配置**: scripts/に配置すべきファイルがルートに存在
5. **src/内の不正ディレクトリ**: 日本語名・一時ディレクトリが混在

---

## 1. 既存ディレクトリルールの調査結果

### 1.1 過去に定めたルール (2026-01-01制定)

#### 出典: `/docs/ja/data-structure.md`

マーケティング組織向けの基本構造として以下が定義されていた:

```
/
├── CLAUDE.md                    # プロジェクト指示書
├── agents/                      # エージェント定義ファイル（89ファイル）
├── docs/                        # 設計書・ドキュメント
│   ├── workflow/
│   ├── sop/
│   └── templates/
├── logs/                        # 実行ログ
├── data/                        # 各種データ
│   ├── market/
│   ├── customers/
│   ├── competitors/
│   ├── products/
│   └── sales/
├── products/                    # 成果物本体
└── reports/                     # レポート
```

**重要**: この構造は**マーケティング組織の実例用**であり、フレームワーク本体の構造ではない。

---

### 1.2 OSS移行計画 (2026-02-03策定)

#### 出典: `tools/migrate_to_oss_structure.sh` (commit: fa9391b)

OSS公開を見据えた**プロフェッショナルな構造**として以下が計画された:

```
/
├── src/chaincrew/              # コアフレームワーク
│   ├── engine/                 # オーケストレーター
│   ├── hooks/                  # フック実装
│   ├── agents/                 # エージェント実行
│   └── utils/                  # ユーティリティ
├── hooks/                      # ユーザー向けエントリーポイント
│   ├── session_start.py
│   └── post_tool_use.py
├── examples/                   # 実例デモ
├── docs/
│   ├── en/                     # 英語ドキュメント
│   └── ja/                     # 日本語ドキュメント
├── scripts/                    # 削除 → tools/へ移行
└── tools/                      # 開発ツール
```

**目的**: フレームワークと実例を分離し、GitHub公開に適した構造へ

---

### 1.3 ディレクトリ統合 (2026-02-03実施)

#### 出典: `/docs/ja/directory-consolidation-report-20260203.md`

3つのディレクトリを統合:
- `chaincrew` (公開版テンプレート)
- `chaincrew` (メイン開発)
- `chaincrew-test` (テスト用)

**結果**: `chaincrew` を `chaincrew` にリネーム

---

## 2. 現在のディレクトリ構造 (2026-02-07時点)

### 2.1 トップレベル構造

```
/path/to/chaincrew/
├── CLAUDE.md
├── README.md
├── LICENSE
├── CHANGELOG.md
├── CONTRIBUTING.md
├── pyproject.toml
├── setup.sh
├── start.sh
├── monitor.sh                  # ⚠️ 逸脱: 本来はscripts/に配置すべき
│
├── .github/                    # CI/CD設定
├── .claude/                    # Claude Code設定
├── .venv/                      # Python仮想環境
├── .session/                   # セッション状態
│
├── agents/                     # エージェント定義
├── config/                     # 設定ファイル
├── rules/                      # ルール定義
├── status/                     # ステータス管理
│
├── assets/                     # ブランディング素材
├── context/                    # コンテキストテンプレート
├── data/                       # 実行時データ (22サブディレクトリ)
├── demo/
├── docs/                       # ドキュメント (27サブディレクトリ)
├── examples/                   # 実例デモ
├── hooks/                      # フックエントリーポイント (symlink多数)
├── logs/                       # 実行ログ (19サブディレクトリ)
├── outputs/                    # 出力ファイル
├── private/                    # 秘密情報 (.gitignore対象)
├── scripts/                    # ⚠️ 48個のPythonファイル (整理対象)
├── skills/
├── src/                        # Pythonパッケージ
├── templates/
├── tests/                      # テストファイル
├── tmp/                        # 一時ファイル
└── tools/                      # 開発ツール
```

---

### 2.2 src/ 内部構造 (⚠️ 問題多数)

```
src/
├── chaincrew/                  # ✅ 正しい
│   ├── __init__.py
│   ├── agents/
│   ├── engine/
│   ├── hooks/                  # ✅ 実装がここにある
│   ├── models/
│   ├── utils/
│   └── validation/
│
├── P1/                         # ⚠️ 逸脱: 意味不明なディレクトリ
├── data/                       # ⚠️ 逸脱: 実行時データがsrc/内に
├── logs/                       # ⚠️ 逸脱: ログがsrc/内に
├── outputs/                    # ⚠️ 逸脱: 出力がsrc/内に
├── status/                     # ⚠️ 逸脱: 状態管理がsrc/内に
├── 一部不整合/                 # ⚠️ 逸脱: 日本語名ディレクトリ
├── 中/                         # ⚠️ 逸脱: 日本語名ディレクトリ
├── 要検討/                     # ⚠️ 逸脱: 日本語名ディレクトリ
└── 重大/                       # ⚠️ 逸脱: 日本語名ディレクトリ
```

**重大な問題**: `src/` はPythonパッケージ専用であるべきだが、一時ファイル・作業ディレクトリが混在

---

### 2.3 scripts/ 内部構造 (⚠️ 整理対象)

```
scripts/
├── (48個のPythonファイル)      # 多数のユーティリティスクリプト
├── analyze/
├── audit/
├── chaincrew/                  # ⚠️ 廃止予定 (src/chaincrew/に移行済み)
├── enforcement/
├── experiments/
├── hooks/                      # ⚠️ 廃止予定 (src/chaincrew/hooks/に移行済み)
├── maintenance/
├── priority_manager/
└── status_manager/
```

**問題**:
- `scripts/chaincrew/` は `src/chaincrew/` と重複
- `scripts/hooks/` は `src/chaincrew/hooks/` と重複（symlinkで接続中）
- 移行スクリプトでは「scripts/を削除してtools/へ移行」が計画されていた

---

### 2.4 hooks/ 内部構造 (⚠️ symlink多数)

```
hooks/
├── session_start.py -> ../../src/chaincrew/hooks/session_start.py
├── post_tool_use.py -> ../../src/chaincrew/hooks/inject_context.py
├── analyze_logs.py -> ../../src/chaincrew/hooks/analyze_logs.py
├── bug_detector.py -> ../../src/chaincrew/hooks/bug_detector.py
├── (その他多数のsymlink)
```

**状態**: 移行計画通りエントリーポイントは `/hooks/` に作成されたが、全てsymlinkで実装

---

## 3. 逸脱箇所の一覧

### 3.1 クリティカル (即座に修正すべき)

| 逸脱箇所 | 問題内容 | 期待される場所 |
|---------|---------|---------------|
| `/monitor.sh` | シェルスクリプトがルートに配置 | `scripts/` または `tools/` |
| `/src/P1/` | 意味不明なディレクトリ | 削除または `/data/` へ移動 |
| `/src/一部不整合/` | 日本語名ディレクトリ | 削除または `/tmp/` へ移動 |
| `/src/中/` | 日本語名ディレクトリ | 削除または `/tmp/` へ移動 |
| `/src/要検討/` | 日本語名ディレクトリ | 削除または `/tmp/` へ移動 |
| `/src/重大/` | 日本語名ディレクトリ | 削除または `/tmp/` へ移動 |
| `/src/data/` | 実行時データ | `/data/` |
| `/src/logs/` | ログファイル | `/logs/` |
| `/src/outputs/` | 出力ファイル | `/outputs/` |
| `/src/status/` | 状態管理ファイル | `/status/` |

---

### 3.2 重要 (OSS公開前に修正すべき)

| 逸脱箇所 | 問題内容 | 推奨される対応 |
|---------|---------|---------------|
| `/agents` (symlink) | examples/への移行が未完了 | OSS移行スクリプト実行 |
| `/config` (symlink) | examples/への移行が未完了 | OSS移行スクリプト実行 |
| `/rules` (symlink) | examples/への移行が未完了 | OSS移行スクリプト実行 |
| `/status` (symlink) | examples/への移行が未完了 | OSS移行スクリプト実行 |
| `/scripts/chaincrew/` | src/chaincrew/と重複 | 削除 (移行済み) |
| `/scripts/hooks/` | src/chaincrew/hooks/と重複 | 削除 (移行済み) |
| `/scripts/*.py` (48ファイル) | 整理されていない | `tools/` へ移行 |

---

### 3.3 軽微 (将来的に改善)

| 逸脱箇所 | 問題内容 | 推奨される対応 |
|---------|---------|---------------|
| `docs/` 内のサブディレクトリ | 27個のサブディレクトリが混在 | カテゴリ整理 (specs, designs, guides等) |
| `data/` 内のサブディレクトリ | 22個のサブディレクトリが混在 | 不要なディレクトリの削除 |
| `logs/` 内のサブディレクトリ | 19個のサブディレクトリが混在 | ログローテーション・アーカイブ化 |

---

## 4. ルール違反の根本原因

### 4.1 OSS移行スクリプトが実行されなかった

- `tools/migrate_to_oss_structure.sh` が作成された (commit: fa9391b)
- しかし**実行されていない**
- 理由: 要確認 (ユーザーに確認が必要)

### 4.2 symlink運用による暫定対応

- agents, config, rules, status を examples/ に移動
- しかし**ルートにsymlinkを作成**して後方互換性を維持
- この状態が固定化された

### 4.3 src/ の目的が不明確

- `src/` はPythonパッケージ専用であるべき
- しかし作業ディレクトリとして使用されている
- `.gitignore` でも除外されていない

---

## 5. 是正提案

### 5.1 即座に実施すべき修正 (Priority 0)

#### A. monitor.sh の移動

```bash
git mv /path/to/chaincrew/monitor.sh \
       /path/to/chaincrew/scripts/monitor.sh
```

#### B. src/ 内の不正ディレクトリを削除

```bash
# バックアップ後に削除
cd /path/to/chaincrew/src
git rm -r --cached P1/ 一部不整合/ 中/ 要検討/ 重大/ data/ logs/ outputs/ status/
```

#### C. .gitignore 更新

```gitignore
# src/ 内には chaincrew/ パッケージのみ許可
src/*
!src/chaincrew/
```

---

### 5.2 OSS公開前に実施すべき修正 (Priority 1)

#### A. OSS移行スクリプトの実行

**オプション1: スクリプトを実行** (推奨)

```bash
cd /path/to/chaincrew
./tools/migrate_to_oss_structure.sh --dry-run  # 確認
./tools/migrate_to_oss_structure.sh            # 実行
```

**オプション2: 手動でsymlinkを実体化**

agents, config, rules, status のsymlinkを削除し、必要に応じて examples/ から参照するよう文書化

---

#### B. scripts/ の整理

```bash
# 開発ツールを tools/ へ移行
mkdir -p tools/dev
git mv scripts/chaincrew_diagnosis.py tools/dev/
git mv scripts/chaincrew_verify.py tools/dev/
# (その他のユーティリティも同様)

# 廃止済みディレクトリを削除
git rm -r scripts/chaincrew/
git rm -r scripts/hooks/
```

---

### 5.3 将来的な改善 (Priority 2)

#### A. docs/ のカテゴリ整理

```
docs/
├── specs/          # 仕様書 (本ファイル等)
├── designs/        # 設計書
├── guides/         # ガイド
├── architecture/   # アーキテクチャ
├── ja/             # 日本語ドキュメント
└── en/             # 英語ドキュメント
```

#### B. data/ の整理

不要なサブディレクトリを削除し、必要なものだけ残す

#### C. logs/ のアーカイブ化

古いログを `logs/archive/` に移動

---

## 6. ディレクトリ構造ルールの明文化

### 6.1 確定ルール (RULE-001)

#### トップレベルディレクトリ

| ディレクトリ | 目的 | 格納するもの |
|-------------|------|-------------|
| `/src/chaincrew/` | **Pythonパッケージのみ** | フレームワーク本体 (engine, hooks, agents, utils) |
| `/hooks/` | **フックエントリーポイント** | Claude Code設定用のPythonスクリプト (薄いラッパー) |
| `/examples/` | **実例デモ** | 実装例 |
| `/docs/` | **ドキュメント** | 仕様書、設計書、ガイド |
| `/tests/` | **テストコード** | pytest用テストファイル |
| `/scripts/` | **実行時ユーティリティ** | 運用中に使用するスクリプト (monitor.sh等) |
| `/tools/` | **開発ツール** | セットアップ、移行、診断ツール |
| `/data/` | **実行時データ** | タスク、状態、違反記録 |
| `/logs/` | **実行ログ** | フック、監査、エンフォースメントのログ |
| `/outputs/` | **出力ファイル** | 生成されたファイル |
| `/tmp/` | **一時ファイル** | 作業用一時ファイル |
| `/private/` | **秘密情報** | .gitignore対象 |

---

#### 禁止事項

1. **src/ 内にPythonパッケージ以外を配置してはならない**
   - ❌ `src/data/`, `src/logs/`, `src/一部不整合/`
   - ✅ `src/chaincrew/` のみ

2. **ルートディレクトリに個別スクリプトを配置してはならない**
   - ❌ `/monitor.sh`
   - ✅ `/scripts/monitor.sh` または `/tools/monitor.sh`

3. **日本語名ディレクトリを使用してはならない**
   - ❌ `/src/一部不整合/`, `/src/要検討/`
   - ✅ `/tmp/inconsistencies/`, `/tmp/review/`

4. **意味不明なディレクトリ名を使用してはならない**
   - ❌ `/src/P1/`, `/src/中/`
   - ✅ 明確な英語名

---

### 6.2 命名規則

#### ディレクトリ名

- **小文字英数字 + ハイフン** を使用: `flow-orchestrator`, `post-task`
- **スネークケースも許容** (Python慣習): `status_manager`, `priority_manager`
- **日本語・記号禁止**: `一部不整合`, `要検討`, `重大`

#### ファイル名

- **Pythonファイル**: `snake_case.py`
- **Markdownファイル**: `kebab-case.md` または `UPPERCASE.md` (README等)
- **シェルスクリプト**: `kebab-case.sh` または `snake_case.sh`

---

## 7. 次のアクション

### チェックリスト

#### 即座に実施 (P0)

- [ ] monitor.sh を `/scripts/` に移動
- [ ] `/src/` 内の不正ディレクトリを削除
- [ ] `.gitignore` を更新して `/src/` を保護

#### OSS公開前に実施 (P1)

- [ ] OSS移行スクリプトの実行判断 (ユーザーに確認)
- [ ] symlink運用の継続/実体化を決定
- [ ] `/scripts/` 内の48ファイルを整理

#### 将来的に改善 (P2)

- [ ] docs/ のカテゴリ整理
- [ ] data/ の不要ディレクトリ削除
- [ ] logs/ のアーカイブ化

---

## 8. 要確認事項 (ユーザーへの質問)

1. **OSS移行スクリプトの実行意図**
   - なぜ作成後に実行されなかったのか？
   - 現時点で実行すべきか？

2. **symlink運用の継続**
   - `/agents`, `/config`, `/rules`, `/status` のsymlinkを維持するか？
   - OSS公開時にどうするか？

3. **src/ 内の不正ディレクトリ**
   - `P1/`, `一部不整合/` 等は削除してよいか？
   - 必要なファイルがある場合、どこに移動するか？

---

## 9. 参考資料

### 調査対象文書

- `/docs/ja/data-structure.md` (2025-01-01制定)
- `/docs/ja/directory-consolidation-report-20260203.md` (2026-02-03)
- `/tools/migrate_to_oss_structure.sh` (commit: fa9391b)
- `/README.md`
- `/.gitignore`

### 関連コミット

- `fa9391b` - feat: add OSS directory migration script
- `1872d12` - refactor: OSS directory migration and task_decomp.py fix
- `bc44b12` - fix: update import paths for OSS directory structure
- `012a698` - fix: update test paths for OSS directory structure
- `23315c7` - feat: ディレクトリ統合完了 - GitHub設定とドキュメント追加

---

**レポート作成者**: Process Auditor
**作成日時**: 2026-02-07
**ステータス**: 調査完了・是正提案済み
