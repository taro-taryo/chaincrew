# Hooks 実装ガイド

Claude Code の Hooks と標準入出力（stdin/stdout）を使って、セッション間の状態管理と自律的なタスク制御を実現する方法を解説します。

---

## Hooks の基本メカニズム

Hooks は Claude Code が提供するイベント駆動の拡張機構です。特定のタイミングで任意のコマンド（スクリプト）を実行し、その**標準出力（stdout）が Claude のコンテキストに自動注入**されます。

利点:

1. **言語非依存**: Python、Bash、Node.js 等、任意の言語が使用可能
2. **状態保持**: ファイルシステムを介してセッション間で状態を継続できる
3. **動的注入**: 実行時の状況に応じたコンテキストを構築できる

---

## 4つのフックポイント

| フックポイント | 発火タイミング | 実装 | 主な用途 |
|---------------|---------------|------|---------|
| `SessionStart` | セッション開始時 | [`session_start.py`](../../src/chaincrew/hooks/session_start.py) | ミッション・中断タスク・警告の注入 |
| `UserPromptSubmit` | ユーザー入力ごと | [`inject_context.py`](../../src/chaincrew/hooks/inject_context.py) | インテント検出・関連ドキュメント参照 |
| `PostToolUse` | ツール実行後 | [`post_edit.py`](../../src/chaincrew/hooks/post_edit.py) | ファイル自動ステージング・コミット |
| `Stop` | セッション終了時 | [`session_end.py`](../../src/chaincrew/hooks/session_end.py) | 状態の永続化・ログ記録 |

---

## 設定方法

Hooks 設定は `.claude/settings.local.json` に記述します（[設定例](../../.claude/settings.local.json.example)）。

```json
{
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 scripts/hooks/session_start.py",
            "timeout": 30
          }
        ]
      }
    ],
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 scripts/hooks/inject_context.py",
            "timeout": 10
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "python3 scripts/hooks/post_edit.py",
            "timeout": 10
          }
        ]
      },
      {
        "matcher": "Task",
        "hooks": [
          {
            "type": "command",
            "command": "python3 scripts/hooks/post_task.py",
            "timeout": 15
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 scripts/hooks/session_end.py",
            "timeout": 30
          }
        ]
      }
    ]
  }
}
```

### 設定パラメータ

| パラメータ | 説明 | 備考 |
|-----------|------|------|
| `type` | 常に `"command"` | 任意のシェルコマンドを実行 |
| `command` | 実行するコマンド | 相対パスまたは絶対パス |
| `timeout` | タイムアウト秒数 | SessionStart: 30秒、UserPrompt: 10秒 |
| `matcher` | PostToolUse のフィルタ | 正規表現でツール名を指定 |

`matcher` の活用例:
- `Edit|Write`: ファイル編集系ツールにのみ反応
- `Task`: タスク管理ツールにのみ反応
- 指定なし: 全ツールに反応

---

## コンテキスト注入の仕組み

Hook の出力は特別な形式ではなく、通常のテキストとして会話履歴に挿入されます。

```mermaid
sequenceDiagram
    participant User as ユーザー
    participant Hook as Hooks
    participant Claude as Claude (LLM)
    participant Tool as Tool (Bash/Edit等)

    Note over User,Tool: セッション開始
    Hook->>Claude: SessionStart: MISSION, PENDING等
    Note right of Claude: システムメッセージとして認識

    User->>Hook: OpenH264の実装を進めて
    Hook->>Claude: UserPromptSubmit: TASK_ANALYSIS等
    Note right of Claude: ユーザー入力の末尾に追加

    Claude->>Tool: Edit tool 実行
    Tool-->>Hook: 実行完了
    Hook->>Claude: PostToolUse: FILE-CHANGE通知
    Note right of Claude: 次ターンの入力として認識
```

### 技術的制約

| 制約 | 詳細 |
|-----|------|
| **stdout のみ注入** | stderr は注入されない（エラーログ用として分離） |
| **戻り値は使用されない** | exit code は無視される（0以外でも継続） |
| **タイムアウト必須** | タイムアウト超過時はスキップ（ブロックしない） |

### PreToolUse と PostToolUse の違い

| フックポイント | 推奨用途 | 注意点 |
|--------------|---------|--------|
| PreToolUse | 危険な操作のブロック（`rm -rf`, `DROP TABLE` 等） | 「止める」以外は期待しない |
| PostToolUse | 状態変化の通知、次アクションのヒント | 強い指示語を使う。ただし従わない可能性を許容 |

PostToolUse の出力は「次のターンの入力」として機能します。注入したコンテキストが Claude の次のアクション決定に影響を与えますが、LLM の応答には「確率的揺らぎ」があるため、1回の注入で完璧な制御を期待するのではなく、SessionStart → UserPromptSubmit → PostToolUse と**繰り返し同じメッセージを注入**することで行動を安定させるアプローチを採用しています。

---

## フェールセーフ設計

全ての Hook スクリプトは以下の原則に従っています。

- `try-except` で全体をラップし例外を握りつぶす
- `sys.exit(0)` で常に正常終了
- エラーは stderr に出力（注入されないがログには残る）

この「失敗しても止まらない」設計により、Hook の不具合がセッション全体に影響することを防いでいます。

---

## SessionStart Hook

セッション開始時に状態を自動復元します。ミッション、中断タスク、過去の違反履歴などを読み込み、stdout に出力して Claude のコンテキストに注入します。

実装: [`session_start.py`](../../src/chaincrew/hooks/session_start.py)

### 処理フロー

1. `check_mission()` - ミッション読み込み
2. `check_violation_history()` - 違反履歴確認
3. `check_pending_tasks()` - 中断タスク検出
4. `check_task_stack_status()` - 実行待ちタスク確認
5. `check_status_file_sizes()` - ファイルサイズ監視
6. stdout 出力 → Claude のコンテキストに注入

### 各関数の役割

#### check_mission()

`config/mission.json`（あなたのミッションに合わせて作成）からミッションを読み込み、`[MISSION]`、`[CORE_RULE_3]`、`[REMINDER]` タグ付きで stdout に出力します。プレースホルダー値（`[YOUR_MISSION_HERE]` 等）は注入しない設計です。

#### check_violation_history()

過去の違反履歴を読み込み、`[VIOLATION:CRITICAL]` 等のタグで出力します。全ての違反を毎回表示すると情報過多になるため、フィルタリングしています。

#### check_pending_tasks()

`status/current.md`（実行時に自動生成）から中断されたタスクを検出し、`[PENDING_ISSUES]` タグで優先再開を促します。

#### check_task_stack_status()

`task_stack.json` から pending ステータスのタスクを読み込み、`[EXECUTION_QUEUE]` タグでキュー状況を報告します。

#### その他

| 関数 | 説明 |
|-----|------|
| `check_status_file_sizes()` | status/ 配下のファイルサイズ監視。肥大化時に警告 |
| `auto_process_pending()` | 分解待ちキューの自動処理 |
| `trigger_chaincrew_background()` | ChainCrew のバックグラウンド起動 |

### 出力例

```
==================================================
SESSION START CHECK (Hook-driven)
==================================================
[MISSION] システム自己修復 - AIエージェント組織システム自体の健全性を維持・改善
[CORE_RULE_3] 自己修復の実行 - 検出された問題を自律的に修正
[REMINDER] 問題を検出したら即座に修正せよ。完璧より動作を優先。
[KPI] 検出問題の修正率: 100

[REMINDER] 違反履歴を読まずに作業するな

[VIOLATION:CRITICAL] 2026-01-15: サブエージェントへの指示が曖昧（2回繰り返し）
  → 具体的なファイルパスと期待出力を明記すること

[PENDING_ISSUES] 中断されたタスクを再開する:
  - ISSUE-003: OpenH264 YUV444デコードテスト停止
  → これらを優先して継続実行すること

[EXECUTION_QUEUE] 実行待ちタスク: 3件
  - [auto] Makefileのアーキテクチャ指定修正...
  - [auto] CI/CDパイプライン設定...
==================================================
```

---

## UserPromptSubmit Hook

ユーザーが入力を送信するたびに実行されます。入力内容に応じて関連ドキュメントを検索し、インテントを検出し、タスク粒度を分析してコンテキストに追加します。

実装: [`inject_context.py`](../../src/chaincrew/hooks/inject_context.py)

### 処理フロー

1. stdin から prompt を取得
2. `check_strategy_keywords()` - キーワードマッチング
3. `search_relevant_qa()` - 関連 Q&A 検索
4. `search_relevant_docs()` - 関連ドキュメント検索
5. `analyze_task_intent()` - タスク意図分析
6. `calculate_granularity_score()` - 粒度スコア算出
7. `queue_for_decomposition()` - 分解キュー追加判定
8. `detect_intent()` - 全体インテント判定
9. stdout 出力 → ユーザーメッセージ末尾に追加

### 主要関数の役割

#### search_relevant_docs()

ユーザー入力に含まれるキーワードから、参照すべきドキュメントを自動的に特定して注入します。キーワードとドキュメントの対応を JSON ファイルで管理することで、設定変更だけでマッピングを更新できます。

```python
def search_relevant_docs(user_input: str) -> List[Dict[str, Any]]:
    """
    ユーザー入力に関連するドキュメントを検索

    キーワードマッピングに基づき、入力に含まれるキーワードから
    参照すべきドキュメントを特定する。
    """
    mapping_data = json.loads(KEYWORD_DOC_MAPPING_FILE.read_text())
    input_lower = user_input.lower()
    results = []

    for mapping in mapping_data.get("mappings", []):
        matched_keywords = [kw for kw in mapping.get("keywords", [])
                          if kw.lower() in input_lower]
        if matched_keywords:
            results.append({
                "document": mapping.get("document"),
                "description": mapping.get("description"),
                "matched_keywords": matched_keywords
            })
    return results
```

#### analyze_task_intent()

入力内容からタスクの意図を分析します。「まず〜、次に〜」といった複合タスクの指標や、「システム」「アーキテクチャ」といった抽象的なキーワードを考慮してスコアを算出します。

#### calculate_granularity_score()

タスクの複雑さを 1〜5 のスコアで評価します。スコアが高いほど分解の必要性が高いことを示します。

#### queue_for_decomposition()

粒度スコアが高いタスクを分解キューに追加します。文字数 30 以上、タスク意図スコア 0.5 以上、粒度スコア 3 以上の 3 条件を満たしたタスクのみキューに追加する設計です。

### 出力例

```
[RELATED_DOCS] 以下のドキュメントを参照してから回答せよ:
  → docs/openh264-architecture.md (コーデック設計) [検出: h264, エンコーダ]
  → docs/yuv-formats.md (YUVフォーマット仕様) [検出: YUV444]

[TASK_ANALYSIS]
  種別: new_task
  粒度スコア: 5/5
  推奨アクション: decompose_both
  → 水平展開+垂直展開後、queue登録

[DECOMPOSE_QUEUED] タスク分解キューに追加
  → 次回処理時に自動登録予定
```

---

## PostToolUse Hook

Edit/Write ツールの実行直後に発火します。ファイル変更の自動ステージング、5 分間隔での自動コミット、変更ログの記録を自動化します。

実装: [`post_edit.py`](../../src/chaincrew/hooks/post_edit.py)

### 処理フロー

1. PostToolUse Hook 実行（matcher: `Edit|Write`）
2. stdin からツール情報を取得
3. `should_track()` - 追跡対象か判定
4. `record_file_change()` - 変更を記録
5. `git_add` - ステージング
6. `should_auto_commit()` - 自動コミット判定
7. 条件を満たせば `git_commit` 実行

### 主要関数の役割

#### should_track()

編集対象ファイルが追跡対象かを判定します。`.env`、`credentials.json` などの機密ファイルは除外します。

#### record_file_change()

ファイル変更をセッション単位のログに記録します。

#### should_auto_commit()

前回コミットから 5 分以上経過しているかを判定します。頻繁なコミットを避けつつ、変更の永続化を自動化します。

### ログローテーション

```python
LOG_RETENTION_DAYS = 7
LOG_MAX_SIZE_MB = 100

def rotate_old_logs() -> int:
    """古いログファイルを削除"""
    deleted = 0
    cutoff = datetime.now().timestamp() - (LOG_RETENTION_DAYS * 24 * 60 * 60)

    for log_file in LOGS_PATH.glob("*.json"):
        if log_file.stat().st_mtime < cutoff:
            log_file.unlink()
            deleted += 1

    return deleted
```

実行タイミング: メイン処理の最後に約 10% の確率で実行（毎回実行すると無駄な I/O が発生するため確率的に間引き）。

### 出力例

```
[FILE-CHANGE] Edit: scripts/hooks/session_start.py
  - lines changed: 15
[AUTO-COMMIT] auto: 3 file(s) changed at 2026-01-29 10:30
```

### 効果

| 機能 | 効果 |
|-----|------|
| 自動ステージング | `git add` 忘れを防止 |
| 自動コミット | 5 分間隔で変更を永続化 |
| 機密ファイル除外 | `.env` や credentials の誤コミット防止 |
| 変更ログ記録 | セッション単位でファイル変更履歴を保存 |

---

## Stop Hook

セッション終了時に自動実行され、状態の永続化と後始末を担います。SessionStart Hook が「状態の読み込み」を担当するのに対し、Stop Hook は「状態の書き出し」を担当します。

実装: [`session_end.py`](../../src/chaincrew/hooks/session_end.py)

### 処理フロー

1. `generate_queue_stub()` - queue.md スタブ生成
2. `check_uncommitted_changes()` - 未コミット変更確認
3. `check_unpushed_commits()` - 未プッシュコミット確認
4. `detect_completed_tasks()` - 完了タスク検出
5. `record_completed_tasks()` - completed/ に記録
6. `auto_move_completed_items()` - 完了アイテム自動移動
7. `check_status_file_sizes()` - ファイルサイズ監視
8. `check_session_reminders()` - 終了時リマインダー
9. `generate_decisions_summary()` - 設計決定サマリー
10. stdout 出力 → Claude のコンテキストに注入

### 主要関数の役割

#### check_uncommitted_changes()

git の未コミット変更を検出し、セッション終了前に警告を出力します。詳細表示は最大 5 件に制限してコンテキストを節約しています。

#### record_completed_tasks()

`task_stack.json` から完了ステータスのタスクを検出し、`status/completed/` ディレクトリに記録します。重複記録を防ぐため既存 ID をチェックし、週単位でファイルを分割してファイル肥大化を防止しています。

#### auto_move_completed_items()

`status/queue/p*.md` から完了マーカーが付いたアイテムを `status/queue/closed/` に自動移動します。移動がなければ何も出力しない設計（ノイズ削減）です。

#### check_status_file_sizes()

status/ 配下のファイルがトークン制限（18,000 トークン）を超えていないかチェックします。超過が検出された場合は、分割スクリプトの実行を促すメッセージも出力されます。

### 出力例

```
==================================================
SESSION END CHECK (Hook-driven)
==================================================
[UNCOMMITTED] 3ファイル未コミット
   M: src/main.py
   A: tests/test_new.py
   M: README.md

[UNPUSHED] 2コミット未プッシュ

[TASK-COMPLETE] t-001: OpenH264ビルド設定の修正...
  → 2026-01-w4.md に1件追記

[AUTO_MOVE] 完了: 2件移動, 1件削除

[REMINDER] current.md に実行中タスクあり - 更新してから終了せよ
[REMINDER] P0タスク 1件あり - 確認せよ

[TODAY_DECISIONS_SUMMARY]
  記録数: 5件
  種別: architecture:2, implementation:2, test:1
  ---
  [architecture] フェールセーフ設計を全Hookに適用...
  [implementation] task_stack.jsonのスキーマ変更...
==================================================
```
