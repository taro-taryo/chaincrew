#!/usr/bin/env python3
"""
Tag Parser Module - Hidden Message Filtering Engine

フック出力からの隠しメッセージをパース・フィルタリングするモジュール。
4層フィルタリングエンジンを提供する。

使用例:
    from chaincrew.utils.tag_parser import HiddenMessageFilter

    filter = HiddenMessageFilter(priority='HIGH,MEDIUM')
    if filter.filter_line('{"tag": "[BLOCKED]", "priority": "HIGH", ...}'):
        # この行を表示
        pass

フィルタリング層:
    1. JSON lines フォーマット検証
    2. 優先度フィルタ (HIGH, MEDIUM, LOW)
    3. タグパターンマッチング
    4. カスタムフィルタ (include/exclude)
"""

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Any


# 優先度定義
PRIORITY_LEVELS = {'HIGH', 'MEDIUM', 'LOW'}

# タグ→優先度マッピング（デフォルト）
DEFAULT_TAG_PRIORITIES: Dict[str, str] = {
    # HIGH - ユーザーアクション必要
    '[BLOCKED]': 'HIGH',
    '[VIOLATION]': 'HIGH',
    '[VIOLATION:CRITICAL]': 'HIGH',
    '[VIOLATION:WARNING]': 'HIGH',
    '[HUMAN-REQUIRED]': 'HIGH',
    '[CRITICAL]': 'HIGH',
    '[ERROR]': 'HIGH',
    '[AUTO-DECOMPOSITION]': 'HIGH',
    '[P0-ALERT]': 'HIGH',
    '[GATE-FAIL]': 'HIGH',
    '[CHECKLIST-BLOCKED]': 'HIGH',

    # MEDIUM - 状態通知
    '[COMPLY]': 'MEDIUM',
    '[CONTEXT-INJECTION]': 'MEDIUM',
    '[HOOK-FIRED]': 'MEDIUM',
    '[HOOK-SUCCESS]': 'MEDIUM',
    '[TASK-COMPLETE]': 'MEDIUM',
    '[TASK-START]': 'MEDIUM',
    '[POST-TASK]': 'MEDIUM',
    '[SESSION_STATE]': 'MEDIUM',
    '[CHECKLIST-PASS]': 'MEDIUM',
    '[AUTO-COMMIT]': 'MEDIUM',
    '[AUTO-COMMIT:FAILED]': 'MEDIUM',

    # LOW - 情報・デバッグ
    '[OK]': 'LOW',
    '[DEBUG]': 'LOW',
    '[INFO]': 'LOW',
    '[REMINDER]': 'LOW',
    '[SIZE_WARN]': 'LOW',
    '[CLEANUP]': 'LOW',
    '[LOG]': 'LOW',
}


@dataclass
class ParsedHiddenMessage:
    """パース済み隠しメッセージ"""
    tag: str
    priority: str
    message: str
    timestamp: Optional[str] = None
    source: Optional[str] = None
    raw_data: Dict[str, Any] = field(default_factory=dict)

    def to_display_line(self) -> str:
        """表示用の1行文字列を生成"""
        ts_part = f"[{self.timestamp}] " if self.timestamp else ""
        return f"{ts_part}{self.tag} {self.message}"


class HiddenMessageFilter:
    """
    複層フィルタリングエンジン

    4層のフィルタリングを行い、条件に合致する行のみ通過させる。
    """

    def __init__(
        self,
        priority: str = 'HIGH',
        config_path: Optional[str] = None,
        tag_priorities: Optional[Dict[str, str]] = None
    ):
        """
        HiddenMessageFilterを初期化

        Args:
            priority: 表示する優先度（カンマ区切りで複数指定可）
                     例: 'HIGH', 'HIGH,MEDIUM', 'HIGH,MEDIUM,LOW'
            config_path: カスタムフィルタ設定ファイルパス（YAML）
            tag_priorities: タグ→優先度のカスタムマッピング
        """
        self._display_priorities = self._parse_priority(priority)
        self._tag_priorities = tag_priorities or DEFAULT_TAG_PRIORITIES.copy()
        self._custom_filters = self._load_custom_filters(config_path) if config_path else {}

    def _parse_priority(self, priority_str: str) -> Set[str]:
        """
        優先度文字列をパース

        Args:
            priority_str: カンマ区切りの優先度文字列

        Returns:
            有効な優先度のセット
        """
        if not priority_str:
            return {'HIGH'}

        priorities = set()
        for p in priority_str.upper().split(','):
            p = p.strip()
            if p in PRIORITY_LEVELS:
                priorities.add(p)

        return priorities if priorities else {'HIGH'}

    def _load_custom_filters(self, config_path: str) -> Dict[str, Any]:
        """
        カスタムフィルタ設定を読み込み

        Args:
            config_path: YAMLファイルパス

        Returns:
            カスタムフィルタ設定辞書
        """
        try:
            import yaml
            path = Path(config_path)
            if not path.exists():
                return {}

            with open(path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
                return config.get('custom_filters', {}) if config else {}
        except ImportError:
            # PyYAMLがない場合は空のフィルタ
            return {}
        except Exception:
            return {}

    def filter_line(self, json_line: str) -> Optional[ParsedHiddenMessage]:
        """
        JSON line形式の1行をフィルタリング

        Args:
            json_line: JSON形式の1行

        Returns:
            フィルタ通過した場合はParsedHiddenMessage、通過しなければNone
        """
        # Layer 1: JSON パース
        try:
            record = json.loads(json_line.strip())
        except json.JSONDecodeError:
            return None

        if not isinstance(record, dict):
            return None

        # タグ抽出
        tag = record.get('tag', '')
        if not tag:
            return None

        # Layer 2: 優先度フィルタ
        message_priority = self._get_tag_priority(tag)
        if message_priority not in self._display_priorities:
            return None

        # Layer 3: タグパターンマッチング（include/exclude）
        if not self._match_custom_filters(record):
            return None

        # Layer 4: 追加条件フィルタ（将来拡張用）
        # 現状は通過

        # パース結果を構築
        return ParsedHiddenMessage(
            tag=tag,
            priority=message_priority,
            message=record.get('message', ''),
            timestamp=record.get('timestamp'),
            source=record.get('source'),
            raw_data=record
        )

    def _get_tag_priority(self, tag: str) -> str:
        """
        タグの優先度を取得

        Args:
            tag: タグ文字列（例: '[BLOCKED]', '[VIOLATION:CRITICAL]'）

        Returns:
            優先度（'HIGH', 'MEDIUM', 'LOW'）
        """
        # 完全一致
        if tag in self._tag_priorities:
            return self._tag_priorities[tag]

        # プレフィックスマッチ（[VIOLATION:*] → [VIOLATION] で検索）
        if ':' in tag:
            base_tag = tag.split(':')[0] + ']'
            if base_tag in self._tag_priorities:
                return self._tag_priorities[base_tag]

        # デフォルトはMEDIUM
        return 'MEDIUM'

    def _match_custom_filters(self, record: Dict[str, Any]) -> bool:
        """
        カスタムフィルタでマッチング

        Args:
            record: パース済みJSONレコード

        Returns:
            フィルタ通過ならTrue
        """
        if not self._custom_filters:
            return True

        tag = record.get('tag', '')

        # include フィルタ（指定があれば、いずれかにマッチ必須）
        include_patterns = self._custom_filters.get('include', [])
        if include_patterns:
            matched = any(
                self._tag_matches(tag, pattern)
                for pattern in include_patterns
            )
            if not matched:
                return False

        # exclude フィルタ（指定があれば、いずれにもマッチしない）
        exclude_patterns = self._custom_filters.get('exclude', [])
        if exclude_patterns:
            excluded = any(
                self._tag_matches(tag, pattern)
                for pattern in exclude_patterns
            )
            if excluded:
                return False

        return True

    def _tag_matches(self, tag: str, pattern: str) -> bool:
        """
        タグがパターンにマッチするかチェック

        Args:
            tag: タグ文字列
            pattern: パターン（ワイルドカード * 対応）

        Returns:
            マッチすればTrue
        """
        if not pattern:
            return False

        # 完全一致
        if pattern == tag:
            return True

        # ワイルドカード対応
        if '*' in pattern:
            # [VIOLATION:*] → [VIOLATION:.* にして正規表現マッチ
            regex_pattern = re.escape(pattern).replace(r'\*', '.*')
            return bool(re.match(f'^{regex_pattern}$', tag))

        return False

    def add_tag_priority(self, tag: str, priority: str) -> None:
        """
        タグ優先度を追加/更新

        Args:
            tag: タグ文字列
            priority: 優先度
        """
        if priority.upper() in PRIORITY_LEVELS:
            self._tag_priorities[tag] = priority.upper()

    def set_display_priorities(self, priority: str) -> None:
        """
        表示優先度を変更

        Args:
            priority: 新しい優先度設定（カンマ区切り）
        """
        self._display_priorities = self._parse_priority(priority)

    @property
    def display_priorities(self) -> Set[str]:
        """現在の表示優先度を取得"""
        return self._display_priorities.copy()


class TagParser:
    """
    基本的なタグパーサー（後方互換用）

    フック出力からタグを抽出する基本機能を提供。
    """

    # タグパターン（[TAG] または [TAG:SUBTYPE] 形式）
    TAG_PATTERN = re.compile(r'\[([A-Z][A-Z0-9_:-]*)\]')

    @classmethod
    def extract_tags(cls, text: str) -> List[str]:
        """
        テキストからタグを抽出

        Args:
            text: 入力テキスト

        Returns:
            見つかったタグのリスト
        """
        matches = cls.TAG_PATTERN.findall(text)
        return [f'[{m}]' for m in matches]

    @classmethod
    def has_tag(cls, text: str, tag: str) -> bool:
        """
        テキストに特定のタグが含まれるかチェック

        Args:
            text: 入力テキスト
            tag: 検索するタグ（例: '[BLOCKED]'）

        Returns:
            含まれていればTrue
        """
        return tag in cls.extract_tags(text)

    @classmethod
    def get_tag_priority(cls, tag: str) -> str:
        """
        タグのデフォルト優先度を取得

        Args:
            tag: タグ文字列

        Returns:
            優先度
        """
        return DEFAULT_TAG_PRIORITIES.get(tag, 'MEDIUM')


# モジュール公開API
__all__ = [
    # Main filter class
    'HiddenMessageFilter',
    'ParsedHiddenMessage',
    # Legacy parser
    'TagParser',
    # Constants
    'PRIORITY_LEVELS',
    'DEFAULT_TAG_PRIORITIES',
]
