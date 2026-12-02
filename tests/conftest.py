import pytest

from scripts.create_fixture import populate


@pytest.fixture
def service(tmp_path):
    return populate(tmp_path)
