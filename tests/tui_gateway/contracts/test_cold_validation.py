"""Registration must leave unused validators cold without weakening RPC checks."""

import subprocess
import sys
from pathlib import Path


def test_concurrent_first_requests_keep_strict_contracts():
    code = """
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from tui_gateway.contracts.registry import METHODS, validate_params, check_result

contract = METHODS['process.stop']
assert not contract.params.__pydantic_complete__
assert not contract.result.__pydantic_complete__
start = Barrier(8)
def request(i):
    start.wait(timeout=10)
    params = {'profile': 'local'} if i % 2 else {'unknown': True}
    value, error = validate_params(contract, params)
    if i % 2:
        assert value == params and error is None
    else:
        assert value is None and 'unknown' in error
    check_result(contract, {'killed': 0})
with ThreadPoolExecutor(max_workers=8) as pool:
    list(pool.map(request, range(8)))
assert contract.params.__pydantic_complete__
assert contract.result.__pydantic_complete__
"""
    subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[3], check=True, timeout=45)
