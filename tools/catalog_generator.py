#!/usr/bin/env python3
"""
Catalog Generator - AST解析による自動機能カタログ生成

IMPROVE-002対応: Pythonモジュールのdocstringからカタログを自動生成する。

使用方法:
    python3 scripts/catalog_generator.py scripts/chaincrew/
    python3 scripts/catalog_generator.py scripts/chaincrew/ --output docs/catalog/module-catalog.md
    python3 scripts/catalog_generator.py scripts/chaincrew/ --format json

機能:
    - AST解析によるクラス・関数の抽出
    - docstringからの説明抽出
    - Markdown/JSON形式での出力
    - モジュール依存関係の可視化
"""

import argparse
import ast
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any, List, Set


@dataclass
class FunctionInfo:
    """関数情報"""
    name: str
    docstring: str = ""
    args: List[str] = field(default_factory=list)
    returns: Optional[str] = None
    is_async: bool = False
    decorators: List[str] = field(default_factory=list)
    line_number: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "docstring": self.docstring,
            "args": self.args,
            "returns": self.returns,
            "is_async": self.is_async,
            "decorators": self.decorators,
            "line_number": self.line_number,
        }


@dataclass
class ClassInfo:
    """クラス情報"""
    name: str
    docstring: str = ""
    bases: List[str] = field(default_factory=list)
    methods: List[FunctionInfo] = field(default_factory=list)
    decorators: List[str] = field(default_factory=list)
    line_number: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "docstring": self.docstring,
            "bases": self.bases,
            "methods": [m.to_dict() for m in self.methods],
            "decorators": self.decorators,
            "line_number": self.line_number,
        }


@dataclass
class ModuleInfo:
    """モジュール情報"""
    name: str
    path: str
    docstring: str = ""
    classes: List[ClassInfo] = field(default_factory=list)
    functions: List[FunctionInfo] = field(default_factory=list)
    imports: List[str] = field(default_factory=list)
    from_imports: Dict[str, List[str]] = field(default_factory=dict)
    line_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "path": self.path,
            "docstring": self.docstring,
            "classes": [c.to_dict() for c in self.classes],
            "functions": [f.to_dict() for f in self.functions],
            "imports": self.imports,
            "from_imports": self.from_imports,
            "line_count": self.line_count,
        }


class CatalogGenerator:
    """
    AST解析による機能カタログ生成器

    Pythonソースコードを解析し、クラス・関数・モジュール情報を抽出する。
    """

    def __init__(self, base_path: Path = None):
        self.base_path = base_path or Path.cwd()
        self.modules: List[ModuleInfo] = []

    def analyze_directory(self, directory: Path, pattern: str = "*.py") -> List[ModuleInfo]:
        """
        ディレクトリ内のPythonファイルを解析

        Args:
            directory: 解析対象ディレクトリ
            pattern: ファイルパターン

        Returns:
            モジュール情報のリスト
        """
        self.modules = []

        for py_file in sorted(directory.rglob(pattern)):
            # __pycache__を除外
            if "__pycache__" in str(py_file):
                continue

            try:
                module_info = self.analyze_file(py_file)
                if module_info:
                    self.modules.append(module_info)
            except Exception as e:
                print(f"Warning: {py_file} の解析に失敗: {e}", file=sys.stderr)

        return self.modules

    def analyze_file(self, file_path: Path) -> Optional[ModuleInfo]:
        """
        単一ファイルを解析

        Args:
            file_path: ファイルパス

        Returns:
            モジュール情報
        """
        try:
            source = file_path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except SyntaxError as e:
            print(f"SyntaxError in {file_path}: {e}", file=sys.stderr)
            return None

        # モジュール名を計算
        try:
            relative_path = file_path.relative_to(self.base_path)
            module_name = str(relative_path.with_suffix("")).replace("/", ".")
        except ValueError:
            module_name = file_path.stem

        module_info = ModuleInfo(
            name=module_name,
            path=str(file_path),
            docstring=ast.get_docstring(tree) or "",
            line_count=len(source.splitlines()),
        )

        # トップレベルの要素を解析
        for node in ast.iter_child_nodes(tree):
            if isinstance(node, ast.ClassDef):
                class_info = self._extract_class(node)
                module_info.classes.append(class_info)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                func_info = self._extract_function(node)
                module_info.functions.append(func_info)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    module_info.imports.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    names = [alias.name for alias in node.names]
                    module_info.from_imports[node.module] = names

        return module_info

    def _extract_class(self, node: ast.ClassDef) -> ClassInfo:
        """クラス情報を抽出"""
        class_info = ClassInfo(
            name=node.name,
            docstring=ast.get_docstring(node) or "",
            bases=[self._get_name(base) for base in node.bases],
            decorators=[self._get_name(d) for d in node.decorator_list],
            line_number=node.lineno,
        )

        # メソッドを抽出
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                method_info = self._extract_function(item)
                class_info.methods.append(method_info)

        return class_info

    def _extract_function(self, node) -> FunctionInfo:
        """関数/メソッド情報を抽出"""
        # 引数を抽出
        args = []
        for arg in node.args.args:
            arg_str = arg.arg
            if arg.annotation:
                arg_str += f": {self._get_name(arg.annotation)}"
            args.append(arg_str)

        # 戻り値の型
        returns = None
        if node.returns:
            returns = self._get_name(node.returns)

        return FunctionInfo(
            name=node.name,
            docstring=ast.get_docstring(node) or "",
            args=args,
            returns=returns,
            is_async=isinstance(node, ast.AsyncFunctionDef),
            decorators=[self._get_name(d) for d in node.decorator_list],
            line_number=node.lineno,
        )

    def _get_name(self, node) -> str:
        """ノードから名前を取得"""
        if isinstance(node, ast.Name):
            return node.id
        elif isinstance(node, ast.Attribute):
            return f"{self._get_name(node.value)}.{node.attr}"
        elif isinstance(node, ast.Subscript):
            return f"{self._get_name(node.value)}[{self._get_name(node.slice)}]"
        elif isinstance(node, ast.Constant):
            return repr(node.value)
        elif isinstance(node, ast.Call):
            return self._get_name(node.func)
        elif isinstance(node, ast.Tuple):
            return ", ".join(self._get_name(e) for e in node.elts)
        else:
            return str(type(node).__name__)

    def generate_markdown(self, title: str = "モジュールカタログ") -> str:
        """
        Markdown形式のカタログを生成

        Args:
            title: カタログタイトル

        Returns:
            Markdown文字列
        """
        lines = [
            f"# {title}",
            "",
            f"> 自動生成: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            f"> 生成元: scripts/catalog_generator.py",
            "",
            "---",
            "",
            "## 概要",
            "",
            "| 項目 | 数値 |",
            "|------|------|",
            f"| モジュール数 | {len(self.modules)} |",
            f"| クラス数 | {sum(len(m.classes) for m in self.modules)} |",
            f"| 関数数 | {sum(len(m.functions) for m in self.modules)} |",
            f"| 総行数 | {sum(m.line_count for m in self.modules):,} |",
            "",
            "---",
            "",
        ]

        # モジュール一覧
        lines.append("## モジュール一覧")
        lines.append("")

        for i, module in enumerate(self.modules, 1):
            lines.append(f"### {i}. {module.name}")
            lines.append("")

            if module.docstring:
                # docstringの最初の行を説明として使用
                first_line = module.docstring.split("\n")[0].strip()
                lines.append(f"**説明**: {first_line}")
                lines.append("")

            lines.append(f"**ファイル**: `{module.path}`")
            lines.append(f"**行数**: {module.line_count}")
            lines.append("")

            # クラス
            if module.classes:
                lines.append("#### クラス")
                lines.append("")
                lines.append("| クラス名 | 説明 | メソッド数 |")
                lines.append("|----------|------|-----------|")
                for cls in module.classes:
                    desc = cls.docstring.split("\n")[0][:50] if cls.docstring else "-"
                    lines.append(f"| `{cls.name}` | {desc} | {len(cls.methods)} |")
                lines.append("")

            # 関数
            if module.functions:
                lines.append("#### 関数")
                lines.append("")
                lines.append("| 関数名 | 説明 | 引数 |")
                lines.append("|--------|------|------|")
                for func in module.functions:
                    if func.name.startswith("_") and func.name != "__init__":
                        continue  # プライベート関数はスキップ
                    desc = func.docstring.split("\n")[0][:40] if func.docstring else "-"
                    args = ", ".join(func.args[:3])
                    if len(func.args) > 3:
                        args += ", ..."
                    lines.append(f"| `{func.name}` | {desc} | {args} |")
                lines.append("")

            lines.append("---")
            lines.append("")

        # 依存関係
        lines.append("## 依存関係マップ")
        lines.append("")
        lines.append("```")

        for module in self.modules:
            if module.from_imports:
                deps = list(module.from_imports.keys())[:5]
                lines.append(f"{module.name}")
                for dep in deps:
                    lines.append(f"  └─ {dep}")

        lines.append("```")
        lines.append("")
        lines.append("---")
        lines.append("")
        lines.append("*自動生成: scripts/catalog_generator.py*")

        return "\n".join(lines)

    def generate_json(self) -> str:
        """
        JSON形式のカタログを生成

        Returns:
            JSON文字列
        """
        data = {
            "generated_at": datetime.now().isoformat(),
            "summary": {
                "module_count": len(self.modules),
                "class_count": sum(len(m.classes) for m in self.modules),
                "function_count": sum(len(m.functions) for m in self.modules),
                "total_lines": sum(m.line_count for m in self.modules),
            },
            "modules": [m.to_dict() for m in self.modules],
        }
        return json.dumps(data, ensure_ascii=False, indent=2)

    def get_stats(self) -> Dict[str, Any]:
        """統計情報を取得"""
        all_imports: Set[str] = set()
        for module in self.modules:
            all_imports.update(module.imports)
            all_imports.update(module.from_imports.keys())

        return {
            "module_count": len(self.modules),
            "class_count": sum(len(m.classes) for m in self.modules),
            "function_count": sum(len(m.functions) for m in self.modules),
            "total_lines": sum(m.line_count for m in self.modules),
            "unique_imports": len(all_imports),
            "external_imports": [i for i in all_imports if not i.startswith(".")],
        }


def main():
    """メイン処理"""
    parser = argparse.ArgumentParser(
        description="AST解析による自動機能カタログ生成",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
例:
  python3 scripts/catalog_generator.py scripts/chaincrew/
  python3 scripts/catalog_generator.py scripts/chaincrew/ --output docs/catalog/module-catalog.md
  python3 scripts/catalog_generator.py scripts/chaincrew/ --format json
        """
    )

    parser.add_argument(
        "directory",
        help="解析対象ディレクトリ"
    )
    parser.add_argument(
        "--output", "-o",
        help="出力ファイルパス（省略時は標準出力）"
    )
    parser.add_argument(
        "--format", "-f",
        choices=["markdown", "json"],
        default="markdown",
        help="出力形式（default: markdown）"
    )
    parser.add_argument(
        "--title", "-t",
        default="モジュールカタログ",
        help="カタログタイトル（Markdown形式のみ）"
    )
    parser.add_argument(
        "--pattern", "-p",
        default="*.py",
        help="ファイルパターン（default: *.py）"
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="統計情報のみ表示"
    )

    args = parser.parse_args()

    directory = Path(args.directory)
    if not directory.exists():
        print(f"Error: ディレクトリが存在しません: {directory}", file=sys.stderr)
        return 1

    generator = CatalogGenerator(base_path=directory.parent)
    generator.analyze_directory(directory, pattern=args.pattern)

    if args.stats:
        stats = generator.get_stats()
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return 0

    if args.format == "json":
        output = generator.generate_json()
    else:
        output = generator.generate_markdown(title=args.title)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(output, encoding="utf-8")
        print(f"✅ カタログを生成しました: {output_path}")
    else:
        print(output)

    return 0


if __name__ == "__main__":
    sys.exit(main())
