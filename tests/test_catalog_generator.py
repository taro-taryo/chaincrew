"""
CatalogGenerator テスト

IMPROVE-002対応: AST解析による自動機能カタログ生成のテスト
"""

import pytest
import json
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

# catalog_generatorモジュールが存在するかチェック
try:
    from catalog_generator import (
        CatalogGenerator,
        ModuleInfo,
        ClassInfo,
        FunctionInfo,
    )
    CATALOG_GENERATOR_AVAILABLE = True
except ImportError:
    CATALOG_GENERATOR_AVAILABLE = False
    # ダミー定義
    CatalogGenerator = None
    ModuleInfo = None
    ClassInfo = None
    FunctionInfo = None

pytestmark = pytest.mark.skipif(
    not CATALOG_GENERATOR_AVAILABLE,
    reason="catalog_generator module not available"
)


class TestCatalogGeneratorInit:
    """CatalogGenerator初期化テスト"""

    def test_init_creates_generator(self):
        """初期化が正常に完了する"""
        generator = CatalogGenerator()
        assert generator is not None
        assert generator.modules == []

    def test_init_with_base_path(self, tmp_path):
        """base_pathを指定して初期化"""
        generator = CatalogGenerator(base_path=tmp_path)
        assert generator.base_path == tmp_path


class TestAnalyzeFile:
    """ファイル解析テスト"""

    @pytest.fixture
    def generator(self, tmp_path):
        return CatalogGenerator(base_path=tmp_path)

    def test_analyze_simple_module(self, generator, tmp_path):
        """シンプルなモジュールを解析"""
        test_file = tmp_path / "simple.py"
        test_file.write_text('''
"""モジュールのdocstring"""

def hello(name: str) -> str:
    """挨拶を返す"""
    return f"Hello, {name}"
''')
        result = generator.analyze_file(test_file)

        assert result is not None
        assert result.docstring == "モジュールのdocstring"
        assert len(result.functions) == 1
        assert result.functions[0].name == "hello"
        assert result.functions[0].docstring == "挨拶を返す"

    def test_analyze_class(self, generator, tmp_path):
        """クラスを解析"""
        test_file = tmp_path / "with_class.py"
        test_file.write_text('''
class MyClass:
    """クラスのdocstring"""

    def __init__(self, value: int):
        self.value = value

    def get_value(self) -> int:
        """値を取得"""
        return self.value
''')
        result = generator.analyze_file(test_file)

        assert result is not None
        assert len(result.classes) == 1
        assert result.classes[0].name == "MyClass"
        assert result.classes[0].docstring == "クラスのdocstring"
        assert len(result.classes[0].methods) == 2

    def test_analyze_async_function(self, generator, tmp_path):
        """非同期関数を解析"""
        test_file = tmp_path / "async_module.py"
        test_file.write_text('''
async def fetch_data(url: str) -> dict:
    """データを非同期で取得"""
    pass
''')
        result = generator.analyze_file(test_file)

        assert result is not None
        assert len(result.functions) == 1
        assert result.functions[0].is_async is True

    def test_analyze_imports(self, generator, tmp_path):
        """インポートを解析"""
        test_file = tmp_path / "imports.py"
        test_file.write_text('''
import os
import json
from pathlib import Path
from typing import List, Dict
''')
        result = generator.analyze_file(test_file)

        assert result is not None
        assert "os" in result.imports
        assert "json" in result.imports
        assert "pathlib" in result.from_imports
        assert "typing" in result.from_imports

    def test_analyze_decorators(self, generator, tmp_path):
        """デコレータを解析"""
        test_file = tmp_path / "decorated.py"
        test_file.write_text('''
from dataclasses import dataclass

@dataclass
class Config:
    """設定クラス"""
    name: str
    value: int
''')
        result = generator.analyze_file(test_file)

        assert result is not None
        assert len(result.classes) == 1
        assert "dataclass" in result.classes[0].decorators

    def test_analyze_syntax_error(self, generator, tmp_path):
        """構文エラーのあるファイルはNone"""
        test_file = tmp_path / "syntax_error.py"
        test_file.write_text("def broken(")

        result = generator.analyze_file(test_file)
        assert result is None


class TestAnalyzeDirectory:
    """ディレクトリ解析テスト"""

    @pytest.fixture
    def generator(self, tmp_path):
        return CatalogGenerator(base_path=tmp_path)

    def test_analyze_directory(self, generator, tmp_path):
        """ディレクトリを解析"""
        # テストファイルを作成
        (tmp_path / "module1.py").write_text('"""Module 1"""\ndef func1(): pass')
        (tmp_path / "module2.py").write_text('"""Module 2"""\ndef func2(): pass')

        results = generator.analyze_directory(tmp_path)

        assert len(results) == 2

    def test_analyze_directory_excludes_pycache(self, generator, tmp_path):
        """__pycache__を除外"""
        (tmp_path / "module.py").write_text('def func(): pass')
        pycache = tmp_path / "__pycache__"
        pycache.mkdir()
        (pycache / "module.cpython-311.pyc").write_text("")

        results = generator.analyze_directory(tmp_path)

        # __pycache__内のファイルは含まれない
        assert all("__pycache__" not in m.path for m in results)


class TestGenerateMarkdown:
    """Markdown生成テスト"""

    def test_generate_markdown(self, tmp_path):
        """Markdownを生成"""
        generator = CatalogGenerator(base_path=tmp_path)

        # テストモジュールを追加
        generator.modules = [
            ModuleInfo(
                name="test_module",
                path="test_module.py",
                docstring="テストモジュール",
                classes=[
                    ClassInfo(
                        name="TestClass",
                        docstring="テストクラス",
                        methods=[
                            FunctionInfo(name="test_method", docstring="テストメソッド")
                        ]
                    )
                ],
                functions=[
                    FunctionInfo(name="test_func", docstring="テスト関数", args=["arg1", "arg2"])
                ],
                line_count=100
            )
        ]

        markdown = generator.generate_markdown(title="テストカタログ")

        assert "# テストカタログ" in markdown
        assert "test_module" in markdown
        assert "TestClass" in markdown
        assert "test_func" in markdown

    def test_generate_markdown_includes_summary(self, tmp_path):
        """サマリーを含む"""
        generator = CatalogGenerator(base_path=tmp_path)
        generator.modules = [
            ModuleInfo(name="m1", path="m1.py", line_count=50),
            ModuleInfo(name="m2", path="m2.py", line_count=100),
        ]

        markdown = generator.generate_markdown()

        assert "モジュール数 | 2" in markdown
        assert "150" in markdown  # 総行数


class TestGenerateJson:
    """JSON生成テスト"""

    def test_generate_json(self, tmp_path):
        """JSONを生成"""
        generator = CatalogGenerator(base_path=tmp_path)
        generator.modules = [
            ModuleInfo(
                name="test_module",
                path="test_module.py",
                docstring="テスト",
                line_count=100
            )
        ]

        json_str = generator.generate_json()
        data = json.loads(json_str)

        assert "generated_at" in data
        assert "summary" in data
        assert "modules" in data
        assert data["summary"]["module_count"] == 1

    def test_generate_json_includes_classes(self, tmp_path):
        """クラス情報を含む"""
        generator = CatalogGenerator(base_path=tmp_path)
        generator.modules = [
            ModuleInfo(
                name="test",
                path="test.py",
                classes=[
                    ClassInfo(name="MyClass", docstring="クラス")
                ],
                line_count=50
            )
        ]

        json_str = generator.generate_json()
        data = json.loads(json_str)

        assert len(data["modules"][0]["classes"]) == 1
        assert data["modules"][0]["classes"][0]["name"] == "MyClass"


class TestGetStats:
    """統計情報テスト"""

    def test_get_stats(self, tmp_path):
        """統計情報を取得"""
        generator = CatalogGenerator(base_path=tmp_path)
        generator.modules = [
            ModuleInfo(
                name="m1",
                path="m1.py",
                classes=[ClassInfo(name="C1")],
                functions=[FunctionInfo(name="f1")],
                imports=["os", "json"],
                line_count=100
            ),
            ModuleInfo(
                name="m2",
                path="m2.py",
                classes=[ClassInfo(name="C2"), ClassInfo(name="C3")],
                imports=["os"],  # 重複
                line_count=200
            )
        ]

        stats = generator.get_stats()

        assert stats["module_count"] == 2
        assert stats["class_count"] == 3
        assert stats["function_count"] == 1
        assert stats["total_lines"] == 300
        assert stats["unique_imports"] == 2  # os, json


class TestModuleInfo:
    """ModuleInfoモデルのテスト"""

    def test_to_dict(self):
        """辞書変換"""
        module = ModuleInfo(
            name="test",
            path="test.py",
            docstring="テスト",
            line_count=100
        )
        d = module.to_dict()

        assert d["name"] == "test"
        assert d["path"] == "test.py"
        assert d["docstring"] == "テスト"


class TestClassInfo:
    """ClassInfoモデルのテスト"""

    def test_to_dict(self):
        """辞書変換"""
        cls = ClassInfo(
            name="MyClass",
            docstring="クラス",
            bases=["BaseClass"],
            methods=[FunctionInfo(name="method1")]
        )
        d = cls.to_dict()

        assert d["name"] == "MyClass"
        assert d["bases"] == ["BaseClass"]
        assert len(d["methods"]) == 1


class TestFunctionInfo:
    """FunctionInfoモデルのテスト"""

    def test_to_dict(self):
        """辞書変換"""
        func = FunctionInfo(
            name="my_func",
            docstring="関数",
            args=["arg1: str", "arg2: int"],
            returns="bool",
            is_async=True
        )
        d = func.to_dict()

        assert d["name"] == "my_func"
        assert d["args"] == ["arg1: str", "arg2: int"]
        assert d["returns"] == "bool"
        assert d["is_async"] is True
