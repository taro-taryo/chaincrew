"""
参照整合性チェックモジュール

モジュール・設定間の参照整合性を検証する。

チェック項目:
- R-01: agents/配下の.mdファイルと実際の参照の整合性
- R-02: config/配下の設定ファイル参照の検証
- R-03: JSONファイル形式と期待される構造の整合性
- R-04: importされるモジュールの存在確認
"""

import ast
import json
import re
import sys
from pathlib import Path
from typing import List, Dict, Set, Optional, Any
from collections import defaultdict

from .models import AuditIssue


class ReferenceChecker:
    """参照整合性を検証するクラス"""

    def __init__(self, project_root: Path):
        """
        初期化

        Args:
            project_root: プロジェクトルートパス
        """
        self.project_root = project_root
        self._issue_counter: Dict[str, int] = defaultdict(int)

    def _generate_issue_id(self, check_id: str) -> str:
        """課題IDを生成（例: R-01-001）"""
        self._issue_counter[check_id] += 1
        return f"{check_id}-{self._issue_counter[check_id]:03d}"

    def _relative_path(self, file_path: Path) -> str:
        """相対パスを取得"""
        try:
            return str(file_path.relative_to(self.project_root))
        except ValueError:
            return str(file_path)

    def _get_flows_agents(self) -> Dict[str, List[str]]:
        """
        FLOWSから各フローのエージェント一覧を取得

        Returns:
            フロー名 -> エージェント名リストの辞書
        """
        flows = {}

        # constants.pyを直接パースしてFLOWSを取得
        constants_path = self.project_root / "scripts" / "chaincrew" / "constants.py"
        if not constants_path.exists():
            return flows

        try:
            # sys.pathに追加してインポート
            scripts_path = str(self.project_root / "scripts")
            if scripts_path not in sys.path:
                sys.path.insert(0, scripts_path)

            # キャッシュをクリアして再インポート
            if "chaincrew.constants" in sys.modules:
                del sys.modules["chaincrew.constants"]

            from chaincrew.constants import FLOWS
            return {name: config.get("agents", []) for name, config in FLOWS.items()}

        except Exception:
            # インポートに失敗した場合は空を返す
            return flows

    def check_agent_definitions(self) -> List[AuditIssue]:
        """
        R-01: agents/配下の.mdファイルとFLOWS辞書の整合性

        FLOWSで参照されているエージェントが実際に存在するかチェック。

        Returns:
            検出された課題のリスト
        """
        issues = []
        agents_dir = self.project_root / "agents"

        if not agents_dir.exists():
            issues.append(AuditIssue(
                id=self._generate_issue_id("R-01"),
                category="reference",
                check_id="R-01",
                severity="critical",
                file="agents/",
                line=None,
                message="agents/ ディレクトリが存在しません",
                fix_hint="agents/ ディレクトリを作成し、エージェント定義ファイルを配置してください。"
            ))
            return issues

        # 実際に存在するエージェント定義ファイル
        existing_agents = {
            f.stem for f in agents_dir.glob("*.md")
        }

        # FLOWSから参照されているエージェント
        flows_agents = self._get_flows_agents()
        referenced_agents: Set[str] = set()
        for agents in flows_agents.values():
            referenced_agents.update(agents)

        # 参照されているが存在しないエージェント
        for agent in referenced_agents:
            if agent not in existing_agents:
                # どのフローで参照されているか特定
                referencing_flows = [
                    flow for flow, agents in flows_agents.items()
                    if agent in agents
                ]
                issues.append(AuditIssue(
                    id=self._generate_issue_id("R-01"),
                    category="reference",
                    check_id="R-01",
                    severity="high",
                    file=f"agents/{agent}.md",
                    line=None,
                    message=f"FLOWSで参照されているエージェント定義が存在しません: {agent}",
                    fix_hint=f"agents/{agent}.md を作成するか、{referencing_flows} フローから参照を削除してください。"
                ))

        # 存在するが参照されていないエージェント（警告レベル）
        for agent in existing_agents:
            if agent not in referenced_agents:
                issues.append(AuditIssue(
                    id=self._generate_issue_id("R-01"),
                    category="reference",
                    check_id="R-01",
                    severity="low",
                    file=f"agents/{agent}.md",
                    line=None,
                    message=f"エージェント定義は存在するがFLOWSで参照されていません: {agent}",
                    fix_hint="このエージェントが不要であれば削除を検討してください。"
                ))

        return issues

    def check_config_references(self) -> List[AuditIssue]:
        """
        R-02: config/配下の設定ファイル参照の検証

        設定ファイル内のパス参照が実際に存在するかチェック。

        Returns:
            検出された課題のリスト
        """
        issues = []
        config_dir = self.project_root / "config"

        if not config_dir.exists():
            issues.append(AuditIssue(
                id=self._generate_issue_id("R-02"),
                category="reference",
                check_id="R-02",
                severity="medium",
                file="config/",
                line=None,
                message="config/ ディレクトリが存在しません",
                fix_hint="config/ ディレクトリを作成してください。"
            ))
            return issues

        # 設定ファイルを走査
        for config_file in config_dir.rglob("*.json"):
            try:
                content = json.loads(config_file.read_text(encoding="utf-8"))
                self._check_path_references_in_config(
                    content, config_file, issues
                )
            except json.JSONDecodeError as e:
                issues.append(AuditIssue(
                    id=self._generate_issue_id("R-02"),
                    category="reference",
                    check_id="R-02",
                    severity="high",
                    file=self._relative_path(config_file),
                    line=e.lineno if hasattr(e, 'lineno') else None,
                    message=f"JSONパースエラー: {e.msg}",
                    fix_hint="JSONの構文を確認してください。"
                ))

        return issues

    def _check_path_references_in_config(
        self,
        obj: Any,
        config_file: Path,
        issues: List[AuditIssue],
        path_keys: Set[str] = None
    ):
        """
        設定オブジェクト内のパス参照を再帰的にチェック

        Args:
            obj: 検査対象オブジェクト
            config_file: 設定ファイルパス
            issues: 課題リスト（変更される）
            path_keys: パス参照と見なすキー名のセット
        """
        if path_keys is None:
            path_keys = {"path", "file", "dir", "directory", "template", "output"}

        if isinstance(obj, dict):
            for key, value in obj.items():
                # キー名がパス参照を示唆する場合
                key_lower = key.lower()
                if any(pk in key_lower for pk in path_keys):
                    if isinstance(value, str) and value:
                        # パスとして解釈を試みる
                        if value.startswith("/"):
                            # 絶対パス
                            target_path = Path(value)
                        else:
                            # 相対パス（プロジェクトルート基準）
                            target_path = self.project_root / value

                        # 存在確認（ファイルまたはディレクトリ）
                        if not target_path.exists():
                            # テンプレート変数（{xxx}）を含む場合はスキップ
                            if not re.search(r'\{[^}]+\}', value):
                                issues.append(AuditIssue(
                                    id=self._generate_issue_id("R-02"),
                                    category="reference",
                                    check_id="R-02",
                                    severity="medium",
                                    file=self._relative_path(config_file),
                                    line=None,
                                    message=f"参照先が存在しません: {key}={value}",
                                    fix_hint=f"{value} を作成するか、設定を修正してください。"
                                ))

                # 再帰的に検査
                self._check_path_references_in_config(value, config_file, issues, path_keys)

        elif isinstance(obj, list):
            for item in obj:
                self._check_path_references_in_config(item, config_file, issues, path_keys)

    def check_json_structure(self) -> List[AuditIssue]:
        """
        R-03: JSONファイル形式と期待される構造の整合性

        重要な設定ファイルが期待される構造を持っているかチェック。

        Returns:
            検出された課題のリスト
        """
        issues = []

        # 期待される構造の定義
        expected_structures = {
            "config/mission.json": {
                "required_keys": ["mission"],
                "description": "ミッション設定ファイル"
            },
            "config/flows/content.json": {
                "required_keys": [],
                "description": "コンテンツフロー設定"
            },
            "config/flows/research.json": {
                "required_keys": [],
                "description": "リサーチフロー設定"
            },
            "config/flows/qa.json": {
                "required_keys": [],
                "description": "QAフロー設定"
            },
            "config/flows/launch.json": {
                "required_keys": [],
                "description": "ローンチフロー設定"
            },
            "config/flows/feasibility.json": {
                "required_keys": [],
                "description": "技術検証フロー設定"
            },
        }

        for rel_path, spec in expected_structures.items():
            config_file = self.project_root / rel_path

            if not config_file.exists():
                # 必須ファイルが存在しない場合
                issues.append(AuditIssue(
                    id=self._generate_issue_id("R-03"),
                    category="reference",
                    check_id="R-03",
                    severity="medium",
                    file=rel_path,
                    line=None,
                    message=f"{spec['description']}が存在しません",
                    fix_hint=f"{rel_path} を作成してください。"
                ))
                continue

            try:
                content = json.loads(config_file.read_text(encoding="utf-8"))

                # 必須キーのチェック
                for required_key in spec.get("required_keys", []):
                    if required_key not in content:
                        issues.append(AuditIssue(
                            id=self._generate_issue_id("R-03"),
                            category="reference",
                            check_id="R-03",
                            severity="high",
                            file=rel_path,
                            line=None,
                            message=f"必須キーがありません: {required_key}",
                            fix_hint=f"'{required_key}' キーを追加してください。"
                        ))

            except json.JSONDecodeError as e:
                issues.append(AuditIssue(
                    id=self._generate_issue_id("R-03"),
                    category="reference",
                    check_id="R-03",
                    severity="high",
                    file=rel_path,
                    line=e.lineno if hasattr(e, 'lineno') else None,
                    message=f"JSONパースエラー: {e.msg}",
                    fix_hint="JSONの構文を確認してください。"
                ))

        return issues

    def check_import_modules(self) -> List[AuditIssue]:
        """
        R-04: importされるモジュールの存在確認

        プロジェクト内のPythonファイルでインポートされている
        ローカルモジュールが実際に存在するかチェック。

        Returns:
            検出された課題のリスト
        """
        issues = []
        scripts_dir = self.project_root / "scripts"

        if not scripts_dir.exists():
            return issues

        # プロジェクト内のPythonモジュールを収集
        local_modules: Dict[str, Path] = {}
        for py_file in scripts_dir.rglob("*.py"):
            try:
                rel_path = py_file.relative_to(scripts_dir)
                module_parts = list(rel_path.with_suffix("").parts)
                if module_parts[-1] == "__init__":
                    module_parts = module_parts[:-1]

                # 各階層のモジュール名を登録
                for i in range(len(module_parts)):
                    module_name = ".".join(module_parts[:i + 1])
                    if module_name not in local_modules:
                        local_modules[module_name] = py_file
            except ValueError:
                pass

        # プロジェクト内のトップレベルパッケージ
        top_level_packages = {
            "chaincrew", "audit", "hooks", "priority_manager", "status_manager"
        }

        # 各ファイルのインポートをチェック
        for py_file in scripts_dir.rglob("*.py"):
            try:
                source = py_file.read_text(encoding="utf-8")
                tree = ast.parse(source, filename=str(py_file))

                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom):
                        if node.module and node.level == 0:
                            module_name = node.module.split(".")[0]

                            # プロジェクト内パッケージの場合
                            if module_name in top_level_packages:
                                full_module = node.module

                                # 完全なモジュールパスが存在するか確認
                                if full_module not in local_modules:
                                    # サブモジュールの場合、親モジュールの存在をチェック
                                    parent_module = ".".join(full_module.split(".")[:-1])
                                    if parent_module and parent_module in local_modules:
                                        # 親は存在するが子が存在しない
                                        issues.append(AuditIssue(
                                            id=self._generate_issue_id("R-04"),
                                            category="reference",
                                            check_id="R-04",
                                            severity="medium",
                                            file=self._relative_path(py_file),
                                            line=node.lineno,
                                            message=f"インポート先モジュールが存在しない可能性: {full_module}",
                                            fix_hint=f"{full_module} モジュールを作成するか、インポートを修正してください。"
                                        ))

                        # 相対インポートのチェック
                        elif node.level > 0:
                            # 相対インポートの解決
                            try:
                                current_dir = py_file.parent
                                for _ in range(node.level - 1):
                                    current_dir = current_dir.parent

                                if node.module:
                                    target_parts = node.module.split(".")
                                    target_path = current_dir
                                    for part in target_parts:
                                        target_path = target_path / part

                                    # .py ファイルまたはディレクトリ（パッケージ）として存在するか
                                    if not (target_path.with_suffix(".py").exists() or
                                            (target_path.is_dir() and (target_path / "__init__.py").exists())):
                                        issues.append(AuditIssue(
                                            id=self._generate_issue_id("R-04"),
                                            category="reference",
                                            check_id="R-04",
                                            severity="high",
                                            file=self._relative_path(py_file),
                                            line=node.lineno,
                                            message=f"相対インポート先が存在しません: {'.' * node.level}{node.module}",
                                            fix_hint="インポートパスを確認してください。"
                                        ))
                            except Exception:
                                pass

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

        # R-01: エージェント定義
        all_issues.extend(self.check_agent_definitions())

        # R-02: 設定ファイル参照
        all_issues.extend(self.check_config_references())

        # R-03: JSON構造
        all_issues.extend(self.check_json_structure())

        # R-04: インポートモジュール
        all_issues.extend(self.check_import_modules())

        return all_issues

    def get_passed_checks(self) -> List[str]:
        """パスしたチェックのリストを取得"""
        passed = []
        check_ids = ["R-01", "R-02", "R-03", "R-04"]

        for check_id in check_ids:
            if self._issue_counter.get(check_id, 0) == 0:
                passed.append(check_id)

        return passed

    def get_skipped_checks(self) -> List[str]:
        """スキップしたチェックのリストを取得"""
        # 現在スキップ対象なし
        return []
