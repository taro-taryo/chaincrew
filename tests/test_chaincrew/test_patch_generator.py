"""
PatchGenerator テスト

IMPROVE-001対応: 自己修復メカニズムのパッチ生成テスト
"""

import pytest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))

from chaincrew.patch_generator import (
    PatchGenerator,
    Patch,
    PatchType,
    PatchResult,
    KNOWN_PIP_PACKAGES,
    get_generator,
)
from chaincrew.failure_analyzer import (
    Diagnosis,
    FailureCategory,
)


class TestPatchGeneratorInit:
    """PatchGenerator初期化テスト"""

    def test_init_creates_generator(self):
        """初期化が正常に完了する"""
        generator = PatchGenerator()
        assert generator is not None

    def test_init_with_base_path(self, tmp_path):
        """base_pathを指定して初期化"""
        generator = PatchGenerator(base_path=tmp_path)
        assert generator.base_path == tmp_path

    def test_get_generator_returns_instance(self):
        """get_generator()がインスタンスを返す"""
        generator = get_generator()
        assert isinstance(generator, PatchGenerator)


class TestGenerateImportErrorPatch:
    """インポートエラーパッチ生成テスト"""

    @pytest.fixture
    def generator(self):
        return PatchGenerator()

    def test_generate_pip_install_for_known_package(self, generator):
        """既知パッケージはpip installを提案"""
        diagnosis = Diagnosis(
            category=FailureCategory.IMPORT_ERROR,
            is_healable=True,
            message="ModuleNotFoundError: No module named 'requests'",
            extracted_info={"module_name": "requests"}
        )
        patches = generator.generate(diagnosis)
        assert len(patches) >= 1
        assert patches[0].type == PatchType.COMMAND
        assert "pip install requests" in patches[0].content
        assert patches[0].confidence >= 0.9

    def test_generate_pip_install_for_unknown_package(self, generator):
        """未知パッケージでもpip installを提案"""
        diagnosis = Diagnosis(
            category=FailureCategory.IMPORT_ERROR,
            is_healable=True,
            message="ModuleNotFoundError: No module named 'somepackage'",
            extracted_info={"module_name": "somepackage"}
        )
        patches = generator.generate(diagnosis)
        assert len(patches) >= 1
        # 未知パッケージは低い信頼度で提案
        pip_patch = [p for p in patches if "pip install" in p.content]
        assert len(pip_patch) >= 1
        assert pip_patch[0].requires_confirmation is True

    def test_no_patch_for_non_healable(self, generator):
        """修復不可能な診断ではパッチなし"""
        diagnosis = Diagnosis(
            category=FailureCategory.EXTERNAL_DEPENDENCY,
            is_healable=False,
            message="ConnectionError"
        )
        patches = generator.generate(diagnosis)
        assert len(patches) == 0


class TestGenerateSyntaxErrorPatch:
    """構文エラーパッチ生成テスト"""

    @pytest.fixture
    def generator(self, tmp_path):
        return PatchGenerator(base_path=tmp_path)

    def test_fix_indentation_error(self, generator, tmp_path):
        """インデントエラーを修正"""
        # テスト用ファイル作成
        test_file = tmp_path / "test.py"
        test_file.write_text("def foo():\nreturn 1\n")

        diagnosis = Diagnosis(
            category=FailureCategory.SYNTAX_ERROR,
            is_healable=True,
            message="IndentationError: expected an indented block",
            file_path=str(test_file),
            line_number=2
        )
        patches = generator.generate(diagnosis)
        assert len(patches) >= 1
        assert patches[0].type == PatchType.EDIT

    def test_fix_missing_colon(self, generator, tmp_path):
        """コロン欠落を修正"""
        test_file = tmp_path / "test.py"
        test_file.write_text("def foo()\n    return 1\n")

        diagnosis = Diagnosis(
            category=FailureCategory.SYNTAX_ERROR,
            is_healable=True,
            message="SyntaxError: invalid syntax",
            file_path=str(test_file),
            line_number=1
        )
        patches = generator.generate(diagnosis)
        colon_patches = [p for p in patches if "コロン" in p.description]
        assert len(colon_patches) >= 1


class TestGenerateMissingFilePatch:
    """ファイル不足パッチ生成テスト"""

    @pytest.fixture
    def generator(self, tmp_path):
        return PatchGenerator(base_path=tmp_path)

    def test_create_missing_directory(self, generator):
        """不足ディレクトリ作成を提案"""
        diagnosis = Diagnosis(
            category=FailureCategory.MISSING_FILE,
            is_healable=True,
            message="FileNotFoundError",
            extracted_info={"file_path": "/path/to/missing/file.json"}
        )
        patches = generator.generate(diagnosis)
        mkdir_patches = [p for p in patches if p.type == PatchType.COMMAND and "mkdir" in p.content]
        assert len(mkdir_patches) >= 1

    def test_create_missing_json_file(self, generator):
        """JSON設定ファイル作成を提案"""
        diagnosis = Diagnosis(
            category=FailureCategory.MISSING_FILE,
            is_healable=True,
            message="FileNotFoundError",
            extracted_info={"file_path": "/path/to/config.json"}
        )
        patches = generator.generate(diagnosis)
        create_patches = [p for p in patches if p.type == PatchType.CREATE]
        assert len(create_patches) >= 1
        assert create_patches[0].content == "{}"

    def test_create_missing_init_py(self, generator):
        """__init__.py作成を提案"""
        diagnosis = Diagnosis(
            category=FailureCategory.MISSING_FILE,
            is_healable=True,
            message="FileNotFoundError",
            extracted_info={"file_path": "/path/to/package/__init__.py"}
        )
        patches = generator.generate(diagnosis)
        init_patches = [p for p in patches if "__init__.py" in p.description]
        assert len(init_patches) >= 1
        assert init_patches[0].confidence >= 0.9


class TestGenerateAttributeErrorPatch:
    """属性エラーパッチ生成テスト"""

    @pytest.fixture
    def generator(self):
        return PatchGenerator()

    def test_suggest_fix_for_dict_append(self, generator):
        """dict.appendの修正を提案"""
        diagnosis = Diagnosis(
            category=FailureCategory.ATTRIBUTE_ERROR,
            is_healable=True,
            message="AttributeError: 'dict' object has no attribute 'append'",
            extracted_info={"object_type": "dict", "attribute_name": "append"}
        )
        patches = generator.generate(diagnosis)
        assert len(patches) >= 1
        assert "辞書" in patches[0].description or "dict" in patches[0].description

    def test_suggest_fix_for_list_get(self, generator):
        """list.getの修正を提案"""
        diagnosis = Diagnosis(
            category=FailureCategory.ATTRIBUTE_ERROR,
            is_healable=True,
            message="AttributeError: 'list' object has no attribute 'get'",
            extracted_info={"object_type": "list", "attribute_name": "get"}
        )
        patches = generator.generate(diagnosis)
        assert len(patches) >= 1


class TestPatchApplication:
    """パッチ適用テスト"""

    @pytest.fixture
    def generator(self, tmp_path):
        return PatchGenerator(base_path=tmp_path)

    def test_apply_create_patch(self, generator, tmp_path):
        """ファイル作成パッチの適用"""
        new_file = tmp_path / "new_file.txt"
        patch = Patch(
            type=PatchType.CREATE,
            description="テストファイル作成",
            file_path=str(new_file),
            content="Hello, World!"
        )
        result = generator.apply(patch)
        assert result.success is True
        assert new_file.exists()
        assert new_file.read_text() == "Hello, World!"

    def test_apply_edit_patch(self, generator, tmp_path):
        """編集パッチの適用"""
        test_file = tmp_path / "test.txt"
        test_file.write_text("Hello, World!")

        patch = Patch(
            type=PatchType.EDIT,
            description="テキスト置換",
            file_path=str(test_file),
            old_content="World",
            new_content="Python"
        )
        result = generator.apply(patch)
        assert result.success is True
        assert test_file.read_text() == "Hello, Python!"

    def test_apply_edit_patch_not_found(self, generator, tmp_path):
        """存在しない文字列の置換は失敗"""
        test_file = tmp_path / "test.txt"
        test_file.write_text("Hello, World!")

        patch = Patch(
            type=PatchType.EDIT,
            description="存在しない文字列の置換",
            file_path=str(test_file),
            old_content="NotExists",
            new_content="New"
        )
        result = generator.apply(patch)
        assert result.success is False

    def test_apply_delete_patch(self, generator, tmp_path):
        """削除パッチの適用"""
        test_file = tmp_path / "to_delete.txt"
        test_file.write_text("Delete me")

        patch = Patch(
            type=PatchType.DELETE,
            description="ファイル削除",
            file_path=str(test_file)
        )
        result = generator.apply(patch)
        assert result.success is True
        assert not test_file.exists()

    def test_apply_command_patch_echo(self, generator):
        """コマンドパッチの適用"""
        patch = Patch(
            type=PatchType.COMMAND,
            description="echoコマンド",
            content="echo 'test'"
        )
        result = generator.apply(patch)
        assert result.success is True


class TestPatch:
    """Patchモデルのテスト"""

    def test_to_dict(self):
        """辞書変換"""
        patch = Patch(
            type=PatchType.COMMAND,
            description="テストコマンド",
            content="echo test",
            confidence=0.9
        )
        d = patch.to_dict()
        assert d["type"] == "command"
        assert d["description"] == "テストコマンド"
        assert d["confidence"] == 0.9

    def test_to_dict_truncates_content(self):
        """長いコンテンツは切り詰められる"""
        long_content = "x" * 300
        patch = Patch(
            type=PatchType.EDIT,
            description="テスト",
            old_content=long_content,
            new_content=long_content
        )
        d = patch.to_dict()
        assert len(d["old_content"]) == 200
        assert len(d["new_content"]) == 200


class TestKnownPipPackages:
    """既知pipパッケージのテスト"""

    def test_common_packages_are_known(self):
        """一般的なパッケージが登録されている"""
        assert "requests" in KNOWN_PIP_PACKAGES
        assert "numpy" in KNOWN_PIP_PACKAGES
        assert "pandas" in KNOWN_PIP_PACKAGES
        assert "pytest" in KNOWN_PIP_PACKAGES

    def test_package_name_mapping(self):
        """パッケージ名のマッピングが正しい"""
        assert KNOWN_PIP_PACKAGES["pillow"] == "Pillow"
        assert KNOWN_PIP_PACKAGES["cv2"] == "opencv-python"
        assert KNOWN_PIP_PACKAGES["yaml"] == "pyyaml"
        assert KNOWN_PIP_PACKAGES["bs4"] == "beautifulsoup4"
