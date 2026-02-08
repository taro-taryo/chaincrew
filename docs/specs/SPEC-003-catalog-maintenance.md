# カタログメンテナンス強制・自動参照の仕組み

**SPEC-ID**: SPEC-003
**バージョン**: 1.0.0
**作成日**: 2026-02-07
**担当**: Automation Engineer
**状態**: DRAFT

---

## 概要

仕様カタログ (`docs/specs/catalog.md`) の陳腐化を防ぐため、以下を実現する仕組みを設計する:

1. **変更時の強制更新**: ファイル変更時にカタログ更新を促進
2. **自動参照の注入**: タスク着手時に関連仕様を自動参照
3. **整合性チェック**: セッション開始時にカタログとコードの乖離を検出

これにより、カタログが常に最新状態に保たれ、仕様書とコードのトレーサビリティが確保される。

---

## 前提条件

- **SPEC-001**: 仕様カタログが `docs/specs/catalog.md` に存在
- **SPEC-002**: SPEC-ID命名システムが定義済み
- 145文書が分類済み（カタログに登録済み）

---

## 設計方針

### 原則

1. **シンプル性**: 複雑な自動化より、警告とガイダンスを重視
2. **非ブロッキング**: カタログ更新忘れでもワークフローをブロックしない（警告のみ）
3. **段階的実装**: Phase 1で警告、Phase 2で自動化を検討

### アプローチ

- **post_edit.py**: ファイル変更時にカタログ関連を検出し警告
- **inject_context.py**: タスク着手時に関連仕様を注入
- **session_start.py**: セッション開始時にカタログ整合性をチェック

---

## 機能設計

### 機能1: 変更時の強制更新（post_edit.py拡張）

#### 目的

仕様書や設計書が編集されたとき、カタログ更新を促進する。

#### トリガー

- `post_edit.py`の`main()`内で、`tool_name == "Edit" or "Write"`時に動作
- 対象ファイルパスが以下のパターンに一致する場合:
  - `docs/designs/*.md`
  - `docs/architecture/*.md`
  - `docs/ja/*.md`
  - `config/rules/*.json`
  - `config/schemas/*.json`

#### 処理フロー

```python
def check_catalog_update_needed(file_path: str) -> Tuple[bool, List[str]]:
    """
    カタログ更新が必要かチェック

    Args:
        file_path: 編集されたファイルパス

    Returns:
        Tuple[警告が必要か, 警告メッセージのリスト]
    """
    output = []

    # 1. カタログ対象ファイルか判定
    if not is_catalog_target(file_path):
        return False, output

    # 2. カタログ内にエントリが存在するか確認
    catalog_path = BASE_PATH / "docs/specs/catalog.md"
    if not catalog_path.exists():
        return False, output

    catalog_content = catalog_path.read_text(encoding='utf-8')
    file_name = Path(file_path).name

    # 3. ファイルがカタログに登録されているか確認
    if file_name not in catalog_content and str(file_path) not in catalog_content:
        # 未登録の場合: 登録を促す
        output.append("")
        output.append("[CATALOG-NOTICE] 仕様カタログへの登録を推奨")
        output.append(f"  File: {file_name}")
        output.append("")
        output.append("[SUGGESTED ACTION]")
        output.append("  1. docs/specs/catalog.md を確認")
        output.append("  2. 該当カテゴリにエントリを追加")
        output.append("  3. SPEC-IDを付与（未付与の場合）")
        output.append("")
        output.append("  参考: docs/specs/spec-id-system.md")
        output.append("")
        return True, output

    # 4. 既存エントリの場合: 最終更新日の更新を促す
    # （ファイル内にSPEC-IDが記載されている場合のみ）
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read(200)  # 先頭200文字のみチェック
        if 'SPEC-ID:' in content or '**SPEC-ID**:' in content:
            output.append("")
            output.append("[CATALOG-NOTICE] カタログの最終更新日を更新してください")
            output.append(f"  File: {file_name}")
            output.append(f"  Catalog: docs/specs/catalog.md")
            output.append("")

    return True, output
```

#### 判定ロジック

```python
def is_catalog_target(file_path: str) -> bool:
    """
    ファイルがカタログ管理対象か判定

    Args:
        file_path: チェック対象ファイルパス

    Returns:
        カタログ対象の場合True
    """
    catalog_patterns = [
        "docs/designs/*.md",
        "docs/architecture/*.md",
        "docs/ja/*.md",
        "config/rules/*.json",
        "config/schemas/*.json",
        "config/agent_*.json",
        "config/chaincrew_character.json",
    ]

    path = Path(file_path)
    for pattern in catalog_patterns:
        if path.match(pattern):
            return True

    return False
```

#### 実装ポイント

- **post_edit.pyの配置位置**: 既存のチェック（エージェントエンフォースメント、ディレクトリルール等）の後、`git_add()`の前に配置
- **exit code**: 0（警告のみ、ブロックしない）
- **ログ記録**: 不要（stdoutへの警告出力のみ）

---

### 機能2: 自動参照の注入（inject_context.py拡張）

#### 目的

タスク着手時に、関連する仕様書を自動的にコンテキストに注入する。

#### トリガー

- `inject_context.py`の`main()`内で、ユーザー入力に以下のキーワードが含まれる場合:
  - "SPEC-", "仕様", "設計", "アーキテクチャ", "フロー", "ルール"
  - タスクIDが`status/current.md`に記載されている場合

#### 処理フロー

```python
def inject_related_specs(user_input: str) -> List[str]:
    """
    関連仕様書を検出し、参照を注入

    Args:
        user_input: ユーザー入力

    Returns:
        注入するメッセージのリスト
    """
    output = []

    # 1. SPEC-IDが明示的に指定されている場合
    spec_ids = extract_spec_ids(user_input)
    if spec_ids:
        output.append("")
        output.append("[SPEC-REFERENCE] 関連仕様書")
        for spec_id in spec_ids:
            spec_info = lookup_spec_in_catalog(spec_id)
            if spec_info:
                output.append(f"  {spec_id}: {spec_info['title']}")
                output.append(f"    → {spec_info['file_path']}")
        output.append("")
        return output

    # 2. キーワードベースの推測
    keywords = extract_keywords(user_input)
    if keywords:
        related_specs = find_specs_by_keywords(keywords)
        if related_specs:
            output.append("")
            output.append("[SPEC-HINT] 関連仕様の可能性")
            for spec in related_specs[:3]:  # 上位3件のみ
                output.append(f"  {spec['spec_id']}: {spec['title']}")
                output.append(f"    → {spec['file_path']}")
            output.append("")
            output.append("  参考: docs/specs/catalog.md")
            output.append("")

    return output


def extract_spec_ids(user_input: str) -> List[str]:
    """
    ユーザー入力からSPEC-IDを抽出

    Args:
        user_input: ユーザー入力

    Returns:
        抽出されたSPEC-IDのリスト
    """
    import re
    pattern = r'SPEC-[A-Z]+-\d{3}'
    return re.findall(pattern, user_input)


def lookup_spec_in_catalog(spec_id: str) -> Optional[Dict[str, str]]:
    """
    カタログからSPEC-IDを検索

    Args:
        spec_id: SPEC-ID（例: SPEC-ARCH-001）

    Returns:
        仕様情報の辞書（タイトル、ファイルパス等）、見つからない場合None
    """
    catalog_path = BASE_PATH / "docs/specs/catalog.md"
    if not catalog_path.exists():
        return None

    try:
        content = catalog_path.read_text(encoding='utf-8')
        # カタログのMarkdownテーブルから該当行を抽出
        for line in content.splitlines():
            if spec_id in line and '|' in line:
                # テーブル行をパース: | SPEC-ID | タイトル | ファイル | ... |
                parts = [p.strip() for p in line.split('|')]
                if len(parts) >= 4:
                    # parts[1]=SPEC-ID, parts[2]=タイトル, parts[3]=ファイル
                    file_match = re.search(r'\[.*?\]\((.*?)\)', parts[3])
                    file_path = file_match.group(1) if file_match else ""
                    return {
                        'spec_id': parts[1],
                        'title': parts[2],
                        'file_path': file_path
                    }
    except Exception:
        pass

    return None


def find_specs_by_keywords(keywords: List[str]) -> List[Dict[str, str]]:
    """
    キーワードから関連仕様を検索

    Args:
        keywords: キーワードリスト

    Returns:
        関連仕様のリスト
    """
    catalog_path = BASE_PATH / "docs/specs/catalog.md"
    if not catalog_path.exists():
        return []

    try:
        content = catalog_path.read_text(encoding='utf-8')
        results = []

        # カテゴリマッピング
        keyword_to_category = {
            'フック': 'HOOK',
            'hook': 'HOOK',
            'フロー': 'FLOW',
            'flow': 'FLOW',
            'ワークフロー': 'FLOW',
            'アーキテクチャ': 'ARCH',
            'architecture': 'ARCH',
            'ルール': 'RULE',
            'rule': 'RULE',
            'データ': 'DATA',
            'data': 'DATA',
            'テスト': 'QA',
            'test': 'QA',
            'エージェント': 'ORG',
            'agent': 'ORG',
        }

        # キーワードに該当するカテゴリを特定
        target_categories = set()
        for keyword in keywords:
            for kw, cat in keyword_to_category.items():
                if kw.lower() in keyword.lower():
                    target_categories.add(cat)

        # カタログからカテゴリに一致するエントリを抽出
        for line in content.splitlines():
            if '|' in line and 'SPEC-' in line:
                for category in target_categories:
                    if f'SPEC-{category}-' in line:
                        parts = [p.strip() for p in line.split('|')]
                        if len(parts) >= 4:
                            file_match = re.search(r'\[.*?\]\((.*?)\)', parts[3])
                            file_path = file_match.group(1) if file_match else ""
                            results.append({
                                'spec_id': parts[1],
                                'title': parts[2],
                                'file_path': file_path
                            })

        return results[:5]  # 最大5件
    except Exception:
        return []


def extract_keywords(user_input: str) -> List[str]:
    """
    ユーザー入力からキーワードを抽出

    Args:
        user_input: ユーザー入力

    Returns:
        キーワードリスト
    """
    keyword_patterns = [
        "フック", "hook",
        "フロー", "flow", "ワークフロー",
        "アーキテクチャ", "architecture",
        "ルール", "rule",
        "データ構造", "data",
        "テスト", "test",
        "エージェント", "agent",
    ]

    keywords = []
    for pattern in keyword_patterns:
        if pattern.lower() in user_input.lower():
            keywords.append(pattern)

    return keywords
```

#### 実装ポイント

- **inject_context.pyの配置位置**: `main()`関数内の最終出力直前（既存の戦略キーワードチェック等の後）
- **軽量性**: カタログを毎回全文パースするのではなく、正規表現で該当行のみ抽出
- **キャッシング**: 不要（カタログは数百行程度で読み込みコスト低）

---

### 機能3: 整合性チェック（session_start.py拡張）

#### 目的

セッション開始時に、カタログとコードの乖離を検出する。

#### トリガー

- `session_start.py`の`main()`内で、毎回実行

#### 処理フロー

```python
def check_catalog_consistency() -> List[str]:
    """
    カタログとコードの整合性チェック

    Returns:
        警告メッセージのリスト
    """
    output = []
    catalog_path = BASE_PATH / "docs/specs/catalog.md"

    if not catalog_path.exists():
        output.append("[CATALOG] 仕様カタログが存在しません")
        output.append("  推奨: docs/specs/catalog.md を作成")
        return output

    # カタログの最終更新日を確認
    catalog_mtime = catalog_path.stat().st_mtime
    catalog_age_days = (datetime.now().timestamp() - catalog_mtime) / 86400

    if catalog_age_days > 30:
        output.append("")
        output.append("[CATALOG-WARNING] カタログが30日以上更新されていません")
        output.append(f"  Last modified: {datetime.fromtimestamp(catalog_mtime).strftime('%Y-%m-%d')}")
        output.append("  推奨: カタログ内容を確認・更新してください")
        output.append("")

    # カタログに記載されているファイルの存在チェック
    missing_files = check_catalog_file_existence()
    if missing_files:
        output.append("")
        output.append("[CATALOG-WARNING] カタログに存在しないファイルが記載されています")
        for file_path in missing_files[:5]:  # 最大5件
            output.append(f"  - {file_path}")
        if len(missing_files) > 5:
            output.append(f"  ... 他{len(missing_files) - 5}件")
        output.append("")
        output.append("  推奨: カタログを更新し、廃止された仕様書をDEPRECATED状態に変更")
        output.append("")

    return output


def check_catalog_file_existence() -> List[str]:
    """
    カタログに記載されたファイルの存在を確認

    Returns:
        存在しないファイルパスのリスト
    """
    catalog_path = BASE_PATH / "docs/specs/catalog.md"
    if not catalog_path.exists():
        return []

    try:
        content = catalog_path.read_text(encoding='utf-8')
        missing = []

        # Markdownリンクからファイルパスを抽出: [text](path)
        import re
        file_links = re.findall(r'\[.*?\]\((.*?\.(?:md|json))\)', content)

        for file_path in file_links:
            # 絶対パスの場合
            if file_path.startswith('/'):
                full_path = Path(file_path)
            else:
                # 相対パスの場合はBASE_PATHからの相対とみなす
                full_path = BASE_PATH / file_path

            if not full_path.exists():
                missing.append(file_path)

        return missing
    except Exception:
        return []
```

#### 実装ポイント

- **session_start.pyの配置位置**: 既存の`check_mission()`等のチェックと同列に配置
- **頻度**: 毎セッション1回のみ
- **重要度**: 低（情報提供のみ）

---

## データ構造

### カタログのパース方式

カタログ（`docs/specs/catalog.md`）はMarkdownテーブル形式。

```markdown
| SPEC-ID | タイトル | ファイル | 状態 | 関連機能 | 最終更新 |
|---------|---------|---------|------|---------|---------|
| SPEC-ARCH-001 | ... | [link](path) | ACTIVE | ... | 2026-02-07 |
```

パース方法:
- 正規表現で`| SPEC-{CATEGORY}-{NUMBER} |`行を抽出
- リンク部分から`\[.*?\]\((.*?)\)`でファイルパスを抽出

### カタログエントリの表現

```python
@dataclass
class SpecEntry:
    """仕様書エントリ"""
    spec_id: str          # SPEC-ARCH-001
    title: str            # 仕様書タイトル
    file_path: str        # docs/designs/xxx.md
    status: str           # ACTIVE | DRAFT | DEPRECATED
    features: str         # 関連機能
    last_updated: str     # 最終更新日（YYYY-MM-DD）
```

---

## 実装計画

### Phase 1: 警告のみ（推奨）

| 機能 | ファイル | 実装内容 |
|------|---------|---------|
| 変更時の警告 | `post_edit.py` | `check_catalog_update_needed()` を追加 |
| 自動参照注入 | `inject_context.py` | `inject_related_specs()` を追加 |
| 整合性チェック | `session_start.py` | `check_catalog_consistency()` を追加 |

### Phase 2: 自動化（将来検討）

- カタログエントリの自動生成（新規ファイル作成時）
- SPEC-IDの自動採番
- カタログの自動更新（最終更新日の自動記録）

Phase 2は、Phase 1の運用実績を踏まえて検討する。

---

## テスト設計

### ユニットテスト

| テストケース | 対象関数 | 期待結果 |
|-------------|---------|---------|
| カタログ対象ファイル判定 | `is_catalog_target()` | `docs/designs/foo.md` → True |
| SPEC-ID抽出 | `extract_spec_ids()` | "SPEC-ARCH-001を参照" → ["SPEC-ARCH-001"] |
| カタログ検索 | `lookup_spec_in_catalog()` | SPEC-ARCH-001 → エントリ情報 |
| キーワード抽出 | `extract_keywords()` | "フック実装" → ["フック", "hook"] |

### インテグレーションテスト

| シナリオ | 入力 | 期待出力 |
|---------|------|---------|
| 仕様書編集時の警告 | `Edit docs/designs/new-design.md` | `[CATALOG-NOTICE]` が出力される |
| SPEC-ID指定時の参照注入 | "SPEC-ARCH-001に基づいて実装" | `[SPEC-REFERENCE]` が出力される |
| カタログ整合性チェック | セッション開始時 | 存在しないファイルが警告される |

---

## 運用

### カタログ更新の推奨フロー

1. **仕様書作成時**:
   - カタログで最新SPEC-IDを確認
   - 新規SPEC-IDを採番
   - 仕様書冒頭にSPEC-IDを記載
   - カタログにエントリを追加

2. **仕様書更新時**:
   - カタログの「最終更新」列を更新

3. **仕様書廃止時**:
   - カタログの「状態」列を`DEPRECATED`に変更

### 運用ガイドライン

- カタログ更新は週次レビュー時にまとめて実施可能
- 警告が出ても作業をブロックしないため、緊急時はスキップ可能
- カタログ整合性チェックは月次で確認を推奨

---

## トレードオフと制約

### トレードオフ

| 項目 | Phase 1（警告のみ） | Phase 2（自動化） |
|------|------------------|-----------------|
| 実装コスト | 低 | 高 |
| メンテナンスコスト | 低 | 中 |
| カタログ精度 | 中（人手依存） | 高（自動更新） |
| 柔軟性 | 高 | 低（ロジック固定） |

### 制約

- カタログのMarkdown形式は変更しない（既存ツールとの互換性）
- 既存フックの実行時間を増やさない（inject_context.pyの軽量性を維持）
- exit code 2でのブロックは行わない（ユーザー体験優先）

---

## 関連ドキュメント

- [SPEC-001: 仕様カタログ](/path/to/chaincrew/docs/specs/catalog.md)
- [SPEC-002: SPEC-ID命名システム](/path/to/chaincrew/docs/specs/spec-id-system.md)
- [SPEC-HOOK-002: Exit Code仕様](/path/to/chaincrew/docs/designs/exit-code-specification.md)
- [SPEC-DATA-001: データ構造定義書](/path/to/chaincrew/docs/ja/data-structure.md)

---

## 変更履歴

| 日付 | バージョン | 変更内容 | 担当者 |
|------|-----------|---------|--------|
| 2026-02-07 | 1.0.0 | 初版作成: カタログメンテナンス仕組み設計 | Automation Engineer |

---

**End of SPEC-003 Document**
