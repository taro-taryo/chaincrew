"""
ChainCrew パスリゾルバー

全モジュールが使うプロジェクトルートとサブディレクトリのパスを一元管理。

パス解決の優先順位:
1. CHAINCREW_PROJECT_ROOT 環境変数（明示指定）
2. カレントディレクトリから上方探索（.chaincrew マーカーファイル）
3. カレントディレクトリ（フォールバック）

pip install -e でフレームワークをインストールした場合でも、
消費プロジェクト側のディレクトリを正しく解決する。
"""

import os
from functools import lru_cache
from pathlib import Path

# プロジェクトルート検出に使うマーカーファイル
_MARKER_FILES = [".chaincrew", "pyproject.toml"]


def _find_project_root_from_cwd() -> Path:
    """
    カレントディレクトリから上方向にプロジェクトルートを探索。
    .chaincrew または pyproject.toml を含むディレクトリを返す。
    """
    current = Path.cwd().resolve()
    for directory in [current, *current.parents]:
        # .chaincrew マーカーを優先
        if (directory / ".chaincrew").exists():
            return directory
        # pyproject.toml があれば候補（chaincrew関連か確認）
        pyproject = directory / "pyproject.toml"
        if pyproject.exists():
            try:
                content = pyproject.read_text(encoding="utf-8")
                if "chaincrew" in content:
                    return directory
            except Exception:
                pass
    return Path.cwd().resolve()


@lru_cache(maxsize=1)
def get_project_root() -> Path:
    """
    プロジェクトルートを返す。

    解決順序:
    1. CHAINCREW_PROJECT_ROOT 環境変数
    2. cwd から上方探索
    3. cwd フォールバック
    """
    env_root = os.environ.get("CHAINCREW_PROJECT_ROOT")
    if env_root:
        return Path(env_root).resolve()
    return _find_project_root_from_cwd()


# サブディレクトリアクセサ
def get_data_dir() -> Path:
    return get_project_root() / "data"


def get_config_dir() -> Path:
    return get_project_root() / "config"


def get_status_dir() -> Path:
    return get_project_root() / "status"


def get_logs_dir() -> Path:
    return get_project_root() / "logs"


def get_agents_dir() -> Path:
    return get_project_root() / "agents"


def get_scripts_dir() -> Path:
    return get_project_root() / "scripts"


def get_docs_dir() -> Path:
    return get_project_root() / "docs"


def get_outputs_dir() -> Path:
    return get_project_root() / "outputs"
