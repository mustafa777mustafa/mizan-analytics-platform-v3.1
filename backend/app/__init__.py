"""Application package for Mizan Analytics Platform backend."""

import os

# LiteLLM (imported by DSPy and CrewAI) calls ``dotenv.load_dotenv()`` at import time
# unless it runs in PRODUCTION mode. That would copy every key from the repository
# ``.env`` into ``os.environ`` and silently override explicit ``Settings(...)`` values.
# ``app.core.config.Settings`` is the single configuration source, so opt out here,
# before any third-party AI library is imported.
os.environ.setdefault("LITELLM_MODE", "PRODUCTION")
