# To do

## Docker image size

The image is 308 MB (arm64, measured 2 December 2026), down from 632 MB once Clip Studio, AI Highlights and Make shorts were removed (`feature/download-only`). That took out the Whisper model, faster-whisper, ONNX Runtime, NumPy, the caption fonts and FFmpeg's H.264, AAC, libass and dav1d parts.

- [ ] **Look again at a smaller base image.**
  Alpine was ruled out because onnxruntime and ctranslate2 have no musl builds. Neither is in the image any more, so Alpine (or a distroless base) is worth measuring again. Check that yt-dlp's optional packages (pycryptodomex, brotli, websockets) and Deno still work, and that `scripts/docker-smoke.sh` keeps its shell.

### Looked at and left as they are

- **Deno (86 MB):** yt-dlp needs a JavaScript runtime for YouTube. Node is bigger, and QuickJS is much slower and has no permission sandbox.
- **FFmpeg:** already a minimal build with only what downloads use (stream copy, MP3, tags).
- **Compiled standard-library files (about 5 MB):** they speed up every worker's start, and the app user can't write them at runtime.
