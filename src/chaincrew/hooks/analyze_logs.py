#!/usr/bin/env python3
"""
フック実行ログ分析スクリプト

機能:
- エラー分析
- パフォーマンス分析
- アラート分析
- 日次/週次サマリー生成

使用例:
    python3 analyze_logs.py --date 2026-01-17 --metric errors
    python3 analyze_logs.py --range 7d --metric performance
    python3 analyze_logs.py --range 30d --metric alerts --output json
    python3 analyze_logs.py --generate-daily 2026-01-17

設計書: /docs/designs/hook-execution-log-system.md
"""

import argparse
import gzip
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterator, Dict, List, Any, Optional


class HookLogAnalyzer:
    """フック実行ログ分析クラス"""

    def __init__(self, logs_path: Path = None):
        """
        初期化

        Args:
            logs_path: ログディレクトリのパス
        """
        if logs_path:
            self.logs_path = logs_path
        else:
            base_path = Path(__file__).resolve().parent.parent.parent.parent
            self.logs_path = base_path / "logs" / "hooks"

    def iter_logs(
        self,
        start_date: datetime,
        end_date: datetime,
        hook_type: str = None
    ) -> Iterator[dict]:
        """
        指定期間のログを順次読み込み

        Args:
            start_date: 開始日
            end_date: 終了日
            hook_type: フック種別（指定しない場合は全て）

        Yields:
            dict: ログエントリ
        """
        current = start_date
        while current <= end_date:
            year = current.strftime("%Y")
            month = current.strftime("%m")
            day = current.strftime("%d")

            base_dir = self.logs_path / year / month / day
            if not base_dir.exists():
                current += timedelta(days=1)
                continue

            for subdir in base_dir.iterdir():
                if not subdir.is_dir():
                    continue

                # hook_type フィルタ
                if hook_type:
                    hook_type_lower = hook_type.lower().replace("prompt", "_prompt_")
                    if subdir.name != hook_type_lower:
                        continue

                # JSONファイルとgzipファイルを読み込み
                for log_file in subdir.glob("*.json*"):
                    try:
                        if log_file.suffix == ".gz":
                            with gzip.open(log_file, "rt", encoding="utf-8") as f:
                                yield json.load(f)
                        else:
                            with open(log_file, encoding="utf-8") as f:
                                yield json.load(f)
                    except (json.JSONDecodeError, IOError):
                        continue

            current += timedelta(days=1)

    def analyze_errors(
        self,
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, Any]:
        """
        エラー分析

        Args:
            start_date: 開始日
            end_date: 終了日

        Returns:
            dict: エラー分析結果
        """
        errors_by_hook = defaultdict(list)
        error_types = defaultdict(int)
        total_logs = 0
        error_count = 0

        for log in self.iter_logs(start_date, end_date):
            total_logs += 1
            if log.get("status") in ("error", "timeout", "blocked"):
                error_count += 1
                hook_type = log.get("hook_type", "unknown")
                error_info = {
                    "timestamp": log.get("timestamp"),
                    "status": log.get("status"),
                    "error": log.get("error", {}),
                    "duration_ms": log.get("duration_ms"),
                }
                errors_by_hook[hook_type].append(error_info)

                if log.get("error"):
                    error_type = log["error"].get("type", "unknown")
                    error_types[error_type] += 1

        return {
            "period": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat(),
            },
            "summary": {
                "total_logs": total_logs,
                "error_count": error_count,
                "error_rate": error_count / total_logs if total_logs > 0 else 0,
            },
            "by_hook_type": {
                hook: {
                    "count": len(errs),
                    "errors": errs[:10],  # 最新10件のみ
                }
                for hook, errs in errors_by_hook.items()
            },
            "by_error_type": dict(sorted(error_types.items(), key=lambda x: x[1], reverse=True)),
        }

    def analyze_performance(
        self,
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, Any]:
        """
        パフォーマンス分析

        Args:
            start_date: 開始日
            end_date: 終了日

        Returns:
            dict: パフォーマンス分析結果
        """
        stats = defaultdict(lambda: {
            "count": 0,
            "total_ms": 0,
            "max_ms": 0,
            "min_ms": float("inf"),
            "durations": [],
        })

        for log in self.iter_logs(start_date, end_date):
            hook_type = log.get("hook_type", "unknown")
            duration = log.get("duration_ms", 0)

            stats[hook_type]["count"] += 1
            stats[hook_type]["total_ms"] += duration
            stats[hook_type]["max_ms"] = max(stats[hook_type]["max_ms"], duration)
            stats[hook_type]["min_ms"] = min(stats[hook_type]["min_ms"], duration)
            stats[hook_type]["durations"].append(duration)

        result = {
            "period": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat(),
            },
            "by_hook_type": {},
        }

        for hook_type, data in stats.items():
            durations = sorted(data["durations"])
            count = data["count"]

            # パーセンタイル計算
            p50_idx = int(count * 0.5)
            p95_idx = int(count * 0.95)
            p99_idx = int(count * 0.99)

            result["by_hook_type"][hook_type] = {
                "count": count,
                "avg_ms": round(data["total_ms"] / count, 2) if count > 0 else 0,
                "min_ms": round(data["min_ms"], 2) if data["min_ms"] != float("inf") else 0,
                "max_ms": round(data["max_ms"], 2),
                "p50_ms": round(durations[p50_idx], 2) if count > 0 else 0,
                "p95_ms": round(durations[p95_idx], 2) if count > 0 else 0,
                "p99_ms": round(durations[p99_idx], 2) if count > 0 else 0,
            }

        return result

    def analyze_alerts(
        self,
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, Any]:
        """
        アラート分析

        Args:
            start_date: 開始日
            end_date: 終了日

        Returns:
            dict: アラート分析結果
        """
        total_alerts = 0
        tag_counts = defaultdict(int)
        alerts_by_date = defaultdict(int)
        failed_checks = defaultdict(int)

        for log in self.iter_logs(start_date, end_date):
            # アラート数
            alerts = log.get("output", {}).get("alerts_count", 0)
            total_alerts += alerts

            # タグカウント
            for tag in log.get("output", {}).get("tags_detected", []):
                tag_counts[tag] += 1

            # 日付別
            timestamp = log.get("timestamp", "")
            if timestamp:
                date_str = timestamp[:10]
                alerts_by_date[date_str] += alerts

            # 失敗したチェック
            for check in log.get("checks", []):
                if not check.get("passed", True):
                    check_name = check.get("name", "unknown")
                    failed_checks[check_name] += 1

        return {
            "period": {
                "start": start_date.isoformat(),
                "end": end_date.isoformat(),
            },
            "summary": {
                "total_alerts": total_alerts,
            },
            "by_tag": dict(sorted(tag_counts.items(), key=lambda x: x[1], reverse=True)),
            "by_date": dict(sorted(alerts_by_date.items())),
            "failed_checks": dict(sorted(failed_checks.items(), key=lambda x: x[1], reverse=True)),
        }

    def generate_daily_aggregate(self, date: datetime) -> Dict[str, Any]:
        """
        日次集計を生成

        Args:
            date: 対象日

        Returns:
            dict: 日次集計データ
        """
        end_date = date.replace(hour=23, minute=59, second=59)

        total = 0
        success = 0
        error = 0
        timeout = 0
        blocked = 0

        by_hook = defaultdict(lambda: {
            "count": 0,
            "success": 0,
            "error": 0,
            "total_ms": 0,
            "max_ms": 0,
        })

        tag_counts = defaultdict(int)
        total_alerts = 0

        for log in self.iter_logs(date, end_date):
            total += 1
            hook_type = log.get("hook_type", "unknown")
            status = log.get("status", "unknown")
            duration = log.get("duration_ms", 0)

            by_hook[hook_type]["count"] += 1
            by_hook[hook_type]["total_ms"] += duration
            by_hook[hook_type]["max_ms"] = max(by_hook[hook_type]["max_ms"], duration)

            if status == "success":
                success += 1
                by_hook[hook_type]["success"] += 1
            elif status == "error":
                error += 1
                by_hook[hook_type]["error"] += 1
            elif status == "timeout":
                timeout += 1
                by_hook[hook_type]["error"] += 1
            elif status == "blocked":
                blocked += 1

            # アラート
            alerts = log.get("output", {}).get("alerts_count", 0)
            total_alerts += alerts
            for tag in log.get("output", {}).get("tags_detected", []):
                tag_counts[tag] += 1

        aggregate = {
            "date": date.strftime("%Y-%m-%d"),
            "generated_at": datetime.now().isoformat(),
            "summary": {
                "total_executions": total,
                "success_count": success,
                "error_count": error,
                "timeout_count": timeout,
                "blocked_count": blocked,
                "success_rate": success / total if total > 0 else 0,
            },
            "by_hook_type": {},
            "alerts": {
                "total": total_alerts,
                "by_tag": dict(sorted(tag_counts.items(), key=lambda x: x[1], reverse=True)[:20]),
            },
        }

        for hook_type, data in by_hook.items():
            count = data["count"]
            aggregate["by_hook_type"][hook_type] = {
                "count": count,
                "success_count": data["success"],
                "error_count": data["error"],
                "avg_duration_ms": round(data["total_ms"] / count, 2) if count > 0 else 0,
                "max_duration_ms": round(data["max_ms"], 2),
            }

        return aggregate

    def save_daily_aggregate(self, date: datetime) -> Path:
        """
        日次集計を生成してファイルに保存

        Args:
            date: 対象日

        Returns:
            Path: 保存先ファイルパス
        """
        aggregate = self.generate_daily_aggregate(date)

        output_dir = self.logs_path / "aggregates" / "daily"
        output_dir.mkdir(parents=True, exist_ok=True)

        output_file = output_dir / f"{date.strftime('%Y-%m-%d')}.json"

        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(aggregate, f, ensure_ascii=False, indent=2)

        return output_file


def parse_date_range(range_str: str) -> tuple:
    """
    日付範囲文字列をパース

    Args:
        range_str: "7d", "30d", "1w", "1m" など

    Returns:
        tuple: (start_date, end_date)
    """
    end_date = datetime.now()
    unit = range_str[-1].lower()
    value = int(range_str[:-1])

    if unit == "d":
        start_date = end_date - timedelta(days=value)
    elif unit == "w":
        start_date = end_date - timedelta(weeks=value)
    elif unit == "m":
        start_date = end_date - timedelta(days=value * 30)
    else:
        raise ValueError(f"Invalid range format: {range_str}")

    return start_date, end_date


def format_output(data: dict, output_format: str) -> str:
    """出力フォーマット"""
    if output_format == "json":
        return json.dumps(data, ensure_ascii=False, indent=2)
    else:
        # テキスト形式
        lines = []
        for key, value in data.items():
            if isinstance(value, dict):
                lines.append(f"\n{key}:")
                for k, v in value.items():
                    lines.append(f"  {k}: {v}")
            else:
                lines.append(f"{key}: {value}")
        return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Analyze hook execution logs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    # Analyze errors for a specific date
    python3 analyze_logs.py --date 2026-01-17 --metric errors

    # Analyze performance for last 7 days
    python3 analyze_logs.py --range 7d --metric performance

    # Analyze alerts and output as JSON
    python3 analyze_logs.py --range 30d --metric alerts --output json

    # Generate daily aggregate for a specific date
    python3 analyze_logs.py --generate-daily 2026-01-17
        """
    )

    parser.add_argument(
        "--date",
        type=str,
        help="Specific date to analyze (YYYY-MM-DD)"
    )
    parser.add_argument(
        "--range",
        type=str,
        help="Date range (e.g., 7d, 30d, 1w, 1m)"
    )
    parser.add_argument(
        "--metric",
        type=str,
        choices=["errors", "performance", "alerts", "all"],
        default="all",
        help="Metric to analyze"
    )
    parser.add_argument(
        "--hook-type",
        type=str,
        help="Filter by hook type"
    )
    parser.add_argument(
        "--output",
        type=str,
        choices=["text", "json"],
        default="text",
        help="Output format"
    )
    parser.add_argument(
        "--generate-daily",
        type=str,
        metavar="DATE",
        help="Generate daily aggregate for a specific date (YYYY-MM-DD)"
    )
    parser.add_argument(
        "--logs-path",
        type=str,
        help="Path to logs/hooks directory"
    )

    args = parser.parse_args()

    logs_path = Path(args.logs_path) if args.logs_path else None
    analyzer = HookLogAnalyzer(logs_path)

    # 日次集計生成モード
    if args.generate_daily:
        date = datetime.strptime(args.generate_daily, "%Y-%m-%d")
        output_file = analyzer.save_daily_aggregate(date)
        print(f"Daily aggregate saved to: {output_file}")
        return

    # 日付範囲の決定
    if args.date:
        start_date = datetime.strptime(args.date, "%Y-%m-%d")
        end_date = start_date.replace(hour=23, minute=59, second=59)
    elif args.range:
        start_date, end_date = parse_date_range(args.range)
    else:
        # デフォルト: 今日
        start_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        end_date = datetime.now()

    # 分析実行
    results = {}

    if args.metric in ("errors", "all"):
        results["errors"] = analyzer.analyze_errors(start_date, end_date)

    if args.metric in ("performance", "all"):
        results["performance"] = analyzer.analyze_performance(start_date, end_date)

    if args.metric in ("alerts", "all"):
        results["alerts"] = analyzer.analyze_alerts(start_date, end_date)

    # 出力
    if args.metric != "all":
        output_data = results[args.metric]
    else:
        output_data = results

    print(format_output(output_data, args.output))


if __name__ == "__main__":
    main()
