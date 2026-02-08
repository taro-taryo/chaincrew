#!/usr/bin/env python3
"""
sdk_checker.py - SDKインストール状態チェックモジュール

IMPROVE-004: SDKインストール状態の記録と検証

機能:
1. SDK利用可否のチェック
2. チェック結果の記録
3. インポート失敗時のバグチケット自動作成
4. フォールバック発生時の警告

Usage:
    from sdk_checker import check_all_sdks, format_sdk_status

    # セッション開始時に全SDKをチェック
    result = check_all_sdks()
    lines = format_sdk_status(result)
    for line in lines:
        print(line)
"""

import importlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
DATA_PATH = BASE_PATH / "data"
SDK_FAILURES_DIR = DATA_PATH / "sdk_failures"
BUG_REPORTS_DIR = DATA_PATH / "bugs"


# SDK定義
# critical=True のSDKが利用不可の場合は警告を強化
SDK_DEFINITIONS = [
    {
        "name": "anthropic",
        "import_name": "anthropic",
        "description": "Anthropic Claude API SDK",
        "critical": True,
        "install_cmd": "pip install anthropic",
    },
    {
        "name": "openai",
        "import_name": "openai",
        "description": "OpenAI API SDK",
        "critical": False,
        "install_cmd": "pip install openai",
    },
    {
        "name": "requests",
        "import_name": "requests",
        "description": "HTTP library",
        "critical": False,
        "install_cmd": "pip install requests",
    },
    {
        "name": "pydantic",
        "import_name": "pydantic",
        "description": "Data validation library",
        "critical": False,
        "install_cmd": "pip install pydantic",
    },
    {
        "name": "pytest",
        "import_name": "pytest",
        "description": "Testing framework",
        "critical": False,
        "install_cmd": "pip install pytest",
    },
]


def check_sdk_availability(name: str, import_name: str) -> Dict[str, Any]:
    """
    単一SDKの利用可否をチェック

    Args:
        name: SDK名（表示用）
        import_name: インポート名

    Returns:
        チェック結果の辞書
    """
    result = {
        "name": name,
        "import_name": import_name,
        "available": False,
        "version": None,
        "error": None,
        "checked_at": datetime.now().isoformat(),
    }

    try:
        module = importlib.import_module(import_name)
        result["available"] = True

        # バージョン取得を試みる
        if hasattr(module, "__version__"):
            result["version"] = module.__version__
        elif hasattr(module, "VERSION"):
            result["version"] = str(module.VERSION)

    except ImportError as e:
        result["error"] = str(e)
    except Exception as e:
        result["error"] = f"Unexpected error: {str(e)}"

    return result


def check_all_sdks() -> Dict[str, Any]:
    """
    全SDKの利用可否をチェック

    Returns:
        チェック結果と統計
    """
    results = []
    available_count = 0
    unavailable_count = 0
    critical_missing = 0

    for sdk_def in SDK_DEFINITIONS:
        result = check_sdk_availability(sdk_def["name"], sdk_def["import_name"])
        result["critical"] = sdk_def.get("critical", False)
        result["description"] = sdk_def.get("description", "")
        result["install_cmd"] = sdk_def.get("install_cmd", "")

        if result["available"]:
            available_count += 1
        else:
            unavailable_count += 1
            if result["critical"]:
                critical_missing += 1

        results.append(result)

    return {
        "results": results,
        "summary": {
            "total": len(results),
            "available": available_count,
            "unavailable": unavailable_count,
            "critical_missing": critical_missing,
            "checked_at": datetime.now().isoformat(),
        }
    }


def format_sdk_status(check_result: Dict[str, Any]) -> List[str]:
    """
    チェック結果をフォーマット

    Args:
        check_result: check_all_sdks()の結果

    Returns:
        表示用文字列のリスト
    """
    lines = []
    summary = check_result.get("summary", {})
    results = check_result.get("results", [])

    # クリティカルな問題があれば警告
    if summary.get("critical_missing", 0) > 0:
        lines.append("")
        lines.append("[SDK-CRITICAL] 重要なSDKがインストールされていません")
        lines.append("")

        for result in results:
            if not result["available"] and result.get("critical"):
                lines.append(f"  ❌ {result['name']}: {result.get('error', 'Not available')}")
                if result.get("install_cmd"):
                    lines.append(f"     インストール: {result['install_cmd']}")
                lines.append("")

        lines.append("[ACTION REQUIRED]")
        lines.append("  上記のSDKをインストールしてください。")
        lines.append("  または setup.sh を再実行してください。")
        lines.append("")

    # 非クリティカルな欠落があれば情報として表示
    elif summary.get("unavailable", 0) > 0:
        lines.append("")
        lines.append("[SDK-INFO] 一部のSDKが利用できません（非クリティカル）")

        for result in results:
            if not result["available"] and not result.get("critical"):
                lines.append(f"  ⚠️ {result['name']}: {result.get('description', '')}")

        lines.append("")

    return lines


def record_sdk_failure(
    sdk_name: str,
    error: str,
    critical: bool,
    data_dir: Path = None
) -> bool:
    """
    SDK失敗を記録

    Args:
        sdk_name: SDK名
        error: エラーメッセージ
        critical: クリティカルか
        data_dir: データディレクトリ（テスト用）

    Returns:
        記録成功したか
    """
    try:
        failures_dir = (data_dir / "sdk_failures") if data_dir else SDK_FAILURES_DIR
        failures_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_path = failures_dir / f"{sdk_name}_{timestamp}.json"

        record = {
            "sdk_name": sdk_name,
            "error": error,
            "critical": critical,
            "timestamp": datetime.now().isoformat(),
            "python_version": sys.version,
            "cwd": os.getcwd(),
        }

        file_path.write_text(
            json.dumps(record, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        # クリティカルな失敗はバグレポートも作成
        if critical:
            _create_bug_report(sdk_name, error, data_dir)

        return True

    except Exception:
        return False


def _create_bug_report(sdk_name: str, error: str, data_dir: Path = None) -> bool:
    """
    バグレポートを自動作成

    Args:
        sdk_name: SDK名
        error: エラーメッセージ
        data_dir: データディレクトリ（テスト用）

    Returns:
        作成成功したか
    """
    try:
        bugs_dir = (data_dir / "bugs") if data_dir else BUG_REPORTS_DIR
        bugs_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        bug_id = f"SDK-{sdk_name.upper()}-{timestamp}"
        file_path = bugs_dir / f"{bug_id}.json"

        report = {
            "bug_id": bug_id,
            "type": "sdk_import_failure",
            "sdk_name": sdk_name,
            "error": error,
            "severity": "critical",
            "status": "new",
            "created_at": datetime.now().isoformat(),
            "description": f"SDK '{sdk_name}' のインポートに失敗しました。",
            "suggested_fix": f"run: pip install {sdk_name}",
            "auto_generated": True,
        }

        file_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

        return True

    except Exception:
        return False


def get_sdk_status_summary() -> str:
    """
    SDK状態のサマリーを取得（1行）

    Returns:
        サマリー文字列
    """
    result = check_all_sdks()
    summary = result["summary"]

    if summary["critical_missing"] > 0:
        return f"[SDK] CRITICAL: {summary['critical_missing']}件のクリティカルSDKが不足"
    elif summary["unavailable"] > 0:
        return f"[SDK] {summary['available']}/{summary['total']} available"
    else:
        return f"[SDK] All {summary['total']} SDKs available"


def run_sdk_check_and_record() -> List[str]:
    """
    SDKチェックを実行し、失敗を記録して結果を返す

    session_start.pyから呼び出される統合関数。

    Returns:
        表示用メッセージのリスト
    """
    output_lines = []

    # 全SDKチェック
    check_result = check_all_sdks()

    # 失敗を記録
    for result in check_result["results"]:
        if not result["available"]:
            record_sdk_failure(
                sdk_name=result["name"],
                error=result.get("error", "Unknown error"),
                critical=result.get("critical", False)
            )

    # フォーマット
    status_lines = format_sdk_status(check_result)
    if status_lines:
        output_lines.extend(status_lines)

    return output_lines


# ========================================
# CLI
# ========================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="SDK Checker CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # check コマンド
    check_parser = subparsers.add_parser("check", help="Check all SDKs")

    # status コマンド
    status_parser = subparsers.add_parser("status", help="Show SDK status summary")

    # list コマンド
    list_parser = subparsers.add_parser("list", help="List SDK definitions")

    args = parser.parse_args()

    if args.command == "check":
        result = check_all_sdks()
        print(f"SDK Check Results ({result['summary']['checked_at']})")
        print("=" * 50)

        for r in result["results"]:
            status = "✅" if r["available"] else "❌"
            version = f" (v{r['version']})" if r.get("version") else ""
            critical = " [CRITICAL]" if r.get("critical") else ""
            print(f"{status} {r['name']}{version}{critical}")
            if not r["available"] and r.get("error"):
                print(f"   Error: {r['error']}")

        print()
        print(f"Summary: {result['summary']['available']}/{result['summary']['total']} available")
        if result["summary"]["critical_missing"] > 0:
            print(f"WARNING: {result['summary']['critical_missing']} critical SDKs missing!")

    elif args.command == "status":
        print(get_sdk_status_summary())

    elif args.command == "list":
        print("Defined SDKs:")
        for sdk in SDK_DEFINITIONS:
            critical = "[CRITICAL]" if sdk.get("critical") else ""
            print(f"  - {sdk['name']}: {sdk['description']} {critical}")

    else:
        parser.print_help()
