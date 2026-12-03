"""Run a Gemini call on a fallback model when the primary model is overloaded.

Only overload-type failures move to the fallback (503 high demand, 429 quota,
500). Anything else, including a bad prompt or a timeout, is raised unchanged,
so a real error is never hidden behind a second model.
"""
import logging
from typing import Callable, TypeVar

from google.api_core import exceptions as gexc

logger = logging.getLogger(__name__)

T = TypeVar('T')

OVERLOAD_ERRORS = (
    gexc.ServiceUnavailable,   # 503: "high demand"
    gexc.ResourceExhausted,    # 429: quota or credit
    gexc.InternalServerError,  # 500
)


def generate_with_fallback(call: Callable[[str], T], *, primary: str, fallback: str) -> T:
    """Call `call(model)` on `primary`; on an overload error, retry once on `fallback`."""
    try:
        return call(primary)
    except OVERLOAD_ERRORS as exc:
        if not fallback or fallback == primary:
            raise
        logger.warning("Gemini %s overloaded (%s); falling back to %s",
                       primary, type(exc).__name__, fallback)
        return call(fallback)
