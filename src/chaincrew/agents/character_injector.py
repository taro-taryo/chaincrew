"""
ChainCrew v3.12.1 - キャラクター注入（汎用化対応版）

contentフロー実行時にキャラクター定義と戦略を
タスクコンテキストに自動注入する

v3.12.1更新（2026-01-18）:
- 技術文書へのキャラクター誤適用バグ修正
- should_inject()にtask引数追加
- excluded_content_patterns設定でタスク内容判定

バージョン: 3.12.1
更新日: 2026-01-18
"""

import json
import re
import sys
from pathlib import Path
from typing import Optional
from dataclasses import dataclass

# character_loaderをインポート
sys.path.insert(0, str(Path(__file__).parent.parent))
try:
    from character_loader import (
        CharacterLoader,
        CharacterContext,
        CharacterLoadError,
        StrategyLoadError
    )
except ImportError:
    CharacterLoader = None
    CharacterContext = None
    CharacterLoadError = Exception
    StrategyLoadError = Exception


@dataclass
class CharacterConfig:
    """キャラクター設定（後方互換用）"""
    name: str
    definition_path: str
    summary: str = ""
    definition_content: str = ""


class CharacterInjector:
    """
    キャラクター定義の自動注入

    contentフロー実行時にキャラクター定義と戦略を
    タスクコンテキストに注入する
    """

    # 抽出対象セクション
    ESSENTIAL_SECTIONS = [
        "話し方・文体",
        "NG事項",
        "性格・価値観",
        "ポジショニング",
    ]

    def __init__(self, base_path: Path):
        self.base_path = base_path
        self.config_path = base_path / "config" / "chaincrew_character.json"
        self.config = self._load_config()

        # 新しいCharacterLoaderを初期化（存在する場合）
        self._loader = None
        if CharacterLoader:
            try:
                self._loader = CharacterLoader(base_path)
            except Exception:
                pass

    def _load_config(self) -> dict:
        """設定ファイルを読み込み"""
        if not self.config_path.exists():
            return self._default_config()

        try:
            return json.loads(self.config_path.read_text(encoding="utf-8"))
        except Exception:
            return self._default_config()

    def _default_config(self) -> dict:
        """デフォルト設定（キャラクター未設定時は注入無効）"""
        return {
            "injection_enabled": False,
            "injection_flows": ["content", "qa"],
            "default_character": None,
            "characters": {},
            "flow_character_mapping": {}
        }

    def should_inject(self, flow_name: str, task: str = "") -> bool:
        """
        キャラクター注入が必要か判定

        Args:
            flow_name: フロー名
            task: タスク内容（技術文書判定用）

        Returns:
            bool: 注入が必要ならTrue
        """
        if not self.config.get("injection_enabled", True):
            return False

        injection_flows = self.config.get("injection_flows", ["content"])
        if flow_name not in injection_flows:
            return False

        # 技術文書パターン除外（v3.12.1追加）
        # QA基準 character-application-scope.md に準拠
        excluded_patterns = self.config.get("excluded_content_patterns", [])
        for pattern in excluded_patterns:
            if pattern in task:
                return False

        return True

    def load_character_definition(self, character_id: str) -> str:
        """
        キャラクター定義ファイルを読み込み

        Args:
            character_id: キャラクターID

        Returns:
            str: キャラクター定義全文（見つからない場合は空文字）
        """
        # 新しいCharacterLoaderを優先使用
        if self._loader:
            try:
                context = self._loader.load(character_id)
                return context.definition
            except (CharacterLoadError, StrategyLoadError):
                pass

        # 後方互換: 旧設定から読み込み
        characters = self.config.get("characters", {})
        char_data = characters.get(character_id)

        if not char_data:
            return ""

        definition_path = char_data.get("definition_path", "")
        full_path = self.base_path / definition_path.lstrip("/")

        if full_path.exists():
            return full_path.read_text(encoding="utf-8")

        return ""

    def extract_essential_sections(self, full_definition: str) -> str:
        """
        キャラクター定義から必須セクションのみ抽出

        抽出対象:
        - 話し方・文体
        - NG事項
        - 性格・価値観
        - ポジショニング

        Args:
            full_definition: キャラクター定義全文

        Returns:
            str: 抽出された必須セクション
        """
        if not full_definition:
            return ""

        extracted = []

        for section_name in self.ESSENTIAL_SECTIONS:
            section_content = self._extract_section(full_definition, section_name)
            if section_content:
                extracted.append(section_content)

        if extracted:
            return "\n\n".join(extracted)

        # セクションが見つからない場合は先頭2000文字
        if len(full_definition) > 2000:
            return full_definition[:2000] + "\n...(省略)"
        return full_definition

    def _extract_section(self, text: str, section_name: str) -> str:
        """
        指定セクションを抽出

        Args:
            text: 全文
            section_name: セクション名（## の後の部分）

        Returns:
            str: セクション内容（見つからない場合は空文字）
        """
        # ## セクション名 を探す
        pattern = rf"## {re.escape(section_name)}"
        match = re.search(pattern, text)

        if not match:
            return ""

        start = match.start()

        # 次の ## または --- または文末を探す
        next_section = re.search(r"\n## |\n---", text[start + 1:])
        if next_section:
            end = start + 1 + next_section.start()
        else:
            end = len(text)

        return text[start:end].strip()

    def _format_prohibited(self, strategy: dict) -> str:
        """禁止事項を整形出力"""
        prohibited = strategy.get("content_rules", {}).get("prohibited", {})
        lines = []

        if prohibited.get("links"):
            lines.append("- リンク: 禁止")
        if prohibited.get("promotion"):
            lines.append("- 宣伝: 禁止")
        if prohibited.get("ai_jargon"):
            lines.append("- AI専門用語: 禁止")
        if prohibited.get("revenue_topics"):
            lines.append("- 収益系話題: 禁止")

        strong = prohibited.get("strong_assertions", [])
        if strong:
            lines.append(f"- 強い断定: {', '.join(strong)}")

        return "\n".join(lines) if lines else "なし"

    def inject(self, task: str, flow_name: str) -> str:
        """
        タスクにキャラクター定義と戦略を注入

        Args:
            task: 元のタスク
            flow_name: フロー名

        Returns:
            str: キャラクター定義が注入されたタスク
        """
        if not self.should_inject(flow_name, task):
            return task

        # フロー→キャラクターマッピングから取得
        mapping = self.config.get("flow_character_mapping", {})
        character_id = mapping.get(flow_name, self.config.get("default_character"))

        if not character_id:
            return task

        # 新しいCharacterLoaderを優先使用
        if self._loader:
            try:
                context = self._loader.load(character_id)
                return self._inject_with_context(task, context)
            except (CharacterLoadError, StrategyLoadError) as e:
                print(f"[WARN] キャラクター情報ロード失敗: {e}")
                # フォールバック

        # 後方互換: 旧方式で注入
        character = self._get_character_for_flow_legacy(flow_name)
        if not character:
            return task

        essential_rules = self.extract_essential_sections(character.definition_content)
        if not essential_rules:
            return task

        injected_task = f"""【キャラクター設定（必ず遵守）】

キャラクター名: {character.name}
概要: {character.summary}

{essential_rules}

---

【タスク】
{task}

【重要】
- 上記キャラクター設定に従って執筆すること
- キャラクターの話し方・価値観を厳守すること
- NG事項を絶対に書かないこと
"""
        return injected_task

    def _inject_with_context(self, task: str, context: CharacterContext) -> str:
        """
        CharacterContextを使った注入（新方式）

        Args:
            task: 元のタスク
            context: キャラクターコンテキスト

        Returns:
            str: 注入されたタスク
        """
        # 必須セクションを抽出
        essential_rules = self.extract_essential_sections(context.definition)

        # 戦略情報を取得
        phase_info = json.dumps(
            context.strategy.get('current_phase', {}),
            ensure_ascii=False,
            indent=2
        )
        prohibited_info = self._format_prohibited(context.strategy)

        # index.jsonからsummaryを取得
        summary = ""
        if self._loader:
            try:
                char_config = self._loader.index.get("characters", {}).get(context.character_id, {})
                summary = char_config.get("summary", "")
            except Exception:
                pass

        injected_task = f"""【キャラクター設定（必ず遵守）】

キャラクター名: {context.name}
概要: {summary}

■ 現在のフェーズ制限
{phase_info}

■ 禁止事項
{prohibited_info}

{essential_rules}

---

【タスク】
{task}

【重要】
- 上記キャラクター設定に従って執筆すること
- 現在フェーズの制限を厳守すること
- NG表現を絶対に使用しないこと
"""
        return injected_task

    def _get_character_for_flow_legacy(self, flow_name: str) -> Optional[CharacterConfig]:
        """
        フローに対応するキャラクターを取得（後方互換用）

        Args:
            flow_name: フロー名

        Returns:
            CharacterConfig: キャラクター設定（なければNone）
        """
        # フロー→キャラクターマッピングを確認
        mapping = self.config.get("flow_character_mapping", {})
        char_id = mapping.get(flow_name, self.config.get("default_character"))

        if not char_id:
            return None

        # キャラクター情報取得
        characters = self.config.get("characters", {})
        char_data = characters.get(char_id)

        if not char_data:
            return None

        # 定義ファイル読み込み
        definition_content = self.load_character_definition(char_id)

        return CharacterConfig(
            name=char_data.get("name", ""),
            definition_path=char_data.get("definition_path", ""),
            summary=char_data.get("summary", ""),
            definition_content=definition_content
        )

    def get_consistency_check_prompt(self, flow_name: str) -> str:
        """
        キャラクター一貫性チェック用のプロンプトを生成

        Human Voice Checker向け

        Args:
            flow_name: フロー名

        Returns:
            str: チェックプロンプト
        """
        # フロー→キャラクターマッピングから取得
        mapping = self.config.get("flow_character_mapping", {})
        character_id = mapping.get(flow_name, self.config.get("default_character"))

        if not character_id:
            return ""

        # 新しいCharacterLoaderを優先使用
        name = ""
        if self._loader:
            try:
                context = self._loader.load(character_id)
                name = context.name
            except Exception:
                pass

        if not name:
            # 後方互換
            characters = self.config.get("characters", {})
            char_data = characters.get(character_id, {})
            name = char_data.get("name", character_id)

        return f"""
【キャラクター一貫性チェック】

対象キャラクター: {name}

チェック項目:
1. 一人称がキャラクター設定値と一致するか
2. 語尾がキャラクター設定のトーンパターンと一致するか
3. 「絶対」「必ず」「間違いなく」など強い断定を使っていないか
4. 「教えます」「伝授」など上から目線の表現を使っていないか
5. 「〜ではないでしょうか」「いかがでしょうか」などAI臭い表現を使っていないか
6. 失敗談・迷い・ぼやきなど人間味のある表現が含まれているか
7. キャラクター設定のポジショニングになっているか
8. 「完璧な成功報告」ではなく「試行錯誤の共有」になっているか

FAIL判定基準:
- 上記チェック項目のうち3つ以上に違反
- NG事項（config/rules/で定義済み）に該当
"""
