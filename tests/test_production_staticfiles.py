"""Focused production-manifest and Heroku build-settings tests."""

import json
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.template.loader import get_template
from django.test import Client, override_settings

from apps.core.storage import EcoTraceStaticFilesStorage
from apps.core.templatetags import vite
from config.settings import base
from manage import _default_settings_module


PRODUCTION_STATICFILES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        'BACKEND': 'apps.core.storage.EcoTraceStaticFilesStorage',
    },
    'private_media': {
        'BACKEND': 'apps.media_assets.storage.PrivateFileSystemStorage',
    },
}

PRODUCTION_MIDDLEWARE = [
    base.MIDDLEWARE[0],
    'whitenoise.middleware.WhiteNoiseMiddleware',
    *base.MIDDLEWARE[1:],
]


def _write_synthetic_static_source(tmp_path):
    static_source = tmp_path / 'source'
    (static_source / 'images').mkdir(parents=True)
    (static_source / 'css').mkdir()
    (static_source / 'frontend' / 'assets').mkdir(parents=True)
    (static_source / 'images' / 'favicon.svg').write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"/>',
        encoding='utf-8',
    )
    (static_source / 'css' / 'ecotrace.css').write_text(
        'body { color: #123; }',
        encoding='utf-8',
    )
    (static_source / 'frontend' / 'manifest.json').write_text(
        json.dumps(
            {
                'src/main.tsx': {
                    'file': 'assets/main-vite.js',
                    'css': ['assets/main-vite.css'],
                }
            }
        ),
        encoding='utf-8',
    )
    (static_source / 'frontend' / 'assets' / 'main-vite.js').write_text(
        'import "./main-vite.css";',
        encoding='utf-8',
    )
    (static_source / 'frontend' / 'assets' / 'main-vite.css').write_text(
        '.map { color: #456; }',
        encoding='utf-8',
    )
    return static_source


def test_heroku_build_collectstatic_selects_production_settings_only_on_heroku_24():
    assert _default_settings_module(
        ['manage.py', 'collectstatic', '--noinput'],
        {'STACK': 'heroku-24'},
    ) == 'config.settings.production'
    assert _default_settings_module(
        ['manage.py', 'collectstatic', '--noinput'],
        {},
    ) == 'config.settings.development'
    assert _default_settings_module(
        ['manage.py', 'runserver'],
        {'STACK': 'heroku-24'},
    ) == 'config.settings.development'


def test_clean_production_collectstatic_resolves_the_vite_asset_graph(
    tmp_path,
    monkeypatch,
):
    static_source = _write_synthetic_static_source(tmp_path)
    static_root = tmp_path / 'collected'
    with override_settings(
        STATIC_ROOT=static_root,
        STATICFILES_DIRS=[static_source],
        STORAGES=PRODUCTION_STATICFILES,
    ):
        call_command('collectstatic', interactive=False, verbosity=0, clear=True)

        manifest = json.loads((static_root / 'staticfiles.json').read_text('utf-8'))
        assert 'images/favicon.svg' in manifest['paths']
        assert 'css/ecotrace.css' in manifest['paths']
        assert 'frontend/manifest.json' in manifest['paths']

        storage = EcoTraceStaticFilesStorage(location=static_root, base_url='/static/')
        assert storage.url('images/favicon.svg') != '/static/images/favicon.svg'
        assert storage.url('images/favicon.svg').endswith('.svg')
        assert storage.url('css/ecotrace.css') != '/static/css/ecotrace.css'
        assert storage.url('css/ecotrace.css').endswith('.css')

        with storage.open('frontend/manifest.json') as manifest_file:
            vite_manifest = json.load(manifest_file)
        entry = vite_manifest['src/main.tsx']
        referenced_assets = []
        for manifest_entry in vite_manifest.values():
            if not isinstance(manifest_entry, dict):
                continue
            if manifest_entry.get('file'):
                referenced_assets.append(manifest_entry['file'])
            referenced_assets.extend(manifest_entry.get('css', []))
            referenced_assets.extend(manifest_entry.get('assets', []))
        for asset in referenced_assets:
            assert (static_root / 'frontend' / Path(asset)).is_file()
            assert storage.url(f'frontend/{asset}') == f'/static/frontend/{asset}'
        assert (static_root / 'frontend' / 'assets' / 'main-vite.js').read_text(
            encoding='utf-8',
        ) == 'import "./main-vite.css";'
        assert (static_root / 'frontend' / 'assets' / 'main-vite.css').read_text(
            encoding='utf-8',
        ) == '.map { color: #456; }'

        monkeypatch.setattr(vite.finders, 'find', lambda path: None)
        monkeypatch.setattr(vite, 'staticfiles_storage', storage)
        monkeypatch.setattr(vite, 'static', storage.url)
        assert vite.vite_asset('src/main.tsx') == (
            '<link rel="stylesheet" href="/static/frontend/assets/main-vite.css">'
            f'<script type="module" src="/static/frontend/{entry["file"]}"></script>'
        )


def test_production_middleware_serves_collected_static_files_only(tmp_path):
    static_source = _write_synthetic_static_source(tmp_path)
    static_root = tmp_path / 'collected'
    with override_settings(
        DEBUG=False,
        MIDDLEWARE=PRODUCTION_MIDDLEWARE,
        STATIC_ROOT=static_root,
        STATICFILES_DIRS=[static_source],
        STORAGES=PRODUCTION_STATICFILES,
    ):
        call_command('collectstatic', interactive=False, verbosity=0, clear=True)
        storage = EcoTraceStaticFilesStorage(location=static_root, base_url='/static/')
        client = Client()

        css_response = client.get(storage.url('css/ecotrace.css'), secure=True)
        favicon_response = client.get(storage.url('images/favicon.svg'), secure=True)
        vite_response = client.get(
            storage.url('frontend/assets/main-vite.js'),
            secure=True,
        )

        assert css_response.status_code == 200
        assert css_response['Content-Type'].startswith('text/css')
        assert favicon_response.status_code == 200
        assert favicon_response['Content-Type'].startswith('image/svg+xml')
        assert vite_response.status_code == 200
        assert 'javascript' in vite_response['Content-Type']
        assert client.get('/media/private/unpublished-file.jpg', secure=True).status_code == 404


def test_vite_prefix_hashing_normalizes_windows_paths_and_hashes_other_files():
    storage = object.__new__(EcoTraceStaticFilesStorage)

    assert storage.hashed_name('frontend/assets/main-vite.js') == (
        'frontend/assets/main-vite.js'
    )
    assert storage.hashed_name('frontend\\assets\\main-vite.js') == (
        'frontend/assets/main-vite.js'
    )
    assert storage.hashed_name('css/ecotrace.css', ContentFile(b'body {}')) != (
        'css/ecotrace.css'
    )


def test_500_template_does_not_depend_on_staticfiles_storage(monkeypatch):
    def failed_static_url(*args, **kwargs):
        raise ValueError('staticfiles unavailable')

    monkeypatch.setattr(EcoTraceStaticFilesStorage, 'url', failed_static_url)

    response = get_template('500.html').render()

    assert 'Something went wrong' in response
