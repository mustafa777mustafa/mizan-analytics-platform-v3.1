"""Import guard for CrewAI, which loads ``.env`` into ``os.environ`` on import."""

import os
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def without_dotenv_side_effects() -> Iterator[None]:
    """Undo environment variables that a third-party import loads from ``.env``.

    ``crewai.llm`` calls ``dotenv.load_dotenv()`` unconditionally on first import.
    Keys it adds would leak repository secrets and settings into ``os.environ`` and
    override explicit ``Settings`` values, so remove anything added during the import.
    """
    before = set(os.environ)
    try:
        yield
    finally:
        for key in set(os.environ) - before:
            os.environ.pop(key, None)
