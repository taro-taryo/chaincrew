#!/usr/bin/env python3
"""
キャラクターローダー

投稿処理前にキャラクター定義・戦略を強制的に読み込む。
ファイルが存在しない場合は例外を発生させ、投稿を阻止する。

バージョン: 1.0.0
作成日: 2026-01-17
"""

import json
from pathlib import Path
from dataclasses import dataclass
from typing import Optional


class CharacterLoadError(Exception):
    """キャラクター読み込みエラー（投稿禁止）"""
    pass


class StrategyLoadError(Exception):
    """戦略読み込みエラー（投稿禁止）"""
    pass


@dataclass
class CharacterContext:
    """キャラクターコンテキスト（投稿判断に必要な全情報）"""
    character_id: str
    name: str
    definition: str              # キャラクター定義全文
    strategy: dict               # 戦略設定
    ng_expressions: dict         # NG表現リスト
    checklist: Optional[str]     # チェックリスト


class CharacterLoader:
    """
    キャラクター情報の強制ロード

    投稿前に必ず呼び出す。
    必須ファイルがない場合は例外を発生させる。
    """

    def __init__(self, base_path: Path):
        """
        初期化

        Args:
            base_path: プロジェクトのベースパス
        """
        if isinstance(base_path, str):
            base_path = Path(base_path)
        self.base_path = base_path
        self.index_path = base_path / "config" / "characters" / "index.json"
        self._index = None

    @property
    def index(self) -> dict:
        """キャラクターインデックス（遅延ロード）"""
        if self._index is None:
            if not self.index_path.exists():
                raise CharacterLoadError(
                    f"キャラクターインデックスが見つかりません: {self.index_path}"
                )
            try:
                self._index = json.loads(self.index_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as e:
                raise CharacterLoadError(
                    f"キャラクターインデックスのJSON解析に失敗しました: {self.index_path}\n"
                    f"エラー: {e}"
                )
        return self._index

    def get_character_for_platform(self, platform: str) -> str:
        """
        プラットフォームのデフォルトキャラクターIDを取得

        Args:
            platform: プラットフォーム名

        Returns:
            str: キャラクターID

        Raises:
            CharacterLoadError: キャラクターが設定されていない場合
        """
        defaults = self.index.get("platform_defaults", {})
        char_id = defaults.get(platform)
        if not char_id:
            char_id = self.index.get("default_character")
        if not char_id:
            raise CharacterLoadError(
                f"プラットフォーム '{platform}' のキャラクターが設定されていません"
            )
        return char_id

    def get_character_config(self, character_id: str) -> dict:
        """
        キャラクター設定を取得

        Args:
            character_id: キャラクターID

        Returns:
            dict: キャラクター設定

        Raises:
            CharacterLoadError: キャラクターが登録されていない場合
        """
        characters = self.index.get("characters", {})
        char_config = characters.get(character_id)
        if not char_config:
            raise CharacterLoadError(
                f"キャラクター '{character_id}' が登録されていません"
            )
        return char_config

    def _safe_resolve_path(self, path_str: str, raise_on_invalid: bool = True) -> Optional[Path]:
        """
        パスを安全に解決（パストラバーサル対策）

        Args:
            path_str: パス文字列
            raise_on_invalid: 不正パスで例外を発生させるか

        Returns:
            Path: 解決されたパス（不正な場合はNone）

        Raises:
            CharacterLoadError: raise_on_invalid=Trueかつ不正パスの場合
        """
        try:
            resolved = (self.base_path / path_str.lstrip("/")).resolve()
            base_resolved = self.base_path.resolve()

            # base_pathの配下にあることを確認
            if not str(resolved).startswith(str(base_resolved)):
                if raise_on_invalid:
                    raise CharacterLoadError(
                        f"不正なファイルパスです（ベースディレクトリ外へのアクセス）: {path_str}"
                    )
                return None

            return resolved
        except Exception as e:
            if raise_on_invalid:
                raise CharacterLoadError(f"パス解決エラー: {path_str}\nエラー: {e}")
            return None

    def load(self, character_id: str) -> CharacterContext:
        """
        キャラクター情報を強制ロード

        必須ファイルがない場合は例外を発生させる。

        Args:
            character_id: キャラクターID

        Returns:
            CharacterContext: 投稿判断に必要な全情報

        Raises:
            CharacterLoadError: キャラクター定義がない場合
            StrategyLoadError: 戦略ファイルがない場合
        """
        char_config = self.get_character_config(character_id)
        paths = char_config.get("paths", {})

        # 1. キャラクター定義（必須）
        def_path_str = paths.get("definition", "")
        if not def_path_str:
            raise CharacterLoadError(
                f"キャラクター '{character_id}' の定義ファイルパスが設定されていません"
            )
        def_path = self._safe_resolve_path(def_path_str)
        if not def_path.exists():
            raise CharacterLoadError(
                f"キャラクター定義ファイルが見つかりません: {def_path}\n"
                f"投稿は禁止されます。"
            )
        definition = def_path.read_text(encoding="utf-8")

        # 2. 戦略ファイル（必須）
        strategy_path_str = paths.get("strategy", "")
        if not strategy_path_str:
            raise StrategyLoadError(
                f"キャラクター '{character_id}' の戦略ファイルパスが設定されていません"
            )
        strategy_path = self._safe_resolve_path(strategy_path_str)
        if not strategy_path.exists():
            raise StrategyLoadError(
                f"戦略ファイルが見つかりません: {strategy_path}\n"
                f"投稿は禁止されます。"
            )
        try:
            strategy = json.loads(strategy_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise StrategyLoadError(
                f"戦略ファイルのJSON解析に失敗しました: {strategy_path}\n"
                f"エラー: {e}"
            )

        # 3. NG表現リスト（任意だが推奨）
        ng_path_str = paths.get("ng_expressions", "")
        ng_expressions = {}
        if ng_path_str:
            ng_path = self._safe_resolve_path(ng_path_str, raise_on_invalid=False)
            if ng_path and ng_path.exists():
                try:
                    ng_expressions = json.loads(ng_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    pass  # NG表現は任意なのでエラーでも続行

        # 4. チェックリスト（任意）
        checklist_path_str = paths.get("checklist", "")
        checklist = None
        if checklist_path_str:
            checklist_path = self._safe_resolve_path(checklist_path_str, raise_on_invalid=False)
            if checklist_path and checklist_path.exists():
                checklist = checklist_path.read_text(encoding="utf-8")

        return CharacterContext(
            character_id=character_id,
            name=char_config.get("name", ""),
            definition=definition,
            strategy=strategy,
            ng_expressions=ng_expressions,
            checklist=checklist
        )

    def load_for_platform(self, platform: str) -> CharacterContext:
        """
        プラットフォームのデフォルトキャラクターをロード

        Args:
            platform: プラットフォーム名

        Returns:
            CharacterContext: キャラクターコンテキスト
        """
        char_id = self.get_character_for_platform(platform)
        return self.load(char_id)

    def get_queue_path(self, character_id: str) -> Path:
        """
        キャラクター別キューファイルのパスを取得

        Args:
            character_id: キャラクターID

        Returns:
            Path: キューファイルのパス

        Raises:
            CharacterLoadError: パスが設定されていない場合、または不正なパスの場合
        """
        char_config = self.get_character_config(character_id)
        paths = char_config.get("paths", {})
        queue_path_str = paths.get("queue", "")
        if not queue_path_str:
            raise CharacterLoadError(
                f"キャラクター '{character_id}' のキューパスが設定されていません"
            )
        return self._safe_resolve_path(queue_path_str)

    def list_characters(self) -> list:
        """
        登録されている全キャラクターのリストを取得

        Returns:
            list: キャラクター情報のリスト
        """
        characters = self.index.get("characters", {})
        result = []
        for char_id, char_data in characters.items():
            result.append({
                "id": char_id,
                "name": char_data.get("name", ""),
                "status": char_data.get("status", "unknown"),
                "platforms": char_data.get("platforms", []),
                "summary": char_data.get("summary", "")
            })
        return result


# 後方互換用のグローバルインスタンス生成関数
def get_loader(base_path: Optional[Path] = None) -> CharacterLoader:
    """
    CharacterLoaderのインスタンスを取得

    Args:
        base_path: ベースパス（省略時はスクリプトの親ディレクトリ）

    Returns:
        CharacterLoader: ローダーインスタンス
    """
    if base_path is None:
        base_path = Path(__file__).parent.parent
    return CharacterLoader(base_path)


if __name__ == "__main__":
    # テスト実行
    import sys

    base_path = Path(__file__).parent.parent
    loader = CharacterLoader(base_path)

    print("=== キャラクターローダー テスト ===\n")

    # キャラクター一覧
    print("【登録キャラクター】")
    for char in loader.list_characters():
        print(f"  - {char['id']}: {char['name']} ({char['status']})")
    print()

    # デフォルトキャラクターロード
    try:
        char_id = loader.get_character_for_platform("default")
        print(f"【デフォルトキャラクター】{char_id}")

        context = loader.load(char_id)
        print(f"  名前: {context.name}")
        print(f"  定義ファイル: {len(context.definition)} 文字")
        print(f"  戦略: {context.strategy.get('meta', {}).get('version', 'N/A')}")
        print(f"  NG表現: {len(context.ng_expressions)} エントリ")
        print(f"  チェックリスト: {'あり' if context.checklist else 'なし'}")

        # 戦略の現在フェーズ
        phase = context.strategy.get("current_phase", {})
        print(f"\n【現在フェーズ】")
        print(f"  名前: {phase.get('name', 'N/A')}")
        print(f"  制限: {', '.join(phase.get('restrictions', []))}")

        print("\n[OK] テスト成功")

    except (CharacterLoadError, StrategyLoadError) as e:
        print(f"[ERROR] {e}")
        sys.exit(1)
