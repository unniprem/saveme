# To do

## Docker image size

The image is 632 MB (arm64, measured 24 November 2026), down from 770 MB after the Python packages were trimmed (`feature/slim-docker-image`). What's left:

- [ ] **Ship the Whisper `base` model already in 8-bit (about 70 MB less).**
  The image holds `Systran/faster-whisper-base` in float16 (145 MB), and the transcriber turns it into 8-bit every time it loads it (`compute_type="int8"` in `app/transcriber.py`). Storing it in 8-bit would give the same precision the app runs at today, in about half the space.
  - How: a build-only stage that converts `openai/whisper-base` with `ct2-transformers-converter --quantization int8`, copying `tokenizer.json` and `preprocessor_config.json`, and puts the result where `app.whisper_models` and `check_model_files` find it.
  - Cost: the converter needs `transformers` and PyTorch in that stage, so the first build downloads well over 1 GB and takes longer. None of it reaches the final image.
  - Check: `--build-arg WHISPER_MODELS="base small"` must still work. Transcripts of real speech must match the current model's (see the container check below), and the memory peak must not grow.

- [ ] **Transcribe real speech in `scripts/docker-smoke.sh`.**
  The smoke test checks that the model is installed, but never runs it. The trim was checked by hand: speech from macOS `say` went through `python -m app.transcriber` in the container. A short, freely licensed speech clip under `tests/fixtures` would let the smoke test do this on any host, so a later trim can't quietly break transcription.

### Looked at and left as they are

- **Deno (86 MB):** yt-dlp needs a JavaScript runtime for YouTube. Node is bigger, and QuickJS is much slower and has no permission sandbox.
- **Python and Debian base (about 145 MB):** Alpine would need musl builds of onnxruntime and ctranslate2, which aren't published. A distroless base would save little and lose the shell the smoke tests use.
- **FFmpeg (20 MB):** already a minimal build with only what the app uses.
- **Compiled standard-library files (about 5 MB):** they speed up every worker's start, and the app user can't write them at runtime.
