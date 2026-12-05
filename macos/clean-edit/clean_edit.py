"""Loopback-only clean-edit API: POST a song, get back a FLAC with listed words muted."""

import asyncio
import json
import logging
import os
from pathlib import Path
import sys
import tempfile

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

MAX_BODY = 512 * 1024 * 1024
MAX_OPTIONS = 16384
UPLOAD_TIMEOUT = 300
JOB_TIMEOUT = 20 * 60
logger = logging.getLogger("studio_clean_edit")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
job_lock = asyncio.Lock()
WORKER = Path(__file__).with_name("clean_worker.py")


def parse_options(raw):
    try:
        options = json.loads(raw)
    except (TypeError, ValueError):
        raise HTTPException(400, "X-Clean-Options must be JSON")
    words = options.get("words") if isinstance(options, dict) else None
    if not isinstance(words, list) or not words or not all(
            isinstance(w, str) and w.strip("*") for w in words):
        raise HTTPException(400, "A nonempty words list is required")
    for key in ("album", "album_artist", "title_suffix"):
        if not isinstance(options.get(key, ""), str):
            raise HTTPException(400, f"{key} must be a string")
    if not isinstance(options.get("track", 0), int):
        raise HTTPException(400, "track must be an integer")
    return options


async def run_worker(source, output, options_path):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-I", str(WORKER), source, output, options_path,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(JOB_TIMEOUT):
            stdout, stderr = await proc.communicate()
    except (TimeoutError, asyncio.CancelledError):
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        raise
    for line in stderr.decode("utf-8", errors="replace").splitlines():
        if "separation failed" in line:
            logger.warning("%s", line)
    if proc.returncode != 0:
        tail = stderr.decode("utf-8", errors="replace").strip().splitlines()[-1:]
        logger.error("Clean-edit worker failed with exit code %s: %s", proc.returncode, tail)
        raise HTTPException(500, "Clean-edit worker failed")
    return json.loads(stdout.decode().strip().splitlines()[-1])


@app.get("/")
@app.get("/status")
async def status():
    return {"version": "Studio clean edit", "busy": job_lock.locked()}


@app.post("/clean")
async def clean(request: Request):
    try:
        length = int(request.headers["content-length"])
    except (KeyError, ValueError):
        raise HTTPException(411, "Content-Length required")
    if length <= 0 or length > MAX_BODY:
        raise HTTPException(413, "Request too large")
    raw = request.headers.get("x-clean-options", "")
    if len(raw) > MAX_OPTIONS:
        raise HTTPException(400, "Options too large")
    options = parse_options(raw)
    if job_lock.locked():
        raise HTTPException(503, "Clean-edit worker busy")
    async with job_lock:
        with tempfile.TemporaryDirectory(prefix="clean-") as directory:
            source = os.path.join(directory, "source")
            output = os.path.join(directory, "clean.flac")
            options_path = os.path.join(directory, "options.json")
            with open(options_path, "x") as f:
                json.dump(options, f)
            received = 0
            try:
                async with asyncio.timeout(UPLOAD_TIMEOUT):
                    with open(source, "xb") as target:
                        async for chunk in request.stream():
                            received += len(chunk)
                            if received > length:
                                raise HTTPException(413, "Body exceeds Content-Length")
                            target.write(chunk)
            except TimeoutError:
                raise HTTPException(408, "Upload timed out")
            if received != length:
                raise HTTPException(400, "Incomplete upload")
            try:
                report = await run_worker(source, output, options_path)
            except TimeoutError:
                logger.error("Clean-edit worker timed out")
                raise HTTPException(504, "Clean-edit worker timed out")
            header = {"X-Clean-Report": json.dumps(report, ensure_ascii=True)}
            if not report["muted"]:
                return Response(status_code=204, headers=header)
            with open(output, "rb") as f:
                return Response(f.read(), media_type="audio/flac", headers=header)
