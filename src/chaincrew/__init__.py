# ChainCrew - AI Agent Organization System
#
# This package provides backward compatible imports.
# Modules can be imported as:
#   from chaincrew.agent_runner import AgentRunner
#   from chaincrew.models import TaskConfig

import sys
import importlib
import importlib.abc
import importlib.machinery
import importlib.util

__version__ = "3.21.0"

# Module location mapping
_MODULE_MAP = {
    # Engine modules
    'chaincrew.completion': 'chaincrew.engine.completion',
    'chaincrew.execution': 'chaincrew.engine.execution',
    'chaincrew.flow_router': 'chaincrew.engine.flow_router',
    'chaincrew.orchestrator': 'chaincrew.engine.orchestrator',
    # Agent modules
    'chaincrew.agent_runner': 'chaincrew.agents.agent_runner',
    'chaincrew.character_injector': 'chaincrew.agents.character_injector',
}

class _ChaincrewFinder(importlib.abc.MetaPathFinder):
    """Custom module finder for backward compatible imports."""

    def find_spec(self, fullname, path, target=None):
        # Skip if not a chaincrew module
        if not fullname.startswith('chaincrew.'):
            return None

        # Skip subpackages
        parts = fullname.split('.')
        if len(parts) == 2:
            module_name = parts[1]
            # Skip known subpackages
            if module_name in ('engine', 'agents', 'utils', 'hooks'):
                return None
            # Skip test modules
            if module_name.startswith('test_'):
                return None

        # Check if it's a mapped module
        if fullname in _MODULE_MAP:
            actual_path = _MODULE_MAP[fullname]
        elif len(parts) == 2:
            # Default to utils for chaincrew.X
            actual_path = f'chaincrew.utils.{parts[1]}'
        else:
            return None

        # Try to find the actual module
        try:
            actual_spec = importlib.util.find_spec(actual_path)
            if actual_spec is None:
                return None

            # Create a spec that loads from the actual location
            # but registers under the requested name
            loader = _AliasLoader(fullname, actual_path)
            return importlib.machinery.ModuleSpec(fullname, loader)
        except (ImportError, ModuleNotFoundError):
            return None


class _AliasLoader(importlib.abc.Loader):
    """Loader that aliases one module to another."""

    def __init__(self, alias_name, actual_name):
        self.alias_name = alias_name
        self.actual_name = actual_name

    def create_module(self, spec):
        # Import the actual module
        return importlib.import_module(self.actual_name)

    def exec_module(self, module):
        # Module already executed during import
        # Register the alias
        sys.modules[self.alias_name] = module


# Install the custom finder
if not any(isinstance(f, _ChaincrewFinder) for f in sys.meta_path):
    sys.meta_path.insert(0, _ChaincrewFinder())
