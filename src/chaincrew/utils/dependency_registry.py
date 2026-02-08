"""
ChainCrew v3.5 - 依存関係レジストリ

エージェント定義とPythonコード間の依存関係を追跡し、
更新漏れを検出する。

問題の背景:
- エージェント定義(.md)を作成/更新した際、参照するPythonコード
  (pmo_integrator.py等)の更新漏れが発生した
- 完了条件に「依存先コードの更新チェック」が欠落していた
"""

import re
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, List, Set, Optional


@dataclass
class DependencyInfo:
    """依存関係情報"""
    source_file: str           # 依存元ファイル
    target_file: str           # 依存先ファイル
    dependency_type: str       # "agent_reference", "import", "config_mapping"
    line_numbers: List[int] = field(default_factory=list)  # 参照箇所


@dataclass
class ImpactAnalysis:
    """影響範囲分析結果"""
    affected_files: List[str]  # 影響を受けるファイル
    requires_update: List[str] # 更新が必要なファイル
    update_suggestions: Dict[str, str] = field(default_factory=dict)  # ファイル→更新内容


class DependencyRegistry:
    """
    依存関係レジストリ

    機能:
    1. エージェント定義とPythonコード間の依存関係を追跡
    2. 変更時の影響範囲を分析
    3. 更新漏れを検出
    """

    # エージェント名を参照しているPythonファイル群
    PYTHON_FILES_WITH_AGENT_REFS = [
        "pmo_integrator.py",
        "flow_router.py",
        "constants.py",
        "agent_runner.py",
    ]

    # 依存関係のパターン定義
    DEPENDENCY_PATTERNS = {
        # pmo_integrator.py内のドメイン→専門家マッピング
        "domain_decomposer": r'"(\w+)":\s*"([a-z\-]+)"',
        # constants.py内のフロー定義
        "flow_agent": r'"([a-z\-]+)"',
        # agent_runner.py内のエージェント呼び出し
        "agent_call": r'agent_name\s*=\s*["\']([a-z\-]+)["\']',
    }

    def __init__(self, base_path: Path):
        self.base_path = base_path
        self.agents_path = base_path / "agents"
        self.scripts_path = base_path / "scripts" / "chaincrew"
        self._cache: Dict[str, Set[str]] = {}

    def get_agent_names(self) -> Set[str]:
        """
        定義されているエージェント名一覧を取得

        Returns:
            Set[str]: エージェント名のセット
        """
        if "agents" in self._cache:
            return self._cache["agents"]

        agents = set()
        if self.agents_path.exists():
            for md_file in self.agents_path.glob("*.md"):
                # ファイル名から.mdを除去
                agent_name = md_file.stem
                agents.add(agent_name)

        self._cache["agents"] = agents
        return agents

    def get_referenced_agents_in_python(self, python_file: Path) -> Dict[str, List[int]]:
        """
        Pythonファイル内で参照されているエージェント名を取得

        Args:
            python_file: 検査対象のPythonファイル

        Returns:
            Dict[str, List[int]]: エージェント名→行番号リスト
        """
        references = {}

        if not python_file.exists():
            return references

        content = python_file.read_text(encoding="utf-8")
        lines = content.split("\n")

        # エージェント名パターン（ハイフン区切りの小文字）
        agent_pattern = r'["\']([a-z]+(?:-[a-z]+)*)["\']'

        existing_agents = self.get_agent_names()

        for i, line in enumerate(lines, 1):
            matches = re.findall(agent_pattern, line)
            for match in matches:
                # 既存エージェント名と照合
                if match in existing_agents or self._looks_like_agent_name(match):
                    if match not in references:
                        references[match] = []
                    references[match].append(i)

        return references

    def _looks_like_agent_name(self, name: str) -> bool:
        """エージェント名らしいかを判定"""
        # 2文字以上、ハイフン区切り、小文字のみ
        if len(name) < 3:
            return False
        if not re.match(r'^[a-z]+(-[a-z]+)*$', name):
            return False
        # 一般的な単語（キーワード）は除外
        excluded = {
            "auto", "content", "default", "none", "true", "false",
            "exec", "pmo", "qa", "utf-8", "utf-8-sig"
        }
        if name in excluded:
            return False
        return True

    def analyze_impact(self, changed_file: str) -> ImpactAnalysis:
        """
        ファイル変更時の影響範囲を分析

        Args:
            changed_file: 変更されたファイル（エージェント定義など）

        Returns:
            ImpactAnalysis: 影響範囲分析結果
        """
        affected = []
        requires_update = []
        suggestions = {}

        # エージェント定義ファイルの場合
        if changed_file.endswith(".md") and "/agents/" in changed_file:
            agent_name = Path(changed_file).stem

            # このエージェントを参照しているPythonファイルを探す
            for py_file_name in self.PYTHON_FILES_WITH_AGENT_REFS:
                py_file = self.scripts_path / py_file_name
                if py_file.exists():
                    refs = self.get_referenced_agents_in_python(py_file)
                    if agent_name in refs:
                        affected.append(str(py_file))
                        # 参照箇所の確認が必要
                        suggestions[str(py_file)] = (
                            f"エージェント '{agent_name}' への参照あり "
                            f"(行: {refs[agent_name]}). 整合性を確認する。"
                        )

        # 新規エージェント追加の場合、マッピング追加が必要か判定
        if changed_file.endswith(".md"):
            agent_name = Path(changed_file).stem

            # pmo_integrator.pyのDOMAIN_DECOMPOSERSにマッピングが必要か
            if self._is_task_decomposer(agent_name):
                pmo_file = self.scripts_path / "pmo_integrator.py"
                if pmo_file.exists():
                    content = pmo_file.read_text(encoding="utf-8")
                    if agent_name not in content:
                        requires_update.append(str(pmo_file))
                        suggestions[str(pmo_file)] = (
                            f"DOMAIN_DECOMPOSERS に '{agent_name}' のマッピング追加が必要"
                        )

        return ImpactAnalysis(
            affected_files=affected,
            requires_update=requires_update,
            update_suggestions=suggestions
        )

    def _is_task_decomposer(self, agent_name: str) -> bool:
        """タスク分解専門家かを判定"""
        return agent_name.endswith("-task-decomposer") or agent_name == "pmo-task"

    def check_consistency(self) -> Dict[str, List[str]]:
        """
        全体の整合性チェック

        Returns:
            Dict[str, List[str]]: 問題カテゴリ→問題リスト
        """
        issues = {
            "missing_agent_definitions": [],  # 参照されているが定義がない
            "orphan_agents": [],              # 定義はあるがどこからも参照されていない
            "missing_mappings": [],           # マッピング追加が必要
        }

        existing_agents = self.get_agent_names()
        referenced_agents = set()

        # 全Pythonファイルから参照エージェントを収集
        for py_file_name in self.PYTHON_FILES_WITH_AGENT_REFS:
            py_file = self.scripts_path / py_file_name
            if py_file.exists():
                refs = self.get_referenced_agents_in_python(py_file)
                referenced_agents.update(refs.keys())

        # 参照されているが定義がない
        for agent in referenced_agents:
            if agent not in existing_agents:
                issues["missing_agent_definitions"].append(agent)

        # 定義はあるがどこからも参照されていない（警告レベル）
        # ただしこれは意図的な場合もあるのでスキップ

        # タスク分解専門家のマッピング確認
        pmo_file = self.scripts_path / "pmo_integrator.py"
        if pmo_file.exists():
            pmo_content = pmo_file.read_text(encoding="utf-8")
            for agent in existing_agents:
                if self._is_task_decomposer(agent):
                    if agent not in pmo_content:
                        issues["missing_mappings"].append(
                            f"{agent} → pmo_integrator.py DOMAIN_DECOMPOSERS"
                        )

        return issues

    def get_dependencies_for_file(self, file_path: str) -> List[DependencyInfo]:
        """
        特定ファイルの依存関係を取得

        Args:
            file_path: ファイルパス

        Returns:
            List[DependencyInfo]: 依存関係リスト
        """
        dependencies = []
        path = Path(file_path)

        if path.suffix == ".md" and "agents" in str(path):
            # エージェント定義の場合
            agent_name = path.stem

            for py_file_name in self.PYTHON_FILES_WITH_AGENT_REFS:
                py_file = self.scripts_path / py_file_name
                if py_file.exists():
                    refs = self.get_referenced_agents_in_python(py_file)
                    if agent_name in refs:
                        dependencies.append(DependencyInfo(
                            source_file=str(path),
                            target_file=str(py_file),
                            dependency_type="agent_reference",
                            line_numbers=refs[agent_name]
                        ))

        return dependencies
