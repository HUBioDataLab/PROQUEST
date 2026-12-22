"""The web app and API share the same explicit model allowlist."""
import json
from datetime import datetime, timezone
from pathlib import Path

_catalog = json.loads(
    (Path(__file__).resolve().parents[1] / "frontend/src/modelCatalog.json").read_text()
)
PROVIDER_MODELS = _catalog["models"]


def get_provider_for_model_name(model_name: str) -> str | None:
    today = datetime.now(timezone.utc).date().isoformat()
    if today >= _catalog["retireOn"].get(model_name, "9999-12-31"):
        return None
    return next((p for p, models in PROVIDER_MODELS.items() if model_name in models), None)
