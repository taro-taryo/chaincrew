#!/usr/bin/env python3
"""
test_sdk_checker.py - SDKインストール状態チェックのテスト
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from unittest.mock import patch, MagicMock

import pytest

# モジュールパスを追加
HOOK_DIR = Path(__file__).parent.parent.parent / "src" / "chaincrew" / "hooks"
sys.path.insert(0, str(HOOK_DIR))

from sdk_checker import (
    SDK_DEFINITIONS,
    check_sdk_availability,
    check_all_sdks,
    format_sdk_status,
    record_sdk_failure,
    get_sdk_status_summary,
)


class TestSDKDefinitions:
    """SDK定義テスト"""

    def test_definitions_exist(self):
        """SDK定義が存在する"""
        assert len(SDK_DEFINITIONS) > 0

    def test_each_definition_has_required_fields(self):
        """各定義に必須フィールドがある"""
        required_fields = ["name", "import_name", "description", "critical"]
        for sdk in SDK_DEFINITIONS:
            for field in required_fields:
                assert field in sdk, f"{sdk.get('name', 'unknown')} missing {field}"

    def test_anthropic_sdk_defined(self):
        """Anthropic SDKが定義されている"""
        sdk_names = [s["name"] for s in SDK_DEFINITIONS]
        assert "anthropic" in sdk_names


class TestCheckSDKAvailability:
    """SDK利用可否チェックテスト"""

    def test_check_existing_module(self):
        """存在するモジュールのチェック"""
        result = check_sdk_availability("json", "json")

        assert result["name"] == "json"
        assert result["available"] is True
        assert result["error"] is None

    def test_check_nonexistent_module(self):
        """存在しないモジュールのチェック"""
        result = check_sdk_availability("nonexistent_sdk_12345", "nonexistent_sdk_12345")

        assert result["available"] is False
        assert result["error"] is not None

    def test_check_result_has_timestamp(self):
        """結果にタイムスタンプが含まれる"""
        result = check_sdk_availability("json", "json")

        assert "checked_at" in result
        datetime.fromisoformat(result["checked_at"])

    def test_check_result_has_version_for_available(self):
        """利用可能な場合バージョン情報が含まれる"""
        result = check_sdk_availability("json", "json")

        assert result["available"] is True
        # jsonモジュールはバージョンがないのでNoneでもOK


class TestCheckAllSDKs:
    """全SDK一括チェックテスト"""

    def test_returns_dict(self):
        """辞書を返す"""
        result = check_all_sdks()

        assert isinstance(result, dict)
        assert "results" in result
        assert "summary" in result

    def test_summary_has_counts(self):
        """サマリーにカウントが含まれる"""
        result = check_all_sdks()
        summary = result["summary"]

        assert "total" in summary
        assert "available" in summary
        assert "unavailable" in summary
        assert "critical_missing" in summary

    def test_results_contains_all_definitions(self):
        """結果に全定義が含まれる"""
        result = check_all_sdks()

        assert len(result["results"]) == len(SDK_DEFINITIONS)


class TestFormatSDKStatus:
    """SDK状態フォーマットテスト"""

    def test_format_all_available(self):
        """全SDK利用可能時のフォーマット"""
        check_result = {
            "results": [
                {"name": "sdk1", "available": True, "version": "1.0.0", "critical": False},
                {"name": "sdk2", "available": True, "version": "2.0.0", "critical": True},
            ],
            "summary": {
                "total": 2,
                "available": 2,
                "unavailable": 0,
                "critical_missing": 0,
            }
        }

        lines = format_sdk_status(check_result)

        # 全て利用可能なら空リスト（警告なし）
        assert len(lines) == 0

    def test_format_critical_missing(self):
        """クリティカルSDK不足時のフォーマット"""
        check_result = {
            "results": [
                {"name": "critical_sdk", "available": False, "error": "Not found", "critical": True},
            ],
            "summary": {
                "total": 1,
                "available": 0,
                "unavailable": 1,
                "critical_missing": 1,
            }
        }

        lines = format_sdk_status(check_result)

        assert len(lines) > 0
        assert any("[SDK-CRITICAL]" in line or "critical_sdk" in line for line in lines)

    def test_format_non_critical_missing(self):
        """非クリティカルSDK不足時のフォーマット"""
        check_result = {
            "results": [
                {"name": "optional_sdk", "available": False, "error": "Not found", "critical": False},
            ],
            "summary": {
                "total": 1,
                "available": 0,
                "unavailable": 1,
                "critical_missing": 0,
            }
        }

        lines = format_sdk_status(check_result)

        # 非クリティカルなので警告のみ
        assert not any("[SDK-CRITICAL]" in line for line in lines)


class TestRecordSDKFailure:
    """SDK失敗記録テスト"""

    def test_record_creates_file(self, tmp_path):
        """ファイルが作成される"""
        result = record_sdk_failure(
            sdk_name="test_sdk",
            error="Import error",
            critical=True,
            data_dir=tmp_path
        )

        assert result is True
        # ファイルが作成されたか確認
        sdk_failures_dir = tmp_path / "sdk_failures"
        assert sdk_failures_dir.exists()

    def test_record_contains_required_fields(self, tmp_path):
        """記録に必須フィールドが含まれる"""
        record_sdk_failure(
            sdk_name="test_sdk",
            error="Import error",
            critical=True,
            data_dir=tmp_path
        )

        # ファイルを読み込んで確認
        sdk_failures_dir = tmp_path / "sdk_failures"
        files = list(sdk_failures_dir.glob("*.json"))
        assert len(files) > 0

        content = json.loads(files[0].read_text())
        assert "sdk_name" in content
        assert "error" in content
        assert "critical" in content
        assert "timestamp" in content


class TestGetSDKStatusSummary:
    """SDKステータスサマリーテスト"""

    def test_returns_string(self):
        """文字列を返す"""
        result = get_sdk_status_summary()

        assert isinstance(result, str)

    def test_contains_sdk_info(self):
        """SDK情報が含まれる"""
        result = get_sdk_status_summary()

        # 何らかのSDK情報が含まれる
        assert "SDK" in result or "sdk" in result.lower()


class TestIntegration:
    """統合テスト"""

    def test_full_check_workflow(self, tmp_path):
        """完全なチェックワークフロー"""
        # 1. 全SDKチェック
        check_result = check_all_sdks()
        assert "results" in check_result
        assert "summary" in check_result

        # 2. フォーマット
        lines = format_sdk_status(check_result)
        assert isinstance(lines, list)

        # 3. 失敗があれば記録
        for result in check_result["results"]:
            if not result["available"]:
                recorded = record_sdk_failure(
                    sdk_name=result["name"],
                    error=result.get("error", "Unknown error"),
                    critical=result.get("critical", False),
                    data_dir=tmp_path
                )
                assert recorded is True

    def test_json_sdk_always_available(self):
        """jsonモジュールは常に利用可能"""
        result = check_sdk_availability("json", "json")
        assert result["available"] is True
