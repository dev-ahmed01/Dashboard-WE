"""Regression tests for authenticated legacy template loading.

The object-backup helper returns (client, bucket), so using it as a client
silently disabled all real template previews. Exercise the application store
contract directly to catch that regression without needing a live MinIO.
"""
from app.legacy_render import fetch_template_html


def test_template_fetch_uses_app_object_store(monkeypatch):
    calls = []

    class FakeStore:
        def get(self, key):
            calls.append(key)
            return b"<!doctype html><html><body>Preserved original template</body></html>"

    monkeypatch.setattr("app.storage.ObjectStore", FakeStore)

    result = fetch_template_html("templates/office.html")
    assert result is not None
    assert "Preserved original template" in result
    assert calls == ["templates/office.html"]


def test_template_fetch_rejects_unsafe_paths_without_accessing_storage(monkeypatch):
    def forbidden_store():
        raise AssertionError("Unsafe object key reached object storage")

    monkeypatch.setattr("app.storage.ObjectStore", forbidden_store)
    for key in (None, "../office.html", "/templates/office.html",
                "templates/../../etc/passwd", "templates/office.txt",
                "templates\\office.html"):
        assert fetch_template_html(key) is None


def test_template_fetch_fails_closed_on_storage_exception(monkeypatch):
    class BrokenStore:
        def get(self, key):
            raise FileNotFoundError(key)

    monkeypatch.setattr("app.storage.ObjectStore", BrokenStore)
    assert fetch_template_html("templates/missing.html") is None
