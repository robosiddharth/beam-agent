"""Shared YAML parsing for configuration and plugin discovery."""

from copy import deepcopy
from functools import lru_cache

from utils import fast_safe_load


@lru_cache(maxsize=128)
def _parse_bundled(text: str):
    return fast_safe_load(text)


def load_manifest_yaml(text: str, source: str):
    # Always read the file first. Even same-size edits and permission changes
    # must be visible to the next scan. Never retain profile or project YAML.
    if source != "bundled":
        return fast_safe_load(text)
    return deepcopy(_parse_bundled(text))
