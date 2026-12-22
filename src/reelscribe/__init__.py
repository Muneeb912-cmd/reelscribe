"""reelscribe: video -> transcript -> reviews, with Claude, GPT or Gemini."""

__version__ = "0.1.0"

from .config import Settings  # noqa: E402
from .models import LLMResponse, MediaFile, ReviewResult, RunResult, Segment, Transcript  # noqa: E402
from .pipeline import Pipeline  # noqa: E402
from .templates import Template, list_templates, load_template  # noqa: E402

__all__ = [
    "__version__",
    "LLMResponse",
    "MediaFile",
    "Pipeline",
    "ReviewResult",
    "RunResult",
    "Segment",
    "Settings",
    "Template",
    "Transcript",
    "list_templates",
    "load_template",
]
