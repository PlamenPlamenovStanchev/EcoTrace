"""Template integration for Vite-generated, Django-collected assets."""

import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from django import template
from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import staticfiles_storage
from django.templatetags.static import static
from django.utils.html import format_html, format_html_join


register = template.Library()
MANIFEST_PATH = 'frontend/manifest.json'
ASSET_PREFIX = 'frontend/'


def _is_asset_path(value: object) -> bool:
    if not isinstance(value, str) or not value:
        return False

    parsed = urlsplit(value)
    decoded_path = unquote(parsed.path)
    return (
        not parsed.scheme
        and not parsed.netloc
        and not parsed.query
        and not parsed.fragment
        and not decoded_path.startswith(('/', '\\'))
        and '\\' not in decoded_path
        and '..' not in decoded_path.split('/')
    )


def _manifest_entry(entry_name: str) -> dict[str, object] | None:
    manifest_file = finders.find(MANIFEST_PATH)

    try:
        if manifest_file:
            manifest = json.loads(Path(manifest_file).read_text(encoding='utf-8'))
        else:
            with staticfiles_storage.open(MANIFEST_PATH) as manifest_handle:
                manifest = json.load(manifest_handle)
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return None

    if not isinstance(manifest, dict):
        return None
    entry = manifest.get(entry_name)
    return entry if isinstance(entry, dict) else None


@register.simple_tag
def vite_asset(entry_name: str) -> str:
    """Render an island's manifest-listed CSS and module script when available."""
    entry = _manifest_entry(entry_name)
    if not entry or not _is_asset_path(entry.get('file')):
        return ''

    styles = entry.get('css', [])
    if not isinstance(styles, list) or not all(_is_asset_path(asset) for asset in styles):
        styles = []
    style_tags = format_html_join(
        '',
        '<link rel="stylesheet" href="{}">',
        ((static(f'{ASSET_PREFIX}{asset}'),) for asset in styles),
    )
    script_tag = format_html(
        '<script type="module" src="{}"></script>',
        static(f'{ASSET_PREFIX}{entry["file"]}'),
    )
    return format_html('{}{}', style_tags, script_tag)
