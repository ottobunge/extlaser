"""The sizes every test runs on: the default machine and the corners of the input range."""
import pytest

from extlaser.layout import Spec

SIZES = [
    pytest.param(Spec(400, 300, 50), id="default-400x300x50-50w"),
    pytest.param(Spec(300, 200, 30, tube_power=40), id="small-300x200x30-40w"),
    pytest.param(Spec(600, 400, 80, tube_power=60), id="tall-z-600x400x80-60w"),
    pytest.param(Spec(900, 600, 50, tube_power=100), id="wide-900x600x50-100w"),
    pytest.param(Spec(1000, 1000, 80, tube_power=150), id="square-1000x1000x80-150w"),
    pytest.param(Spec(150, 150, 20, tube_power=40), id="tiny-150x150x20-40w"),
]


@pytest.fixture(params=SIZES)
def layout(request):
    from extlaser.layout import Layout

    return Layout(request.param)
