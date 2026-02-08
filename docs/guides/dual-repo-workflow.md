# Dual-Repo Workflow Guide

## 構成

```
chaincrew/                  ← 公開リポ（フレームワーク）
my-chaincrew-workspace/     ← 私用リポ（作業データ）
```

接続: `pip install -e /path/to/chaincrew`（初回のみ）

## 基本ルール

| やること | どこで |
|---------|-------|
| フレームワーク修正 | chaincrew/ |
| ビジネス作業 | my-chaincrew-workspace/ |
| config/mission.json 変更 | my-chaincrew-workspace/ |
| テスト実行 | chaincrew/ (`pytest`) |

## Q&A

**Q: フレームワークを修正したら私用プロジェクトにどう反映する？**
A: 何もしなくていい。`pip install -e` は参照リンクなので、chaincrew/ を編集した瞬間に反映される。

**Q: 私用プロジェクトにいる時にフレームワークのバグに気づいたら？**
A: chaincrew/ を直接編集してcommit/push。私用プロジェクトに戻ればもう直っている。

**Q: 新しいPCで環境構築するには？**
```bash
git clone <chaincrew-repo>
git clone <my-workspace-repo>
cd my-chaincrew-workspace
pip install -e ../chaincrew
```

**Q: pip install -e が切れた気がする**
```bash
pip install -e /path/to/chaincrew
```
再実行するだけ。データは消えない。

## パス解決の仕組み

`chaincrew.paths.get_project_root()` が自動で判定:

1. `CHAINCREW_PROJECT_ROOT` 環境変数（最優先）
2. cwdから上方向に `.chaincrew` ファイルを探索
3. cwdフォールバック

→ 私用プロジェクトで作業中は私用プロジェクトの `data/`, `config/` を使う。
→ フレームワーク側で `pytest` を実行するとフレームワーク側のパスを使う。
