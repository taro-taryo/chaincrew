"""
pytest共通fixture定義

ChainCrewテストシステム用の共通fixture
"""

import sys
from pathlib import Path

# プロジェクトルートをパスに追加（他のインポートより先に実行）
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_PATH = PROJECT_ROOT / "src"
SCRIPTS_PATH = PROJECT_ROOT / "scripts"

# src/ ディレクトリをパスに追加（chaincrewパッケージ用）
if str(SRC_PATH) not in sys.path:
    sys.path.insert(0, str(SRC_PATH))

# scripts/ ディレクトリをパスに追加
# これにより audit.* などのインポートが可能になる
if str(SCRIPTS_PATH) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PATH))

# chaincrew パッケージを明示的にインポートして、モジュールファインダーを有効化
import chaincrew

import pytest
import json
import tempfile
from typing import Dict, Any, Generator
from unittest.mock import MagicMock


# =============================================================================
# パス関連fixture
# =============================================================================

@pytest.fixture
def project_root() -> Path:
    """プロジェクトルートパス"""
    return PROJECT_ROOT


@pytest.fixture
def chaincrew_path() -> Path:
    """chaincrewモジュールパス"""
    return PROJECT_ROOT / "scripts" / "chaincrew"


@pytest.fixture
def agents_path() -> Path:
    """エージェント定義ディレクトリパス"""
    return PROJECT_ROOT / "agents"


@pytest.fixture
def config_path() -> Path:
    """設定ファイルディレクトリパス"""
    return PROJECT_ROOT / "config"


# =============================================================================
# 一時ファイル/ディレクトリfixture
# =============================================================================

@pytest.fixture
def temp_dir() -> Generator[Path, None, None]:
    """テスト用一時ディレクトリ"""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def sample_agent_dir(temp_dir: Path) -> Path:
    """テスト用エージェント定義ディレクトリ"""
    agent_dir = temp_dir / "agents"
    agent_dir.mkdir()

    # サンプルエージェント作成
    (agent_dir / "test_agent.md").write_text(
        """---
role: Test Agent
model: claude-sonnet-4-20250514
---

# Test Agent

You are a test agent for unit testing.
""",
        encoding="utf-8",
    )

    (agent_dir / "copywriter.md").write_text(
        """---
role: Copywriter
model: claude-sonnet-4-20250514
---

# Copywriter

You write content.
""",
        encoding="utf-8",
    )

    return agent_dir


@pytest.fixture
def temp_config(temp_dir: Path) -> Path:
    """テスト用設定ファイル"""
    config = temp_dir / "config.json"
    config.write_text(
        json.dumps({"test": True, "debug": False}, indent=2),
        encoding="utf-8",
    )
    return config


@pytest.fixture
def temp_output_dir(temp_dir: Path) -> Path:
    """テスト用出力ディレクトリ"""
    output_dir = temp_dir / "output"
    output_dir.mkdir()
    return output_dir


# =============================================================================
# モックfixture
# =============================================================================

@pytest.fixture
def mock_claude_response() -> Dict[str, Any]:
    """Claude CLIレスポンスのモック（成功）"""
    return {
        "success": True,
        "output": "Task completed successfully",
        "exit_code": 0,
    }


@pytest.fixture
def mock_claude_error_response() -> Dict[str, Any]:
    """Claude CLIレスポンスのモック（失敗）"""
    return {
        "success": False,
        "output": "",
        "error": "Error occurred during execution",
        "exit_code": 1,
    }


@pytest.fixture
def mock_subprocess_result() -> MagicMock:
    """subprocess.runの成功結果モック"""
    mock = MagicMock()
    mock.returncode = 0
    mock.stdout = "Task completed successfully"
    mock.stderr = ""
    return mock


@pytest.fixture
def mock_subprocess_error() -> MagicMock:
    """subprocess.runの失敗結果モック"""
    mock = MagicMock()
    mock.returncode = 1
    mock.stdout = ""
    mock.stderr = "Error occurred"
    return mock


# =============================================================================
# 監査システムfixture
# =============================================================================

@pytest.fixture
def sample_audit_issue() -> Dict[str, Any]:
    """サンプル監査課題データ"""
    return {
        "id": "S-01-001",
        "category": "static_analysis",
        "check_id": "S-01",
        "severity": "high",
        "file": "scripts/chaincrew/orchestrator.py",
        "line": 42,
        "message": "Syntax error detected",
        "fix_hint": "Check line 42 for missing parenthesis",
    }


@pytest.fixture
def sample_audit_report_data() -> Dict[str, Any]:
    """サンプル監査レポートデータ"""
    return {
        "timestamp": "2026-01-28T10:00:00",
        "summary": {
            "total_issues": 2,
            "critical": 0,
            "high": 1,
            "medium": 1,
            "low": 0,
        },
        "issues": [
            {
                "id": "S-01-001",
                "category": "static_analysis",
                "check_id": "S-01",
                "severity": "high",
                "file": "scripts/test.py",
                "line": 10,
                "message": "Unused import",
                "fix_hint": "Remove unused import",
            },
            {
                "id": "R-01-001",
                "category": "reference",
                "check_id": "R-01",
                "severity": "medium",
                "file": "scripts/config.py",
                "line": None,
                "message": "Missing module reference",
                "fix_hint": None,
            },
        ],
        "passed_checks": ["S-02", "S-03"],
        "skipped_checks": ["E-01"],
        "execution_time_sec": 5.23,
        "target_path": "scripts/",
        "audit_version": "1.0.0",
    }


# =============================================================================
# タスク関連fixture
# =============================================================================

@pytest.fixture
def sample_task_config() -> Dict[str, Any]:
    """サンプルタスク設定"""
    return {
        "task_id": "test-001",
        "task": "Write a test article",
        "flow_name": "content",
        "completion_conditions": [],
        "max_retries": 3,
    }


@pytest.fixture
def sample_flow_config() -> Dict[str, Any]:
    """サンプルフロー設定"""
    return {
        "name": "content",
        "agents": ["copywriter", "editor", "reviewer"],
        "max_rounds": 5,
    }


# =============================================================================
# テストモード設定（本番データ保護）
# =============================================================================

@pytest.fixture(autouse=True)
def enable_test_mode(request, monkeypatch):
    """
    ユニットテストで自動的にテストモード環境変数を設定

    これにより、subprocess経由で呼び出されるスクリプト（task_decomp.py等）も
    テストモードを認識し、サンドボックスパスを使用する。

    Note: E2Eテスト（@pytest.mark.e2e）ではテストモードを設定しない。
    E2Eテストは実際のブロック動作を検証するため、TestModeスキップを回避する。
    ただし、protect_queue_files フィクスチャにより本番ファイルは保護される。
    """
    # E2Eマーカーがあるテストではテストモードを設定しない
    if request.node.get_closest_marker("e2e"):
        yield
        return

    monkeypatch.setenv("CHAINCREW_TEST_MODE", "1")
    yield
    # monkeypatchは自動的にクリーンアップされる


@pytest.fixture(scope="session", autouse=True)
def protect_test_data_files():
    """
    BUG-011: テスト中に本番のテストデータファイルを保護

    キューファイル + state ファイル + task_contexts を保護。
    テスト終了後に元の状態に戻す。

    既存の protect_queue_files を拡張・置換。
    """
    import shutil

    backup_dir = PROJECT_ROOT / ".test_backup_data"

    # 保護対象の定義
    files_to_protect = [
        PROJECT_ROOT / "data" / "state" / "pending_assign.json",
        PROJECT_ROOT / "data" / "state" / "pending_flow.json",
        PROJECT_ROOT / "data" / "state" / "test_mode.json",
        # BUG-017: ユーザーテスト状態ファイルを保護対象に追加
        PROJECT_ROOT / "data" / "state" / "pending_user_test.json",
    ]
    dirs_to_protect = [
        PROJECT_ROOT / "status" / "queue",
        PROJECT_ROOT / "data" / "task_contexts",
    ]

    # バックアップ作成
    if backup_dir.exists():
        shutil.rmtree(backup_dir)
    backup_dir.mkdir(parents=True)

    # ファイルのバックアップ
    for f in files_to_protect:
        if f.exists():
            backup_file = backup_dir / f.name
            shutil.copy(f, backup_file)

    # ディレクトリのバックアップ
    for d in dirs_to_protect:
        if d.exists():
            backup_subdir = backup_dir / d.name
            shutil.copytree(d, backup_subdir)

    yield

    # リストア
    # ファイルのリストア
    for f in files_to_protect:
        backup_file = backup_dir / f.name
        if backup_file.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(backup_file, f)
        elif f.exists():
            f.unlink()

    # ディレクトリのリストア
    for d in dirs_to_protect:
        backup_subdir = backup_dir / d.name
        if backup_subdir.exists():
            if d.exists():
                shutil.rmtree(d)
            shutil.copytree(backup_subdir, d)

    # バックアップディレクトリ削除
    shutil.rmtree(backup_dir, ignore_errors=True)


@pytest.fixture(scope="session", autouse=True)
def provide_agent_rules():
    """
    Phase 4: post_task_hookテスト用にagent-rules.jsonを配置

    tests/fixtures/agent-rules.json → config/rules/agent-rules.json
    テスト終了後に削除（元々存在した場合はリストア）
    """
    import shutil

    fixture_src = PROJECT_ROOT / "tests" / "fixtures" / "agent-rules.json"
    target = PROJECT_ROOT / "config" / "rules" / "agent-rules.json"

    # 既存ファイルのバックアップ
    had_existing = target.exists()
    backup = None
    if had_existing:
        backup = target.with_suffix(".json.bak")
        shutil.copy(target, backup)

    # fixtureをコピー
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(fixture_src, target)

    yield

    # クリーンアップ
    if had_existing and backup and backup.exists():
        shutil.copy(backup, target)
        backup.unlink()
    elif target.exists():
        target.unlink()


@pytest.fixture(autouse=True)
def auto_cleanup_test_mode():
    """
    BUG-011: 各テスト後にTestMode.cleanup()を自動呼び出し
    """
    yield

    # テスト終了後にクリーンアップ
    try:
        from src.chaincrew.test_mode import TestMode
        if TestMode.is_enabled():
            TestMode.cleanup()
    except Exception:
        pass  # インポートエラー等は無視


# =============================================================================
# pytest設定
# =============================================================================

def pytest_configure(config):
    """pytestマーカー定義"""
    config.addinivalue_line("markers", "integration: 統合テスト")
    config.addinivalue_line("markers", "slow: 実行時間の長いテスト")
    config.addinivalue_line("markers", "requires_claude: Claude CLIが必要なテスト")
    config.addinivalue_line("markers", "requires_network: ネットワーク接続が必要なテスト")
    config.addinivalue_line("markers", "e2e: E2Eテスト（本番環境に影響する可能性あり）")


def pytest_collection_modifyitems(config, items):
    """テスト収集時の処理"""
    # マーカーに応じたスキップ処理などをここに追加可能
    pass


# =============================================================================
# ユーティリティ関数
# =============================================================================

@pytest.fixture
def create_temp_python_file(temp_dir: Path):
    """一時Pythonファイルを作成するfactory fixture"""

    def _create(filename: str, content: str) -> Path:
        filepath = temp_dir / filename
        filepath.write_text(content, encoding="utf-8")
        return filepath

    return _create


@pytest.fixture
def create_temp_json_file(temp_dir: Path):
    """一時JSONファイルを作成するfactory fixture"""

    def _create(filename: str, data: Dict[str, Any]) -> Path:
        filepath = temp_dir / filename
        filepath.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return filepath

    return _create
