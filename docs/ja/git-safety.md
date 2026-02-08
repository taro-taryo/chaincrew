# Git 安全運用ガイド

## 概要

このプロジェクトでは、許可されていないリモートリポジトリへの誤プッシュを防止するため、pre-pushフックによるURL検証機構を導入している。

## 仕組み

```
git push 実行
    ↓
pre-push フック起動
    ↓
.git-allowed-remotes 読み込み
    ↓
プッシュ先URLが許可リストに含まれるか検証
    ↓
[一致] → プッシュ実行
[不一致] → プッシュ中止 + エラーメッセージ
```

## ファイル構成

| ファイル | 用途 |
|---------|------|
| `.git-allowed-remotes` | 許可するリモートURLリスト |
| `scripts/git/pre-push` | pre-pushフック本体 |
| `scripts/git/setup-git-hooks.sh` | フックインストーラー |

## 初期セットアップ手順

### 1. Git初期化

```bash
cd ${PROJECT_ROOT}
git init
```

### 2. フックインストール

```bash
./scripts/git/setup-git-hooks.sh
```

### 3. リモート設定

```bash
# GitHubリポジトリを作成後
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
```

### 4. 許可リスト確認

`.git-allowed-remotes` に設定したリモートURLが含まれていることを確認。

### 5. 初回コミット & プッシュ

```bash
git add .
git commit -m "Initial commit"
git push -u origin main
```

## 許可リストの管理

### 許可URLの追加

```bash
echo 'https://github.com/YOUR_USERNAME/new-repo.git' >> .git-allowed-remotes
```

### 許可URLの確認

```bash
cat .git-allowed-remotes
```

### 注意事項

- URLは完全一致で検証される（末尾の`.git`も含む）
- HTTPS形式とSSH形式は別URLとして扱われる
- 両方使う場合は両方記載すること

## エラー対処

### エラー: 「プッシュ先が許可リストにありません」

**原因:** プッシュ先URLが`.git-allowed-remotes`に含まれていない

**対処:**
1. プッシュ先URLが正しいか確認
2. 正しい場合は許可リストに追加:
   ```bash
   echo '<URL>' >> .git-allowed-remotes
   ```
3. 誤っている場合はリモートを修正:
   ```bash
   git remote set-url origin <正しいURL>
   ```

### エラー: 「許可リストファイルが見つかりません」

**原因:** `.git-allowed-remotes`が存在しない

**対処:**
```bash
# プロジェクトルートに作成
cat > .git-allowed-remotes << 'EOF'
# 許可するリモートURLを記載
https://github.com/YOUR_USERNAME/YOUR_REPO.git
EOF
```

## セキュリティ考慮事項

1. **許可リストの改ざん防止**
   - `.git-allowed-remotes`の変更はPRレビュー対象とする
   - 不審なURL追加がないか定期確認

2. **フック無効化の検知**
   - `git push --no-verify`は緊急時のみ使用
   - 使用時はチーム共有必須

3. **リモート変更の監視**
   - `git remote -v`の定期確認
   - 不審なリモート追加がないか確認

## トラブルシューティング

### フックが動作しない

```bash
# 実行権限確認
ls -la .git/hooks/pre-push

# 権限がない場合
chmod +x .git/hooks/pre-push
```

### フックを一時的にスキップ（緊急時のみ）

```bash
git push --no-verify
```

**注意:** この操作は検証をスキップするため、緊急時以外は使用禁止。

## 参照

- pre-pushフック: `/scripts/git/pre-push`
- 許可リスト: `/.git-allowed-remotes`
- セットアップスクリプト: `/scripts/git/setup-git-hooks.sh`
