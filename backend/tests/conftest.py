import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ.pop("TABLE_NAME", None)
os.environ.setdefault("DEMO_MODE", "true")

import pytest  # noqa: E402
from fogline.store import MemoryStore, set_store  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_store():
    s = MemoryStore()
    set_store(s)
    return s
