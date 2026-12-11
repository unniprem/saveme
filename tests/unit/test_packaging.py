"""Checks on the Docker packaging files and on how scripts/docker-smoke.sh fails.

The image itself is checked by running scripts/docker-smoke.sh against a real Docker daemon.
"""
import dataclasses
import os
import re
import subprocess
import sys
import textwrap
import time
from pathlib import Path

from app.config import Settings, load_settings

ROOT = Path(__file__).resolve().parents[2]


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _parse_env_file(text: str) -> list[tuple[str, str]]:
    pairs = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        assert sep, f"not a KEY=value line: {line!r}"
        pairs.append((key.strip(), value.strip()))
    return pairs


def test_dockerfile_ytdlp_arg_matches_lock():
    arg = re.search(r"^ARG YTDLP_VERSION=(\S+)\s*$", _read("Dockerfile"), re.M)
    pin = re.search(r"^yt-dlp(?:\[[^\]]*\])?==(\S+)\s*$", _read("requirements.txt"), re.M)
    assert arg and pin
    assert arg.group(1) == pin.group(1)


# Variables in .env.example that Docker Compose reads and the app does not.
_COMPOSE_VARS = ["SAVEME_PORT"]


def test_env_example_matches_settings_defaults():
    pairs = _parse_env_file(_read(".env.example"))
    keys = [k for k, _ in pairs]
    settings_vars = [f.name.upper() for f in dataclasses.fields(Settings)]
    # exactly the Settings variables plus the compose ones, no duplicates
    assert sorted(keys) == sorted(settings_vars + _COMPOSE_VARS)
    assert all(v for _k, v in pairs), "every variable carries its default value"
    assert load_settings(dict(pairs)) == load_settings({})


def test_compose_binds_loopback_only():
    # SAVEME_PORT picks the host port; the address is always loopback.
    text = _read("compose.yaml")
    ports = [v.strip() for v in re.findall(r"^\s*ports:(.*)$", text, re.M)]
    assert ports == ['["127.0.0.1:${SAVEME_PORT:-8000}:8000"]']
    assert "network_mode" not in text


def test_container_listens_on_all_interfaces():
    # `python -m app` defaults to loopback, but inside the container it must listen on
    # every interface so compose's 127.0.0.1 port mapping can reach it. A CLI flag, not an
    # env var, so a .env copied from .env.example can't override it.
    runtime = _read("Dockerfile").rsplit("\nFROM ", 1)[1]
    assert re.findall(r"^CMD .*$", runtime, re.M) == [
        'CMD ["python", "-m", "app", "--host", "0.0.0.0"]']


def test_env_example_port_matches_compose_default():
    assert dict(_parse_env_file(_read(".env.example")))["SAVEME_PORT"] == "8000"


def test_no_curl_cffi_in_lock():
    assert "curl" not in _read("requirements.txt").lower()


def test_deno_stage_pinned_by_index_digest():
    text = _read("Dockerfile")
    assert re.search(r"^ARG DENO_VERSION=2\.\d+\.\d+$", text, re.M)
    assert re.search(r"^ARG DENO_DIGEST=sha256:[0-9a-f]{64}$", text, re.M)
    froms = re.findall(r"^FROM (\S+) AS deno$", text, re.M)
    assert froms == ["denoland/deno:bin-${DENO_VERSION}@${DENO_DIGEST}"]
    # The digest wins over the tag, so the build checks the binary is the version named.
    assert re.search(r'^RUN deno --version \| grep -q "\^deno \$\{DENO_VERSION\} "$', text, re.M)


# A fake `docker` for running the smoke script without a daemon. `docker inspect -f TEMPLATE`
# renders {{.Field.Path}} from STATE ({{if ...}}/{{end}} markers are dropped).
_FAKE_DOCKER = textwrap.dedent("""\
    #!{python}
    import os, re, sys
    STATE = {{"State.Status": "exited", "State.Running": "false", "State.ExitCode": "1",
             "State.Health.Status": "starting", "RestartCount": "0"}}
    args = sys.argv[1:]
    if args[:2] == ["compose", "ps"]:
        rc = int(os.environ.get("FAKE_PS_RC", "0"))
        if not rc:
            print("c0ffee")
        sys.exit(rc)
    if args[:1] == ["inspect"]:
        template = re.sub(r"{{{{(if [^}}]*|end)}}}}", "", args[args.index("-f") + 1])
        print(re.sub(r"{{{{\\s*\\.([\\w.]+)\\s*}}}}", lambda m: STATE.get(m[1], "<no value>"), template))
    sys.exit(0)
""")


def _run_smoke(tmp_path, **env_extra):
    fake = tmp_path / "docker"
    fake.write_text(_FAKE_DOCKER.format(python=sys.executable))
    fake.chmod(0o755)
    env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", **env_extra}
    started = time.monotonic()
    proc = subprocess.run([str(ROOT / "scripts" / "docker-smoke.sh")], env=env,
                          capture_output=True, text=True, timeout=30)
    return proc, time.monotonic() - started


def test_smoke_reports_compose_ps_failure(tmp_path):
    proc, _ = _run_smoke(tmp_path, FAKE_PS_RC="3")
    assert proc.returncode == 1
    assert "SMOKE FAIL" in proc.stderr


def test_smoke_fails_fast_when_container_exits(tmp_path):
    proc, elapsed = _run_smoke(tmp_path)
    assert proc.returncode == 1
    assert "SMOKE FAIL" in proc.stderr and "exited" in proc.stderr
    assert elapsed < 10


def test_readme_hedges_the_reddit_cause():
    # Observed: Reddit answered 403 and yt-dlp reported login_required. That the cause is the
    # missing curl_cffi impersonation is inferred, so the README must not state it as fact.
    text = _read("README.md")
    causal = [line for line in text.splitlines()
              if "Reddit" in line and ("curl_cffi" in line or "browser" in line)]
    assert causal
    for line in causal:
        assert re.search(r"\b(likely|appears?)\b", line), line
    assert "Reddit blocks" not in text
    assert "This is why some Reddit links fail" not in text


def test_readme_states_when_files_get_cover_art():
    # Cover art is best effort, so the README must not promise it unconditionally.
    text = _read("README.md")
    lines = text.splitlines()
    assert "carry the video's thumbnail as cover art" not in text
    feature = next(line for line in lines if line.startswith("- Files are tagged"))
    assert "JPEG or PNG" in feature
    usage = next(line for line in lines if line.startswith("**Tags and cover art.**"))
    for condition in ("best effort", "JPEG or PNG", "15 seconds", "MKV or WebM"):
        assert condition in usage, condition
    security = next(line for line in lines if line.startswith("**Cover art is handled outside FFmpeg.**"))
    assert "15 seconds" in security and security.endswith("A failed cover never fails a download.")
    m4a = next(line for line in lines if line.startswith("**M4A audio (original).**"))
    assert "says its audio is AAC" in m4a


def _ffmpeg_configure() -> str:
    text = _read("Dockerfile")
    stage = text.split("\nFROM debian:trixie-slim AS ffmpeg\n", 1)[1].split("\nFROM ", 1)[0]
    run = re.search(r"^RUN \./configure((?:.*\\\n)+.*)$", stage, re.M)
    assert run, "the ffmpeg stage runs ./configure"
    return run.group(1)


def test_ffmpeg_source_pinned_by_checksum():
    text = _read("Dockerfile")
    assert re.search(r"^ARG FFMPEG_VERSION=\d+\.\d+(\.\d+)?$", text, re.M)
    assert re.search(r"^ARG FFMPEG_SHA256=[0-9a-f]{64}$", text, re.M)
    assert '"https://ffmpeg.org/releases/ffmpeg-${FFMPEG_VERSION}.tar.xz"' in text
    assert re.search(r'echo "\$\{FFMPEG_SHA256\}  ffmpeg\.tar\.xz" \| sha256sum -c -', text)
    # The runtime stage checks the copied binary is the version named.
    runtime = text.rsplit("\nFROM ", 1)[1]
    assert 'grep -q "^ffmpeg version ${FFMPEG_VERSION} "' in runtime


def test_ffmpeg_build_reads_local_files_only():
    flags = _ffmpeg_configure()
    for flag in ("--disable-everything", "--disable-autodetect", "--disable-network",
                 "--enable-protocol=file,pipe "):
        assert flag in flags, flag
    demuxers = re.search(r"--enable-demuxer=(\S+)", flags).group(1).split(",")
    # These open other files or URLs named inside the media.
    assert not {"hls", "dash", "concat", "image2", "tee"} & set(demuxers)
    assert "ffmetadata" in demuxers
    decoders = re.search(r"--enable-decoder=(\S+)", flags).group(1).split(",")
    images = {"mjpeg", "png", "webp", "image2", "jpeg_pipe", "png_pipe", "webp_pipe", "bmp", "gif"}
    assert not images & (set(demuxers) | set(decoders))
    # Debian's ffmpeg package must not come back in the runtime stage.
    runtime = _read("Dockerfile").rsplit("\nFROM ", 1)[1]
    assert not re.search(r"apt-get install[^\n]*\bffmpeg\b", runtime)


def _stage(name: str) -> str:
    """The Dockerfile stage `FROM … AS name`, up to the next FROM."""
    parts = re.split(rf"^FROM \S+ AS {re.escape(name)}$", _read("Dockerfile"), flags=re.M)
    assert len(parts) == 2, f"exactly one {name} stage"
    return parts[1].split("\nFROM ", 1)[0]


def test_runtime_copies_python_packages_from_a_build_stage():
    # The packages are installed in the python stage, and the runtime copies only the venv,
    # so pip never reaches the final image.
    text = _read("Dockerfile")
    runtime = text.rsplit("\nFROM ", 1)[1]
    assert not re.search(r"\bpip\b[^\n]*\binstall\b", runtime)
    assert re.search(r"^COPY --from=python /opt/venv /opt/venv$", runtime, re.M)
    assert re.search(r"^ENV PATH=/opt/venv/bin:\$PATH$", runtime, re.M)
    assert "python -m pip uninstall -q -y pip" in _stage("python")
    # The venv's python links to the base image's, so both stages must use the same one.
    python_from = re.search(r"^FROM (\S+) AS python$", text, re.M).group(1)
    assert runtime.split("\n", 1)[0] == python_from
    # The build fails if a package the app imports is missing.
    assert re.search(r'^RUN python -c "import yt_dlp, fastapi, uvicorn, mutagen"$', runtime, re.M)


def test_image_only_downloads():
    # No transcription, AI or rendering: no Whisper models, PyAV stub, caption fonts or video
    # encoders, and FFmpeg goes back to stream copy and MP3.
    text = _read("Dockerfile")
    for gone in ("huggingface", "whisper", "pyav", "onnxruntime", "fonts-", "libx264", "libass", "libdav1d"):
        assert gone not in text.lower(), gone
    assert not (ROOT / "docker").exists()
    requirements = _read("requirements.in")
    for gone in ("faster-whisper", "httpx", "onnxruntime", "numpy"):
        assert gone not in requirements, gone
    encoders = re.search(r"--enable-encoder=(\S+)", _ffmpeg_configure()).group(1).split(",")
    assert encoders == ["libmp3lame"]


def test_runtime_stage_disables_deno_update_check():
    # Deno must not phone home: everything after the last FROM is the runtime stage.
    runtime = _read("Dockerfile").rsplit("\nFROM ", 1)[1]
    assert re.search(r"^ENV DENO_NO_UPDATE_CHECK=1$", runtime, re.M)


def _make_targets() -> tuple[set[str], set[str]]:
    """(every target in the Makefile, the ones `make help` lists: those with a ## comment)."""
    text = _read("Makefile")
    targets = set(re.findall(r"^([a-z][a-z-]*):", text, re.M))
    listed = set(re.findall(r"^([a-z][a-z-]*):.*## ", text, re.M))
    return targets, listed


def _readme_make_commands() -> set[str]:
    """Targets the README shows as commands: `make x` in backticks, or a code line `make x`.
    Prose such as "make sure" doesn't count."""
    return set(re.findall(r"(?:`|^[ \t]*)make ([a-z][a-z-]*)(?![\w-])", _read("README.md"), re.M))


def test_readme_make_commands_exist():
    # Every `make <target>` the README tells someone to run is a real target.
    targets, _ = _make_targets()
    used = _readme_make_commands()
    assert used, "the README shows make commands"
    assert used <= targets, sorted(used - targets)


def test_readme_documents_every_make_command():
    # Every command `make help` lists appears in the README.
    _, listed = _make_targets()
    missing = listed - _readme_make_commands()
    assert not missing, sorted(missing)


def test_make_help_is_the_default():
    # A bare `make` lists the commands rather than building or deleting anything.
    assert re.search(r"^\.DEFAULT_GOAL := help$", _read("Makefile"), re.M)


def test_readme_configuration_table_lists_every_setting():
    text = _read("README.md")
    table = text.split("## Configuration", 1)[1].split("\n### ", 1)[0]
    rows = set(re.findall(r"^\| `([A-Z_]+)` \|", table, re.M))
    settings_vars = {f.name.upper() for f in dataclasses.fields(Settings)} | set(_COMPOSE_VARS)
    assert settings_vars == rows, sorted(settings_vars ^ rows)

