import json
from io import StringIO

from apps.core.templatetags import vite


class StaticfilesStorageStub:
    def __init__(self, manifest: str | None):
        self.manifest = manifest

    def open(self, path: str):
        if self.manifest is None:
            raise FileNotFoundError(path)
        return StringIO(self.manifest)


def test_vite_asset_resolves_manifest_file_under_frontend_static_prefix(tmp_path, monkeypatch):
    manifest_path = tmp_path / 'manifest.json'
    manifest_path.write_text(
        json.dumps({'src/main.tsx': {'file': 'assets/main-test.js'}}),
        encoding='utf-8',
    )
    monkeypatch.setattr(vite.finders, 'find', lambda path: str(manifest_path))

    assert vite.vite_asset('src/main.tsx') == (
        '<script type="module" src="/static/frontend/assets/main-test.js"></script>'
    )


def test_vite_asset_reads_manifest_from_collected_staticfiles(monkeypatch):
    monkeypatch.setattr(vite.finders, 'find', lambda path: None)
    monkeypatch.setattr(
        vite,
        'staticfiles_storage',
        StaticfilesStorageStub('{"src/main.tsx": {"file": "assets/main-test.js"}}'),
    )

    assert vite.vite_asset('src/main.tsx') == (
        '<script type="module" src="/static/frontend/assets/main-test.js"></script>'
    )


def test_vite_asset_renders_manifest_listed_styles_before_the_script(tmp_path, monkeypatch):
    manifest_path = tmp_path / 'manifest.json'
    manifest_path.write_text(
        json.dumps({'src/main.tsx': {'file': 'assets/main-test.js', 'css': ['assets/main-test.css']}}),
        encoding='utf-8',
    )
    monkeypatch.setattr(vite.finders, 'find', lambda path: str(manifest_path))

    assert vite.vite_asset('src/main.tsx') == (
        '<link rel="stylesheet" href="/static/frontend/assets/main-test.css">'
        '<script type="module" src="/static/frontend/assets/main-test.js"></script>'
    )


def test_vite_asset_is_empty_when_manifest_is_missing(monkeypatch):
    monkeypatch.setattr(vite.finders, 'find', lambda path: None)
    monkeypatch.setattr(vite, 'staticfiles_storage', StaticfilesStorageStub(None))

    assert vite.vite_asset('src/main.tsx') == ''


def test_vite_asset_ignores_manifest_with_an_unexpected_root_structure(monkeypatch):
    monkeypatch.setattr(vite.finders, 'find', lambda path: None)
    monkeypatch.setattr(vite, 'staticfiles_storage', StaticfilesStorageStub('[]'))

    assert vite.vite_asset('src/main.tsx') == ''


def test_vite_asset_ignores_malformed_entries_and_invalid_required_assets(tmp_path, monkeypatch):
    manifest_path = tmp_path / 'manifest.json'
    monkeypatch.setattr(vite.finders, 'find', lambda path: str(manifest_path))

    for manifest in (
        {'src/main.tsx': []},
        {'src/main.tsx': {}},
        {'src/main.tsx': {'file': ''}},
        {'src/main.tsx': {'file': '../outside.js'}},
        {'src/main.tsx': {'file': 'assets\\main-test.js'}},
        {'src/main.tsx': {'file': 'assets%2f..%2foutside.js'}},
        {'src/main.tsx': {'file': 'assets%5c..%5coutside.js'}},
        {'src/main.tsx': {'file': 'https://invalid.example/main.js'}},
        {'src/main.tsx': {'file': '//invalid.example/main.js'}},
        {'src/main.tsx': {'file': 'assets/main-test.js?unexpected=true'}},
    ):
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        assert vite.vite_asset('src/main.tsx') == ''


def test_vite_asset_ignores_invalid_styles_but_keeps_a_valid_script(tmp_path, monkeypatch):
    manifest_path = tmp_path / 'manifest.json'
    manifest_path.write_text(
        json.dumps(
            {
                'src/main.tsx': {
                    'file': 'assets/main-test.js',
                    'css': ['assets/main-test.css', 'assets%2f..%2foutside.css'],
                }
            }
        ),
        encoding='utf-8',
    )
    monkeypatch.setattr(vite.finders, 'find', lambda path: str(manifest_path))

    assert vite.vite_asset('src/main.tsx') == (
        '<script type="module" src="/static/frontend/assets/main-test.js"></script>'
    )
