import pytest

from app.schemas.media import ImageAnalysisExtraction
from app.services.media_service import validate_media_bytes


def test_valid_png_signature_is_accepted():
    payload = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 24)
    assert validate_media_bytes(payload, "flood.png", "image", "image/png") == "image/png"


def test_image_extension_and_content_must_match():
    with pytest.raises(ValueError, match="does not match"):
        validate_media_bytes(b"\xff\xd8\xff" + (b"\x00" * 24), "flood.png", "image", "image/png")


def test_image_mime_mismatch_is_rejected():
    payload = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 24)
    with pytest.raises(ValueError, match="content type"):
        validate_media_bytes(payload, "flood.png", "image", "text/plain")


def test_valid_wav_signature_is_accepted():
    payload = b"RIFF" + (b"\x00" * 4) + b"WAVE" + (b"\x00" * 20)
    assert validate_media_bytes(payload, "volunteer.wav", "audio", "audio/wav") == "audio/wav"


def test_unsupported_audio_extension_is_rejected():
    with pytest.raises(ValueError, match="Unsupported audio file extension"):
        validate_media_bytes(b"fake", "voice.exe", "audio", "application/octet-stream")


def test_image_schema_rejects_unexpected_fields():
    with pytest.raises(Exception):
        ImageAnalysisExtraction.model_validate({"observations": [], "invented_dispatch": True})


def test_visible_people_count_is_a_separate_optional_field():
    result = ImageAnalysisExtraction.model_validate({
        "observations": ["Three people visible on a roof"],
        "visible_people_count": 3,
        "possible_life_threat": True,
        "needs": ["rescue"],
    })
    assert result.visible_people_count == 3
    assert result.possible_life_threat is True


def test_upload_persists_report_and_media_asset_with_generated_storage_key(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.core.config import settings
    from app.db.base import Base
    from app.models.media import MediaAsset
    from app.models.report import ReportSourceType
    from app.services.media_service import save_media_report

    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine)
    monkeypatch.setattr(settings, "media_storage_dir", str(tmp_path))
    png = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 24)
    report, asset = save_media_report(
        db, media_type="image", filename="../../flood.png", declared_mime="image/png",
        data=png, source_description="Synthetic flood photo", context_text="Flooding in Ward 12.",
    )
    stored = (tmp_path / asset.storage_key).resolve()
    assert report.source_type == ReportSourceType.IMAGE
    assert report.raw_text == "Flooding in Ward 12."
    assert asset.original_filename == "flood.png"
    assert stored.is_file()
    assert db.get(MediaAsset, asset.id) is not None
    db.close()
    engine.dispose()
