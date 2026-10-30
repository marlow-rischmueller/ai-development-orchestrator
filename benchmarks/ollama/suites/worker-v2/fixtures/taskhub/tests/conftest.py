import pytest

from taskhub.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "taskhub.db")
