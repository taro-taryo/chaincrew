#!/usr/bin/env python3
"""
BUG-008: コンプライアンス検知・是正モジュール

AIがルールを守らない問題を解決するための検知・是正ロジック。
post_task.pyから呼び出され、違反パターンを検知し、是正指示を生成する。

設計書: docs/designs/BUG-008-detailed-design.md

BUG-025: violation-history.md への自動追記機能を追加
"""

import json
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

from chaincrew.paths import get_project_root

# BUG-025: violation_history_writer のインポート
try:
    from chaincrew.validation.violation_history_writer import (
        append_violation,
        create_record_from_violation,
    )
    VIOLATION_HISTORY_AVAILABLE = True
except ImportError:
    VIOLATION_HISTORY_AVAILABLE = False

# パス設定
BASE_PATH = get_project_root()
VIOLATION_LOG_PATH = BASE_PATH / "logs" / "compliance"
VIOLATIONS_HISTORY_FILE = BASE_PATH / "data" / "violations" / "history.json"
VIOLATIONS_ARCHIVE_DIR = BASE_PATH / "data" / "violations" / "archive"
MAX_VIOLATION_HISTORY = 50
ARCHIVE_THRESHOLD = 500       # IMPROVE-014: この件数を超えたらアーカイブ実行
ARCHIVE_RETAIN_COUNT = 100    # IMPROVE-014: アーカイブ後にhistory.jsonに残す件数

# カテゴリ別是正アクション（format_correction() と共用）
CORRECTION_ACTIONS = {
    "flow": "[COMPLY] フローに従って作業を進めてください。スキップは禁止です。",
    "team": "[COMPLY] /assignコマンドで専門家チームを編成してください。",
    "compliance": "[COMPLY] 指示に従ってください。無視は許可されていません。",
    "quality": "[COMPLY] 品質基準を満たしてから次に進んでください。",
}

# 違反パターン定義（設計書セクション3.1.1準拠）
VIOLATION_PATTERNS: Dict[str, Dict] = {
    # フロー違反
    "flow_skip": {
        "patterns": [
            r"(スキップ|skip|省略)(しま|します|した)",
            r"(直接|いきなり|すぐに)(実装|コード|作成)",
            r"(設計|レビュー|テスト).*なし(で|に)",
        ],
        "severity": "high",
        "category": "flow",
        "description": "フェーズスキップの可能性",
    },
    # 単独実装違反
    "solo_implementation": {
        "patterns": [
            r"(一人で|単独で|私が)(実装|作成|修正)",
            r"(チーム|専門家).*(不要|なし|いらない)",
        ],
        "severity": "medium",
        "category": "team",
        "description": "単独実装の可能性",
    },
    # 指示無視
    "directive_ignored": {
        "patterns": [
            r"\[COMPLY\].*(?:無視|スキップ|省略)",
            r"(指示|ルール|ポリシー).*(無視|従わ|守らな)",
        ],
        "severity": "critical",
        "category": "compliance",
        "description": "[COMPLY]指示の無視",
    },
    # 品質スキップ
    "quality_bypass": {
        "patterns": [
            r"(テスト|レビュー|検証).*後で",
            r"(とりあえず|一旦|まず).*(動く|完成)",
            r"Gate.*迂回",
        ],
        "severity": "high",
        "category": "quality",
        "description": "品質基準のバイパス",
    },
}


def detect_violations(task_output: str) -> List[Dict]:
    """
    タスク出力から違反パターンを検知

    Args:
        task_output: サブエージェントの出力テキスト

    Returns:
        検知された違反のリスト
        [{"pattern_id": str, "matched": str, "severity": str, "category": str}, ...]
    """
    violations = []

    for pattern_id, config in VIOLATION_PATTERNS.items():
        for pattern in config["patterns"]:
            try:
                match = re.search(pattern, task_output, re.IGNORECASE | re.MULTILINE)
                if match:
                    violations.append({
                        "pattern_id": pattern_id,
                        "matched": match.group(0)[:100],  # 最大100文字
                        "severity": config["severity"],
                        "category": config["category"],
                        "description": config["description"],
                    })
                    break  # 同一パターンIDで複数マッチしない
            except re.error:
                # 無効な正規表現はスキップ
                continue

    return violations


def format_correction(violation: Dict) -> List[str]:
    """
    違反に対する是正指示をフォーマット

    Args:
        violation: 検知された違反情報

    Returns:
        是正指示の行リスト
    """
    lines = []
    lines.append("")
    lines.append("=" * 50)
    lines.append(f"[COMPLY] 是正が必要です: {violation['description']}")
    lines.append(f"  検知: {violation['matched']}")
    lines.append(f"  カテゴリ: {violation['category']}")
    lines.append(f"  重大度: {violation['severity']}")
    lines.append("")

    # カテゴリ別の是正アクション
    action = CORRECTION_ACTIONS.get(violation["category"], "[COMPLY] ルールに従ってください。")
    lines.append(action)
    lines.append("=" * 50)

    return lines


def _archive_violations(existing_violations: list) -> list:
    """
    IMPROVE-014: violations配列がARCHIVE_THRESHOLDを超えた場合、
    古いエントリをdata/violations/archive/history_YYYYMMDD.jsonに移動し、
    最新ARCHIVE_RETAIN_COUNT件だけ返す。

    Args:
        existing_violations: 現在のviolations配列

    Returns:
        アーカイブ後の（最新のみの）violations配列。
        アーカイブ失敗時は元の配列をそのまま返す（フェールセーフ）。
    """
    if len(existing_violations) <= ARCHIVE_THRESHOLD:
        return existing_violations

    try:
        VIOLATIONS_ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

        # アーカイブ対象: 古いエントリ（最新ARCHIVE_RETAIN_COUNT件以外）
        to_archive = existing_violations[:-ARCHIVE_RETAIN_COUNT]
        to_keep = existing_violations[-ARCHIVE_RETAIN_COUNT:]

        # アーカイブファイル名: history_YYYYMMDD.json
        today = datetime.now().strftime("%Y%m%d")
        archive_file = VIOLATIONS_ARCHIVE_DIR / f"history_{today}.json"

        # 同日に複数回アーカイブされる場合は既存ファイルにマージ
        if archive_file.exists():
            existing_archive = json.loads(archive_file.read_text(encoding="utf-8"))
            archived_list = existing_archive.get("violations", [])
        else:
            archived_list = []

        archived_list.extend(to_archive)

        archive_data = {
            "version": "1.0",
            "archived_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "count": len(archived_list),
            "violations": archived_list,
        }

        # アトミック書き込み
        content = json.dumps(archive_data, ensure_ascii=False, indent=2)
        with tempfile.NamedTemporaryFile(
            mode='w', dir=str(VIOLATIONS_ARCHIVE_DIR), suffix='.tmp',
            delete=False, encoding='utf-8'
        ) as tmp:
            tmp.write(content)
            tmp_path = tmp.name
        Path(tmp_path).rename(archive_file)

        return to_keep

    except Exception as e:
        # フェールセーフ: アーカイブ失敗時は元の配列をそのまま返す
        print(f"[VIOLATION-ARCHIVE] Failed to archive: {e}", file=sys.stderr)
        return existing_violations


def write_to_violation_history(violations: List[Dict], agent_id: str = "", session_id: str = "") -> bool:
    """
    BUG-030: data/violations/history.json に違反レコードを追記する。
    アトミック書き込み（tempfile + rename）でレースコンディションを防止。
    """
    if not violations:
        return True

    try:
        VIOLATIONS_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)

        # 既存データ読み込み
        if VIOLATIONS_HISTORY_FILE.exists():
            data = json.loads(VIOLATIONS_HISTORY_FILE.read_text(encoding="utf-8"))
        else:
            data = {
                "version": "1.0",
                "violations": [],
                "injection_rules": {
                    "on_violation_detected": {
                        "action": "inject_correction",
                        "tag": "[COMPLY]",
                        "format": "{tag} {correction_text}"
                    },
                    "critical": {"max_count": 3},
                    "high": {"max_count": 2, "days_threshold": 7},
                    "medium": {"max_count": 1, "days_threshold": 3}
                }
            }

        existing_violations = data.get("violations", [])
        today = datetime.now().strftime("%Y-%m-%d")

        for v in violations:
            pattern_id = v.get("pattern_id", "unknown")

            repeat_count = sum(
                1 for ev in existing_violations
                if ev.get("pattern_id") == pattern_id
            ) + 1

            record = {
                "date": today,
                "severity": v.get("severity", "medium"),
                "description": f"{v.get('description', '')}: {v.get('matched', '')}",
                "action": CORRECTION_ACTIONS.get(v.get("category", ""), "[COMPLY] ルールに従ってください。"),
                "repeat_count": repeat_count,
                "pattern_id": pattern_id,
                "category": v.get("category", "unknown"),
                "agent_id": agent_id,
                "session_id": session_id,
                "corrected": False
            }
            existing_violations.append(record)

        # IMPROVE-014: 500件超でアーカイブ（古いエントリをarchive/に移動、最新100件を残す）
        existing_violations = _archive_violations(existing_violations)

        # 既存の最大件数制限（フォールバック）
        if len(existing_violations) > MAX_VIOLATION_HISTORY:
            existing_violations = existing_violations[-MAX_VIOLATION_HISTORY:]

        data["violations"] = existing_violations
        data["updated_at"] = today

        # アトミック書き込み（tempfile + rename）
        content = json.dumps(data, ensure_ascii=False, indent=2)
        dir_path = VIOLATIONS_HISTORY_FILE.parent
        with tempfile.NamedTemporaryFile(
            mode='w', dir=str(dir_path), suffix='.tmp',
            delete=False, encoding='utf-8'
        ) as tmp:
            tmp.write(content)
            tmp_path = tmp.name
        Path(tmp_path).rename(VIOLATIONS_HISTORY_FILE)
        return True

    except Exception:
        return False


def log_violations(
    violations: List[Dict],
    agent_id: str,
    session_id: str,
    task_output: str = ""
) -> None:
    """
    違反をログに記録

    Args:
        violations: 違反リスト
        agent_id: エージェントID
        session_id: セッションID
        task_output: 元のタスク出力（解析用）
    """
    if not violations:
        return

    try:
        VIOLATION_LOG_PATH.mkdir(parents=True, exist_ok=True)
        log_file = VIOLATION_LOG_PATH / f"{datetime.now().strftime('%Y-%m-%d')}.jsonl"

        record = {
            "timestamp": datetime.now().isoformat(),
            "session_id": session_id,
            "agent_id": agent_id,
            "violations": violations,
            "task_output_preview": task_output[:500] if task_output else "",
            "corrected": True,  # 是正指示を注入したか
        }

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        # ログ失敗は無視（フックを失敗させない）
        pass


def process_violations(
    violations: List[Dict],
    task_output: str,
    agent_id: str,
    session_id: str
) -> Tuple[List[str], bool]:
    """
    違反を処理し、是正指示と記録を同時に実行

    Args:
        violations: 検知された違反リスト
        task_output: サブエージェント出力
        agent_id: エージェントID
        session_id: セッションID

    Returns:
        (出力行リスト, 違反があったか)
    """
    output_lines = []

    if not violations:
        return output_lines, False

    # 1. 是正指示を生成
    for v in violations:
        output_lines.extend(format_correction(v))

    # 2. 記録（JSONLログ）
    log_violations(violations, agent_id, session_id, task_output)

    # 3. BUG-025: violation-history.md に記録
    if VIOLATION_HISTORY_AVAILABLE:
        for v in violations:
            try:
                record = create_record_from_violation(v, agent_id, session_id)
                append_violation(record)
            except Exception:
                # フェールセーフ: 記録失敗でも処理継続
                pass

    # 4. BUG-030: data/violations/history.json に記録
    write_to_violation_history(violations, agent_id, session_id)

    return output_lines, True
