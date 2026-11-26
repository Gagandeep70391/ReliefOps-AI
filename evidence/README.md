# Evaluation evidence inventory

## Synthetic test assets

- `images/IMG-001-synthetic-illustration.png` — locally drawn 1280×960 raster illustration of a flooded road with submerged vehicles and no visible people. It is a stylized synthetic smoke-test input, not a photograph or field-performance evidence. No location is encoded in the image.
- `audio/AUD-001-synthetic.wav` — 8.5-second, mono 22.05 kHz PCM WAV generated locally with the macOS `Aman` (`en_IN`) system voice from `audio/AUD-001-synthetic-script.txt`. The script says: “Synthetic test report. Around twenty people at the community school in Ward Five need drinking water. This is a staged training sample and does not describe a real emergency.” It is a synthetic smoke-test input, not volunteer-recorded audio, and does not count toward the capstone's naturally recorded audio evidence requirement. Backend media validation accepts it; no Nexus inference has been run on it yet.
- `audio/AUD-001-synthetic.aiff` is an intermediate created by macOS `say`; use the WAV for application tests.
- No Nexus inference has been run on the image or audio. `NEXUS_API_KEY` is not configured in the current environment.

## Capstone evidence requirements

Use only approved files for evaluation. For each asset, record its case ID, filename, whether it is captured, staged, licensed or synthetic, source/license or recording consent where applicable, restrictions, expected behavior, actual model result, and screenshot. The capstone target requires at least 3 suitable captured/licensed images and 3 naturally recorded audio samples among the 5 cases for each modality. Synthetic samples help exercise model paths but do not count as real-world performance evidence.
