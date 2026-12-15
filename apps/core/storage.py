"""Production staticfiles storage preserving Vite's manifest asset graph."""

from whitenoise.storage import CompressedManifestStaticFilesStorage


class EcoTraceStaticFilesStorage(CompressedManifestStaticFilesStorage):
    """Manifest ordinary static files without renaming Vite's hashed assets.

    Vite writes its own content-hashed filenames and references those exact
    paths from ``frontend/manifest.json`` and lazy-import chunks. Applying a
    second Django manifest hash would leave that JSON graph stale. Other
    project static assets, including the favicon and stylesheet, retain normal
    WhiteNoise/Django manifest hashing and compression.
    """

    vite_prefix = 'frontend/'

    def hashed_name(self, name, content=None, filename=None):
        clean_name = self.clean_name(name)
        if clean_name.startswith(self.vite_prefix):
            return clean_name
        return super().hashed_name(name, content, filename)
