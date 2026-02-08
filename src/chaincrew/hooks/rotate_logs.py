#!/usr/bin/env python3
"""
フック実行ログのローテーションスクリプト

機能:
- 古いログファイルの削除
- 古いログファイルの圧縮
- 古い集計ファイルの削除

crontab例:
    0 3 * * * python3 /path/to/scripts/hooks/rotate_logs.py

設計書: /docs/designs/hook-execution-log-system.md
ポリシー: /config/schemas/hook-log-retention-policy.json
"""

import argparse
import gzip
import json
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path


# デフォルト設定
DEFAULT_RETENTION = {
    "individual_logs": 30,      # 日
    "daily_aggregates": 90,     # 日
    "weekly_aggregates": 365,   # 日
    "monthly_aggregates": -1,   # 無期限
    "error_logs": 90,           # 日
}

DEFAULT_COMPRESSION_THRESHOLD_DAYS = 7
ERROR_LOG_MAX_SIZE_MB = 100


class LogRotator:
    """ログローテーション実行クラス"""

    def __init__(self, logs_path: Path = None, dry_run: bool = False, verbose: bool = False):
        """
        初期化

        Args:
            logs_path: ログディレクトリのパス
            dry_run: True の場合、実際の削除/圧縮を行わない
            verbose: True の場合、詳細な出力を行う
        """
        if logs_path:
            self.logs_path = logs_path
        else:
            base_path = Path(__file__).resolve().parent.parent.parent.parent
            self.logs_path = base_path / "logs" / "hooks"

        self.dry_run = dry_run
        self.verbose = verbose
        self.retention = self._load_retention_policy()
        self.stats = {
            "deleted_files": 0,
            "deleted_dirs": 0,
            "compressed_files": 0,
            "freed_bytes": 0,
        }

    def _load_retention_policy(self) -> dict:
        """保持ポリシーを読み込み"""
        policy_file = (
            Path(__file__).resolve().parent.parent.parent.parent
            / "config" / "schemas" / "hook-log-retention-policy.json"
        )
        if policy_file.exists():
            try:
                with open(policy_file) as f:
                    policy = json.load(f)
                    retention = {}
                    for key, value in policy.get("retention", {}).items():
                        if isinstance(value, dict) and "max_age_days" in value:
                            retention[key] = value["max_age_days"]
                    if retention:
                        return retention
            except (json.JSONDecodeError, IOError):
                pass
        return DEFAULT_RETENTION

    def log(self, message: str, level: str = "info"):
        """ログ出力"""
        if self.verbose or level in ("warning", "error"):
            prefix = {"info": "[INFO]", "warning": "[WARN]", "error": "[ERROR]"}.get(level, "[INFO]")
            print(f"{prefix} {message}")

    def rotate_all(self):
        """全てのローテーション処理を実行"""
        self.log(f"Starting log rotation (dry_run={self.dry_run})")
        self.log(f"Logs path: {self.logs_path}")

        if not self.logs_path.exists():
            self.log("Logs directory does not exist, nothing to rotate")
            return

        # 1. 古い個別ログの削除
        self.rotate_individual_logs()

        # 2. 古い個別ログの圧縮
        self.compress_old_logs()

        # 3. 古い集計ファイルの削除
        self.rotate_aggregates()

        # 4. エラーログのローテーション
        self.rotate_error_logs()

        # 5. 空ディレクトリの削除
        self.cleanup_empty_dirs()

        # 統計出力
        self.log("=" * 50)
        self.log(f"Rotation complete:")
        self.log(f"  Deleted files: {self.stats['deleted_files']}")
        self.log(f"  Deleted dirs: {self.stats['deleted_dirs']}")
        self.log(f"  Compressed files: {self.stats['compressed_files']}")
        self.log(f"  Freed space: {self.stats['freed_bytes'] / 1024 / 1024:.2f} MB")

    def rotate_individual_logs(self):
        """個別ログファイルの削除"""
        max_age_days = self.retention.get("individual_logs", DEFAULT_RETENTION["individual_logs"])
        if max_age_days < 0:
            return

        cutoff_date = datetime.now() - timedelta(days=max_age_days)
        self.log(f"Deleting individual logs older than {cutoff_date.date()}")

        for year_dir in self.logs_path.iterdir():
            if not year_dir.is_dir() or year_dir.name.startswith(("_", "aggregates", "errors")):
                continue

            try:
                year = int(year_dir.name)
            except ValueError:
                continue

            for month_dir in year_dir.iterdir():
                if not month_dir.is_dir():
                    continue

                try:
                    month = int(month_dir.name)
                except ValueError:
                    continue

                for day_dir in month_dir.iterdir():
                    if not day_dir.is_dir():
                        continue

                    try:
                        day = int(day_dir.name)
                        dir_date = datetime(year, month, day)
                    except (ValueError, TypeError):
                        continue

                    if dir_date < cutoff_date:
                        self._delete_directory(day_dir)

    def compress_old_logs(self):
        """古いログファイルを圧縮"""
        threshold_days = DEFAULT_COMPRESSION_THRESHOLD_DAYS
        cutoff_date = datetime.now() - timedelta(days=threshold_days)
        max_age_days = self.retention.get("individual_logs", DEFAULT_RETENTION["individual_logs"])

        # 削除対象より古いログは圧縮しない
        if max_age_days > 0:
            oldest_to_compress = datetime.now() - timedelta(days=max_age_days)
        else:
            oldest_to_compress = datetime.min

        self.log(f"Compressing logs older than {cutoff_date.date()}")

        for year_dir in self.logs_path.iterdir():
            if not year_dir.is_dir() or year_dir.name.startswith(("_", "aggregates", "errors")):
                continue

            try:
                year = int(year_dir.name)
            except ValueError:
                continue

            for month_dir in year_dir.iterdir():
                if not month_dir.is_dir():
                    continue

                try:
                    month = int(month_dir.name)
                except ValueError:
                    continue

                for day_dir in month_dir.iterdir():
                    if not day_dir.is_dir():
                        continue

                    try:
                        day = int(day_dir.name)
                        dir_date = datetime(year, month, day)
                    except (ValueError, TypeError):
                        continue

                    # 圧縮対象期間内かチェック
                    if oldest_to_compress <= dir_date < cutoff_date:
                        self._compress_directory(day_dir)

    def _compress_directory(self, dir_path: Path):
        """ディレクトリ内のJSONファイルを圧縮"""
        for hook_type_dir in dir_path.iterdir():
            if not hook_type_dir.is_dir():
                continue

            for json_file in hook_type_dir.glob("*.json"):
                # すでに圧縮済みはスキップ
                if json_file.suffix == ".gz":
                    continue

                gz_file = json_file.with_suffix(".json.gz")
                if gz_file.exists():
                    continue

                self.log(f"Compressing: {json_file}")

                if not self.dry_run:
                    try:
                        with open(json_file, "rb") as f_in:
                            with gzip.open(gz_file, "wb") as f_out:
                                f_out.writelines(f_in)

                        original_size = json_file.stat().st_size
                        json_file.unlink()
                        self.stats["compressed_files"] += 1
                        self.stats["freed_bytes"] += original_size - gz_file.stat().st_size
                    except (IOError, OSError) as e:
                        self.log(f"Failed to compress {json_file}: {e}", "error")

    def rotate_aggregates(self):
        """集計ファイルのローテーション"""
        aggregates_dir = self.logs_path / "aggregates"
        if not aggregates_dir.exists():
            return

        # 日次集計
        daily_max_age = self.retention.get("daily_aggregates", DEFAULT_RETENTION["daily_aggregates"])
        if daily_max_age > 0:
            self._rotate_aggregate_type(aggregates_dir / "daily", daily_max_age)

        # 週次集計
        weekly_max_age = self.retention.get("weekly_aggregates", DEFAULT_RETENTION["weekly_aggregates"])
        if weekly_max_age > 0:
            self._rotate_aggregate_type(aggregates_dir / "weekly", weekly_max_age)

        # 月次集計は無期限のためスキップ

    def _rotate_aggregate_type(self, dir_path: Path, max_age_days: int):
        """特定タイプの集計ファイルをローテーション"""
        if not dir_path.exists():
            return

        cutoff_date = datetime.now() - timedelta(days=max_age_days)

        for file_path in dir_path.glob("*.json"):
            # ファイル名から日付を抽出
            try:
                # 2026-01-17.json or 2026-W03.json or 2026-01.json
                name = file_path.stem
                if "-W" in name:
                    # 週次: 2026-W03
                    year, week = name.split("-W")
                    # 週の最初の日を計算
                    file_date = datetime.strptime(f"{year}-W{week}-1", "%Y-W%W-%w")
                elif len(name) == 7:
                    # 月次: 2026-01
                    file_date = datetime.strptime(name, "%Y-%m")
                else:
                    # 日次: 2026-01-17
                    file_date = datetime.strptime(name, "%Y-%m-%d")
            except ValueError:
                continue

            if file_date < cutoff_date:
                self._delete_file(file_path)

    def rotate_error_logs(self):
        """エラーログのローテーション"""
        errors_dir = self.logs_path / "errors"
        if not errors_dir.exists():
            return

        max_age_days = self.retention.get("error_logs", DEFAULT_RETENTION["error_logs"])
        cutoff_date = datetime.now() - timedelta(days=max_age_days)

        total_size = 0
        files_by_date = []

        for file_path in errors_dir.glob("*_errors.jsonl"):
            try:
                # 2026-01-17_errors.jsonl
                date_str = file_path.stem.replace("_errors", "")
                file_date = datetime.strptime(date_str, "%Y-%m-%d")
                file_size = file_path.stat().st_size
                total_size += file_size
                files_by_date.append((file_date, file_path, file_size))
            except (ValueError, OSError):
                continue

        # 日付でソート
        files_by_date.sort(key=lambda x: x[0])

        # 古いファイルを削除（日数超過）
        for file_date, file_path, file_size in files_by_date:
            if file_date < cutoff_date:
                self._delete_file(file_path)
                total_size -= file_size

        # サイズ超過の場合も古いファイルから削除
        max_size_bytes = ERROR_LOG_MAX_SIZE_MB * 1024 * 1024
        if total_size > max_size_bytes:
            self.log(f"Error logs exceed {ERROR_LOG_MAX_SIZE_MB}MB, deleting oldest files")
            for file_date, file_path, file_size in files_by_date:
                if file_path.exists() and total_size > max_size_bytes:
                    self._delete_file(file_path)
                    total_size -= file_size

    def cleanup_empty_dirs(self):
        """空ディレクトリの削除"""
        # 下から上に走査して空ディレクトリを削除
        for year_dir in sorted(self.logs_path.iterdir()):
            if not year_dir.is_dir() or year_dir.name.startswith(("_", "aggregates", "errors")):
                continue

            for month_dir in sorted(year_dir.iterdir()):
                if not month_dir.is_dir():
                    continue

                for day_dir in sorted(month_dir.iterdir()):
                    if not day_dir.is_dir():
                        continue

                    for hook_type_dir in list(day_dir.iterdir()):
                        if hook_type_dir.is_dir() and not any(hook_type_dir.iterdir()):
                            self._delete_directory(hook_type_dir)

                    if not any(day_dir.iterdir()):
                        self._delete_directory(day_dir)

                if not any(month_dir.iterdir()):
                    self._delete_directory(month_dir)

            if not any(year_dir.iterdir()):
                self._delete_directory(year_dir)

    def _delete_file(self, file_path: Path):
        """ファイルを削除"""
        self.log(f"Deleting file: {file_path}")
        if not self.dry_run:
            try:
                file_size = file_path.stat().st_size
                file_path.unlink()
                self.stats["deleted_files"] += 1
                self.stats["freed_bytes"] += file_size
            except (IOError, OSError) as e:
                self.log(f"Failed to delete {file_path}: {e}", "error")

    def _delete_directory(self, dir_path: Path):
        """ディレクトリを削除"""
        self.log(f"Deleting directory: {dir_path}")
        if not self.dry_run:
            try:
                # ディレクトリ内のファイルサイズを計算
                total_size = sum(f.stat().st_size for f in dir_path.rglob("*") if f.is_file())
                shutil.rmtree(dir_path)
                self.stats["deleted_dirs"] += 1
                self.stats["freed_bytes"] += total_size
            except (IOError, OSError) as e:
                self.log(f"Failed to delete {dir_path}: {e}", "error")


def main():
    parser = argparse.ArgumentParser(
        description="Rotate hook execution logs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    # Dry run (show what would be done)
    python3 rotate_logs.py --dry-run --verbose

    # Actually rotate logs
    python3 rotate_logs.py --verbose

    # Specify custom logs path
    python3 rotate_logs.py --logs-path /path/to/logs/hooks
        """
    )

    parser.add_argument(
        "--logs-path",
        type=str,
        default=None,
        help="Path to logs/hooks directory"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be done without actually doing it"
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Verbose output"
    )

    args = parser.parse_args()

    logs_path = Path(args.logs_path) if args.logs_path else None
    rotator = LogRotator(logs_path=logs_path, dry_run=args.dry_run, verbose=args.verbose)
    rotator.rotate_all()


if __name__ == "__main__":
    main()
