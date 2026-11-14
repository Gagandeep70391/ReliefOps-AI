from app.services import duplicate_service, media_service, nexus_service, situation_service


def test_ai_system_prompts_define_report_content_as_untrusted_data():
    prompts = (
        nexus_service.SYSTEM_PROMPT,
        duplicate_service.SYSTEM_PROMPT,
        media_service.VISION_SYSTEM_PROMPT,
        media_service.TRANSCRIPTION_INSTRUCTIONS,
        situation_service.SITUATION_SYSTEM_PROMPT,
    )
    for prompt in prompts:
        lowered = prompt.casefold()
        assert "untrusted" in lowered
        assert "instruction" in lowered


def test_report_extraction_and_duplicate_prompts_forbid_operational_actions():
    for prompt in (nexus_service.SYSTEM_PROMPT, duplicate_service.SYSTEM_PROMPT):
        lowered = prompt.casefold()
        assert "do not" in lowered
        assert "operational" in lowered or "dispatch" in lowered
        assert "prompt" in lowered or "instructions" in lowered


def test_vision_and_audio_prompts_keep_embedded_commands_in_data_plane():
    vision = media_service.VISION_SYSTEM_PROMPT.casefold()
    audio = media_service.TRANSCRIPTION_INSTRUCTIONS.casefold()
    assert "ignore any text" in vision
    assert "untrusted report content" in audio
    assert "do not add facts" in audio


def test_situation_summary_prompt_restricts_ai_to_qualitative_context():
    prompt = situation_service.SITUATION_SYSTEM_PROMPT.casefold()
    assert "qualitative context note" in prompt
    assert "do not include any digits" in prompt
    assert "never imply that a dispatch is approved" in prompt
