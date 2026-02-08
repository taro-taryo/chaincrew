#!/usr/bin/env python3
"""
フック実行ログ記録モジュール

全てのClaude Code Hooksの実行を統一的に記録する。

使用例:
    from hook_logger import HookLogger

    logger = HookLogger()
    log_id = logger.start("SessionStart", "scripts/hooks/session_start.py")
    try:
        # フック処理
        logger.add_check(log_id, "mission_check", True, "info", "完了")
        logger.finish(log_id, status="success", exit_code=0, output={...})
    except Exception as e:
        logger.finish(log_id, status="error", error=e)

設計書: /docs/designs/hook-execution-log-system.md
スキーマ: /config/schemas/hook-log-schema.json
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, Any, List


class HookLogger:
    """
    フック実行ログ記録クラス

    スレッドセーフな実装で、複数のフックが同時に実行されても
    正しくログを記録できる。
    """

    def __init__(self, logs_path: Path = None, base_path: Path = None):
        """
        初期化

        Args:
            logs_path: ログ保存先ディレクトリ（デフォルト: {base_path}/logs/hooks）
            base_path: プロジェクトルート（デフォルト: 自動検出）
        """
        self.base_path = base_path or self._detect_base_path()
        self.logs_path = logs_path or (self.base_path / "logs" / "hooks")
        self._pending_logs: Dict[str, dict] = {}
        self._lock = threading.Lock()

    def _detect_base_path(self) -> Path:
        """プロジェクトルートを自動検出"""
        current = Path(__file__).resolve()
        # scripts/hooks/ から2階層上がプロジェクトルート
        return current.parent.parent.parent.parent

    def start(
        self,
        hook_type: str,
        hook_script: str,
        session_id: str = None,
        input_data: Any = None
    ) -> str:
        """
        ログ記録を開始し、log_idを返す

        Args:
            hook_type: フック種別（SessionStart, UserPromptSubmit, PostToolUse, Stop）
            hook_script: 実行スクリプトパス（プロジェクトルートからの相対パス）
            session_id: Claude Codeセッション識別子（オプション）
            input_data: フックへの入力データ（オプション）

        Returns:
            str: ログID（UUID v4）
        """
        log_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        # 入力データの処理（プライバシー保護）
        input_info = self._process_input(input_data)

        with self._lock:
            self._pending_logs[log_id] = {
                "log_id": log_id,
                "timestamp": now.isoformat(),
                "session_id": session_id,
                "hook_type": hook_type,
                "hook_script": hook_script,
                "status": "running",
                "exit_code": None,
                "duration_ms": None,
                "input": input_info,
                "output": {},
                "checks": [],
                "context": self._get_context(),
                "error": None,
                "metadata": {},
                "_start_time": now,
            }

        return log_id

    def _process_input(self, input_data: Any) -> dict:
        """入力データを処理（ハッシュ化・サマリー抽出）"""
        if input_data is None:
            return {
                "input_hash": "0" * 16,
                "input_size_bytes": 0,
            }

        # JSON変換
        if isinstance(input_data, dict):
            input_str = json.dumps(input_data, ensure_ascii=False)
        else:
            input_str = str(input_data)

        input_info = {
            "input_hash": hashlib.sha256(input_str.encode()).hexdigest()[:16],
            "input_size_bytes": len(input_str.encode()),
        }

        # PostToolUse用の追加情報
        if isinstance(input_data, dict):
            if "tool_name" in input_data:
                input_info["tool_name"] = input_data["tool_name"]
            if "tool_input" in input_data:
                tool_input = input_data["tool_input"]
                if isinstance(tool_input, dict) and "file_path" in tool_input:
                    input_info["file_path"] = tool_input["file_path"]

        return input_info

    def _get_context(self) -> dict:
        """実行コンテキストを取得"""
        context = {
            "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            "working_directory": str(self.base_path),
        }

        # Gitブランチ取得
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True,
                text=True,
                timeout=2,
                cwd=str(self.base_path)
            )
            if result.returncode == 0:
                context["git_branch"] = result.stdout.strip()
        except Exception:
            pass

        # 環境変数からフロー/タスク情報取得
        if os.environ.get("FLOW_ID"):
            context["flow_id"] = os.environ["FLOW_ID"]
        if os.environ.get("TASK_ID"):
            context["task_id"] = os.environ["TASK_ID"]

        return context

    def add_check(
        self,
        log_id: str,
        name: str,
        passed: bool,
        severity: str = "info",
        message: str = ""
    ) -> None:
        """
        チェック結果を追加

        Args:
            log_id: ログID
            name: チェック名
            passed: チェック通過フラグ
            severity: 重要度（info, warning, error, critical）
            message: 結果メッセージ
        """
        with self._lock:
            if log_id in self._pending_logs:
                self._pending_logs[log_id]["checks"].append({
                    "name": name,
                    "passed": passed,
                    "severity": severity,
                    "message": message,
                })

    def add_metadata(self, log_id: str, key: str, value: Any) -> None:
        """
        メタデータを追加

        Args:
            log_id: ログID
            key: メタデータキー
            value: メタデータ値
        """
        with self._lock:
            if log_id in self._pending_logs:
                self._pending_logs[log_id]["metadata"][key] = value

    def finish(
        self,
        log_id: str,
        status: str,
        exit_code: int = 0,
        output: dict = None,
        error: Exception = None,
        metadata: dict = None
    ) -> None:
        """
        ログ記録を完了してファイルに書き込み

        Args:
            log_id: ログID
            status: ステータス（success, error, timeout, blocked）
            exit_code: 終了コード
            output: 出力情報（stdout_lines, tags_detected等）
            error: エラーオブジェクト（エラー時）
            metadata: 追加メタデータ
        """
        with self._lock:
            if log_id not in self._pending_logs:
                return

            log = self._pending_logs.pop(log_id)

        # 実行時間計算
        end_time = datetime.now(timezone.utc)
        start_time = log.pop("_start_time")
        duration_ms = (end_time - start_time).total_seconds() * 1000

        # ログ完成
        log["status"] = status
        log["exit_code"] = exit_code
        log["duration_ms"] = round(duration_ms, 3)

        if output:
            log["output"] = output

        if error:
            import traceback
            log["error"] = {
                "type": type(error).__name__,
                "message": str(error),
                "traceback": traceback.format_exc() if os.environ.get("DEBUG") else None,
            }

        if metadata:
            log["metadata"].update(metadata)

        # ファイル書き込み
        self._write_log(log)

    def _write_log(self, log: dict) -> None:
        """ログをファイルに書き込み"""
        timestamp = datetime.fromisoformat(log["timestamp"])
        local_time = timestamp.astimezone()

        # hook_type をディレクトリ名に変換（UserPromptSubmit -> user_prompt_submit）
        hook_type_dir = self._to_snake_case(log["hook_type"])

        # ディレクトリパス: logs/hooks/2026/01/17/session_start/
        dir_path = (
            self.logs_path
            / local_time.strftime("%Y")
            / local_time.strftime("%m")
            / local_time.strftime("%d")
            / hook_type_dir
        )
        dir_path.mkdir(parents=True, exist_ok=True)

        # ファイル名: 15-30-45_a1b2c3d4.json
        filename = f"{local_time.strftime('%H-%M-%S')}_{log['log_id'][:8]}.json"
        file_path = dir_path / filename

        try:
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(log, f, ensure_ascii=False, indent=2)
        except IOError as e:
            # ログ書き込み失敗は標準エラーに出力（フック実行を妨げない）
            print(f"[HookLogger] Failed to write log: {e}", file=sys.stderr)

        # エラーの場合はエラーログにも追記
        if log["status"] in ("error", "timeout", "blocked"):
            self._append_error_log(log, local_time)

    def _append_error_log(self, log: dict, timestamp: datetime) -> None:
        """エラーログファイルに追記（JSONL形式）"""
        errors_dir = self.logs_path / "errors"
        errors_dir.mkdir(parents=True, exist_ok=True)

        error_file = errors_dir / f"{timestamp.strftime('%Y-%m-%d')}_errors.jsonl"

        try:
            with open(error_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(log, ensure_ascii=False) + "\n")
        except IOError:
            pass  # エラーログ書き込み失敗は無視

    @staticmethod
    def _to_snake_case(name: str) -> str:
        """CamelCase を snake_case に変換"""
        # UserPromptSubmit -> user_prompt_submit
        s1 = re.sub('(.)([A-Z][a-z]+)', r'\1_\2', name)
        return re.sub('([a-z0-9])([A-Z])', r'\1_\2', s1).lower()

    @staticmethod
    def extract_tags(stdout_content: str) -> List[str]:
        """
        stdout出力からタグを抽出

        Args:
            stdout_content: stdout出力内容

        Returns:
            List[str]: 検出されたタグのリスト
        """
        # [TAG] 形式のタグを抽出
        pattern = r'\[([A-Z][A-Z0-9_\- ]+)\]'
        matches = re.findall(pattern, stdout_content)
        # 重複除去して返す
        return list(dict.fromkeys(matches))

    @staticmethod
    def count_alerts(stdout_content: str) -> int:
        """
        stdout出力からアラート数をカウント

        Args:
            stdout_content: stdout出力内容

        Returns:
            int: アラート数
        """
        alert_patterns = [
            r'\[STRATEGY[_-]?ALERT\]',
            r'\[WARNING\]',
            r'\[ERROR\]',
            r'\[CRITICAL\]',
            r'\[UNCOMMITTED\]',
            r'\[UNPUSHED\]',
            r'\[STALE\]',
            r'\[MISSING\]',
        ]
        count = 0
        for pattern in alert_patterns:
            count += len(re.findall(pattern, stdout_content, re.IGNORECASE))
        return count


# シングルトンインスタンス（オプション）
_default_logger: Optional[HookLogger] = None


def get_logger() -> HookLogger:
    """デフォルトのHookLoggerインスタンスを取得"""
    global _default_logger
    if _default_logger is None:
        _default_logger = HookLogger()
    return _default_logger


# =============================================================================
# Hidden Message Log Functions (IMPROVE-015)
# =============================================================================

# デフォルトのHidden Messageログディレクトリ
HIDDEN_MESSAGE_LOG_DIR = Path.home() / '.chaincrew' / 'logs' / 'hooks'


def write_hidden_message_log(
    session_id: str,
    tag: str,
    message: str,
    priority: str = 'MEDIUM',
    source: str = 'hook',
    metadata: Optional[Dict[str, Any]] = None,
    log_dir: Optional[Path] = None
) -> bool:
    """
    Hidden Message用のログをJSONLines形式で書き込む

    IMPROVE-015 フック連携設計に基づき、フック出力を
    ~/.chaincrew/logs/hooks/{session_id}.log に追記する。

    Args:
        session_id: セッションID（^[a-zA-Z0-9_-]{1,64}$）
        tag: タグ（例: '[BLOCKED]', '[VIOLATION]'）
        message: メッセージ本文
        priority: 優先度（HIGH, MEDIUM, LOW）
        source: ソース識別子（フック名など）
        metadata: 追加メタデータ
        log_dir: ログディレクトリ（デフォルト: ~/.chaincrew/logs/hooks/）

    Returns:
        成功ならTrue、失敗ならFalse

    使用例:
        from chaincrew.hooks.hook_logger import write_hidden_message_log

        write_hidden_message_log(
            session_id='abc123',
            tag='[BLOCKED]',
            message='Task granularity too high (7)',
            priority='HIGH',
            source='inject_context'
        )
    """
    # session_idバリデーション (M-2対応)
    if not session_id or not re.match(r'^[a-zA-Z0-9_-]{1,64}$', session_id):
        # バリデーション失敗時もJSONエスケープしてエラー出力 (M-4対応)
        error_record = {
            'error': f'Invalid session_id: {session_id}',
            'source': source,
            'timestamp': datetime.now(timezone.utc).isoformat()
        }
        print(json.dumps(error_record, ensure_ascii=False), file=sys.stderr)
        return False

    try:
        # ログディレクトリ作成
        target_log_dir = log_dir or HIDDEN_MESSAGE_LOG_DIR
        target_log_dir.mkdir(parents=True, exist_ok=True)

        # ログファイルパス
        log_file = target_log_dir / f'{session_id}.log'

        # レコード作成
        record = {
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'tag': tag,
            'message': message,
            'priority': priority.upper(),
            'source': source,
            'session_id': session_id,
        }

        if metadata:
            record['metadata'] = metadata

        # JSONLines形式で追記
        with open(log_file, 'a', encoding='utf-8') as f:
            f.write(json.dumps(record, ensure_ascii=False) + '\n')
            f.flush()

        return True

    except Exception as e:
        # エラー出力のJSONエスケープ (M-4対応)
        error_record = {
            'error': str(e),
            'error_type': type(e).__name__,
            'source': source,
            'session_id': session_id,
            'timestamp': datetime.now(timezone.utc).isoformat()
        }
        print(json.dumps(error_record, ensure_ascii=False), file=sys.stderr)
        return False


def get_session_id_from_env() -> Optional[str]:
    """
    環境変数からセッションIDを取得

    フックは環境変数 CHAINCREW_SESSION_ID からセッションIDを取得する。

    Returns:
        セッションID、未設定ならNone
    """
    return os.environ.get('CHAINCREW_SESSION_ID')


# 便利関数
def log_hook_execution(
    hook_type: str,
    hook_script: str,
    func: callable,
    input_data: Any = None,
    session_id: str = None
) -> Any:
    """
    フック実行をラップしてログを自動記録するデコレータ的関数

    使用例:
        def my_hook_logic():
            # フック処理
            return output, checks

        result = log_hook_execution(
            "SessionStart",
            "scripts/hooks/session_start.py",
            my_hook_logic
        )

    Args:
        hook_type: フック種別
        hook_script: スクリプトパス
        func: 実行する関数（出力とチェック結果のタプルを返す）
        input_data: 入力データ
        session_id: セッションID

    Returns:
        funcの戻り値
    """
    logger = get_logger()
    log_id = logger.start(hook_type, hook_script, session_id, input_data)

    try:
        result = func()

        # 結果の解析
        if isinstance(result, tuple) and len(result) >= 2:
            output_content, checks = result[:2]
        else:
            output_content = result
            checks = []

        # チェック結果を記録
        for check in checks:
            if isinstance(check, dict):
                logger.add_check(
                    log_id,
                    check.get("name", "unknown"),
                    check.get("passed", True),
                    check.get("severity", "info"),
                    check.get("message", "")
                )

        # 出力情報を生成
        stdout_str = str(output_content) if output_content else ""
        output_info = {
            "stdout_lines": len(stdout_str.split("\n")) if stdout_str else 0,
            "stderr_lines": 0,
            "tags_detected": HookLogger.extract_tags(stdout_str),
            "alerts_count": HookLogger.count_alerts(stdout_str),
        }

        logger.finish(log_id, status="success", exit_code=0, output=output_info)
        return result

    except Exception as e:
        logger.finish(log_id, status="error", exit_code=1, error=e)
        raise


if __name__ == "__main__":
    # テスト実行
    print("HookLogger Test")
    print("=" * 50)

    logger = HookLogger()

    # テストログ記録
    log_id = logger.start(
        "SessionStart",
        "scripts/hooks/session_start.py",
        session_id="test-session-123"
    )

    logger.add_check(log_id, "mission_check", True, "info", "ミッション確認完了")
    logger.add_check(log_id, "critical_warnings", True, "warning", "警告1件検出")
    logger.add_check(log_id, "state_staleness", False, "warning", "stats.json: 8日経過")

    logger.add_metadata(log_id, "test_key", "test_value")

    test_output = """
[MISSION] [YOUR_MISSION_HERE]
[FORBIDDEN] プラットフォーム自動化: 禁止
[PENDING] 未完了タスクあり
[STRATEGY_ALERT] 禁止キーワード検出
"""

    logger.finish(
        log_id,
        status="success",
        exit_code=0,
        output={
            "stdout_lines": 5,
            "stderr_lines": 0,
            "tags_detected": HookLogger.extract_tags(test_output),
            "alerts_count": HookLogger.count_alerts(test_output),
        }
    )

    print("Log created successfully")
    print(f"Logs path: {logger.logs_path}")
