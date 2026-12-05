"""Short-lived clean-edit worker: mutes listed words by swapping in the instrumental.

Usage: clean_worker.py <input> <output.flac> <options.json>
Prints a JSON report; writes the output only when something was muted.
"""

import json
import re
import subprocess
import sys
import time

import numpy as np

WHISPER = "mlx-community/whisper-large-v3-mlx"
WHISPER_REVISION = "49e6aa286ad60c14352c404340ded53710378a11"
DEMUCS = "htdemucs"
DEMUCS_RATE = 44100
PAD = 0.12  # seconds of instrumental either side of a word
FADE = 0.03
# Tags worth keeping; MusicBrainz and AcoustID IDs would let Plex fold the edit
# back into the original album.
KEEP_TAGS = {"title", "artist", "artists", "date", "originaldate", "genre",
             "composer", "lyricist", "isrc", "copyright", "language"}


def normalize(word):
    return re.sub(r"[^a-z*]", "", word.lower())


def is_muted(word, patterns):
    """Patterns ending in * match prefixes; Whisper's own asterisk censoring always matches."""
    token = normalize(word)
    if not token.strip("*"):
        return False
    if "*" in token:
        return True
    return any(token.startswith(p[:-1]) if p.endswith("*") else token == p for p in patterns)


def spans(words, patterns, duration):
    found = [w for w in words if is_muted(w["word"], patterns)]
    merged = []
    for w in found:
        start, end = max(0.0, w["start"] - PAD), min(duration, w["end"] + PAD)
        if merged and start <= merged[-1][1] + FADE:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return found, merged


def mask(spans, rate, length):
    m = np.zeros(length, dtype=np.float32)
    fade = int(FADE * rate)
    for start, end in spans:
        i, j = max(0, int(start * rate)), min(length, int(end * rate))
        m[i:j] = 1
        a = max(0, i - fade)
        m[a:i] = np.maximum(m[a:i], np.linspace(0, 1, i - a, endpoint=False, dtype=np.float32))
        b = min(length, j + fade)
        m[j:b] = np.maximum(m[j:b], np.linspace(1, 0, b - j, dtype=np.float32))
    return m


def mix(original, instrumental, m):
    n = min(len(original), len(instrumental), len(m))
    out = original.copy()
    out[:n] = original[:n] * (1 - m[:n, None]) + instrumental[:n] * m[:n, None]
    return np.clip(out, -1, 1)


def run(args, data=None):
    return subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=True).stdout


def probe(path):
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                           "-of", "json", path]))
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    bits = int(audio.get("bits_per_raw_sample") or audio.get("bits_per_sample") or 16)
    tags = {k.lower(): v for k, v in {**info["format"].get("tags", {}),
                                      **audio.get("tags", {})}.items()}
    return int(audio["sample_rate"]), bits, tags


def decode(path, rate):
    pcm = run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-ac", "2",
               "-ar", str(rate), "-f", "f32le", "-"])
    return np.frombuffer(pcm, dtype="<f4").reshape(-1, 2)


def convert(audio, rate, out_rate, channels=2):
    pcm = run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(rate), "-ac", "2", "-i", "-",
               "-af", f"aresample={out_rate}:filter_size=64:cutoff=0.97", "-ac", str(channels),
               "-f", "f32le", "-"], np.ascontiguousarray(audio, dtype="<f4").tobytes())
    return np.frombuffer(pcm, dtype="<f4").reshape(-1, channels)


def separate(audio):
    """Return (vocals, instrumental, device) at DEMUCS_RATE. MPS is tried first, then the CPU."""
    import torch
    from demucs.api import Separator
    tensor = torch.from_numpy(np.ascontiguousarray(audio.T))
    devices = (["mps"] if torch.backends.mps.is_available() else []) + ["cpu"]
    for device in devices:
        try:
            _, stems = Separator(model=DEMUCS, device=device, progress=False).separate_tensor(
                tensor, DEMUCS_RATE)
            break
        except RuntimeError as error:
            if device == "cpu":
                raise
            print(f"{device} separation failed, using the CPU: {error}", file=sys.stderr)
    vocals = stems.pop("vocals").cpu().numpy().T
    instrumental = sum(s.cpu() for s in stems.values()).numpy().T
    return vocals, instrumental, device


def transcribe(vocals):
    import mlx_whisper
    from huggingface_hub import snapshot_download
    model = snapshot_download(WHISPER, revision=WHISPER_REVISION)
    speech = convert(vocals, DEMUCS_RATE, 16000, channels=1)[:, 0]
    result = mlx_whisper.transcribe(speech, path_or_hf_repo=model, word_timestamps=True,
                                    language="en", condition_on_previous_text=False)
    return [w for s in result["segments"] for w in s.get("words", [])]


def encode(audio, rate, bits, source, output, tags):
    fmt = ["-sample_fmt", "s16"] if bits <= 16 else ["-sample_fmt", "s32", "-bits_per_raw_sample", "24"]
    metadata = [arg for k, v in tags.items() for arg in ("-metadata", f"{k}={v}")]
    run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(rate), "-ac", "2", "-i", "-",
         "-i", source, "-map", "0:a", "-map", "1:v?", "-c:a", "flac", *fmt, "-c:v", "copy",
         "-disposition:v", "attached_pic", "-map_metadata", "-1", *metadata, "-y", output],
        np.ascontiguousarray(audio, dtype="<f4").tobytes())


def main(source, output, options_path):
    began = time.monotonic()
    with open(options_path) as f:
        options = json.load(f)
    patterns = [normalize(p) for p in options["words"]]
    rate, bits, tags = probe(source)
    original = decode(source, rate)
    vocals, instrumental, device = separate(
        original if rate == DEMUCS_RATE else decode(source, DEMUCS_RATE))
    words = transcribe(vocals)
    found, merged = spans(words, patterns, len(original) / rate)
    report = {"words": len(words), "device": device,
              "muted": [{"word": w["word"].strip(), "start": round(w["start"], 2),
                         "end": round(w["end"], 2),
                         "probability": round(w.get("probability", 0), 3)} for w in found]}
    if merged:
        if rate != DEMUCS_RATE:
            instrumental = convert(instrumental, DEMUCS_RATE, rate)
        clean = mix(original, instrumental, mask(merged, rate, len(original)))
        kept = {k: v for k, v in tags.items() if k in KEEP_TAGS}
        kept["title"] = kept.get("title", "") + options.get("title_suffix", "")
        for key in ("album", "album_artist"):
            if options.get(key):
                kept[key] = options[key]
        if options.get("track"):
            kept["track"] = str(options["track"])
        encode(clean, rate, bits, source, output, kept)
    report["seconds"] = round(time.monotonic() - began, 1)
    print(json.dumps(report))


if __name__ == "__main__":
    main(*sys.argv[1:4])
