import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from harness.pipeline import Pipeline  # noqa: E402

_CACHE = {}
_BASE = {}


def get_run(domain, scenario="clean", **kw):
    """Cached dry runs (deterministic). Runs with custom kwargs are not cached."""
    if kw:
        return Pipeline(domain, scenario, **kw).run()
    if (domain, scenario) not in _CACHE:
        run = Pipeline(domain, scenario).run()
        _CACHE[(domain, scenario)] = run
        _BASE[(domain, scenario)] = (len(run.store.log), run.store.now, list(run.store.exceptions), dict(run.store.submissions))
    return _CACHE[(domain, scenario)]


@pytest.fixture(scope="session", params=["traditional", "crypto"])
def domain(request):
    return request.param


@pytest.fixture(scope="session")
def clean_run(domain):
    return get_run(domain)


@pytest.fixture(autouse=True)
def _restore_cached_runs():
    """Cached dry runs are shared across tests. Tests that probe a store (denied reads, exceptions, clock changes) must
    not leak state into later tests, so mutable store state is restored after every test."""
    yield
    for key, run in _CACHE.items():
        n, now, exc, subs = _BASE[key]
        del run.store.log[n:]
        run.store.now = now
        run.store.exceptions[:] = exc
        run.store.submissions.clear()
        run.store.submissions.update(subs)
