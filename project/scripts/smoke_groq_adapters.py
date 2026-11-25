"""Manual dev-only Groq smoke test. Never imported by the app or pytest.

Run with a pre-existing fictional recording; no audio/output files are created.
Console output is explicitly intentional. Do not redirect it to persistent logs
or run inside a terminal transcript/recording session. This is not the production
edit/confirm/language-detection flow. Name/address redaction is still incomplete.
"""

import argparse
import asyncio
from io import BytesIO
import json
import logging
from pathlib import Path
import struct
import sys
from time import perf_counter
import wave


WARNING = (
    "!!! WARNING: USE ONLY FICTIONAL SCRIPTS READ ALOUD BY CONSENTING TEAM MEMBERS. !!!\n"
    "Do not use real incidents, names, NICs, phone numbers or other personal data.\n"
    "Name/address redaction is incomplete. Confirm Groq ZDR covers transcription\n"
    "and text inference; do not record or redirect this console output."
)
_MESSAGES = {
    "DEV_ONLY": "Refusing to run: APP_ENV must be exactly dev.",
    "SETTINGS_INVALID": "Cannot load settings. Check environment configuration; values are not displayed.",
    "MISSING_KEY": "Missing GROQ_API_KEY. Configure it through the existing backend settings.",
    "FILE_UNREADABLE": "Cannot read the audio file. Check the path and read permissions.",
    "WAV_INVALID": "Invalid WAV: require uncompressed mono 16-bit PCM, 8-48 kHz, with complete sample data.",
    "AUDIO_TOO_LARGE": "Oversized audio: maximum 10 MB PCM plus 64 KiB WAV container overhead.",
    "AUDIO_TOO_LONG": "Audio exceeds the 55-second limit. Use a shorter fictional recording.",
    "AUDIO_INVALID": "Audio is empty, truncated, misaligned or shorter than 0.01 seconds.",
    "AUDIO_FORMAT_UNSUPPORTED": "Unsupported audio format or language; require mono 16-bit PCM and si, ta or en.",
    "PROCESSING_TIMEOUT": "Groq request timed out. No automatic retry was made.",
    "RATE_LIMITED": "Groq rate limit reached (429). Wait before retrying manually.",
    "PROCESSING_UNAVAILABLE": "Groq authentication/service unavailable. Check credentials and project/model access.",
    "TRANSLATION_INVALID": "Translation rejected: placeholder loss/count mismatch, an invented placeholder, or invalid content.",
    "TRANSLATION_TOO_LONG": "Translation exceeds the 2,000-character limit.",
    "TRANSLATION_FAILED": "Translation request/response failed. Provider details are deliberately omitted.",
    "TRANSCRIPT_TOO_LONG": "Transcript exceeds the 2,000-character limit. Use a shorter fictional script.",
    "TRANSCRIPTION_FAILED": "Transcription request/response failed. Provider details are deliberately omitted.",
    "NO_SPEECH": "No nonempty transcript was returned. Check the fictional recording.",
    "VALIDATION_FAILED": "Adapter input validation failed; no input values are displayed.",
    "CANCELLED": "Smoke test cancelled.",
    "UNEXPECTED": "Smoke test failed unexpectedly. No exception, content or credentials are displayed.",
}


class SmokeFailure(Exception):
    pass


class PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's normal message can echo arbitrary command-line values.
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. Supply a WAV path and --voice-language si, ta or en. Use --help.\n")


def _read_pcm(path: Path) -> tuple[bytes, int]:
    # Bound the read without trusting file metadata. Only the supplied file is
    # opened, strictly read-only; WAV parsing happens against an in-memory copy.
    limit = 10_000_000 + 65_536
    try:
        with path.open("rb") as source:
            data = source.read(limit + 1)
    except OSError:
        raise SmokeFailure("FILE_UNREADABLE") from None
    if len(data) > limit:
        raise SmokeFailure("AUDIO_TOO_LARGE")
    try:
        with wave.open(BytesIO(data), "rb") as wav:
            rate, frames = wav.getframerate(), wav.getnframes()
            if wav.getcomptype() != "NONE" or wav.getnchannels() != 1 or wav.getsampwidth() != 2 or not 8000 <= rate <= 48000:
                raise SmokeFailure("WAV_INVALID")
            if frames * 2 > 10_000_000:
                raise SmokeFailure("AUDIO_TOO_LARGE")
            if frames > rate * 55:
                raise SmokeFailure("AUDIO_TOO_LONG")
            if frames * 100 < rate:
                raise SmokeFailure("AUDIO_INVALID")
            # Read one extra frame to expose a malformed odd trailing byte.
            pcm = wav.readframes(frames + 1)
            if len(pcm) != frames * 2:
                raise SmokeFailure("AUDIO_INVALID")
    except (wave.Error, EOFError, OSError, struct.error, ValueError):
        raise SmokeFailure("WAV_INVALID") from None
    return pcm, rate


async def _run(args, settings) -> None:
    from app.modules.reports.provider_tools import GroqTranscriber, GroqTranslator
    from app.modules.reports.service import redact

    pcm, rate = _read_pcm(args.audio)
    started = perf_counter()
    speech = await GroqTranscriber(settings).transcribe(pcm, rate, args.voice_language)
    transcription_ms = (perf_counter() - started) * 1000
    del pcm

    started = perf_counter()
    redacted = redact(speech.transcript)
    redaction_ms = (perf_counter() - started) * 1000

    started = perf_counter()
    # Manual fictional smoke test: chosen voice language is the translation
    # context. No classifier or production confirmation flow is implied.
    english = await GroqTranslator(settings).translate(redacted.text, args.voice_language)
    translation_ms = (perf_counter() - started) * 1000

    # Deliberately print only requested outputs, in order, after all steps pass.
    # JSON string rendering escapes terminal control characters without hiding
    # Sinhala/Tamil; no content is sent through Python's logging framework.
    print("Transcript:")
    print(json.dumps(speech.transcript, ensure_ascii=False))
    print("Redacted text:")
    print(json.dumps(redacted.text, ensure_ascii=False))
    print("English text:")
    print(json.dumps(english, ensure_ascii=False))
    print("Per-segment needs_review:")
    print(json.dumps([segment.needs_review for segment in speech.segments]))
    print(f"Transcription latency: {transcription_ms:.3f} ms")
    print(f"Redaction latency: {redaction_ms:.3f} ms")
    print(f"Translation latency: {translation_ms:.3f} ms")


def main() -> int:
    sys.dont_write_bytecode = True
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    print(WARNING, flush=True)
    # This isolated manual process suppresses library/HTTP/provider logs too.
    logging.disable(logging.CRITICAL)
    parser = PrivateArgumentParser(description="Dev-only fictional WAV -> Groq -> redact -> Groq English smoke test.")
    parser.add_argument("audio", type=Path, help="Path to an existing short fictional mono 16-bit PCM WAV.")
    parser.add_argument("--voice-language", required=True, choices=("si", "ta", "en"))
    args = parser.parse_args()
    # Allow direct invocation from project/ or another working directory without
    # importing the FastAPI app or relying on an installed project package.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.core.config import get_settings
    from app.modules.reports.provider_tools import ProviderAdapterError

    try:
        settings = get_settings()
    except Exception:
        print(_MESSAGES["SETTINGS_INVALID"], file=sys.stderr)
        return 2
    if settings.app_env != "dev":
        print(_MESSAGES["DEV_ONLY"], file=sys.stderr)
        return 2
    if settings.groq_api_key is None or not settings.groq_api_key.get_secret_value().strip():
        print(_MESSAGES["MISSING_KEY"], file=sys.stderr)
        return 2
    try:
        asyncio.run(_run(args, settings))
    except (SmokeFailure, ProviderAdapterError) as error:
        print(_MESSAGES.get(error.args[0], _MESSAGES["UNEXPECTED"]), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(_MESSAGES["CANCELLED"], file=sys.stderr)
        return 130
    except Exception:
        print(_MESSAGES["UNEXPECTED"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
