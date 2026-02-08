# Claude Code フック機能ガイド

**作成日:** 2026-01-17
**目的:** コンテキスト永続化・自動化のためのフック活用

---

## 1. 利用可能なフック（10種類）

| フック | タイミング | 用途 |
|--------|-----------|------|
| **SessionStart** | セッション開始/再開時 | 環境変数・コンテキスト初期化 |
| **UserPromptSubmit** | ユーザー入力時 | プロンプト検証・コンテキスト追加 |
| **PreToolUse** | ツール実行前 | 実行前検証・ブロック |
| **PostToolUse** | ツール実行後 | 自動フォーマット・状態更新 |
| **Stop** | Claude停止時 | 停止判定を動的制御（LLMベース可） |
| **SubagentStop** | サブエージェント停止時 | サブエージェント継続判定 |
| **PreCompact** | コンテキスト圧縮前 | 圧縮前の処理 |
| **SessionEnd** | セッション終了時 | クリーンアップ・ロギング |
| **Notification** | 通知送信時 | カスタム通知 |
| **PermissionRequest** | 権限要求時 | 自動承認/拒否 |

---

## 2. コンテキスト永続化への活用

### 2.1 SessionStart（セッション開始時）

**目的:** セッション開始時に必要な情報をロード

```json
{
  "hooks": {
    "SessionStart": [{
      "hooks": [{
        "type": "command",
        "command": "python3 scripts/hooks/session_start.py"
      }]
    }]
  }
}
```

**CLAUDE_ENV_FILE:** 環境変数をBashコマンド間で永続化
```bash
if [ -n "$CLAUDE_ENV_FILE" ]; then
  echo 'export PROJECT_ROOT=/path/to/project' >> "$CLAUDE_ENV_FILE"
fi
```

### 2.2 UserPromptSubmit（毎回注入）

**目的:** ユーザー入力時に自動でコンテキストを追加

```json
{
  "hooks": {
    "UserPromptSubmit": [{
      "hooks": [{
        "type": "command",
        "command": "python3 scripts/hooks/inject_context.py"
      }]
    }]
  }
}
```

**効果:** stdoutに出力した内容がClaudeのコンテキストに自動追加される

### 2.3 PostToolUse（ツール実行後）

**目的:** ファイル変更後に自動コミット・状態更新

```json
{
  "hooks": {
    "PostToolUse": [{
      "matcher": "Edit|Write",
      "hooks": [{
        "type": "command",
        "command": "python3 scripts/hooks/post_edit.py"
      }]
    }]
  }
}
```

### 2.4 Stop（LLMベース停止判定）

**目的:** タスク未完了なら停止をブロック

```json
{
  "hooks": {
    "Stop": [{
      "hooks": [{
        "type": "prompt",
        "prompt": "Check if tasks in current.md are complete. Respond {\"ok\": false} to continue."
      }]
    }]
  }
}
```

---

## 3. 設定スコープ（優先度順）

| スコープ | 場所 | 共有範囲 |
|---------|------|---------|
| Managed | `/Library/Application Support/ClaudeCode/managed-settings.json` | 組織全体 |
| Project | `.claude/settings.json` | チーム（git追跡） |
| Local | `.claude/settings.local.json` | 個人（.gitignore） |
| User | `~/.claude/settings.json` | 全プロジェクト |

---

## 4. フック入力データ

フックはstdinでJSON形式のデータを受け取る：

```json
{
  "session_id": "abc123",
  "tool_name": "Edit",
  "tool_input": {
    "file_path": "/path/to/file.py",
    "old_string": "...",
    "new_string": "..."
  }
}
```

---

## 5. フック出力形式

### ブロック（exit code 2）
```bash
exit 2  # ツール実行をブロック
```

### コンテキスト追加（stdout）
```bash
echo "追加コンテキスト情報"  # Claudeに伝達される
```

### JSON応答（Stop/SubagentStop用）
```json
{"ok": false, "reason": "タスク未完了のため継続"}
```

---

## 6. 本プロジェクトでの実装（完了）

### 6.1 フックスクリプト配置
```
scripts/hooks/
├── session_start.py    # セッション開始時（ミッション・警告・状態確認）
├── inject_context.py   # コンテキスト注入（Intent判定・状態表示）
└── post_edit.py        # 編集後処理（自動ステージング・コミット）
```

### 6.2 設定ファイル
```
.claude/settings.local.json  # フック設定
```

### 6.3 実装済みフック

| フック | スクリプト | 機能 |
|--------|----------|------|
| SessionStart | session_start.py | ミッション確認、重要警告、インシデント、未完了タスク、リモート状態 |
| UserPromptSubmit | inject_context.py | Intent判定、現在状態、キュー先頭を毎回注入 |
| PostToolUse(Edit\|Write) | post_edit.py | 自動ステージング、5分間隔で自動コミット |

### 6.4 ミッション動的注入の仕組み

**設定ファイル:** `config/mission.json`

```json
{
  "mission": "[YOUR_MISSION_HERE]",
  "reminder": "[YOUR_REMINDER_HERE]",
  "core_rule_3": {
    "title": "[YOUR_GOAL_HERE]",
    "description": "[Rule according to your goal]"
  },
  "kpis": {
    "primary_metric": "[YOUR_PRIMARY_KPI]",
    "target_value": 0
  }
}
```

**注入タイミング:** SessionStart（セッション開始時）

**注入される内容:**
```
[MISSION] Your configured mission
[CORE_RULE_3] Your goal - Your description
[REMINDER] Your reminder
[KPI] your_metric: target_value
```

**注意:**
- プレースホルダー値（`[YOUR_...`で始まる値）は注入されない
- CLAUDE.mdはテンプレートとして汎用的に保持し、具体的なミッションはconfig/mission.jsonで設定

### 6.5 置き換えられた手動スクリプト

| 旧（手動） | 新（フック自動） |
|----------|---------------|
| session_guard.py | SessionStart |
| check_state_staleness.py | SessionStart |
| context_injector.py | UserPromptSubmit |
| 手動 git add/commit | PostToolUse |

### 6.6 テスト
```bash
python3 tests/test_hooks.py
```

---

## 7. デバッグ

```bash
claude --debug  # フック実行ログを表示
```

---

## 8. 参考

- [Claude Code フック公式ガイド](https://docs.anthropic.com/claude-code/hooks)
