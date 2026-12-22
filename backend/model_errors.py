"""Translate permanent provider errors before the search/context retry loops."""
import re
from fastapi import HTTPException

MODEL_MESSAGE = "This model is no longer available or your key cannot access it. Refresh the page and choose another model."


def check_model_error(error):
    # Never expose the provider's raw error (it can include credentials).
    text = str(error).lower()
    code = getattr(error, "code", None)
    if code in ("model_not_found", "model_decommissioned", "model_deprecated") or re.search(
        r"model[_ ](?:not[_ ]found|decommissioned|deprecated)|"
        r"\bmodels?\b.{0,150}(?:deprecated|decommissioned|retired|shut down|"
        r"no longer (?:available|supported)|does not exist|not found|not supported)|"
        r"no endpoints found for", text
    ):
        raise HTTPException(400, MODEL_MESSAGE) from error
    status = getattr(error, "status_code", None) or code
    if status in (401, 403):
        raise HTTPException(403, "The provider rejected the API key or model access.") from error
    if status == 429:
        raise HTTPException(429, "Provider rate limit or quota reached. Try later or use another key.") from error
