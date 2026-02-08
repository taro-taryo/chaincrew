"""
CharacterInjector テスト

QA-012: インジェクター系テストコード作成
対象: scripts/chaincrew/character_injector.py
"""

import pytest
import json
from unittest.mock import patch, MagicMock
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from chaincrew.character_injector import CharacterInjector, CharacterConfig


class TestCharacterInjectorInit:
    """CharacterInjector初期化テスト"""

    def test_init_creates_injector(self, tmp_path):
        """初期化が正常に完了する"""
        config_path = tmp_path / "config" / "chaincrew_character.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text('{"injection_enabled": false}')

        injector = CharacterInjector(tmp_path)
        assert injector is not None

    def test_init_with_missing_config(self, tmp_path):
        """設定ファイルなしでもデフォルト設定で初期化"""
        injector = CharacterInjector(tmp_path)
        assert injector.config.get("injection_enabled") is False

    def test_init_with_invalid_json(self, tmp_path):
        """不正JSONでもデフォルト設定で初期化"""
        config_path = tmp_path / "config" / "chaincrew_character.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text("{invalid json}")

        injector = CharacterInjector(tmp_path)
        assert injector.config.get("injection_enabled") is False


class TestCharacterInjectorShouldInject:
    """CharacterInjector.should_inject()のテスト"""

    @pytest.fixture
    def injector_enabled(self, tmp_path):
        """注入有効なInjector"""
        config = {
            "injection_enabled": True,
            "injection_flows": ["content", "qa"],
            "excluded_content_patterns": ["設計書", "API", "仕様書"]
        }
        config_path = tmp_path / "config" / "chaincrew_character.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(config))
        return CharacterInjector(tmp_path)

    @pytest.fixture
    def injector_disabled(self, tmp_path):
        """注入無効なInjector"""
        config = {"injection_enabled": False}
        config_path = tmp_path / "config" / "chaincrew_character.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(config))
        return CharacterInjector(tmp_path)

    # === フロー判定テスト ===

    def test_content_flow_returns_true(self, injector_enabled):
        """contentフローでTrueを返す"""
        assert injector_enabled.should_inject("content", "記事を書いて") is True

    def test_qa_flow_returns_true(self, injector_enabled):
        """qaフローでTrueを返す"""
        assert injector_enabled.should_inject("qa", "品質チェック") is True

    def test_infra_flow_returns_false(self, injector_enabled):
        """infraフローでFalseを返す"""
        assert injector_enabled.should_inject("infra", "バグ修正") is False

    def test_research_flow_returns_false(self, injector_enabled):
        """researchフローでFalseを返す"""
        assert injector_enabled.should_inject("research", "市場調査") is False

    # === 無効設定テスト ===

    def test_disabled_config_returns_false(self, injector_disabled):
        """injection_enabled=FalseでFalseを返す"""
        assert injector_disabled.should_inject("content", "記事") is False

    # === 除外パターンテスト ===

    def test_excluded_pattern_design_doc(self, injector_enabled):
        """'設計書'パターンでFalseを返す"""
        assert injector_enabled.should_inject("content", "設計書を作成") is False

    def test_excluded_pattern_api(self, injector_enabled):
        """'API'パターンでFalseを返す"""
        assert injector_enabled.should_inject("content", "API仕様を記述") is False

    def test_excluded_pattern_spec(self, injector_enabled):
        """'仕様書'パターンでFalseを返す"""
        assert injector_enabled.should_inject("content", "仕様書を更新") is False

    def test_non_excluded_pattern_returns_true(self, injector_enabled):
        """除外パターンなしでTrueを返す"""
        assert injector_enabled.should_inject("content", "ブログ記事を書いて") is True


class TestCharacterInjectorExtractEssentialSections:
    """CharacterInjector.extract_essential_sections()のテスト"""

    @pytest.fixture
    def injector(self, tmp_path):
        return CharacterInjector(tmp_path)

    def test_extract_all_sections(self, injector):
        """全セクション抽出"""
        definition = """
# キャラクター

## 話し方・文体
テスト話し方

## NG事項
テストNG

## 性格・価値観
テスト性格

## ポジショニング
テストポジション

## その他
無視される
"""
        result = injector.extract_essential_sections(definition)

        assert "話し方・文体" in result
        assert "NG事項" in result
        assert "性格・価値観" in result
        assert "ポジショニング" in result

    def test_extract_partial_sections(self, injector):
        """一部セクションのみ存在"""
        definition = """
# キャラクター

## 話し方・文体
テスト話し方
"""
        result = injector.extract_essential_sections(definition)

        assert "話し方・文体" in result
        assert "テスト話し方" in result

    def test_no_sections_returns_truncated(self, injector):
        """セクションなしで先頭2000文字返却"""
        definition = "A" * 3000
        result = injector.extract_essential_sections(definition)

        assert len(result) <= 2100  # 2000 + "...(省略)"
        assert "省略" in result

    def test_empty_definition_returns_empty(self, injector):
        """空定義で空文字返却"""
        result = injector.extract_essential_sections("")
        assert result == ""

    def test_short_definition_returns_as_is(self, injector):
        """短い定義はそのまま返却"""
        definition = "短いテキスト"
        result = injector.extract_essential_sections(definition)
        assert result == definition


class TestCharacterInjectorInject:
    """CharacterInjector.inject()のテスト"""

    @pytest.fixture
    def injector_with_character(self, tmp_path):
        """キャラクター設定付きInjector"""
        # 設定ファイル
        config = {
            "injection_enabled": True,
            "injection_flows": ["content"],
            "default_character": "test-char",
            "characters": {
                "test-char": {
                    "name": "テストキャラ",
                    "definition_path": "/characters/test.md",
                    "summary": "テスト用キャラクター"
                }
            },
            "flow_character_mapping": {"content": "test-char"},
            "excluded_content_patterns": []
        }
        config_path = tmp_path / "config" / "chaincrew_character.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(config))

        # キャラクター定義ファイル
        char_path = tmp_path / "characters" / "test.md"
        char_path.parent.mkdir(parents=True, exist_ok=True)
        char_path.write_text("""
## 話し方・文体
- 一人称は [CHARACTER_FIRST_PERSON]

## NG事項
- 強い断定禁止
""")

        return CharacterInjector(tmp_path)

    @pytest.fixture
    def injector_disabled(self, tmp_path):
        """注入無効なInjector"""
        config = {"injection_enabled": False}
        config_path = tmp_path / "config" / "chaincrew_character.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(config))
        return CharacterInjector(tmp_path)

    def test_inject_adds_character_context(self, injector_with_character):
        """キャラクターコンテキストが注入される"""
        task = "記事を書いて"
        result = injector_with_character.inject(task, "content")

        assert "【キャラクター設定" in result
        assert "テストキャラ" in result
        assert task in result

    def test_inject_includes_essential_sections(self, injector_with_character):
        """必須セクションが含まれる"""
        task = "記事を書いて"
        result = injector_with_character.inject(task, "content")

        assert "話し方" in result
        assert "NG事項" in result

    def test_inject_returns_original_when_disabled(self, injector_disabled):
        """注入無効時は元タスクを返す"""
        task = "記事を書いて"
        result = injector_disabled.inject(task, "content")

        assert result == task

    def test_inject_returns_original_for_non_target_flow(self, injector_with_character):
        """対象外フローでは元タスクを返す"""
        task = "バグ修正"
        result = injector_with_character.inject(task, "infra")

        assert result == task


class TestCharacterInjectorLoadCharacterDefinition:
    """CharacterInjector.load_character_definition()のテスト"""

    @pytest.fixture
    def injector_with_file(self, tmp_path):
        """キャラクターファイル付きInjector"""
        config = {
            "injection_enabled": True,
            "characters": {
                "test-char": {
                    "name": "テストキャラ",
                    "definition_path": "/characters/test.md"
                }
            }
        }
        config_path = tmp_path / "config" / "chaincrew_character.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(config))

        char_path = tmp_path / "characters" / "test.md"
        char_path.parent.mkdir(parents=True, exist_ok=True)
        char_path.write_text("# テストキャラクター定義")

        return CharacterInjector(tmp_path)

    def test_load_existing_definition(self, injector_with_file):
        """存在するキャラクター定義を読み込む"""
        definition = injector_with_file.load_character_definition("test-char")
        assert "テストキャラクター定義" in definition

    def test_load_nonexistent_definition(self, injector_with_file):
        """存在しないキャラクターで空文字"""
        definition = injector_with_file.load_character_definition("nonexistent")
        assert definition == ""


class TestCharacterInjectorGetConsistencyCheckPrompt:
    """CharacterInjector.get_consistency_check_prompt()のテスト"""

    @pytest.fixture
    def injector_with_character(self, tmp_path):
        """キャラクター設定付きInjector"""
        config = {
            "injection_enabled": True,
            "default_character": "test-char",
            "characters": {
                "test-char": {
                    "name": "テストキャラ",
                    "definition_path": "/characters/test.md"
                }
            },
            "flow_character_mapping": {"content": "test-char"}
        }
        config_path = tmp_path / "config" / "chaincrew_character.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(config))
        return CharacterInjector(tmp_path)

    def test_get_consistency_check_prompt(self, injector_with_character):
        """一貫性チェックプロンプト生成"""
        prompt = injector_with_character.get_consistency_check_prompt("content")

        assert "キャラクター一貫性チェック" in prompt
        assert "テストキャラ" in prompt
        assert "一人称" in prompt
        assert "語尾" in prompt

    def test_get_consistency_check_prompt_no_character(self, tmp_path):
        """キャラクターなしで空文字"""
        config = {"injection_enabled": True, "characters": {}}
        config_path = tmp_path / "config" / "chaincrew_character.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(config))

        injector = CharacterInjector(tmp_path)
        prompt = injector.get_consistency_check_prompt("content")

        assert prompt == ""


class TestCharacterConfigModel:
    """CharacterConfigモデルのテスト"""

    def test_character_config_creation(self):
        """CharacterConfig作成"""
        config = CharacterConfig(
            name="テストキャラ",
            definition_path="/path/to/definition.md",
            summary="テスト用",
            definition_content="定義内容"
        )

        assert config.name == "テストキャラ"
        assert config.definition_path == "/path/to/definition.md"
        assert config.summary == "テスト用"
        assert config.definition_content == "定義内容"

    def test_character_config_default_values(self):
        """CharacterConfigデフォルト値"""
        config = CharacterConfig(
            name="テスト",
            definition_path="/path"
        )

        assert config.summary == ""
        assert config.definition_content == ""
