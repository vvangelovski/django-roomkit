import pytest
from django.core.management import call_command

from demo import actors, setup

setup()


@pytest.fixture
def pair():
    call_command("flush", verbosity=0, interactive=False)
    return actors()
