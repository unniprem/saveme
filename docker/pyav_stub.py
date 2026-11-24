"""Stands in for PyAV (the `av` package), which the Docker image leaves out.

faster-whisper imports `av` to decode audio files, but SaveMe never hands it a file: the
transcriber reads the 16 kHz WAV itself and passes the samples (app/transcriber.py). Leaving
PyAV out saves about 92 MB, and a second, full FFmpeg (every decoder, network protocols
included) next to the minimal one the image builds. If anything asks PyAV for something, it
fails here, by name.
"""


def __getattr__(name: str):
    raise AttributeError(f"PyAV is left out of the SaveMe image (asked for av.{name}): give "
                         "faster-whisper audio samples, not a file. See docker/pyav_stub.py.")
