# テストモード ユーザーガイド

テストモード（Test Mode）は、実環境に影響を与えずに、安全にChainCrewの機能をテストするためのフレームワークです。

## 概要

### テストモードの目的

- **本番データの保護**: テスト入力が本番ファイルシステムに影響しない
- **隔離された環境**: `/tmp/chaincrew-test-*/` 配下の独立したサンドボックスでテスト実行
- **自動クリーンアップ**: テスト終了時に自動的にサンドボックスを削除
- **複数テストの並行実行**: テストID により複数のテストが独立して実行可能

### 主な機能

- **複数の検出方法**: 4つの異なるテスト入力方法をサポート
- **詳細なログ記録**: `test-run.json` にテスト中の全操作を記録
- **パスの自動変換**: テストモード時に本番パスを自動的にサンドボックスパスに変換
- **プレフィックス除去**: テストプレフィックスをタスク処理前に自動除去

---

## クイックスタート

最も簡単な方法は、入力の先頭に `[TEST]` プレフィックスを付けることです。

### 方法1: [TEST] プレフィックス（最も簡単）

```
[TEST] テストしたいタスク説明
```

例：
```
[TEST] マーケティング戦略の提案作成
```

システムが自動的に以下を実行します：
1. テストモードを検出
2. サンドボックスディレクトリを作成（例: `/tmp/chaincrew-test-20260204_140530_123456/`）
3. タスク処理をサンドボックス内で実行
4. テスト終了時にサンドボックスを自動削除

---

## テスト検出方法一覧

### 方法1: [TEST] プレフィックス（英字括弧）

**推奨**: 最も簡潔で読みやすい方法

```
[TEST] 対象となるタスク
```

**特徴**:
- ユーザー入力に直接プレフィックスを付与
- 日本語、英語の両方に対応
- 自動的にプレフィックスをタスク説明から除去

**例**:
```
[TEST] 分析レポートの作成
[TEST] Create quarterly marketing plan
```

**出力例**:
```
テストモード検出: ✓
検出方法: prefix_bracket
タスク: 分析レポートの作成
サンドボックス: /tmp/chaincrew-test-20260204_140530_123456
```

---

### 方法2: 【TEST】プレフィックス（全角括弧）

**特徴**: 日本語環境で統一感を持たせたい場合に使用

```
【TEST】 対象となるタスク
```

**例**:
```
【TEST】 新製品の市場分析
```

**出力例**:
```
テストモード検出: ✓
検出方法: prefix_fullwidth
タスク: 新製品の市場分析
```

---

### 方法3: /test-input コマンド

**特徴**: CLIコマンドラインでの入力に適している

```
/test-input タスク説明
```

**例**:
```
/test-input 営業予測の更新
```

**出力例**:
```
テストモード検出: ✓
検出方法: slash_command
タスク: 営業予測の更新
```

---

### 方法4: TEST_MODE 環境変数

**特徴**: スクリプト/バッチ処理でテストモードを固定したい場合

```bash
# テストモード有効化
export TEST_MODE=1
# または
export CHAINCREW_TEST_MODE=1

# 通常の入力でテストモードが有効
your-command "通常のタスク説明"
```

**例**:
```bash
export TEST_MODE=1
chaincrew "顧客満足度調査の分析"
```

**出力例**:
```
テストモード検出: ✓
検出方法: env_var
タスク: 顧客満足度調査の分析
```

---

### 方法5: pytest/unittest 実行コンテキスト

**特徴**: テストフレームワーク実行時に自動検出

```bash
pytest tests/
python -m unittest discover
```

テストフレームワークが自動的に検出され、テストモードが有効化されます。

---

## 動作確認方法

### テストモード有効時の出力確認

テストモードが有効な場合、以下の表示が出力されます：

```
【テストモード】
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
✓ テストモード: 有効
✓ 検出方法: [TEST] プレフィックス
✓ テストID: 20260204_140530_123456
✓ サンドボックス: /tmp/chaincrew-test-20260204_140530_123456
✓ データ隔離: status/, data/ ディレクトリがサンドボックス内に作成
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

### ステータス確認コマンド

```bash
# テストモードの詳細ステータス確認
python -m chaincrew.test_mode status

# 出力例：
# Enabled: True
# Initialized: True
# Test ID: 20260204_140530_123456
# Detection method: prefix_bracket
# Sandbox root: /tmp/chaincrew-test-20260204_140530_123456
# STATUS_PATH: /tmp/chaincrew-test-20260204_140530_123456/status
# DATA_PATH: /tmp/chaincrew-test-20260204_140530_123456/data
# QUEUE_DIR: /tmp/chaincrew-test-20260204_140530_123456/status/queue
```

---

## サンドボックスの詳細

### ディレクトリ構造

テストモード実行時、以下の構造でサンドボックスが作成されます：

```
/tmp/chaincrew-test-{TEST_ID}/
├── status/
│   ├── current.md          # 現在のタスク状態
│   ├── queue/              # タスクキュー
│   │   ├── p0.md
│   │   ├── p1.md
│   │   └── p2.md
│   └── README.md
├── data/                   # テストデータ保存先
│   ├── reports/
│   ├── exports/
│   └── ...
└── test-run.json          # テスト実行ログ
```

### テスト実行ログの確認

`test-run.json` にはテスト中の全操作が記録されます：

```bash
# テスト完了後、ログを確認
cat /tmp/chaincrew-test-{TEST_ID}/test-run.json
```

**ログフォーマット例**:
```json
{
  "test_id": "20260204_140530_123456",
  "detect_method": "prefix_bracket",
  "started_at": "2026-02-04T14:05:30.123456",
  "ended_at": "2026-02-04T14:05:45.654321",
  "operations_count": 8,
  "cleanup_mode": "deleted",
  "operations": [
    {
      "timestamp": "2026-02-04T14:05:30.123456",
      "operation": "initialize",
      "data": {
        "test_id": "20260204_140530_123456",
        "detect_method": "prefix_bracket",
        "sandbox_root": "/tmp/chaincrew-test-20260204_140530_123456",
        "pid": 12345,
        "cwd": "/path/to/user/chaincrew"
      }
    },
    {
      "timestamp": "2026-02-04T14:05:32.234567",
      "operation": "task_queued",
      "data": {
        "task_id": "001",
        "description": "マーケティング戦略の提案作成"
      }
    },
    {
      "timestamp": "2026-02-04T14:05:45.654321",
      "operation": "cleanup",
      "data": {
        "status": "success",
        "attempt": 1
      }
    }
  ]
}
```

### サンドボックスの保持（デバッグ用）

テスト終了後もサンドボックスを保持してデバッグしたい場合：

```bash
# keep_sandbox=True でクリーンアップ時にサンドボックスを保持
python -m chaincrew.test_mode cleanup --keep
```

保持されたサンドボックスは手動で削除する必要があります。

---

## クリーンアップ

### 自動クリーンアップ

通常は、テスト完了時に自動的にサンドボックスが削除されます。

### 手動削除方法

#### 方法1: クリーンアップコマンド

```bash
python -m chaincrew.test_mode cleanup
```

#### 方法2: 直接削除

```bash
# 特定のテストサンドボックスを削除
rm -rf /tmp/chaincrew-test-20260204_140530_123456

# 全テストサンドボックスを削除
rm -rf /tmp/chaincrew-test-*
```

#### 方法3: 定期クリーンアップスクリプト

古いテストサンドボックスを自動削除する場合：

```bash
# 7日以上前のサンドボックスを削除
find /tmp/chaincrew-test-* -type d -mtime +7 -exec rm -rf {} \; 2>/dev/null || true
```

---

## Phase 2: セッション統合機能

### session_start統合

セッション開始時にテストモード状態が自動的に検出・表示されます。

**自動表示される情報**:
```
[TEST MODE] テストモード実行中
  テストID: 20260204_140530_123456
  検出方法: prefix_bracket
  サンドボックス: /tmp/chaincrew-test-20260204_140530_123456
```

複数のテストサンドボックスが存在する場合は警告が表示されます：
```
[WARN] 複数のテストサンドボックスが存在します:
  - chaincrew-test-20260201_100000_123456 (72時間前)
  - chaincrew-test-20260202_150000_654321 (48時間前)
  → 不要なサンドボックスはクリーンアップを検討してください
```

### session_end統合（自動クリーンアップ）

セッション終了時に自動的にテストサンドボックスがクリーンアップされます。

**表示例**:
```
[TEST_MODE_CLEANUP] テストサンドボックスをクリーンアップ
  - Test ID: 20260204_140530_123456
  - 操作数: 8件
  - ファイル書き込み: 3件
  - ファイル読み込み: 5件
  - タスクキュー: 1件
  - テストログ: /tmp/chaincrew-test-20260204_140530_123456/test-run.json
```

**クリーンアップの詳細**:
- test-run.jsonレポートを表示
- サンドボックスディレクトリを自動削除
- エラーが発生した場合は警告を表示

保持が必要な場合は、セッション終了前に以下を実行：
```bash
python -m chaincrew.test_mode cleanup --keep
```

### CI環境での自動検出

CI/CDパイプライン環境が自動的に検出されテストモードが有効になります。

**対応CI環境**:
- GitHub Actions: `GITHUB_ACTIONS=true` 環境変数
- GitLab CI: `GITLAB_CI=true` 環境変数
- CircleCI: `CIRCLECI=true` 環境変数
- Jenkins: `JENKINS_HOME` 環境変数
- Travis CI: `TRAVIS=true` 環境変数

**自動有効化の例**:
```yaml
# GitHub Actions の例
name: E2E Tests
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Run tests
        run: |
          pytest tests/
          # テストモードが自動有効化されます
```

CI環境の検出結果：
```
[TEST MODE] テストモード実行中
  検出方法: ci_environment (GitHub Actions)
  サンドボックス: /tmp/chaincrew-test-20260204_140530_123456
```

### unittest対応（自動検出）

pytestまたはunittestの実行コンテキストが自動的に検出されます。

**対応フレームワーク**:
- pytest: `pytest tests/`
- unittest: `python -m unittest discover`
- nose: nosetests

**自動検出の例**:
```bash
# pytest 実行時
pytest tests/test_*.py
# → テストモード自動有効化

# unittest 実行時
python -m unittest discover -s tests -p "test_*.py"
# → テストモード自動有効化
```

**テスト内での使用**:
```python
import pytest
from chaincrew.test_mode import TestMode

def test_with_test_mode():
    # テストモードは自動的に有効化されている
    assert TestMode.is_enabled()

    # テストモード内でのファイル操作（サンドボックスに隔離）
    test_id = TestMode.get_test_id()
    sandbox = TestMode.get_sandbox_root()

    # テスト処理...
```

**出力例**:
```
[TEST MODE] テストモード実行中
  検出方法: unittest_context
  テストID: 20260204_140530_123456
  サンドボックス: /tmp/chaincrew-test-20260204_140530_123456
```

### /test-inputコマンド（詳細な使用方法）

CLIコマンドラインでスラッシュコマンドを使用してテストを実行します。

**基本構文**:
```
/test-input <タスク説明>
```

**使用例**:
```
# 基本的な使用
/test-input マーケティング戦略の提案作成

# オプション付き
/test-input --flow content-flow 新規コンテンツの生成

# 複数行タスク
/test-input \
  大規模なデータ分析を実施\
  結果をレポート形式でまとめる
```

**スラッシュコマンドの利点**:
- ユーザー入力から自動的にプレフィックスを除去
- カレントディレクトリを保持
- スクリプト内での埋め込みが容易

**スクリプト内での使用例**:
```bash
#!/bin/bash
# test_batch.sh

# 複数のテストを連続実行
for task in "タスク1" "タスク2" "タスク3"; do
  echo "/test-input $task"
done | chaincrew
```

---

## トラブルシューティング

### よくある問題と解決方法

#### Q1: テストモードが検出されない

**症状**: 入力に `[TEST]` を付けても検出されない

**解決方法**:
1. プレフィックスが正しいか確認
   ```
   正しい: [TEST] タスク説明
   間違い: [test] タスク説明（小文字）
   間違い: [TEST]タスク説明（プレフィックス直後にスペース必須）
   ```

2. 環境変数を設定してテスト
   ```bash
   export TEST_MODE=1
   # または
   export CHAINCREW_TEST_MODE=1
   ```

3. スラッシュコマンドを試す
   ```
   /test-input タスク説明
   ```

#### Q2: サンドボックスが削除されない

**症状**: テスト終了後もディレクトリが残っている

**解決方法**:
1. 手動で削除
   ```bash
   rm -rf /tmp/chaincrew-test-{TEST_ID}
   ```

2. ファイルロックを確認（使用中の場合）
   ```bash
   lsof | grep "chaincrew-test"
   ```

3. デバッグモードでログを確認
   ```bash
   cat logs/hooks/test_mode/debug_$(date +%Y%m%d).log
   ```

#### Q3: 本番データが変更されていないか不安

**確認方法**:
1. テスト前後で本番ディレクトリを確認
   ```bash
   # テスト前
   ls -la status/
   md5sum status/current.md

   # テスト後
   ls -la status/
   md5sum status/current.md  # 同じハッシュ値なら変更なし
   ```

2. `test-run.json` でアクセスされたパスを確認
   ```bash
   cat /tmp/chaincrew-test-{TEST_ID}/test-run.json | grep "path"
   ```

#### Q4: テスト中にエラーが発生した

**デバッグ方法**:
1. デバッグモードでテストを実行
   ```bash
   export DEBUG=1
   [TEST] テストタスク
   ```

2. ログファイルを確認
   ```bash
   tail -f logs/hooks/test_mode/debug_$(date +%Y%m%d).log
   ```

3. サンドボックスを保持してテスト
   ```bash
   python -m chaincrew.test_mode cleanup --keep
   ```

4. サンドボックス内のファイルを確認
   ```bash
   ls -la /tmp/chaincrew-test-{TEST_ID}/
   cat /tmp/chaincrew-test-{TEST_ID}/test-run.json
   ```

#### Q5: 複数のテストを並行実行したい

**方法**:
テストモードはテストIDにより自動的に隔離されるため、複数のテストを同時実行できます。

```bash
# ターミナル1
[TEST] テスト1

# ターミナル2（別プロセス）
[TEST] テスト2

# 両者は /tmp/chaincrew-test-{異なるID}/ で独立実行される
```

---

## 実践的な使用シナリオ

### シナリオ1: 新機能の安全な検証

```bash
# 本番環境に影響なく新機能をテスト
[TEST] 新しいレポート生成ロジックのテスト

# 結果を確認
cat /tmp/chaincrew-test-{TEST_ID}/status/current.md
cat /tmp/chaincrew-test-{TEST_ID}/test-run.json
```

### シナリオ2: バッチスクリプトのテスト

```bash
#!/bin/bash
# test_batch.sh

export TEST_MODE=1

# テスト実行
chaincrew "大量のマーケティングタスク処理"

# 結果確認
echo "テスト結果:"
find /tmp/chaincrew-test-* -name "test-run.json" | xargs cat
```

### シナリオ3: 定期的な回帰テスト

```bash
# crontab -e で設定
0 2 * * * export TEST_MODE=1; /usr/local/bin/chaincrew "定期テスト" && \
  find /tmp/chaincrew-test-* -type d -mtime +7 -exec rm -rf {} \; 2>/dev/null || true
```

---

## 技術仕様

### パス変換ルール

テストモード有効時、以下のパスが自動的に変換されます：

| 本番パス | テストパス |
|---------|-----------|
| `/project/status/current.md` | `/tmp/chaincrew-test-{ID}/status/current.md` |
| `/project/status/queue/p0.md` | `/tmp/chaincrew-test-{ID}/status/queue/p0.md` |
| `/project/data/reports/...` | `/tmp/chaincrew-test-{ID}/data/reports/...` |

### テストID生成

```python
# デフォルト（自動生成）
test_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
# 例: 20260204_140530_123456

# カスタム指定
TestMode.initialize("my_custom_test_001")
# サンドボックス: /tmp/chaincrew-test-my_custom_test_001
```

### 検出優先度

複数の検出方法が有効な場合の優先度（上から順）:

1. `[TEST]` プレフィックス
2. `【TEST】` プレフィックス
3. `/test-input` コマンド
4. `TEST_MODE=1` または `CHAINCREW_TEST_MODE=1` 環境変数
5. pytest/unittest コンテキスト

---

## 参考資料

- 実装詳細: `src/chaincrew/test_mode.py`
- テスト設計: `docs/designs/e2e-test-design.md`
- 設定ファイル: `config/test_mode.json`

---

## サポート

テストモードに関するご質問やバグ報告は、以下までお願いします：

- Issue: GitHub Repository の Issues
- Documentation: `docs/guides/test-mode-guide.md`
