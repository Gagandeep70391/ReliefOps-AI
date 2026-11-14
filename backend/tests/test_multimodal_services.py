from datetime import datetime, timezone
from types import SimpleNamespace
import sys

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.models.media import SituationSummary
from app.models.report import Report, ReportStatus
from app.api.routes import media as media_route
from app.schemas.media import AudioTranscriptionResponse
from app.schemas.report import ReportSourceType
from app.services import media_service, situation_service
from app.services.normalization_service import NormalizationError


def make_db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return engine, Session(engine)


def test_image_analysis_persists_evidence_and_calculates_p0_without_total_count(monkeypatch, tmp_path):
    engine, db = make_db()
    monkeypatch.setattr(settings, "media_storage_dir", str(tmp_path))
    monkeypatch.setattr(settings, "nexus_api_key", "unit-test-key")
    monkeypatch.setattr(settings, "nexus_vision_model", "vision-test")
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
    report, asset = media_service.save_media_report(
        db, media_type="image", filename="roof.png", declared_mime="image/png", data=png,
        source_description="Synthetic rooftop flood photo",
    )

    content = '{"observations":["People are visible on a rooftop above floodwater"],"visible_hazards":["People appear stranded above rising floodwater"],"possible_life_threat":true,"visible_people_count":3,"needs":["rescue"],"visible_location_text":"Ward 12 sign","uncertainties":["Exact total affected population is unknown"]}'
    fake_response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=40, total_tokens=140),
    )

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: fake_response))

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    result = media_service.analyze_image_with_nexus(db, report, asset)

    assert result["priority_assessment"]["priority"] == "P0"
    assert result["analysis"].visible_people_count == 3
    assert report.normalized_data["people_affected"] is None
    assert report.normalized_data["location"]["ward"] is None
    assert report.normalized_data["location"]["verified"] is False
    assert report.normalized_data["needs"] == ["rescue"]
    assert report.normalized_data["life_threat_mentioned"] is True
    assert report.normalized_data["priority_assessment"]["priority"] == "P0"
    assert report.normalized_data["source"]["type"] == "image"
    assert result["normalized_data"] == report.normalized_data
    assert report.normalized_data["image_analysis"]["visual_count_is_not_total_affected"] is True
    assert asset.processing_status == "analyzed"
    assert asset.ai_usage["total_tokens"] == 140
    db.close()
    engine.dispose()


def test_audio_transcription_stores_transcript_as_untrusted_report_text(monkeypatch, tmp_path):
    engine, db = make_db()
    monkeypatch.setattr(settings, "media_storage_dir", str(tmp_path))
    monkeypatch.setattr(settings, "nexus_api_key", "unit-test-key")
    monkeypatch.setattr(settings, "nexus_stt_model", "stt-test")
    wav = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * 24
    report, asset = media_service.save_media_report(
        db, media_type="audio", filename="volunteer.wav", declared_mime="audio/wav", data=wav,
        source_description="Synthetic volunteer recording",
    )
    fake_response = SimpleNamespace(
        text="Around 20 people at the school need drinking water.",
        usage=SimpleNamespace(prompt_tokens=0, completion_tokens=0, total_tokens=0),
    )

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=lambda **kw: fake_response))

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    result = media_service.transcribe_audio_with_nexus(db, report, asset)

    assert result["transcript"].startswith("Around 20 people")
    assert report.raw_text == result["transcript"]
    assert report.source_type == ReportSourceType.AUDIO
    assert asset.processing_status == "transcribed"
    assert asset.extracted_text == report.raw_text
    db.close()
    engine.dispose()


def test_audio_transcription_route_normalizes_report_and_returns_extraction(monkeypatch):
    report = SimpleNamespace(
        id=101, source_type=ReportSourceType.AUDIO, status=ReportStatus.RECEIVED,
        normalized_data=None,
    )
    asset = SimpleNamespace(id=202, processing_status="transcribed", ai_model="stt-test")
    monkeypatch.setattr(media_route, "get_report", lambda db, report_id: report)
    monkeypatch.setattr(media_route, "get_media_asset", lambda db, report_id, media_type: asset)
    monkeypatch.setattr(
        media_route, "transcribe_audio_with_nexus",
        lambda db, report, asset: {
            "transcript": "Three people are trapped on a roof in Ward 8.",
            "ai_usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        },
    )

    def normalize(db, target):
        target.status = ReportStatus.NEEDS_REVIEW
        target.normalized_data = {
            "people_affected": 3,
            "priority_assessment": {"priority": "P0"},
        }
        return target

    monkeypatch.setattr(media_route, "normalize_report", normalize)
    result = media_route.transcribe_uploaded_audio(101, db=object())
    response = AudioTranscriptionResponse.model_validate(result)

    assert response.transcript.startswith("Three people")
    assert response.report_status == "needs_review"
    assert response.normalized_data["priority_assessment"]["priority"] == "P0"
    assert response.normalization_error is None


def test_audio_transcription_route_preserves_transcript_when_normalization_fails(monkeypatch):
    report = SimpleNamespace(
        id=101, source_type=ReportSourceType.AUDIO, status=ReportStatus.RECEIVED,
        normalized_data=None,
    )
    asset = SimpleNamespace(id=202, processing_status="transcribed", ai_model="stt-test")
    monkeypatch.setattr(media_route, "get_report", lambda db, report_id: report)
    monkeypatch.setattr(media_route, "get_media_asset", lambda db, report_id, media_type: asset)
    monkeypatch.setattr(
        media_route, "transcribe_audio_with_nexus",
        lambda db, report, asset: {
            "transcript": "Three people are trapped on a roof in Ward 8.",
            "ai_usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        },
    )

    def fail_normalization(db, target):
        target.status = ReportStatus.FAILED
        raise NormalizationError("Nexus text model is unavailable")

    monkeypatch.setattr(media_route, "normalize_report", fail_normalization)
    result = media_route.transcribe_uploaded_audio(101, db=object())
    response = AudioTranscriptionResponse.model_validate(result)

    assert response.transcript.startswith("Three people")
    assert response.report_status == "failed"
    assert response.normalized_data is None
    assert response.normalization_error == "Nexus text model is unavailable"


def test_situation_summary_uses_database_snapshot_and_records_usage(monkeypatch):
    engine, db = make_db()
    report = Report(
        source_type=ReportSourceType.TEXT,
        raw_text="Three people trapped on a roof in Ward 8.",
        source_description="Synthetic report",
        normalized_data={
            "people_affected": 3,
            "needs": ["rescue"],
            "life_threat_mentioned": True,
            "priority_assessment": {"priority": "P0"},
            "location": {"ward": "Ward 8", "verified": False},
        },
    )
    db.add(report)
    db.commit()
    monkeypatch.setattr(settings, "nexus_api_key", "unit-test-key")
    monkeypatch.setattr(settings, "nexus_text_model", "text-test")
    fake_response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="P0: Three people are reported in a rooftop rescue situation in Ward 8. Coordinates remain unverified."))],
        usage=SimpleNamespace(prompt_tokens=60, completion_tokens=25, total_tokens=85),
    )

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: fake_response))

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    summary = situation_service.create_situation_summary(db, created_by="District Coordinator")

    assert "P0" in summary.summary_text
    assert summary.source_snapshot["priority_counts"]["P0"] == 1
    assert summary.ai_usage["total_tokens"] == 85
    assert db.get(SituationSummary, summary.id) is not None
    db.close()
    engine.dispose()


def test_situation_summary_saves_verified_fallback_when_nexus_fails(monkeypatch):
    engine, db = make_db()
    monkeypatch.setattr(settings, "nexus_api_key", "unit-test-key")
    monkeypatch.setattr(settings, "nexus_text_model", "text-test")

    class BlockedOpenAI:
        def __init__(self, **kwargs):
            def fail(**request):
                raise RuntimeError("provider credentials must not leak")
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=fail))

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=BlockedOpenAI))
    handover = situation_service.create_shift_handover(
        db,
        outgoing_coordinator="outgoing@example.test",
        incoming_coordinator="incoming@example.test",
        handover_notes="Confirm field status on arrival.",
    )
    summary = db.get(SituationSummary, handover.summary_id)

    assert summary is not None
    assert summary.ai_model == "deterministic-fallback"
    assert summary.ai_usage == {}
    assert "## Generation status" in summary.summary_text
    assert "Nexus is unavailable (RuntimeError)" in summary.summary_text
    assert "provider credentials must not leak" not in summary.summary_text
    assert handover.incoming_coordinator == "incoming@example.test"
    assert handover.handover_notes == "Confirm field status on arrival."
    assert db.get(SituationSummary, summary.id) is not None
    db.close()
    engine.dispose()


def test_tts_audio_artifact_is_saved_and_download_path_is_confined(monkeypatch, tmp_path):
    engine, db = make_db()
    monkeypatch.setattr(settings, "media_storage_dir", str(tmp_path))
    monkeypatch.setattr(settings, "nexus_api_key", "unit-test-key")
    monkeypatch.setattr(settings, "nexus_tts_model", "tts-test")
    monkeypatch.setattr(settings, "nexus_tts_voice", "alloy")
    summary = SituationSummary(
        summary_text="P0 rescue incident in Ward 8. External assistance is required.",
        source_snapshot={"priority_counts": {"P0": 1}},
        ai_model="text-test",
        ai_usage={"total_tokens": 12},
        created_by="District Coordinator",
    )
    db.add(summary)
    db.commit()
    db.refresh(summary)

    import io
    import wave

    class FakeBinary:
        def read(self):
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(24000)
                wav_file.writeframes(b"\x00\x00" * 240)
            return buffer.getvalue()

    speech_calls = []

    class FakeOpenAI:
        def __init__(self, **kwargs):
            def create(**kw):
                speech_calls.append(kw)
                return FakeBinary()
            self.audio = SimpleNamespace(speech=SimpleNamespace(create=create))

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    artifact = situation_service.create_audio_briefing(db, summary)

    assert artifact.mime_type == "audio/wav"
    assert artifact.storage_key.endswith(".wav")
    assert artifact.size_bytes > 44
    assert artifact.usage_reported is False
    assert speech_calls[0]["response_format"] == "wav"
    audio_path = situation_service.get_audio_path(artifact)
    assert audio_path.is_file()
    assert audio_path.read_bytes().startswith(b"RIFF")
    db.close()
    engine.dispose()
