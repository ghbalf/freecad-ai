"""Tests against real LLM servers on a shared GPU host (#158).

The host is shared with long training runs, so these tests may only talk to
it inside a booked window. The booking wrapper sets ``SPARK_SLOT_ID``; the
runner sets ``SPARK_HOST``. Without both, every test here is skipped before
it can send a request. Run them through the runner script, never directly.
"""

import os

import pytest


def pytest_collection_modifyitems(config, items):
    here = os.path.dirname(__file__)
    for item in items:
        if str(item.fspath).startswith(here):
            item.add_marker(pytest.mark.spark)


@pytest.fixture(autouse=True)
def _inside_a_booked_window():
    if not os.environ.get("SPARK_SLOT_ID") or not os.environ.get("SPARK_HOST"):
        pytest.skip("needs a booked window: run via the Spark runner script")


@pytest.fixture(autouse=True)
def _fresh_probe_memory():
    from freecad_ai.llm import client as client_mod
    client_mod._NOT_THIS_SERVER.clear()
    yield
    client_mod._NOT_THIS_SERVER.clear()


@pytest.fixture
def host():
    return os.environ["SPARK_HOST"]
