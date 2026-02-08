# ChainCrew障害対応手順書

## 概要

ChainCrewが障害を起こした際の緊急対応手順。
障害発生時は本手順に従い、迅速に復旧または迂回を実施する。

---

## 1. 症状別対応

### 1-1. claude_org.py / orchestrator.py がエラー

**症状**
- `ModuleNotFoundError`
- `ImportError`
- `SyntaxError`
- 起動直後にクラッシュ

**対処**
1. エラーメッセージを確認
2. chaincrew_fix.pyで直接修正（後述）
3. または手動でimport文・構文を修正

```bash
# エラー内容を確認
python3 scripts/chaincrew/orchestrator.py
```

### 1-2. 特定フローが動作しない

**症状**
- quickフローだけ失敗
- contentフローがタイムアウト
- 特定エージェントで止まる

**対処**
1. 該当フローを特定
2. flow_router.py / constants.pyを確認
3. 問題のエージェント定義（/agents/配下）を確認
4. 迂回策: 別フローを明示指定

```bash
# 特定フローを回避して直接実行
claude -p "タスク内容"
```

### 1-3. 全体が不安定

**症状**
- ランダムに失敗
- タイムアウト頻発
- 出力が途中で切れる

**対処**
1. Claude CLIの状態確認
2. システムリソース確認（メモリ、ディスク）
3. 直近の変更をロールバック（後述）
4. 最悪の場合: ChainCrew経由せず直接Claude CLIを使う

---

## 2. 緊急連絡先・ツール

### Emergency Responder

ChainCrew外部から直接呼び出す緊急対応エージェント。
ChainCrew自体が壊れている時に使用。

**定義ファイル**: `/agents/emergency-responder.md`

**呼び出し方法**:
```bash
claude -p "あなたはEmergency Responderです。/agents/emergency-responder.mdの定義に従って行動してください。

【障害状況】
[エラー内容をここに記述]

【対応依頼】
[修正してほしい内容]"
```

**使用可能ツール**: Read, Edit, Glob, Grep のみ

### chaincrew_fix.py

ChainCrew障害時の直接修正スクリプト。
Emergency Responderを自動呼び出しする。

**ファイル**: `/scripts/chaincrew_fix.py`

**使用方法**:
```bash
cd $PROJECT_ROOT

# 例: quickフローのバグ修正
python3 scripts/chaincrew_fix.py 'quickフローのバグ修正'

# 例: インポートエラー修正
python3 scripts/chaincrew_fix.py 'orchestrator.pyのインポートエラー修正'

# 例: 構文エラー修正
python3 scripts/chaincrew_fix.py 'SyntaxError: unexpected indent の修正'
```

**タイムアウト**: 300秒（5分）

---

## 3. ロールバック手順

### 直近の変更を元に戻す

```bash
cd $PROJECT_ROOT

# 変更履歴を確認
git log --oneline -10

# 特定ファイルを元に戻す
git checkout HEAD~1 -- scripts/chaincrew/orchestrator.py

# 複数ファイルを元に戻す（chaincrew全体）
git checkout HEAD~1 -- scripts/chaincrew/

# コミット前の変更を全部取り消す
git checkout -- scripts/chaincrew/
```

### 安定版へ完全復帰

```bash
# 安定していたコミットを特定
git log --oneline --all | head -20

# そのコミットにリセット（注意: 変更は失われる）
git reset --hard <コミットハッシュ>
```

### 変更を一時退避

```bash
# 現在の変更を退避
git stash

# 動作確認後、退避した変更を戻す
git stash pop

# 退避した変更を破棄
git stash drop
```

---

## 4. よくある障害パターンと対処法

### パターン1: ImportError / ModuleNotFoundError

**原因**: ファイル移動、クラス名変更、相対インポートミス

**対処**:
```bash
# どのファイルが問題か特定
python3 -c "from chaincrew import orchestrator"

# インポートパスを修正
python3 scripts/chaincrew_fix.py 'ImportError: cannot import XXX の修正'
```

### パターン2: サブタスク出力が空

**原因**: v3.8.1以前のバグ、pmo_integratorの条件生成ミス

**対処**:
- orchestrator.py の `_execute_subtasks()` を確認
- successful_outputs の判定ロジックを確認
- content_contains条件がファイル作成タスクに付いていないか確認

### パターン3: 無限ループ / リトライ上限

**原因**: 完了条件が達成不可能、QA条件が厳しすぎる

**対処**:
```bash
# qa_validator.pyの条件を確認
cat scripts/chaincrew/qa_validator.py

# completion.pyの判定ロジックを確認
cat scripts/chaincrew/completion.py
```

### パターン4: quickフローでタスク分解される

**原因**: v3.9以前のバグ（修正済み）

**対処**: orchestrator.py の execute() で `flow_name == "auto"` 時のみ分解するよう修正済み

### パターン5: フロー選択ミス

**原因**: flow_router.pyのキーワードマッチング不備

**対処**:
```bash
# フロー選択ロジックを確認
cat scripts/chaincrew/flow_router.py

# 問題があれば直接修正
python3 scripts/chaincrew_fix.py 'flow_routerのキーワード判定修正'
```

---

## 5. ChainCrewモジュール構成

障害調査時の参照用:

- **orchestrator.py** - メインオーケストレーター、タスク実行制御
- **execution.py** - 実行ループ
- **flow_router.py** - フロー選択ロジック
- **pmo_integrator.py** - タスク分解、サブタスク管理
- **qa_validator.py** - QA検証ロジック
- **completion.py** - 完了条件チェック
- **retry_handler.py** - リトライ制御
- **agent_runner.py** - 個別エージェント実行
- **constants.py** - 定数定義、フロー定義
- **models.py** - データモデル
- **status_updater.py** - ステータス更新
- **output_manager.py** - 出力管理
- **dependency_registry.py** - 依存関係管理
- **event_emitter.py** - イベント発行
- **websocket_server.py** - WebSocket通信

---

## 6. 最終手段: ChainCrew迂回

ChainCrewが完全に動作しない場合、直接Claude CLIを使う。

```bash
# 個別エージェントを直接呼び出し
claude -p "あなたは[エージェント名]です。/agents/[エージェント名].mdの定義に従って行動してください。

[タスク内容]"

# 例: copywriterを直接呼び出し
claude -p "あなたはcopywriterです。/agents/copywriter.mdの定義に従って行動してください。

プロダクトXのマーケティングコピーを作成してください。"
```

この方法ならChainCrewの障害に関係なくタスク実行可能。
ただしフロー制御・QA検証・リトライ等の機能は使えない。
