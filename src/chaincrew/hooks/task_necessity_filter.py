#!/usr/bin/env python3
"""
task_necessity_filter.py - タスク必要性フィルターモジュール

IMPROVE-001: タスク分解時の要件調査不足改善

機能:
1. Eliminateの観点強化（本当に必要か？）
2. プロジェクト規模を考慮した展開レベル調整
3. 必要性に関する質問生成
4. タスク必要性スコアリング

Usage:
    from task_necessity_filter import evaluate_task_necessity

    result = evaluate_task_necessity(
        task="Create comprehensive documentation",
        context={"scale": "personal", "users": 1}
    )

    if result["recommendation"] == "eliminate":
        # タスクは不要と判断
        ...
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from chaincrew.paths import get_project_root

# パス設定
BASE_PATH = get_project_root()
LOG_DIR = BASE_PATH / "logs" / "task_necessity"


# プロジェクト規模閾値
PROJECT_SCALE_THRESHOLDS = {
    "personal": {
        "max_users": 1,
        "max_subtasks": 3,
        "skip_features": [
            "sso", "saml", "oauth_enterprise", "multi_tenant",
            "audit_logging", "compliance", "sla", "disaster_recovery",
            "load_balancing", "auto_scaling", "comprehensive_docs",
            "multi_region", "enterprise_support",
        ],
        "simplify_features": [
            "documentation", "monitoring", "alerting", "ci_cd",
            "testing_comprehensive", "security_audit",
        ],
    },
    "small_team": {
        "max_users": 10,
        "max_subtasks": 7,
        "skip_features": [
            "sso", "saml", "multi_tenant", "compliance_enterprise",
            "disaster_recovery_full", "multi_region",
        ],
        "simplify_features": [
            "comprehensive_docs", "enterprise_monitoring",
        ],
    },
    "enterprise": {
        "max_users": 10000,
        "max_subtasks": 20,
        "skip_features": [],
        "simplify_features": [],
    },
}


# Eliminate判定用のキーワードマッピング
ELIMINATE_KEYWORDS = {
    "documentation": {
        "patterns": ["documentation", "docs", "manual", "guide", "readme"],
        "personal_eliminate": True,
        "alternatives": ["簡易なREADMEのみ", "コード内コメントで代替"],
    },
    "monitoring": {
        "patterns": ["monitoring", "alerting", "metrics", "observability"],
        "personal_eliminate": True,
        "alternatives": ["シンプルなログ出力のみ", "エラー通知のみ"],
    },
    "multi_region": {
        "patterns": ["multi-region", "multiple regions", "geo-redundant"],
        "personal_eliminate": True,
        "alternatives": ["単一リージョンで運用"],
    },
    "enterprise_auth": {
        "patterns": ["sso", "saml", "oauth enterprise", "ldap"],
        "personal_eliminate": True,
        "alternatives": ["シンプルなパスワード認証", "OAuth (Google/GitHub)"],
    },
    "compliance": {
        "patterns": ["compliance", "audit log", "gdpr", "hipaa", "sox"],
        "personal_eliminate": True,
        "alternatives": ["基本的なログのみ"],
    },
    "scalability": {
        "patterns": ["auto-scaling", "load balancing", "horizontal scaling"],
        "personal_eliminate": True,
        "alternatives": ["固定サイズで運用", "必要時に手動スケール"],
    },
}


# 必須タスクのキーワード（省略不可）
ESSENTIAL_KEYWORDS = [
    "security vulnerability", "critical bug", "data loss",
    "authentication", "authorization", "backup",
    "セキュリティ脆弱性", "重大バグ", "データ損失",
]


def check_eliminate_criteria(task: str, context: Dict[str, Any]) -> Dict[str, Any]:
    """
    Eliminate基準をチェック

    Args:
        task: タスク説明
        context: コンテキスト（scale, users等）

    Returns:
        {
            "can_eliminate": bool,
            "reason": str,
            "alternatives": list,
            "category": str
        }
    """
    result = {
        "can_eliminate": False,
        "reason": "",
        "alternatives": [],
        "category": None,
    }

    task_lower = task.lower()
    scale = context.get("scale", "personal")

    # 必須タスクは省略不可
    for keyword in ESSENTIAL_KEYWORDS:
        if keyword.lower() in task_lower:
            result["reason"] = f"必須タスク（{keyword}）のため省略不可"
            return result

    # Eliminate判定
    for category, config in ELIMINATE_KEYWORDS.items():
        for pattern in config["patterns"]:
            if pattern.lower() in task_lower:
                # personalプロジェクトでは省略可能
                if scale == "personal" and config.get("personal_eliminate", False):
                    result["can_eliminate"] = True
                    result["reason"] = f"{category}はpersonalプロジェクトでは省略可能"
                    result["alternatives"] = config.get("alternatives", [])
                    result["category"] = category
                    return result

                # small_teamでもskip_featuresに含まれていれば省略可能
                scale_config = PROJECT_SCALE_THRESHOLDS.get(scale, {})
                if category in scale_config.get("skip_features", []):
                    result["can_eliminate"] = True
                    result["reason"] = f"{category}は{scale}規模では省略可能"
                    result["alternatives"] = config.get("alternatives", [])
                    result["category"] = category
                    return result

    return result


def check_project_scale_fit(task: str, context: Dict[str, Any]) -> Dict[str, Any]:
    """
    プロジェクト規模への適合性をチェック

    Args:
        task: タスク説明
        context: コンテキスト

    Returns:
        {
            "fits_scale": bool,
            "reason": str,
            "recommended_scale": str
        }
    """
    result = {
        "fits_scale": True,
        "reason": "",
        "recommended_scale": context.get("scale", "personal"),
    }

    task_lower = task.lower()
    scale = context.get("scale", "personal")
    scale_config = PROJECT_SCALE_THRESHOLDS.get(scale, PROJECT_SCALE_THRESHOLDS["personal"])

    # skip_featuresに含まれるキーワードをチェック
    for skip_feature in scale_config.get("skip_features", []):
        # キーワードをスペースで分割してOR検索
        keywords = skip_feature.replace("_", " ").split()
        if all(kw.lower() in task_lower for kw in keywords):
            result["fits_scale"] = False
            result["reason"] = f"'{skip_feature}'は{scale}規模には過剰（overkill）"
            result["recommended_scale"] = "enterprise"
            return result

    # エンタープライズ機能のキーワード
    enterprise_keywords = [
        ("sso", "enterprise"),
        ("saml", "enterprise"),
        ("multi-tenant", "enterprise"),
        ("compliance", "enterprise"),
        ("audit log", "small_team"),
    ]

    for keyword, min_scale in enterprise_keywords:
        if keyword in task_lower:
            scale_order = ["personal", "small_team", "enterprise"]
            if scale_order.index(scale) < scale_order.index(min_scale):
                result["fits_scale"] = False
                result["reason"] = f"'{keyword}'は{scale}規模には過剰（overkill）"
                result["recommended_scale"] = min_scale
                return result

    return result


def generate_eliminate_questions(task: str) -> List[str]:
    """
    Eliminateの観点からの質問を生成

    Args:
        task: タスク説明

    Returns:
        質問リスト
    """
    base_questions = [
        f"このタスク「{task[:50]}...」は本当に必要ですか？なくても目標は達成できませんか？",
        "より簡単な代替手段はありませんか？",
        "このタスクを省略した場合の影響は何ですか？",
        "このタスクは今すぐ必要ですか？後回しにできませんか？",
        "このタスクの最小実装（MVP）は何ですか？",
    ]

    # タスク固有の質問を追加
    task_lower = task.lower()

    if any(kw in task_lower for kw in ["documentation", "docs", "manual"]):
        base_questions.append("READMEの数行で済ませられませんか？")

    if any(kw in task_lower for kw in ["monitoring", "alerting"]):
        base_questions.append("シンプルなログ出力だけで十分ではありませんか？")

    if any(kw in task_lower for kw in ["test", "testing"]):
        base_questions.append("最もリスクの高い部分だけをテストすれば十分ではありませんか？")

    if any(kw in task_lower for kw in ["deploy", "production"]):
        base_questions.append("ローカルや開発環境での検証で十分ではありませんか？")

    return base_questions[:5]  # 最大5つ


def evaluate_task_necessity(task: str, context: Dict[str, Any]) -> Dict[str, Any]:
    """
    タスクの必要性を総合評価

    Args:
        task: タスク説明
        context: コンテキスト

    Returns:
        {
            "necessity_score": int (0-100),
            "recommendation": "proceed" | "reconsider" | "eliminate" | "simplify",
            "eliminate_check": {...},
            "scale_check": {...},
            "questions": [...],
            "reasoning": str
        }
    """
    # 各チェックを実行
    eliminate_check = check_eliminate_criteria(task, context)
    scale_check = check_project_scale_fit(task, context)
    questions = generate_eliminate_questions(task)

    # スコア計算
    score = 100  # 基本スコア

    # Eliminateチェックによる減点
    if eliminate_check["can_eliminate"]:
        score -= 40

    # 規模適合性による減点
    if not scale_check["fits_scale"]:
        score -= 30

    # 必須タスクによる加点
    task_lower = task.lower()
    for keyword in ESSENTIAL_KEYWORDS:
        if keyword.lower() in task_lower:
            score = max(score, 80)  # 最低80点を保証
            break

    # スコアを0-100に収める
    score = max(0, min(100, score))

    # 推奨決定
    if score >= 70:
        recommendation = "proceed"
    elif score >= 50:
        recommendation = "reconsider"
    elif eliminate_check["can_eliminate"]:
        recommendation = "eliminate"
    else:
        recommendation = "simplify"

    # 理由文生成
    reasoning_parts = []
    if eliminate_check["can_eliminate"]:
        reasoning_parts.append(eliminate_check["reason"])
    if not scale_check["fits_scale"]:
        reasoning_parts.append(scale_check["reason"])
    if not reasoning_parts:
        reasoning_parts.append("標準的なタスク")

    result = {
        "necessity_score": score,
        "recommendation": recommendation,
        "eliminate_check": eliminate_check,
        "scale_check": scale_check,
        "questions": questions,
        "reasoning": "; ".join(reasoning_parts),
    }

    # ログ記録
    _log_evaluation(task, context, result)

    return result


def filter_decomposition_tasks(
    tasks: List[str],
    context: Dict[str, Any],
    threshold: int = 50
) -> Dict[str, Any]:
    """
    分解されたタスクリストをフィルタリング

    Args:
        tasks: タスクリスト
        context: コンテキスト
        threshold: 必要性スコアの閾値

    Returns:
        {
            "kept": [...],
            "eliminated": [...],
            "simplified": [...],
            "summary": {...}
        }
    """
    kept = []
    eliminated = []
    simplified = []

    for task in tasks:
        result = evaluate_task_necessity(task, context)

        if result["necessity_score"] >= threshold:
            kept.append({
                "task": task,
                "score": result["necessity_score"],
            })
        elif result["recommendation"] == "eliminate":
            eliminated.append({
                "task": task,
                "reason": result["reasoning"],
                "alternatives": result["eliminate_check"].get("alternatives", []),
            })
        else:
            simplified.append({
                "task": task,
                "suggestion": "簡略化を検討",
                "score": result["necessity_score"],
            })

    return {
        "kept": kept,
        "eliminated": eliminated,
        "simplified": simplified,
        "summary": {
            "total": len(tasks),
            "kept": len(kept),
            "eliminated": len(eliminated),
            "simplified": len(simplified),
        }
    }


def _log_evaluation(task: str, context: Dict, result: Dict) -> None:
    """評価結果をログに記録"""
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_file = LOG_DIR / f"{datetime.now().strftime('%Y-%m-%d')}.jsonl"

        entry = {
            "timestamp": datetime.now().isoformat(),
            "task": task[:100],
            "scale": context.get("scale"),
            "score": result.get("necessity_score"),
            "recommendation": result.get("recommendation"),
        }

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


# ========================================
# CLI
# ========================================

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Task Necessity Filter CLI")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # evaluate コマンド
    eval_parser = subparsers.add_parser("evaluate", help="Evaluate task necessity")
    eval_parser.add_argument("task", help="Task description")
    eval_parser.add_argument("--scale", default="personal", choices=["personal", "small_team", "enterprise"])

    # questions コマンド
    q_parser = subparsers.add_parser("questions", help="Generate eliminate questions")
    q_parser.add_argument("task", help="Task description")

    args = parser.parse_args()

    if args.command == "evaluate":
        result = evaluate_task_necessity(args.task, {"scale": args.scale})
        print(f"Task: {args.task}")
        print(f"Scale: {args.scale}")
        print(f"Necessity Score: {result['necessity_score']}")
        print(f"Recommendation: {result['recommendation']}")
        print(f"Reasoning: {result['reasoning']}")
        print()
        if result["eliminate_check"]["can_eliminate"]:
            print("Alternatives:")
            for alt in result["eliminate_check"].get("alternatives", []):
                print(f"  - {alt}")

    elif args.command == "questions":
        questions = generate_eliminate_questions(args.task)
        print("Eliminate Questions:")
        for i, q in enumerate(questions, 1):
            print(f"  {i}. {q}")

    else:
        parser.print_help()
