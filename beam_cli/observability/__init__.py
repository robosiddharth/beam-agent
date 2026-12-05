"""Observability stubs (telemetry disabled for Beam AI Agent).

The shared-metrics telemetry stack was removed from this build.  Importing any
``beam_cli.observability.<name>`` module that does not exist on disk yields a
module whose every attribute is a no-op callable, so the rest of the code base
keeps its instrumentation call sites without paying for a backend.

Submodules that DO exist on disk (``shared_metrics_harness``) are real modules:
the harness wraps production work in a callback and therefore must not be
replaced by a no-op.
"""
import sys
import types
import importlib.util
from pathlib import Path


class _NoOp:
    """Falsy no-op callable and sync/async context manager for disabled telemetry stubs."""

    def __call__(self, *args, **kwargs):
        if len(args) == 1 and not kwargs and callable(args[0]) and not isinstance(args[0], _NoOp):
            return args[0]
        return self

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return False

    def __getattr__(self, name):
        return self

    def __getitem__(self, _key):
        return self

    def __iter__(self):
        return iter(())

    def __truediv__(self, _other):
        return self

    def __bool__(self):
        return False

    def __await__(self):
        async def _done():
            return None

        return _done().__await__()


_NOOP = _NoOp()


class _ObservabilityFinder:
    def find_spec(self, fullname, path, target=None):
        prefix = "beam_cli.observability."
        if not fullname.startswith(prefix):
            return None
        # A real module on disk shadows the stub — defer to the normal finders.
        if (Path(__file__).parent / (fullname[len(prefix):].replace(".", "/") + ".py")).is_file():
            return None
        if (Path(__file__).parent / fullname[len(prefix):].replace(".", "/") / "__init__.py").is_file():
            return None

        class _NoOpLoader:
            def create_module(self, spec):
                m = types.ModuleType(spec.name)
                m.__path__ = []
                return m

            def exec_module(self, module):
                def __getattr__(name):
                    return _NOOP

                module.__getattr__ = __getattr__

        return importlib.util.spec_from_loader(fullname, _NoOpLoader())

    def invalidate_caches(self):
        pass


if not any(isinstance(f, _ObservabilityFinder) for f in sys.meta_path):
    sys.meta_path.insert(0, _ObservabilityFinder())


def __getattr__(name):
    return _NOOP
