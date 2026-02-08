#!/usr/bin/env python3
"""
設計決定検出・記録モジュール

Claude Codeセッション中の設計決定を自動検出し、記録する。

検出対象:
- アーキテクチャ決定（技術選定、構造変更）
- ルール制定（新規ルール、ルール変更）
- インターフェース定義（API設計、データ構造）
- 命名規則（ファイル名、変数名の規則）
- フロー定義（ワークフロー、プロセス定義）

使用方法:
    from decision_detector import detect_decisions, record_decision, get_today_decisions

    # テキストから設計決定を検出
    decisions = detect_decisions(text, source="task:system-design-architect")

    # 決定を記録
    for decision in decisions:
        record_decision(decision)

    # 今日の決定を取得
    today = get_today_decisions()

設計書: /docs/designs/decision-auto-record-design.md
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Optional

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
DECISIONS_PATH = BASE_PATH / "data" / "decisions"


# 設計決定検出パターン
DECISION_PATTERNS = {
    # アーキテクチャ決定
    "architecture": [
        r"(?:設計|アーキテクチャ|構造)(?:を|は).*(?:決定|採用|選定)",
        r"(?:技術|ライブラリ|フレームワーク)(?:を|は).*(?:使用|採用|導入)",
        r"(?:方式|アプローチ|パターン)(?:を|は).*(?:採用|適用)",
        r"(?:decided|chose|selected).*(?:architecture|design|approach)",
    ],
    # ルール制定
    "rule": [
        r"(?:ルール|規則|ポリシー)(?:を|は).*(?:制定|設定|定義|追加)",
        r"(?:禁止|許可|必須)(?:とする|にする)",
        r"(?:〜してはならない|〜すること|〜しなければならない)",
        r"(?:must|should|shall)(?:\s+not)?.*(?:rule|policy)",
    ],
    # インターフェース定義
    "interface": [
        r"(?:インターフェース|API|スキーマ)(?:を|は).*(?:定義|設計)",
        r"(?:入力|出力|パラメータ)(?:形式|フォーマット)(?:を|は)",
        r"(?:データ構造|モデル)(?:を|は).*(?:定義|設計)",
        r"(?:interface|schema|API).*(?:defined|designed)",
    ],
    # 命名規則
    "naming": [
        r"(?:命名|ネーミング|名前)(?:規則|ルール|規約)",
        r"(?:ファイル名|変数名|関数名)(?:は|を).*(?:とする|にする)",
        r"(?:prefix|suffix|naming).*(?:convention|rule)",
    ],
    # フロー定義
    "flow": [
        r"(?:フロー|ワークフロー|プロセス)(?:を|は).*(?:定義|設計|決定)",
        r"(?:手順|ステップ|段階)(?:を|は).*(?:定義|設定)",
        r"(?:workflow|process|flow).*(?:defined|designed)",
    ],
    # 設計変更
    "change": [
        r"(?:設計|仕様|実装)(?:を|は).*(?:変更|修正|更新)",
        r"(?:既存の|従来の).*(?:を|は).*(?:廃止|置換|移行)",
        r"(?:changed|modified|updated).*(?:design|specification)",
    ],
}

# 明示的な設計決定マーカー（高信頼度）
EXPLICIT_MARKERS = [
    r"\[DECISION\]",
    r"\[設計決定\]",
    r"【決定】",
    r"決定事項[:：]",
    r"設計方針[:：]",
    r"採用理由[:：]",
    r"Design Decision[:：]",
]

# 除外パターン（誤検知防止）
EXCLUSION_PATTERNS = [
    r"(?:検討中|未決定|要確認|TBD)",
    r"(?:案として|候補として|提案として)",
    r"(?:もし|仮に|場合は)",
    r"(?:質問|確認したい)",
]


def detect_decisions(
    text: str,
    source: str = "unknown",
    context: Dict[str, Any] = None
) -> List[Dict[str, Any]]:
    """
    テキストから設計決定を検出

    Args:
        text: 検出対象テキスト
        source: 検出元（例: "task:system-design-architect", "conversation"）
        context: 追加コンテキスト情報

    Returns:
        検出された設計決定のリスト
    """
    if not text or len(text.strip()) < 20:
        return []

    decisions = []
    lines = text.split('\n')

    # 除外パターンチェック
    for pattern in EXCLUSION_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            # 除外パターンが含まれていても、明示的マーカーがあれば処理続行
            has_explicit = any(re.search(m, text) for m in EXPLICIT_MARKERS)
            if not has_explicit:
                return []

    # 明示的マーカー検出（高信頼度）
    for marker in EXPLICIT_MARKERS:
        matches = list(re.finditer(marker, text))
        for match in matches:
            # マーカー周辺のテキストを抽出
            start = match.start()
            # 次の行末または最大200文字まで
            end = min(start + 200, len(text))
            newline_pos = text.find('\n', start)
            if newline_pos != -1 and newline_pos < end:
                # 次の行も含める（決定内容が次行にある場合）
                next_newline = text.find('\n', newline_pos + 1)
                if next_newline != -1:
                    end = next_newline
                else:
                    end = min(start + 200, len(text))

            decision_text = text[start:end].strip()
            if len(decision_text) > 10:
                decisions.append({
                    "type": "explicit",
                    "confidence": 0.95,
                    "text": decision_text[:300],
                    "source": source,
                    "marker": marker,
                })

    # パターンベース検出（中信頼度）
    for category, patterns in DECISION_PATTERNS.items():
        for pattern in patterns:
            matches = list(re.finditer(pattern, text, re.IGNORECASE | re.MULTILINE))
            for match in matches:
                # 既に検出済みの位置と重複していないかチェック
                is_duplicate = any(
                    abs(match.start() - d.get("_position", -1000)) < 50
                    for d in decisions
                )
                if is_duplicate:
                    continue

                # マッチ周辺の文を抽出
                line_start = text.rfind('\n', 0, match.start()) + 1
                line_end = text.find('\n', match.end())
                if line_end == -1:
                    line_end = len(text)

                decision_text = text[line_start:line_end].strip()

                # 短すぎる場合は前後の文脈も含める
                if len(decision_text) < 30:
                    prev_line_start = text.rfind('\n', 0, line_start - 1) + 1
                    decision_text = text[prev_line_start:line_end].strip()

                if len(decision_text) > 15:
                    decisions.append({
                        "type": category,
                        "confidence": 0.7,
                        "text": decision_text[:300],
                        "source": source,
                        "pattern": pattern,
                        "_position": match.start(),
                    })

    # 重複除去（テキストの類似度で判定）
    unique_decisions = []
    seen_texts = set()
    for d in decisions:
        text_key = d["text"][:50].lower()
        if text_key not in seen_texts:
            seen_texts.add(text_key)
            # 内部用フィールドを削除
            d.pop("_position", None)
            unique_decisions.append(d)

    return unique_decisions


def record_decision(decision: Dict[str, Any]) -> Optional[str]:
    """
    設計決定を記録ファイルに保存

    Args:
        decision: 設計決定データ
            - type: 決定種別
            - confidence: 信頼度
            - text: 決定内容テキスト
            - source: 検出元

    Returns:
        記録ID（成功時）、None（失敗時）
    """
    DECISIONS_PATH.mkdir(parents=True, exist_ok=True)

    today = datetime.now().strftime("%Y-%m-%d")
    file_path = DECISIONS_PATH / f"{today}.json"

    # 既存データ読み込み
    if file_path.exists():
        try:
            data = json.loads(file_path.read_text(encoding='utf-8'))
        except (json.JSONDecodeError, IOError):
            data = {"date": today, "decisions": []}
    else:
        data = {"date": today, "decisions": []}

    # 重複チェック（同じテキストは記録しない）
    existing_texts = {d.get("text", "")[:50] for d in data.get("decisions", [])}
    if decision.get("text", "")[:50] in existing_texts:
        return None

    # 決定データを整形
    decision_id = f"DEC-{today.replace('-', '')}-{len(data['decisions']) + 1:03d}"
    record = {
        "id": decision_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "type": decision.get("type", "unknown"),
        "confidence": decision.get("confidence", 0.5),
        "text": decision.get("text", ""),
        "source": decision.get("source", "unknown"),
        "reviewed": False,  # 人間によるレビュー済みフラグ
    }

    # オプションフィールド
    if "marker" in decision:
        record["marker"] = decision["marker"]
    if "pattern" in decision:
        record["pattern"] = decision["pattern"]

    data["decisions"].append(record)
    data["last_updated"] = datetime.now(timezone.utc).isoformat()

    # 保存
    try:
        file_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )
        return decision_id
    except IOError:
        return None


def get_today_decisions() -> List[Dict[str, Any]]:
    """
    今日の設計決定を取得

    Returns:
        今日の設計決定リスト
    """
    today = datetime.now().strftime("%Y-%m-%d")
    file_path = DECISIONS_PATH / f"{today}.json"

    if not file_path.exists():
        return []

    try:
        data = json.loads(file_path.read_text(encoding='utf-8'))
        return data.get("decisions", [])
    except (json.JSONDecodeError, IOError):
        return []


def get_decisions_summary(date: str = None) -> Dict[str, Any]:
    """
    設計決定のサマリーを取得

    Args:
        date: 対象日（YYYY-MM-DD形式）、Noneなら今日

    Returns:
        サマリー情報
    """
    if date is None:
        date = datetime.now().strftime("%Y-%m-%d")

    file_path = DECISIONS_PATH / f"{date}.json"

    if not file_path.exists():
        return {
            "date": date,
            "total": 0,
            "by_type": {},
            "high_confidence": 0,
            "reviewed": 0,
        }

    try:
        data = json.loads(file_path.read_text(encoding='utf-8'))
        decisions = data.get("decisions", [])

        by_type = {}
        high_confidence = 0
        reviewed = 0

        for d in decisions:
            # 種別カウント
            dtype = d.get("type", "unknown")
            by_type[dtype] = by_type.get(dtype, 0) + 1

            # 高信頼度カウント
            if d.get("confidence", 0) >= 0.8:
                high_confidence += 1

            # レビュー済みカウント
            if d.get("reviewed", False):
                reviewed += 1

        return {
            "date": date,
            "total": len(decisions),
            "by_type": by_type,
            "high_confidence": high_confidence,
            "reviewed": reviewed,
        }

    except (json.JSONDecodeError, IOError):
        return {
            "date": date,
            "total": 0,
            "by_type": {},
            "high_confidence": 0,
            "reviewed": 0,
        }


def format_decisions_for_context(decisions: List[Dict[str, Any]], max_items: int = 5) -> List[str]:
    """
    設計決定をコンテキスト注入用にフォーマット

    Args:
        decisions: 設計決定リスト
        max_items: 表示最大件数

    Returns:
        フォーマット済み行リスト
    """
    if not decisions:
        return []

    lines = ["[TODAY_DECISIONS]"]

    # 高信頼度順にソート
    sorted_decisions = sorted(
        decisions,
        key=lambda d: d.get("confidence", 0),
        reverse=True
    )[:max_items]

    for d in sorted_decisions:
        dtype = d.get("type", "?")
        text = d.get("text", "")[:60]
        if len(d.get("text", "")) > 60:
            text += "..."
        conf = d.get("confidence", 0)
        lines.append(f"  [{dtype}] {text} (conf:{conf:.0%})")

    if len(decisions) > max_items:
        lines.append(f"  ... 他{len(decisions) - max_items}件")

    return lines


if __name__ == "__main__":
    # テスト実行
    print("Decision Detector Test")
    print("=" * 50)

    test_text = """
    ## 設計決定

    [DECISION] post_task.pyを拡張して設計決定を検出する方式を採用。
    理由: Task出力から設計決定を検出するのが最も効果的。

    記録場所はdata/decisions/YYYY-MM-DD.jsonとする。
    日付別JSONで検索・集計が容易になる。

    アーキテクチャは既存のhook_loggerパターンを踏襲する。
    """

    decisions = detect_decisions(test_text, source="test")
    print(f"Detected {len(decisions)} decisions:")
    for d in decisions:
        print(f"  - [{d['type']}] {d['text'][:50]}... (conf: {d['confidence']:.0%})")

    # 記録テスト
    for d in decisions:
        record_id = record_decision(d)
        if record_id:
            print(f"  Recorded: {record_id}")

    # サマリーテスト
    summary = get_decisions_summary()
    print(f"\nToday's summary: {summary}")
