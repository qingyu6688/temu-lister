import pytest

from lister.app import Application
from lister.errors import UserError


class Caller:
    """像界面一样通过方法名调用后端，失败时抛出界面会看到的提示。"""

    def __init__(self, app: Application) -> None:
        self.app = app

    def __call__(self, method: str, **params):
        response = self.app.handle({"id": 1, "method": method, "params": params})
        if not response["ok"]:
            raise UserError(response["error"])
        return response["result"]


@pytest.fixture
def app(tmp_path):
    instance = Application(tmp_path / "data")
    yield instance
    instance.close()


@pytest.fixture
def call(app):
    return Caller(app)
