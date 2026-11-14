"""Non-secret Nexus capability configuration and account model discovery."""
from fastapi import APIRouter, HTTPException, Depends
from app.api.dependencies import get_current_user
from app.core.config import settings

router = APIRouter(tags=["AI configuration"], dependencies=[Depends(get_current_user)])


@router.get("/ai/capabilities")
def ai_capabilities():
    """Report which model slots are configured; never expose API credentials."""
    return {
        "nexus_key_configured": bool(settings.nexus_api_key),
        "base_url": settings.nexus_base_url,
        "models": {
            "text": {"model": settings.nexus_text_model, "configured": bool(settings.nexus_text_model)},
            "vision": {"model": settings.nexus_vision_model, "configured": bool(settings.nexus_vision_model)},
            "speech_to_text": {"model": settings.nexus_stt_model, "configured": bool(settings.nexus_stt_model)},
            "text_to_speech": {"model": settings.nexus_tts_model, "voice": settings.nexus_tts_voice, "configured": bool(settings.nexus_tts_model)},
        },
        "note": "Configured does not mean tested; each modality must be verified against the assigned Nexus key.",
    }


@router.get("/ai/models")
def list_account_models():
    """List model IDs visible to the configured Nexus key, if the gateway supports /models."""
    if not settings.nexus_api_key:
        raise HTTPException(status_code=503, detail="Nexus API key is not configured")
    try:
        from openai import OpenAI
        client = OpenAI(api_key=settings.nexus_api_key, base_url=settings.nexus_base_url, timeout=30.0, max_retries=0)
        page = client.models.list()
        models = []
        for item in getattr(page, "data", []):
            models.append({
                "id": getattr(item, "id", None),
                "owned_by": getattr(item, "owned_by", None),
            })
        return {"count": len(models), "models": models}
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not list models from this Nexus gateway/key: {type(exc).__name__}: {exc}",
        ) from exc
