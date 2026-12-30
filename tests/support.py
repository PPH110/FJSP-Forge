"""Short-lived work areas that inherit project permissions on Windows."""

import shutil
from contextlib import contextmanager
from uuid import uuid4

from fjsp_forge.common.config import ROOT


@contextmanager
def scratch():
    root = (ROOT / ".tmp").resolve()
    path = root / f"v1-test-{uuid4().hex}"
    path.mkdir(parents=True)
    try:
        yield path
    finally:
        if path.resolve().parent == root:
            shutil.rmtree(path)
