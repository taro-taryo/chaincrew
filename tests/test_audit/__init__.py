"""
監査システムテストパッケージ

注意: このパッケージは tests/audit であり、scripts/audit とは異なります。
scripts/audit モジュールをインポートするため、sys.path を設定しています。
"""

import sys
from pathlib import Path

# scripts/ ディレクトリをパスに追加（最優先）
SCRIPTS_PATH = Path(__file__).resolve().parent.parent.parent / "scripts"
if str(SCRIPTS_PATH) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PATH))

# scripts/audit を明示的にインポートして sys.modules に登録
# これにより 'from audit.xxx import ...' が scripts/audit を参照するようになる
import importlib
import importlib.util

# scripts/audit パッケージを読み込み
_audit_spec = importlib.util.spec_from_file_location(
    "audit",
    str(SCRIPTS_PATH / "audit" / "__init__.py"),
    submodule_search_locations=[str(SCRIPTS_PATH / "audit")]
)
_audit_module = importlib.util.module_from_spec(_audit_spec)
sys.modules["audit"] = _audit_module
_audit_spec.loader.exec_module(_audit_module)
