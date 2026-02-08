#!/usr/bin/env python3
"""
Tag Parser Module Tests

HiddenMessageFilterのユニットテスト。
カバレッジ目標: 90%
"""

import json
import pytest
from unittest.mock import patch, mock_open

from chaincrew.utils.tag_parser import (
    HiddenMessageFilter,
    ParsedHiddenMessage,
    TagParser,
    PRIORITY_LEVELS,
    DEFAULT_TAG_PRIORITIES,
)


class TestHiddenMessageFilter:
    """HiddenMessageFilterのユニットテスト"""

    def test_init_default_priority(self):
        """デフォルト優先度（HIGH）で初期化"""
        f = HiddenMessageFilter()
        assert f.display_priorities == {'HIGH'}

    def test_init_custom_priority(self):
        """カスタム優先度で初期化"""
        f = HiddenMessageFilter(priority='HIGH,MEDIUM')
        assert f.display_priorities == {'HIGH', 'MEDIUM'}

    def test_init_all_priorities(self):
        """全優先度で初期化"""
        f = HiddenMessageFilter(priority='HIGH,MEDIUM,LOW')
        assert f.display_priorities == {'HIGH', 'MEDIUM', 'LOW'}

    def test_parse_priority_high(self):
        """priority='HIGH' を正しく解析"""
        f = HiddenMessageFilter(priority='HIGH')
        assert f.display_priorities == {'HIGH'}

    def test_parse_priority_high_medium(self):
        """priority='HIGH,MEDIUM' を正しく解析"""
        f = HiddenMessageFilter(priority='HIGH,MEDIUM')
        assert f.display_priorities == {'HIGH', 'MEDIUM'}

    def test_parse_priority_with_spaces(self):
        """スペース付き優先度文字列を正しく解析"""
        f = HiddenMessageFilter(priority='HIGH, MEDIUM, LOW')
        assert f.display_priorities == {'HIGH', 'MEDIUM', 'LOW'}

    def test_parse_priority_lowercase(self):
        """小文字の優先度も受け付ける"""
        f = HiddenMessageFilter(priority='high,medium')
        assert f.display_priorities == {'HIGH', 'MEDIUM'}

    def test_parse_priority_invalid(self):
        """無効な優先度はデフォルト（HIGH）に"""
        f = HiddenMessageFilter(priority='INVALID')
        assert f.display_priorities == {'HIGH'}

    def test_parse_priority_empty(self):
        """空文字列はデフォルト（HIGH）に"""
        f = HiddenMessageFilter(priority='')
        assert f.display_priorities == {'HIGH'}

    def test_filter_line_valid_json(self):
        """有効なJSON lineをパース"""
        f = HiddenMessageFilter(priority='HIGH')
        line = json.dumps({
            'tag': '[BLOCKED]',
            'message': 'Test message',
            'timestamp': '12:34:56'
        })
        result = f.filter_line(line)
        assert result is not None
        assert result.tag == '[BLOCKED]'
        assert result.message == 'Test message'
        assert result.priority == 'HIGH'

    def test_filter_line_invalid_json(self):
        """無効なJSONはNoneを返す"""
        f = HiddenMessageFilter()
        result = f.filter_line('not a json')
        assert result is None

    def test_filter_line_empty_line(self):
        """空行はNoneを返す"""
        f = HiddenMessageFilter()
        result = f.filter_line('')
        assert result is None

    def test_filter_line_no_tag(self):
        """タグがないJSONはNoneを返す"""
        f = HiddenMessageFilter()
        line = json.dumps({'message': 'No tag'})
        result = f.filter_line(line)
        assert result is None

    def test_filter_line_priority_match(self):
        """優先度フィルタが機能"""
        f = HiddenMessageFilter(priority='HIGH')

        # HIGH優先度タグは通過
        high_line = json.dumps({'tag': '[BLOCKED]', 'message': 'High'})
        result = f.filter_line(high_line)
        assert result is not None

        # MEDIUM優先度タグはフィルタリング
        medium_line = json.dumps({'tag': '[COMPLY]', 'message': 'Medium'})
        result = f.filter_line(medium_line)
        assert result is None

    def test_filter_line_priority_multiple(self):
        """複数優先度でフィルタリング"""
        f = HiddenMessageFilter(priority='HIGH,MEDIUM')

        # HIGHは通過
        high_line = json.dumps({'tag': '[BLOCKED]', 'message': 'High'})
        assert f.filter_line(high_line) is not None

        # MEDIUMも通過
        medium_line = json.dumps({'tag': '[COMPLY]', 'message': 'Medium'})
        assert f.filter_line(medium_line) is not None

        # LOWはフィルタリング
        low_line = json.dumps({'tag': '[OK]', 'message': 'Low'})
        assert f.filter_line(low_line) is None

    def test_get_tag_priority_exact_match(self):
        """完全一致でタグ優先度を取得"""
        f = HiddenMessageFilter()
        assert f._get_tag_priority('[BLOCKED]') == 'HIGH'
        assert f._get_tag_priority('[COMPLY]') == 'MEDIUM'
        assert f._get_tag_priority('[OK]') == 'LOW'

    def test_get_tag_priority_prefix_match(self):
        """プレフィックスマッチでタグ優先度を取得"""
        f = HiddenMessageFilter()
        # [VIOLATION:CRITICAL] → [VIOLATION] で検索
        assert f._get_tag_priority('[VIOLATION:CRITICAL]') == 'HIGH'
        assert f._get_tag_priority('[VIOLATION:WARNING]') == 'HIGH'

    def test_get_tag_priority_unknown_tag(self):
        """未知のタグはMEDIUMを返す"""
        f = HiddenMessageFilter()
        assert f._get_tag_priority('[UNKNOWN-TAG]') == 'MEDIUM'

    def test_tag_matches_exact(self):
        """完全一致マッチング"""
        f = HiddenMessageFilter()
        assert f._tag_matches('[BLOCKED]', '[BLOCKED]') is True
        assert f._tag_matches('[BLOCKED]', '[COMPLY]') is False

    def test_tag_matches_wildcard(self):
        """ワイルドカードマッチング"""
        f = HiddenMessageFilter()
        # [VIOLATION:*] が [VIOLATION:CRITICAL] にマッチ
        assert f._tag_matches('[VIOLATION:CRITICAL]', '[VIOLATION:*]') is True
        assert f._tag_matches('[VIOLATION:WARNING]', '[VIOLATION:*]') is True
        assert f._tag_matches('[BLOCKED]', '[VIOLATION:*]') is False

    def test_tag_matches_empty_pattern(self):
        """空パターンはマッチしない"""
        f = HiddenMessageFilter()
        assert f._tag_matches('[BLOCKED]', '') is False

    def test_add_tag_priority(self):
        """タグ優先度を追加"""
        f = HiddenMessageFilter()
        f.add_tag_priority('[CUSTOM]', 'HIGH')
        assert f._get_tag_priority('[CUSTOM]') == 'HIGH'

    def test_add_tag_priority_invalid(self):
        """無効な優先度は追加されない"""
        f = HiddenMessageFilter()
        f.add_tag_priority('[CUSTOM]', 'INVALID')
        assert f._get_tag_priority('[CUSTOM]') == 'MEDIUM'  # デフォルト

    def test_set_display_priorities(self):
        """表示優先度を変更"""
        f = HiddenMessageFilter(priority='HIGH')
        assert f.display_priorities == {'HIGH'}

        f.set_display_priorities('MEDIUM,LOW')
        assert f.display_priorities == {'MEDIUM', 'LOW'}

    def test_parsed_message_to_display_line(self):
        """ParsedHiddenMessageの表示行生成"""
        msg = ParsedHiddenMessage(
            tag='[BLOCKED]',
            priority='HIGH',
            message='Test message',
            timestamp='12:34:56'
        )
        line = msg.to_display_line()
        assert '[12:34:56]' in line
        assert '[BLOCKED]' in line
        assert 'Test message' in line

    def test_parsed_message_to_display_line_no_timestamp(self):
        """タイムスタンプなしの表示行生成"""
        msg = ParsedHiddenMessage(
            tag='[BLOCKED]',
            priority='HIGH',
            message='Test message'
        )
        line = msg.to_display_line()
        assert '[BLOCKED]' in line
        assert 'Test message' in line


class TestTagParser:
    """TagParser（レガシー）のテスト"""

    def test_extract_tags_single(self):
        """単一タグ抽出"""
        tags = TagParser.extract_tags('[BLOCKED] Task blocked')
        assert '[BLOCKED]' in tags

    def test_extract_tags_multiple(self):
        """複数タグ抽出"""
        tags = TagParser.extract_tags('[BLOCKED] and [VIOLATION:CRITICAL] occurred')
        assert '[BLOCKED]' in tags
        assert '[VIOLATION:CRITICAL]' in tags

    def test_extract_tags_none(self):
        """タグなしテキスト"""
        tags = TagParser.extract_tags('No tags here')
        assert tags == []

    def test_has_tag_true(self):
        """タグ存在確認（存在する）"""
        assert TagParser.has_tag('[BLOCKED] Test', '[BLOCKED]') is True

    def test_has_tag_false(self):
        """タグ存在確認（存在しない）"""
        assert TagParser.has_tag('[COMPLY] Test', '[BLOCKED]') is False

    def test_get_tag_priority(self):
        """タグ優先度取得"""
        assert TagParser.get_tag_priority('[BLOCKED]') == 'HIGH'
        assert TagParser.get_tag_priority('[COMPLY]') == 'MEDIUM'
        assert TagParser.get_tag_priority('[OK]') == 'LOW'


class TestConstants:
    """定数のテスト"""

    def test_priority_levels(self):
        """優先度レベルが正しく定義されている"""
        assert 'HIGH' in PRIORITY_LEVELS
        assert 'MEDIUM' in PRIORITY_LEVELS
        assert 'LOW' in PRIORITY_LEVELS
        assert len(PRIORITY_LEVELS) == 3

    def test_default_tag_priorities(self):
        """デフォルトタグ優先度が定義されている"""
        assert '[BLOCKED]' in DEFAULT_TAG_PRIORITIES
        assert DEFAULT_TAG_PRIORITIES['[BLOCKED]'] == 'HIGH'
        assert '[COMPLY]' in DEFAULT_TAG_PRIORITIES
        assert DEFAULT_TAG_PRIORITIES['[COMPLY]'] == 'MEDIUM'
        assert '[OK]' in DEFAULT_TAG_PRIORITIES
        assert DEFAULT_TAG_PRIORITIES['[OK]'] == 'LOW'


class TestCustomFilters:
    """カスタムフィルタのテスト"""

    def test_match_custom_filters_no_filters(self):
        """フィルタなしは全て通過"""
        f = HiddenMessageFilter()
        record = {'tag': '[BLOCKED]', 'message': 'Test'}
        assert f._match_custom_filters(record) is True

    def test_load_custom_filters_no_file(self):
        """設定ファイルなしは空辞書"""
        f = HiddenMessageFilter(config_path='/nonexistent/path.yaml')
        assert f._custom_filters == {}
