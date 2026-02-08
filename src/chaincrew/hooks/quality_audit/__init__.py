#!/usr/bin/env python3
"""
Critical Quality Auditor - 品質批評官パッケージ

2026-01-28 事件（78テスト成功→本番クラッシュ）を受けて設立。
楽観を許さず、全成果物・プロセス・報告を徹底的に批判する。

主要コンポーネント:
- core.py: QualityAuditEngine クラス（批判ロジック本体）
- gate_reviewer.py: Gate審査用フック
"""

from .core import (
    QualityAuditEngine,
    CriticReport,
    CriticismItem,
    Severity,
    Action,
)

__all__ = [
    "QualityAuditEngine",
    "CriticReport",
    "CriticismItem",
    "Severity",
    "Action",
]

__version__ = "1.0.0"
__author__ = "AI Agent Organization"
