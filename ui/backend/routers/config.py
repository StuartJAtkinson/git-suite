"""config.py — LLM provider and task source configuration."""
import json, logging, os
from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

log = logging.getLogger(__name__)
router = APIRouter()
_CONFIG_DIR = Path(os.environ.get("GIT_SUITE_HOME", str(Path.home() / ".git-suite")))
_CONFIG_FILE = _CONFIG_DIR / "config.json"
# Defaults come from the provider registry — one source of truth. They are
# only fallbacks: the real model list is fetched live from each provider
# (POST /config/models/{provider}) once a key is present.
from llm_providers import PROVIDERS as _PROVIDERS
_DEFAULT_MODELS = {pid: meta["default_model"] for pid, meta in _PROVIDERS.items()}
ALL_PROVIDERS = list(_DEFAULT_MODELS.keys())


def _load() -> dict:
    try:
        _CONFIG_DIR.mkdir(exist_ok=True)
        if _CONFIG_FILE.exists():
            return json.loads(_CONFIG_FILE.read_text())
    except Exception as exc:
        log.warning("failed to load config: %s", exc)
    return {}


def _save(cfg: dict) -> None:
    _CONFIG_DIR.mkdir(exist_ok=True)
    _CONFIG_FILE.write_text(json.dumps(cfg, indent=2))
    os.chmod(_CONFIG_FILE, 0o600)


class ConfigGetResponse(BaseModel):
    llm_keys: dict[str, str]
    llm_models: dict[str, str]
    llm_priority_order: list[str]


class ConfigPostRequest(BaseModel):
    llm_keys: dict[str, str] | None = None
    llm_models: dict[str, str] | None = None
    llm_priority_order: list[str] | None = None


@router.get("/config", response_model=ConfigGetResponse)
async def get_config():
    cfg = _load()
    models = cfg.get("llm_models", {})
    for p in ALL_PROVIDERS:
        if p not in models:
            models[p] = _DEFAULT_MODELS[p]
    return ConfigGetResponse(
        llm_keys=cfg.get("llm_keys", {}), llm_models=models,
        llm_priority_order=cfg.get("llm_priority_order", []),
    )


@router.post("/config")
async def post_config(body: ConfigPostRequest):
    from services import llm
    cfg = _load()
    cfg.update(body.model_dump(exclude_none=True))
    cfg.pop("llm_base_urls", None)
    _save(cfg)
    llm.reset_floor()
    log.info("config saved")
    return {"saved": True}


class ModelsRequest(BaseModel):
    key: str | None = None     # unsaved key from the form; falls back to stored
    kind: str = "llm"          # 'llm' (one-off completion) | 'embedding'


@router.post("/config/models/{provider}")
async def list_provider_models(provider: str, body: ModelsRequest):
    """Live model listing from the provider's own endpoint (static lists rot).

    POST rather than GET so an unsaved key never lands in URLs/access logs.
    """
    from services.models import list_models
    key = body.key or _load().get("llm_keys", {}).get(provider, "")
    try:
        models = await list_models(provider, key, body.kind)
    except ValueError as exc:    # unknown provider / no listing endpoint
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:     # network / auth / provider error
        raise HTTPException(status_code=502, detail=str(exc)[:200])
    return {"provider": provider, "kind": body.kind, "models": models}


@router.get("/config/providers")
async def list_providers():
    """Provider registry for the Setup UI: display name, default call URL,
    default model, where to get a key, and whether a key is required."""
    from llm_providers import PROVIDERS
    out = []
    for pid, meta in PROVIDERS.items():
        out.append({
            "id": pid,
            "display_name": meta["display_name"],
            "api_type": meta["api_type"],
            "base_url": meta["base_url"],
            "setup_url": meta["setup_url"],
            "default_model": meta["default_model"],
            "needs_key": meta["needs_key"],
        })
    return out


@router.get("/config/llm-status")
async def llm_status():
    """Resolved LLM failover chain (no secrets)."""
    from services import llm
    chain = llm.chain_summary()
    return {
        "configured": bool(chain),
        "chain": chain,
    }
