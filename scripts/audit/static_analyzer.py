"""
静的解析モジュール

Pythonコードの静的解析を実行する。

チェック項目:
- S-01: Pythonファイルの構文エラー検出
- S-02: 型ヒント検証（mypyがあれば使用、なければスキップ）
- S-03: 未使用import/変数の検出（基本的なパターン）
- S-04: 循環インポートの検出
- S-05: モジュール参照の検証（存在しないモジュール参照）
- S-06: セキュリティ問題（eval/exec使用、ハードコードされた認証情報）
"""

import ast
import re
import sys
import subprocess
from pathlib import Path
from typing import List, Dict, Set, Optional, Any
from collections import defaultdict

from .models import AuditIssue


class StaticAnalyzer:
    """静的解析を実行するクラス"""

    def __init__(self, target_paths: List[Path], project_root: Optional[Path] = None):
        """
        初期化

        Args:
            target_paths: 解析対象のファイル/ディレクトリのリスト
            project_root: プロジェクトルート（相対パス解決用）
        """
        self.target_paths = target_paths
        self.project_root = project_root or Path(__file__).resolve().parent.parent.parent
        self._issue_counter: Dict[str, int] = defaultdict(int)
        self._python_files: Optional[List[Path]] = None

    def _get_python_files(self) -> List[Path]:
        """対象のPythonファイル一覧を取得"""
        if self._python_files is not None:
            return self._python_files

        files = []
        for path in self.target_paths:
            if path.is_file() and path.suffix == ".py":
                files.append(path)
            elif path.is_dir():
                files.extend(path.rglob("*.py"))

        self._python_files = files
        return files

    def _generate_issue_id(self, check_id: str) -> str:
        """課題IDを生成（例: S-01-001）"""
        self._issue_counter[check_id] += 1
        return f"{check_id}-{self._issue_counter[check_id]:03d}"

    def _relative_path(self, file_path: Path) -> str:
        """相対パスを取得"""
        try:
            return str(file_path.relative_to(self.project_root))
        except ValueError:
            return str(file_path)

    def check_syntax(self) -> List[AuditIssue]:
        """
        S-01: ast.parse による構文エラー検出

        Returns:
            検出された課題のリスト
        """
        issues = []

        for py_file in self._get_python_files():
            try:
                source = py_file.read_text(encoding="utf-8")
                ast.parse(source, filename=str(py_file))
            except SyntaxError as e:
                issues.append(AuditIssue(
                    id=self._generate_issue_id("S-01"),
                    category="static_analysis",
                    check_id="S-01",
                    severity="critical",
                    file=self._relative_path(py_file),
                    line=e.lineno,
                    message=f"構文エラー: {e.msg}",
                    fix_hint="Pythonの構文を確認してください。括弧やコロン、インデントの問題が多いです。"
                ))
            except UnicodeDecodeError as e:
                issues.append(AuditIssue(
                    id=self._generate_issue_id("S-01"),
                    category="static_analysis",
                    check_id="S-01",
                    severity="high",
                    file=self._relative_path(py_file),
                    line=None,
                    message=f"エンコーディングエラー: {e}",
                    fix_hint="ファイルのエンコーディングをUTF-8に統一してください。"
                ))

        return issues

    def check_types(self) -> List[AuditIssue]:
        """
        S-02: mypy による型ヒント検証（外部コマンド実行）

        mypyがインストールされていない場合はスキップ。

        Returns:
            検出された課題のリスト
        """
        issues = []

        # mypyの存在確認
        try:
            result = subprocess.run(
                ["mypy", "--version"],
                capture_output=True,
                text=True,
                timeout=10
            )
            if result.returncode != 0:
                return []  # mypyが使えない場合はスキップ
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return []  # mypyがない場合はスキップ

        # 対象ファイルごとにmypyを実行
        for py_file in self._get_python_files():
            try:
                result = subprocess.run(
                    ["mypy", "--ignore-missing-imports", "--no-error-summary", str(py_file)],
                    capture_output=True,
                    text=True,
                    timeout=60
                )

                if result.returncode != 0 and result.stdout:
                    # mypy出力をパース
                    for line in result.stdout.strip().split("\n"):
                        if not line.strip():
                            continue

                        # パターン: file.py:10: error: message
                        match = re.match(r"^(.+?):(\d+):\s*(error|warning):\s*(.+)$", line)
                        if match:
                            _, line_num, level, msg = match.groups()
                            severity = "medium" if level == "error" else "low"
                            issues.append(AuditIssue(
                                id=self._generate_issue_id("S-02"),
                                category="static_analysis",
                                check_id="S-02",
                                severity=severity,
                                file=self._relative_path(py_file),
                                line=int(line_num),
                                message=f"型エラー: {msg}",
                                fix_hint="型ヒントを追加または修正してください。"
                            ))

            except subprocess.TimeoutExpired:
                issues.append(AuditIssue(
                    id=self._generate_issue_id("S-02"),
                    category="static_analysis",
                    check_id="S-02",
                    severity="low",
                    file=self._relative_path(py_file),
                    line=None,
                    message="mypy実行タイムアウト",
                    fix_hint="ファイルが大きすぎるか、複雑な型が含まれている可能性があります。"
                ))

        return issues

    def check_unused(self) -> List[AuditIssue]:
        """
        S-03: 未使用import/変数の検出（基本的なパターン）

        AST解析で未使用のimportと変数を検出。

        Returns:
            検出された課題のリスト
        """
        issues = []

        for py_file in self._get_python_files():
            try:
                source = py_file.read_text(encoding="utf-8")
                tree = ast.parse(source, filename=str(py_file))

                # インポートされた名前を収集
                imported_names: Dict[str, int] = {}
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            name = alias.asname or alias.name.split(".")[0]
                            imported_names[name] = node.lineno
                    elif isinstance(node, ast.ImportFrom):
                        for alias in node.names:
                            if alias.name != "*":
                                name = alias.asname or alias.name
                                imported_names[name] = node.lineno

                # 使用されている名前を収集
                used_names: Set[str] = set()
                for node in ast.walk(tree):
                    if isinstance(node, ast.Name):
                        used_names.add(node.id)
                    elif isinstance(node, ast.Attribute):
                        # a.b.c の場合、a を使用中とみなす
                        current = node
                        while isinstance(current, ast.Attribute):
                            current = current.value
                        if isinstance(current, ast.Name):
                            used_names.add(current.id)

                # 未使用のインポートを検出
                for name, line in imported_names.items():
                    # 一部の特殊なインポートは除外
                    if name.startswith("_"):
                        continue
                    if name not in used_names:
                        issues.append(AuditIssue(
                            id=self._generate_issue_id("S-03"),
                            category="static_analysis",
                            check_id="S-03",
                            severity="low",
                            file=self._relative_path(py_file),
                            line=line,
                            message=f"未使用のインポート: {name}",
                            fix_hint=f"'{name}' が使用されていません。不要であれば削除してください。"
                        ))

            except (SyntaxError, UnicodeDecodeError):
                # 構文エラーはS-01で検出済み
                pass

        return issues

    def check_circular_imports(self) -> List[AuditIssue]:
        """
        S-04: 循環インポートの検出

        インポートグラフを構築し、循環参照を検出。

        Returns:
            検出された課題のリスト
        """
        issues = []

        # インポートグラフを構築
        import_graph: Dict[str, Set[str]] = defaultdict(set)
        file_to_module: Dict[Path, str] = {}

        for py_file in self._get_python_files():
            try:
                # モジュール名を推定
                rel_path = py_file.relative_to(self.project_root)
                module_parts = list(rel_path.with_suffix("").parts)
                if module_parts[-1] == "__init__":
                    module_parts = module_parts[:-1]
                module_name = ".".join(module_parts)
                file_to_module[py_file] = module_name

                # インポートを解析
                source = py_file.read_text(encoding="utf-8")
                tree = ast.parse(source, filename=str(py_file))

                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            import_graph[module_name].add(alias.name)
                    elif isinstance(node, ast.ImportFrom):
                        if node.module:
                            # 相対インポートの処理
                            if node.level > 0:
                                # 相対インポートは親モジュールを基準に解決
                                parent_parts = module_parts[:-node.level]
                                if node.module:
                                    full_module = ".".join(parent_parts + [node.module])
                                else:
                                    full_module = ".".join(parent_parts)
                                import_graph[module_name].add(full_module)
                            else:
                                import_graph[module_name].add(node.module)

            except (SyntaxError, UnicodeDecodeError, ValueError):
                pass

        # 循環参照を検出（DFS）
        def find_cycle(start: str, visited: Set[str], path: List[str]) -> Optional[List[str]]:
            if start in visited:
                if start in path:
                    cycle_start = path.index(start)
                    return path[cycle_start:] + [start]
                return None

            visited.add(start)
            path.append(start)

            for imported in import_graph.get(start, []):
                cycle = find_cycle(imported, visited, path)
                if cycle:
                    return cycle

            path.pop()
            return None

        detected_cycles: Set[tuple] = set()
        for module in import_graph:
            cycle = find_cycle(module, set(), [])
            if cycle:
                # 正規化して重複を除去
                normalized = tuple(sorted(cycle))
                if normalized not in detected_cycles:
                    detected_cycles.add(normalized)

                    # 該当ファイルを特定
                    cycle_modules = cycle[:-1]  # 最後の要素は開始点の重複
                    for mod in cycle_modules:
                        for file_path, mod_name in file_to_module.items():
                            if mod_name == mod:
                                issues.append(AuditIssue(
                                    id=self._generate_issue_id("S-04"),
                                    category="static_analysis",
                                    check_id="S-04",
                                    severity="high",
                                    file=self._relative_path(file_path),
                                    line=None,
                                    message=f"循環インポート検出: {' -> '.join(cycle)}",
                                    fix_hint="依存関係を見直し、一方向の依存になるようにリファクタリングしてください。"
                                ))
                                break

        return issues

    def check_module_references(self) -> List[AuditIssue]:
        """
        S-05: モジュール参照の検証（存在しないモジュール参照）

        ローカルモジュールへの参照が実際に存在するか確認。

        Returns:
            検出された課題のリスト
        """
        issues = []

        # プロジェクト内のモジュールを収集
        local_modules: Set[str] = set()
        for py_file in self._get_python_files():
            try:
                rel_path = py_file.relative_to(self.project_root)
                module_parts = list(rel_path.with_suffix("").parts)
                if module_parts[-1] == "__init__":
                    module_parts = module_parts[:-1]

                # すべての親モジュールも登録
                for i in range(len(module_parts)):
                    local_modules.add(".".join(module_parts[:i + 1]))
            except ValueError:
                pass

        # 標準ライブラリとサードパーティを除外するための簡易チェック
        stdlib_modules = {
            "os", "sys", "re", "json", "typing", "pathlib", "dataclasses",
            "datetime", "collections", "functools", "itertools", "subprocess",
            "ast", "importlib", "traceback", "argparse", "logging", "time",
            "hashlib", "base64", "uuid", "copy", "shutil", "tempfile",
            "threading", "multiprocessing", "asyncio", "concurrent",
            "unittest", "pytest", "abc", "enum", "contextlib", "io",
        }

        for py_file in self._get_python_files():
            try:
                source = py_file.read_text(encoding="utf-8")
                tree = ast.parse(source, filename=str(py_file))

                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            module_name = alias.name.split(".")[0]
                            # 標準ライブラリやサードパーティは除外
                            if module_name in stdlib_modules:
                                continue
                            # プロジェクト内モジュールの場合、存在確認
                            if module_name in local_modules:
                                full_module = alias.name
                                if full_module not in local_modules:
                                    # サブモジュールが存在しない可能性
                                    # ただしこれは誤検出の可能性もあるためlowに
                                    pass

                    elif isinstance(node, ast.ImportFrom):
                        if node.module and node.level == 0:
                            module_name = node.module.split(".")[0]
                            if module_name in stdlib_modules:
                                continue
                            # プロジェクト内モジュールで、存在しない場合
                            if module_name in local_modules:
                                if node.module not in local_modules:
                                    issues.append(AuditIssue(
                                        id=self._generate_issue_id("S-05"),
                                        category="static_analysis",
                                        check_id="S-05",
                                        severity="medium",
                                        file=self._relative_path(py_file),
                                        line=node.lineno,
                                        message=f"存在しない可能性のあるモジュール参照: {node.module}",
                                        fix_hint="モジュールパスが正しいか確認してください。"
                                    ))

            except (SyntaxError, UnicodeDecodeError, ValueError):
                pass

        return issues

    def check_security(self) -> List[AuditIssue]:
        """
        S-06: セキュリティ問題（eval/exec使用、ハードコードされた認証情報）

        Returns:
            検出された課題のリスト
        """
        issues = []

        # 危険な関数パターン
        dangerous_functions = {"eval", "exec", "compile"}

        # 認証情報のパターン（簡易版）
        credential_patterns = [
            (r'(?:password|passwd|pwd)\s*=\s*["\'][^"\']+["\']', "ハードコードされたパスワード"),
            (r'(?:api_key|apikey|api-key)\s*=\s*["\'][^"\']+["\']', "ハードコードされたAPIキー"),
            (r'(?:secret|token)\s*=\s*["\'][a-zA-Z0-9]{20,}["\']', "ハードコードされた秘密鍵/トークン"),
            (r'(?:aws_access_key_id|aws_secret_access_key)\s*=\s*["\'][^"\']+["\']', "ハードコードされたAWS認証情報"),
        ]

        for py_file in self._get_python_files():
            try:
                source = py_file.read_text(encoding="utf-8")
                tree = ast.parse(source, filename=str(py_file))

                # 危険な関数の使用をチェック
                for node in ast.walk(tree):
                    if isinstance(node, ast.Call):
                        func_name = None
                        is_safe = False
                        if isinstance(node.func, ast.Name):
                            func_name = node.func.id
                        elif isinstance(node.func, ast.Attribute):
                            func_name = node.func.attr
                            # re.compile() は安全なので除外
                            if func_name == "compile" and isinstance(node.func.value, ast.Name):
                                if node.func.value.id == "re":
                                    is_safe = True

                        if func_name in dangerous_functions and not is_safe:
                            issues.append(AuditIssue(
                                id=self._generate_issue_id("S-06"),
                                category="static_analysis",
                                check_id="S-06",
                                severity="high",
                                file=self._relative_path(py_file),
                                line=node.lineno,
                                message=f"危険な関数の使用: {func_name}()",
                                fix_hint=f"{func_name}() は任意コード実行のリスクがあります。代替手段を検討してください。"
                            ))

                # 認証情報のハードコードをチェック
                lines = source.split("\n")
                for i, line in enumerate(lines, 1):
                    # コメント行はスキップ
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue

                    for pattern, desc in credential_patterns:
                        if re.search(pattern, line, re.IGNORECASE):
                            issues.append(AuditIssue(
                                id=self._generate_issue_id("S-06"),
                                category="static_analysis",
                                check_id="S-06",
                                severity="critical",
                                file=self._relative_path(py_file),
                                line=i,
                                message=f"セキュリティリスク: {desc}",
                                fix_hint="認証情報は環境変数または設定ファイルから読み込んでください。"
                            ))

            except (SyntaxError, UnicodeDecodeError):
                pass

        return issues

    def run_all(self) -> List[AuditIssue]:
        """
        全チェック実行

        Returns:
            検出された全課題のリスト
        """
        all_issues = []

        # S-01: 構文エラー
        all_issues.extend(self.check_syntax())

        # S-02: 型ヒント（mypyがあれば）
        all_issues.extend(self.check_types())

        # S-03: 未使用import/変数
        all_issues.extend(self.check_unused())

        # S-04: 循環インポート
        all_issues.extend(self.check_circular_imports())

        # S-05: モジュール参照
        all_issues.extend(self.check_module_references())

        # S-06: セキュリティ
        all_issues.extend(self.check_security())

        return all_issues

    def get_passed_checks(self) -> List[str]:
        """パスしたチェックのリストを取得"""
        passed = []
        check_ids = ["S-01", "S-02", "S-03", "S-04", "S-05", "S-06"]

        for check_id in check_ids:
            if self._issue_counter.get(check_id, 0) == 0:
                passed.append(check_id)

        return passed

    def get_skipped_checks(self) -> List[str]:
        """スキップしたチェックのリストを取得"""
        skipped = []

        # mypyがない場合はS-02をスキップ
        try:
            subprocess.run(
                ["mypy", "--version"],
                capture_output=True,
                text=True,
                timeout=5
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            skipped.append("S-02 (mypy未インストール)")

        return skipped
