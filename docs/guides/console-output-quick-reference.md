# コンソール出力フォーマット クイックリファレンス

**マスター仕様書**: `docs/designs/console-output-format-spec.md`

---

## タグ一覧 (スキャン用)

### タスク実行 [TASK-*]
```
[TASK-STARTED]    開始
[TASK-IN-PROGRESS] 進行中
[TASK-SUCCESS]    完了 ✓
[TASK-BLOCKED]    ブロック ⚠️
[TASK-FAILED]     失敗 ❌
[TASK-CANCELLED]  キャンセル
```

### コンテキスト注入 [CONTEXT-*]
```
[CONTEXT-INJECTION]        注入成功 ✓
[CONTEXT-INJECTION:FAILED] 注入失敗 ❌
[CONTEXT-INJECTION:WARN]   部分成功 ⚠️
```

### フック処理 [HOOK-*]
```
[HOOK-FIRED]      フック実行開始
[HOOK-SUCCESS]    検証成功 ✓
[HOOK-FAILED]     検証失敗 ❌
[HOOK-WARN]       警告 ⚠️
```

### Git自動コミット [AUTO-COMMIT]
```
[AUTO-COMMIT]              コミット成功 ✓
[AUTO-COMMIT:PREPARE]      準備中
[AUTO-COMMIT:FAILED]       コミット失敗 ❌
[AUTO-COMMIT:WARN]         警告 ⚠️
[AUTO-COMMIT:PUSH]         プッシュ成功
[AUTO-COMMIT:PUSH-FAILED]  プッシュ失敗 ❌
```

---

## 出力形式テンプレート

### 成功パターン (1行)
```
[TAG-SUCCESS] key1=value1, key2=value2, duration=123ms
```

### 失敗パターン (最大3行)
```
[TAG-FAILED] key1=value1, error=ErrorType, duration=123ms
  原因: エラーの詳細説明
  → recovery: 解決方法
```

### 警告パターン (最大2行)
```
[TAG-WARN] key1=value1, warning=issue-type
  警告: 詳細説明
```

---

## よく使うフィールド

| フィールド | 例 | 説明 |
|----------|----|----|
| `task_id` | `ABC-123` | タスク識別子 |
| `granularity` | `3` | タスク粒度 (1-5) |
| `duration` | `12m30s` | 実行時間 |
| `files_changed` | `5` | 変更ファイル数 |
| `reason` | `pending-assignment` | ブロック/失敗理由 |
| `error` | `ValidationError` | エラータイプ |
| `hash` | `a1b2c3d` | Gitコミットハッシュ (7文字) |
| `at` | `14:32:15` | タイムスタンプ |
| `keywords` | `12` | 抽出キーワード数 |
| `context_size` | `4.2KB` | コンテキストサイズ |
| `checks_passed` | `8/8` | チェック結果 |
| `progress` | `45%` | 進捗率 |

---

## ユーザーアクション早見表

| タグを見たら | すること | 参照先 |
|-----------|--------|------|
| `[TASK-BLOCKED]` | `/assign` コマンド実行 | `docs/commands.md` |
| `[TASK-FAILED]` | エラーメッセージを詳しく読む | `docs/recovery-guide.md` |
| `[HOOK-FAILED]` | `docs/designs/console-output-format-spec.md` でアクションを確認 | ルール設定 |
| `[AUTO-COMMIT:FAILED]` | `git status` で確認 | `docs/git-troubleshooting.md` |
| `[CONTEXT-INJECTION:FAILED]` | コンテキスト設定を確認 | `config/mission.json` |

---

## 実装チェックリスト

タグを追加する際の確認項目:

- [ ] タグは `[SYSTEM-STATUS]` 形式か
- [ ] 成功時は1行以下か
- [ ] 失敗時は3行以下か
- [ ] ファイルパスは絶対パスか
- [ ] エラー時に解決方法を含めているか
- [ ] フィールドは `key=value` スタイルか
- [ ] 時刻は `HH:MM:SS` 形式か

---

## コピペ用テンプレート

### タスク開始
```python
print(f"[TASK-STARTED] task_id={task_id}, granularity={granularity}, assigned_to={team_name}")
```

### タスク成功
```python
print(f"[TASK-SUCCESS] task_id={task_id}, duration={duration}, files_changed={file_count}")
```

### タスク失敗
```python
print(f"[TASK-FAILED] task_id={task_id}, error={error_type}, duration={duration}")
print(f"  原因: {error_description}")
print(f"  → recovery: {recovery_action}")
```

### フック成功
```python
print(f"[HOOK-SUCCESS] hook={hook_name}, checks_passed={passed}/{total}, duration={duration_ms}ms")
```

### フック失敗
```python
print(f"[HOOK-FAILED] hook={hook_name}, check_failed={check_name}, duration={duration_ms}ms")
print(f"  エラー: {error_message}")
print(f"  → action: {recovery_action}")
```

### コミット成功
```python
print(f"[AUTO-COMMIT] hash={hash}, files={file_count}, at={timestamp}")
```

---

## よくある間違い

### ❌ 間違い
```
[TaskSuccess] task_id=ABC-123  # タグ形式が違う
[TASK-SUCCESS] took 5 minutes  # フィールド形式じゃない
[TASK-FAILED] issue happened   # 原因・アクションなし
[TASK-FAILED] error
  reason: explanation
  fix: action              # 3行超過
  more: details
```

### ✓ 正しい
```
[TASK-SUCCESS] task_id=ABC-123, duration=5m
[TASK-FAILED] task_id=ABC-123, error=TimeoutError, duration=5m
  原因: 処理が制限時間を超過しました
  → retry: タイムアウト値を増やして再実行
```

---

## 関連ドキュメント

- **マスター仕様**: `docs/designs/console-output-format-spec.md`
- **コマンドリファレンス**: `docs/commands.md`
- **復旧ガイド**: `docs/recovery-guide.md`
- **Git トラブルシューティング**: `docs/git-troubleshooting.md`
- **ルール設定**: `config/rules/agent-rules.json`
- **Mission設定**: `config/mission.json`

---

**このドキュメントは `console-output-format-spec.md` の要約です。詳細はマスター仕様書をご参照ください。**
