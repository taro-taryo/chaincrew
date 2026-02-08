"""
Patch Generator - 修復パッチ生成

IMPROVE-001対応: 自己修復メカニズムの一部として、
診断結果から修復パッチを生成する。

設計書: /docs/designs/self-healing-mechanism.md
"""

import re
import subprocess
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Dict, Any, List
from pathlib import Path

from .failure_analyzer import Diagnosis, FailureCategory


class PatchType(Enum):
    """パッチ種別"""
    COMMAND = "command"      # シェルコマンド実行
    EDIT = "edit"            # ファイル編集
    CREATE = "create"        # ファイル作成
    DELETE = "delete"        # ファイル削除
    CONFIG = "config"        # 設定変更


@dataclass
class Patch:
    """修復パッチ"""
    type: PatchType
    description: str
    content: str = ""
    file_path: Optional[str] = None
    old_content: Optional[str] = None
    new_content: Optional[str] = None
    confidence: float = 0.8
    requires_confirmation: bool = False

    def to_dict(self) -> Dict[str, Any]:
        """辞書形式に変換"""
        return {
            "type": self.type.value,
            "description": self.description,
            "content": self.content,
            "file_path": self.file_path,
            "old_content": self.old_content[:200] if self.old_content else None,
            "new_content": self.new_content[:200] if self.new_content else None,
            "confidence": self.confidence,
            "requires_confirmation": self.requires_confirmation,
        }


@dataclass
class PatchResult:
    """パッチ適用結果"""
    success: bool
    patch: Patch
    message: str = ""
    error: Optional[str] = None


# pip installで解決可能なモジュール（よく使われるもの）
KNOWN_PIP_PACKAGES = {
    "requests": "requests",
    "numpy": "numpy",
    "pandas": "pandas",
    "pytest": "pytest",
    "flask": "flask",
    "django": "django",
    "aiohttp": "aiohttp",
    "httpx": "httpx",
    "pydantic": "pydantic",
    "sqlalchemy": "sqlalchemy",
    "redis": "redis",
    "celery": "celery",
    "boto3": "boto3",
    "pillow": "Pillow",
    "opencv": "opencv-python",
    "cv2": "opencv-python",
    "yaml": "pyyaml",
    "dotenv": "python-dotenv",
    "jwt": "pyjwt",
    "bs4": "beautifulsoup4",
    "beautifulsoup4": "beautifulsoup4",
    "lxml": "lxml",
    "anthropic": "anthropic",
    "openai": "openai",
}


class PatchGenerator:
    """
    修復パッチ生成器

    診断結果から適切な修復パッチを生成する。
    """

    def __init__(self, base_path: Path = None):
        self.base_path = base_path or Path.cwd()

    def generate(self, diagnosis: Diagnosis) -> List[Patch]:
        """
        診断結果から修復パッチを生成

        Args:
            diagnosis: 失敗診断結果

        Returns:
            生成されたパッチのリスト
        """
        if not diagnosis.is_healable:
            return []

        strategies = {
            FailureCategory.IMPORT_ERROR: self._fix_import_error,
            FailureCategory.SYNTAX_ERROR: self._fix_syntax_error,
            FailureCategory.TYPE_ERROR: self._fix_type_error,
            FailureCategory.ASSERTION_FAILURE: self._fix_assertion_failure,
            FailureCategory.ATTRIBUTE_ERROR: self._fix_attribute_error,
            FailureCategory.MISSING_FILE: self._fix_missing_file,
            FailureCategory.CONFIG_ERROR: self._fix_config_error,
        }

        strategy = strategies.get(diagnosis.category)
        if strategy:
            return strategy(diagnosis)

        return []

    def _fix_import_error(self, diagnosis: Diagnosis) -> List[Patch]:
        """インポートエラーの修復"""
        patches = []
        module_name = diagnosis.extracted_info.get("module_name", "")
        import_name = diagnosis.extracted_info.get("import_name", "")

        # 1. pip installで解決可能か確認
        pip_package = KNOWN_PIP_PACKAGES.get(module_name)
        if pip_package:
            patches.append(Patch(
                type=PatchType.COMMAND,
                description=f"パッケージ {pip_package} をインストール",
                content=f"pip install {pip_package}",
                confidence=0.95,
            ))
            return patches

        # 2. ローカルモジュールの可能性
        if module_name and not module_name.startswith("_"):
            # モジュールファイルを探す
            possible_paths = self._find_module_candidates(module_name)
            if possible_paths:
                # sys.path修正を提案
                patches.append(Patch(
                    type=PatchType.EDIT,
                    description=f"sys.pathにモジュールパスを追加",
                    content=f"import sys; sys.path.insert(0, '{possible_paths[0].parent}')",
                    confidence=0.7,
                    requires_confirmation=True,
                ))

        # 3. import_nameが指定されている場合（cannot import name）
        if import_name and diagnosis.file_path:
            patches.append(Patch(
                type=PatchType.EDIT,
                description=f"'{import_name}' のインポートパスを確認",
                file_path=diagnosis.file_path,
                content=f"# '{import_name}' が {module_name} からエクスポートされているか確認",
                confidence=0.5,
                requires_confirmation=True,
            ))

        # 4. 汎用的なpip install提案
        if not patches and module_name:
            patches.append(Patch(
                type=PatchType.COMMAND,
                description=f"パッケージ {module_name} をインストール（推測）",
                content=f"pip install {module_name}",
                confidence=0.6,
                requires_confirmation=True,
            ))

        return patches

    def _fix_syntax_error(self, diagnosis: Diagnosis) -> List[Patch]:
        """構文エラーの修復"""
        patches = []

        if not diagnosis.file_path or not diagnosis.line_number:
            return patches

        file_path = Path(diagnosis.file_path)
        if not file_path.exists():
            return patches

        try:
            lines = file_path.read_text().splitlines()
            if diagnosis.line_number <= len(lines):
                error_line = lines[diagnosis.line_number - 1]

                # インデントエラーの検出と修正
                if "IndentationError" in diagnosis.message:
                    # 前の行のインデントを参考に修正
                    if diagnosis.line_number > 1:
                        prev_line = lines[diagnosis.line_number - 2]
                        prev_indent = len(prev_line) - len(prev_line.lstrip())

                        # ブロック開始後なら+4、そうでなければ同じ
                        if prev_line.rstrip().endswith(":"):
                            expected_indent = prev_indent + 4
                        else:
                            expected_indent = prev_indent

                        fixed_line = " " * expected_indent + error_line.lstrip()
                        patches.append(Patch(
                            type=PatchType.EDIT,
                            description="インデントを修正",
                            file_path=str(file_path),
                            old_content=error_line,
                            new_content=fixed_line,
                            confidence=0.8,
                        ))

                # 閉じ括弧の欠落
                elif "(" in error_line and ")" not in error_line:
                    patches.append(Patch(
                        type=PatchType.EDIT,
                        description="閉じ括弧を追加",
                        file_path=str(file_path),
                        old_content=error_line,
                        new_content=error_line.rstrip() + ")",
                        confidence=0.6,
                        requires_confirmation=True,
                    ))

                # コロンの欠落
                elif re.match(r"^\s*(def|class|if|elif|else|for|while|try|except|finally|with)\b", error_line):
                    if not error_line.rstrip().endswith(":"):
                        patches.append(Patch(
                            type=PatchType.EDIT,
                            description="コロンを追加",
                            file_path=str(file_path),
                            old_content=error_line,
                            new_content=error_line.rstrip() + ":",
                            confidence=0.7,
                        ))

        except Exception:
            pass

        return patches

    def _fix_type_error(self, diagnosis: Diagnosis) -> List[Patch]:
        """型エラーの修復"""
        patches = []
        message = diagnosis.message.lower()

        # 引数の数の問題
        if "positional argument" in message or "keyword argument" in message:
            patches.append(Patch(
                type=PatchType.EDIT,
                description="関数呼び出しの引数を確認・修正",
                file_path=diagnosis.file_path,
                content="# 関数のシグネチャと呼び出し箇所の引数を確認してください",
                confidence=0.5,
                requires_confirmation=True,
            ))

        # None型へのアクセス
        if "'nonetype'" in message:
            patches.append(Patch(
                type=PatchType.EDIT,
                description="None チェックを追加",
                file_path=diagnosis.file_path,
                content="# 変数がNoneでないことを確認するチェックを追加してください",
                confidence=0.6,
                requires_confirmation=True,
            ))

        return patches

    def _fix_assertion_failure(self, diagnosis: Diagnosis) -> List[Patch]:
        """アサーション失敗の修復"""
        patches = []

        # アサーション失敗は通常、本体コードの修正が必要
        # 自動修正は難しいため、確認を要求
        actual = diagnosis.extracted_info.get("actual", "")
        expected = diagnosis.extracted_info.get("expected", "")

        if actual and expected:
            patches.append(Patch(
                type=PatchType.EDIT,
                description=f"期待値と実際の値の不一致を修正（{expected} != {actual}）",
                file_path=diagnosis.file_path,
                content=f"# 期待値: {expected}, 実際: {actual}",
                confidence=0.4,
                requires_confirmation=True,
            ))

        return patches

    def _fix_attribute_error(self, diagnosis: Diagnosis) -> List[Patch]:
        """属性エラーの修復"""
        patches = []
        object_type = diagnosis.extracted_info.get("object_type", "")
        attribute_name = diagnosis.extracted_info.get("attribute_name", "")

        if object_type and attribute_name:
            # よくある間違いの修正提案
            common_fixes = {
                ("dict", "append"): "リストではなく辞書です。dict[key] = value を使用",
                ("list", "get"): "辞書ではなくリストです。list[index] または in 演算子を使用",
                ("str", "append"): "文字列は不変です。+ 演算子で連結",
                ("NoneType", "*"): "変数がNoneです。初期化またはNoneチェックが必要",
            }

            for (obj, attr), suggestion in common_fixes.items():
                if obj.lower() in object_type.lower() and (attr == "*" or attr == attribute_name):
                    patches.append(Patch(
                        type=PatchType.EDIT,
                        description=suggestion,
                        file_path=diagnosis.file_path,
                        confidence=0.7,
                        requires_confirmation=True,
                    ))
                    break

        return patches

    def _fix_missing_file(self, diagnosis: Diagnosis) -> List[Patch]:
        """ファイル不足の修復"""
        patches = []
        file_path = diagnosis.extracted_info.get("file_path", "")

        if file_path:
            path = Path(file_path)

            # ディレクトリ作成
            if not path.parent.exists():
                patches.append(Patch(
                    type=PatchType.COMMAND,
                    description=f"ディレクトリ {path.parent} を作成",
                    content=f"mkdir -p '{path.parent}'",
                    confidence=0.9,
                ))

            # 空ファイル作成（設定ファイルの場合）
            if path.suffix in [".json", ".yaml", ".yml", ".toml", ".ini", ".cfg"]:
                default_content = self._get_default_config_content(path.suffix)
                patches.append(Patch(
                    type=PatchType.CREATE,
                    description=f"設定ファイル {path.name} を作成",
                    file_path=str(path),
                    content=default_content,
                    confidence=0.7,
                    requires_confirmation=True,
                ))
            elif path.suffix == ".py":
                # __init__.py の場合
                if path.name == "__init__.py":
                    patches.append(Patch(
                        type=PatchType.CREATE,
                        description=f"__init__.py を作成",
                        file_path=str(path),
                        content="# Auto-generated\n",
                        confidence=0.9,
                    ))

        return patches

    def _fix_config_error(self, diagnosis: Diagnosis) -> List[Patch]:
        """設定エラーの修復"""
        patches = []
        key_name = diagnosis.extracted_info.get("key_name", "")

        if key_name:
            patches.append(Patch(
                type=PatchType.EDIT,
                description=f"設定キー '{key_name}' を追加または確認",
                file_path=diagnosis.file_path,
                content=f"# キー '{key_name}' が設定ファイルに存在するか確認してください",
                confidence=0.5,
                requires_confirmation=True,
            ))

        return patches

    def _find_module_candidates(self, module_name: str) -> List[Path]:
        """モジュール候補を検索"""
        candidates = []

        # scripts/ ディレクトリを検索
        for pattern in [f"**/{module_name}.py", f"**/{module_name}/__init__.py"]:
            candidates.extend(self.base_path.glob(pattern))

        return candidates[:5]  # 上位5件まで

    def _get_default_config_content(self, suffix: str) -> str:
        """デフォルト設定ファイル内容を取得"""
        defaults = {
            ".json": "{}",
            ".yaml": "# Configuration\n",
            ".yml": "# Configuration\n",
            ".toml": "# Configuration\n",
            ".ini": "[DEFAULT]\n",
            ".cfg": "[DEFAULT]\n",
        }
        return defaults.get(suffix, "")

    def apply(self, patch: Patch) -> PatchResult:
        """
        パッチを適用

        Args:
            patch: 適用するパッチ

        Returns:
            適用結果
        """
        try:
            if patch.type == PatchType.COMMAND:
                return self._apply_command(patch)
            elif patch.type == PatchType.EDIT:
                return self._apply_edit(patch)
            elif patch.type == PatchType.CREATE:
                return self._apply_create(patch)
            elif patch.type == PatchType.DELETE:
                return self._apply_delete(patch)
            else:
                return PatchResult(
                    success=False,
                    patch=patch,
                    error=f"未対応のパッチタイプ: {patch.type}"
                )
        except Exception as e:
            return PatchResult(
                success=False,
                patch=patch,
                error=str(e)
            )

    def _apply_command(self, patch: Patch) -> PatchResult:
        """コマンドパッチを適用"""
        try:
            result = subprocess.run(
                patch.content,
                shell=True,
                capture_output=True,
                text=True,
                timeout=60
            )
            if result.returncode == 0:
                return PatchResult(
                    success=True,
                    patch=patch,
                    message=result.stdout or "コマンド実行成功"
                )
            else:
                return PatchResult(
                    success=False,
                    patch=patch,
                    error=result.stderr or f"終了コード: {result.returncode}"
                )
        except subprocess.TimeoutExpired:
            return PatchResult(
                success=False,
                patch=patch,
                error="コマンドがタイムアウトしました"
            )

    def _apply_edit(self, patch: Patch) -> PatchResult:
        """編集パッチを適用"""
        if not patch.file_path or not patch.old_content or not patch.new_content:
            return PatchResult(
                success=False,
                patch=patch,
                error="編集に必要な情報が不足しています"
            )

        file_path = Path(patch.file_path)
        if not file_path.exists():
            return PatchResult(
                success=False,
                patch=patch,
                error=f"ファイルが存在しません: {file_path}"
            )

        content = file_path.read_text()
        if patch.old_content not in content:
            return PatchResult(
                success=False,
                patch=patch,
                error="置換対象の文字列が見つかりません"
            )

        new_content = content.replace(patch.old_content, patch.new_content, 1)
        file_path.write_text(new_content)

        return PatchResult(
            success=True,
            patch=patch,
            message=f"ファイルを編集しました: {file_path}"
        )

    def _apply_create(self, patch: Patch) -> PatchResult:
        """ファイル作成パッチを適用"""
        if not patch.file_path:
            return PatchResult(
                success=False,
                patch=patch,
                error="ファイルパスが指定されていません"
            )

        file_path = Path(patch.file_path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(patch.content or "")

        return PatchResult(
            success=True,
            patch=patch,
            message=f"ファイルを作成しました: {file_path}"
        )

    def _apply_delete(self, patch: Patch) -> PatchResult:
        """ファイル削除パッチを適用"""
        if not patch.file_path:
            return PatchResult(
                success=False,
                patch=patch,
                error="ファイルパスが指定されていません"
            )

        file_path = Path(patch.file_path)
        if not file_path.exists():
            return PatchResult(
                success=True,
                patch=patch,
                message="ファイルは既に存在しません"
            )

        file_path.unlink()
        return PatchResult(
            success=True,
            patch=patch,
            message=f"ファイルを削除しました: {file_path}"
        )


def get_generator(base_path: Path = None) -> PatchGenerator:
    """PatchGeneratorインスタンスを取得"""
    return PatchGenerator(base_path)
