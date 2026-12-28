import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from clinic import Clinic  # noqa: E402


@pytest.fixture
def clinic():
    return Clinic(now=lambda: datetime(2027, 1, 4, 9, 0))  # a Monday
