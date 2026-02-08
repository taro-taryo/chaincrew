# Contributing to chaincrew

このプロジェクトへの貢献に興味を持っていただきありがとうございます。

## 開発環境のセットアップ

```bash
# リポジトリをクローン
git clone https://github.com/YOUR_USERNAME/chaincrew.git
cd chaincrew

# セットアップスクリプトを実行
./setup.sh

# 開発用依存関係をインストール
pip install -e ".[dev]"
```

## コードスタイル

- Python: PEP 8 準拠
- Docstring: 日本語で記述
- 型ヒント: 可能な限り使用

## プルリクエストの手順

1. このリポジトリをフォーク
2. フィーチャーブランチを作成 (`git checkout -b feature/amazing-feature`)
3. 変更をコミット (`git commit -m 'Add amazing feature'`)
4. ブランチをプッシュ (`git push origin feature/amazing-feature`)
5. プルリクエストを作成

## テストの実行

```bash
# 全テストを実行
pytest tests/

# 特定のテストを実行
pytest tests/test_specific.py -v
```

## エージェント定義の追加

新しいエージェントを追加する場合:

1. `/agents/` に Markdown ファイルを作成
2. `/docs/agent-template.md` のフォーマットに従う
3. `/docs/organization.md` に追加

## Issue の報告

バグ報告や機能要望は GitHub Issues をご利用ください。

- バグ報告: 再現手順、期待される動作、実際の動作を記載
- 機能要望: ユースケースと期待される効果を記載

## ライセンス

このプロジェクトへの貢献は MIT License の下でライセンスされます。
