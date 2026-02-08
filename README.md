# ChainCrew

Claude Code の [Hooks](https://docs.anthropic.com/en/docs/claude-code/hooks) を活用したマルチエージェントオーケストレーション。

> **[解説記事 (Zenn)](https://zenn.dev/zaico/articles/d6b882c78fe4b3)** - 設計思想・実装詳細・運用実績についてはこちら

## Quick Setup

**前提条件**: Python 3.10+ / [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code)

```bash
# 1. Fork してからクローン
git clone https://github.com/YOUR_USERNAME/chaincrew.git
cd chaincrew
./setup.sh

# 2. セッション開始
claude

# 3. モニタリング（別ターミナル）
./monitor.sh
```

## Hooks

4 つの Hook で、セッション間の状態管理と自律的なタスク制御を実現しています。

| Hook | 実装 | 役割 |
|------|------|------|
| **SessionStart** | [`session_start.py`](src/chaincrew/hooks/session_start.py) | ミッション・中断タスク・違反履歴の復元 |
| **UserPromptSubmit** | [`inject_context.py`](src/chaincrew/hooks/inject_context.py) | 入力分析・タスク分解・コンテキスト注入 |
| **PostToolUse** | [`post_edit.py`](src/chaincrew/hooks/post_edit.py) / [`post_task.py`](src/chaincrew/hooks/post_task.py) | 自動コミット・サブエージェント品質検証 |
| **Stop** | [`session_end.py`](src/chaincrew/hooks/session_end.py) | セッション状態の永続化 |

## カスタマイズ

`config/mission.json` を編集するだけで、自分のプロジェクトに適用できます。

```json
{
  "mission": "あなたのミッション",
  "kpis": { "primary_metric": "主要KPI", "target_value": 100 }
}
```

既存プロジェクトに組み込む場合:

```bash
pip install git+https://github.com/taro-taryo/chaincrew.git
```

## ドキュメント

- [アーキテクチャ](docs/en/architecture.md)
- [Hooks 仕様](docs/designs/exit-code-specification.md)
- [組織構造](docs/ja/organization.md)

## License

MIT
