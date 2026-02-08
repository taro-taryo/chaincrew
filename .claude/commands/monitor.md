---
description: セッション監視コマンドを表示
allowed-tools: Read
argument-hint: [--list | --priority LEVEL]
---

別ターミナルで実行する監視コマンドを表示する。自分で実行はしない。

## 手順

1. プロジェクトルートはこのファイルの2階層上のディレクトリ

2. ユーザー引数: `$ARGUMENTS`

3. 以下を表示:

```
別ターミナルで実行:

    cd {プロジェクトルート} && ./monitor.sh $ARGUMENTS

Ctrl+C で停止。
```
