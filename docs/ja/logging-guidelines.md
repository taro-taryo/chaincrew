# ログ記録ガイドライン

## 現状の課題

プロジェクト内で複数のログ記録パターンが混在しています。

### 現在使用されているパターン

1. **標準 logging モジュール** - `import logging`
   - 使用箇所: `scripts/chaincrew/` 内の多くのファイル
   - 例: convergence_checker.py, feedback_manager.py, git_handler.py

2. **独自 log() 関数** - `def log(message: str):`
   - 使用箇所: chaincrew_worker.py, chaincrew_monitor.py
   - print() のラッパーとして実装

3. **RefreshLogger クラス** - 専用ログクラス
   - 使用箇所: secretary_manager.py
   - JSONファイルへの永続化

## 推奨パターン

### 新規コード

```python
import logging

# モジュールレベルでロガーを設定
logger = logging.getLogger(__name__)

def some_function():
    logger.info("処理を開始")
    try:
        # 処理
        logger.debug("詳細情報")
    except Exception as e:
        logger.error(f"エラー発生: {e}")
```

### フック用ログ

hooks/ 内のスクリプトは `hook_logger.py` を使用：

```python
from hook_logger import HookLogger

logger = HookLogger()
logger.start("hook_type", "script_name")
# 処理
logger.finish(exit_code=0)
```

### ファイル永続化が必要な場合

RefreshLoggerパターンを参考に、JSONファイルへ出力：

```python
class TaskLogger:
    def __init__(self, log_file: Path):
        self.log_file = log_file

    def log(self, event: str, data: dict):
        logs = self._load()
        logs.append({
            "timestamp": datetime.now().isoformat(),
            "event": event,
            "data": data
        })
        self._save(logs)
```

## 移行計画

### Phase 1（現状維持）
- 既存コードは変更しない
- 新規コードは推奨パターンに従う

### Phase 2（将来）
- 独自 log() 関数を標準 logging に統一
- ログレベルの適切な使い分け（DEBUG/INFO/WARNING/ERROR）

## ログ出力先

| カテゴリ | 出力先 |
|----------|--------|
| フック実行ログ | `logs/hooks/YYYY/MM/DD/` |
| ファイル変更ログ | `logs/file_changes/` |
| ChainCrewエラー | `logs/chaincrew_errors.log` |
| セッションログ | `logs/session.log` |

## 注意事項

- stdout への出力はフック結果に影響するため、フック内では使用しない
- デバッグ時以外は DEBUG レベルを使用しない
- 機密情報（APIキー、パスワード）をログに含めない
