# /test-hook - Interactive E2E Test Mode

Interactive E2Eテストを実行するためのスキルです。

## Usage

```
/test-hook                    # ヘルプを表示
/test-hook --generate         # 全テスト入力ファイルを生成
/test-hook --list             # テストケース一覧を表示
/test-hook --verify <test_id> # テスト結果を自動検証
/test-hook --report           # テストレポートを生成
/test-hook --summary          # サマリーを表示
/test-hook <test_id>          # 特定のテストを準備
```

## Workflow

### 1. テスト入力ファイルを生成

```bash
python3 tests/e2e/interactive/test_input_generator.py --all
```

### 2. テストケース一覧を確認

```bash
python3 tests/e2e/interactive/test_input_generator.py --list
```

### 3. 特定のテストを実行

```bash
# 手順書を確認
cat tests/e2e/interactive/inputs/TC-GRAN-001_instructions.md

# 入力をコピー
cat tests/e2e/interactive/inputs/TC-GRAN-001.txt | pbcopy

# Claude Codeでペーストして実行
# （新しいセッションを開始して入力をペースト）
```

### 4. 結果を検証

```bash
python3 tests/e2e/interactive/result_validator.py --verify TC-GRAN-001
```

### 5. レポートを生成

```bash
python3 tests/e2e/interactive/result_validator.py --report
```

## テストスイート

| Suite | Tests | Description |
|-------|-------|-------------|
| granularity_block | 5 | 粒度ベースのブロック |
| pending_assign | 4 | /assign強制機構 |
| system_messages | 5 | システムメッセージ除外 |

## ファイル構成

```
tests/e2e/interactive/
├── cases/                    # テストケース定義（YAML）
│   ├── test_granularity_block.yaml
│   ├── test_pending_assign.yaml
│   └── test_system_messages.yaml
├── inputs/                   # 生成された入力ファイル
│   ├── TC-GRAN-001.txt
│   ├── TC-GRAN-001_instructions.md
│   └── ...
├── results/                  # テスト結果
│   └── TC-GRAN-001_20260205_123456.json
├── test_input_generator.py   # 入力ファイル生成
└── result_validator.py       # 結果検証
```

## Quick Start

```bash
# 1. 全入力ファイルを生成
python3 tests/e2e/interactive/test_input_generator.py --all

# 2. テスト一覧を確認
python3 tests/e2e/interactive/test_input_generator.py --list

# 3. テストを実行（手順書に従う）
cat tests/e2e/interactive/inputs/TC-GRAN-001_instructions.md

# 4. 結果を検証
python3 tests/e2e/interactive/result_validator.py --verify TC-GRAN-001

# 5. サマリーを確認
python3 tests/e2e/interactive/result_validator.py --summary
```
