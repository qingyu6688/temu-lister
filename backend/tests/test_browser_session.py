import pytest

from lister.browser import SessionBackup


class FakeContext:
    def __init__(self, cookies=()):
        self.store = {cookie["name"]: cookie for cookie in cookies}

    def cookies(self, url):
        return list(self.store.values())

    def add_cookies(self, cookies):
        self.store.update({cookie["name"]: cookie for cookie in cookies})


def login(token: str, expires: float) -> list[dict]:
    return [
        {"name": "autoLoginToken", "value": token, "expires": expires},
        {"name": "mserp", "value": f"session-{token}", "expires": -1},
    ]


@pytest.fixture
def file(tmp_path):
    return tmp_path / "session.bin"


def test_newer_backup_replaces_stale_profile(file):
    """浏览器关得太快，资料目录里还是用过的旧凭证。"""
    SessionBackup(file).save(FakeContext(login("new", 200)))
    context = FakeContext(login("used", 100))
    SessionBackup(file).restore(context)
    assert context.store["autoLoginToken"]["value"] == "new"
    assert context.store["mserp"]["value"] == "session-new"


def test_older_backup_does_not_override_fresh_login(file):
    SessionBackup(file).save(FakeContext(login("old", 100)))
    context = FakeContext(login("fresh", 200))
    SessionBackup(file).restore(context)
    assert context.store["autoLoginToken"]["value"] == "fresh"


def test_backup_is_encrypted_and_logout_keeps_it(file):
    backup = SessionBackup(file)
    backup.save(FakeContext(login("secret-token", 100)))
    content = file.read_bytes()
    assert b"secret-token" not in content
    backup.save(FakeContext())
    assert file.read_bytes() == content


def test_missing_or_broken_backup_is_ignored(file):
    context = FakeContext()
    SessionBackup(file).restore(context)
    file.write_text("broken", encoding="ascii")
    SessionBackup(file).restore(context)
    assert context.store == {}
