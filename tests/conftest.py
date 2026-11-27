import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))


@pytest.fixture
def mini(tmp_path):
    """tests/fixtures/mini を tmp に写して返す（中に facility/ がある）。"""
    dst = tmp_path / "mini"
    shutil.copytree(Path(__file__).parent / "fixtures" / "mini", dst)
    return dst
