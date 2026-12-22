"""Try-on service for the Mac: FLUX.2 Klein 4B through diffusers (docs/TRYON_SPIKE.md).

Runs on the Mac only, started at login by launchd (see docs/OPS.md). Nothing here goes to the
internet: weights are read from disk, and the only other address it calls is Ollama on this Mac,
to free its memory before a render.

  GET  /health   {"ok": true, "loaded": bool, "busy": bool}
  POST /tryon    multipart: person (file), garments (files, in order), kinds ("top,bottom,...")
                 -> image/jpeg. One pass per garment, each on the result of the one before.
"""

import asyncio
import io
import json
import logging
import os
import threading
import time
import urllib.request
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from PIL import Image, ImageOps

HOME = Path(os.environ.get("TRYON_HOME", Path.home() / "tryon-service"))
WEIGHTS = Path(os.environ.get("TRYON_WEIGHTS", HOME / "weights"))
IDLE_UNLOAD_S = int(os.environ.get("TRYON_IDLE_UNLOAD_S", "600"))
OLLAMA = os.environ.get("TRYON_OLLAMA_URL", "http://127.0.0.1:11434")
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_GARMENTS = 4

STEPS = 4  # distilled model: the model card uses 4 steps
GUIDANCE = 1.0
SEED = 42
TARGET_AREA = 1024 * 1024

SAME = (
    "The person from image 1, with exactly the same face, hair, skin tone, body, pose, background "
    "and lighting, "
)
END = " Photorealistic full-length photo, natural fit."
PROMPTS = {
    "top": SAME
    + "now wearing the top from image 2 instead of their current top. Copy the "
    "garment's exact colour, pattern, collar and details. Keep their trousers and shoes unchanged."
    + END,
    "bottom": SAME
    + "now wearing the trousers from image 2 instead of their current trousers. Copy "
    "the garment's exact colour, fabric and details. Keep their top and shoes unchanged."
    + END,
    "outer": SAME
    + "keeping the top they are wearing, now also wearing the jacket from image 2, "
    "open over that top. Copy the jacket's exact colour, fabric and details." + END,
    "full": SAME
    + "now wearing the outfit from image 2 instead of their current clothes. Copy its "
    "exact colour, pattern and details. Keep their shoes unchanged." + END,
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("tryon")
app = FastAPI(title="try-on", docs_url=None, redoc_url=None, openapi_url=None)

_pipe = None
_last_used = 0.0
_gpu = (
    threading.Lock()
)  # one render at a time; the model needs most of the Mac's memory
_busy = False


def _load():
    global _pipe
    if _pipe is None:
        import torch
        from diffusers import Flux2KleinPipeline

        started = time.perf_counter()
        _pipe = Flux2KleinPipeline.from_pretrained(
            str(WEIGHTS), torch_dtype=torch.bfloat16
        ).to("mps")
        log.info("model loaded in %.1f s", time.perf_counter() - started)
    return _pipe


def _unload() -> None:
    global _pipe
    if _pipe is None:
        return
    import gc

    import torch

    _pipe = None
    gc.collect()
    torch.mps.empty_cache()
    log.info("model unloaded after %d s idle", IDLE_UNLOAD_S)


def _free_ollama() -> None:
    """Ask Ollama on this Mac to unload its models. It loads them again on its next request."""
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/ps", timeout=3) as answer:
            models = [m["name"] for m in json.load(answer).get("models", [])]
        for name in models:
            body = json.dumps({"model": name, "keep_alive": 0}).encode()
            request = urllib.request.Request(
                f"{OLLAMA}/api/generate",
                data=body,
                headers={"Content-Type": "application/json"},
            )
            urllib.request.urlopen(request, timeout=30).close()
        if models:
            log.info("asked Ollama to unload %d model(s)", len(models))
    except (OSError, ValueError, KeyError) as e:  # Ollama not running: nothing to free
        log.info("Ollama not freed: %s", type(e).__name__)


def _size(image: Image.Image) -> tuple[int, int]:
    """Same aspect ratio as the photo, about 1 MP, multiples of 16."""
    w, h = image.size
    scale = (TARGET_AREA / (w * h)) ** 0.5
    return max(16, int(w * scale) // 16 * 16), max(16, int(h * scale) // 16 * 16)


def _open(data: bytes) -> Image.Image:
    try:
        return ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(400, "not an image") from None


def _render(
    person: Image.Image, garments: list[Image.Image], kinds: list[str]
) -> bytes:
    global _busy, _last_used
    import torch

    with _gpu:
        _busy = True
        try:
            _free_ollama()
            pipe = _load()
            current = person
            for number, (garment, kind) in enumerate(
                zip(garments, kinds, strict=True), 1
            ):
                started = time.perf_counter()
                width, height = _size(current)
                current = pipe(
                    image=[current, garment],
                    prompt=PROMPTS[kind],
                    width=width,
                    height=height,
                    num_inference_steps=STEPS,
                    guidance_scale=GUIDANCE,
                    generator=torch.Generator(device="cpu").manual_seed(SEED),
                ).images[0]
                torch.mps.synchronize()
                # Kinds and timings only: never anything about the photos.
                log.info(
                    "pass %d/%d (%s) in %.1f s",
                    number,
                    len(kinds),
                    kind,
                    time.perf_counter() - started,
                )
            out = io.BytesIO()
            current.save(out, format="JPEG", quality=90)
            return out.getvalue()
        finally:
            _busy = False
            _last_used = time.monotonic()


async def _idle_watch() -> None:
    while True:
        await asyncio.sleep(60)
        idle = time.monotonic() - _last_used > IDLE_UNLOAD_S
        if _pipe is not None and not _busy and idle and _gpu.acquire(blocking=False):
            try:
                _unload()
            finally:
                _gpu.release()


@app.on_event("startup")
async def _start() -> None:
    if not (WEIGHTS / "model_index.json").exists():
        log.error("no weights in %s", WEIGHTS)
    asyncio.create_task(_idle_watch())


@app.get("/health")
async def health() -> dict:
    return {
        "ok": (WEIGHTS / "model_index.json").exists(),
        "loaded": _pipe is not None,
        "busy": _busy,
    }


async def _read(upload: UploadFile) -> bytes:
    data = await upload.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "image too large")
    return data


@app.post("/tryon")
async def tryon(
    person: Annotated[UploadFile, File()],
    garments: Annotated[list[UploadFile], File()],
    kinds: Annotated[str, Form()],
) -> Response:
    kind_list = [k.strip() for k in kinds.split(",") if k.strip()]
    if not garments or len(garments) > MAX_GARMENTS or len(kind_list) != len(garments):
        raise HTTPException(400, f"one kind per garment, at most {MAX_GARMENTS}")
    if any(k not in PROMPTS for k in kind_list):
        raise HTTPException(400, "kinds are top, bottom, outer or full")
    if not (WEIGHTS / "model_index.json").exists():
        raise HTTPException(503, "weights missing")
    person_image = _open(await _read(person))
    garment_images = [_open(await _read(g)) for g in garments]
    jpeg = await asyncio.to_thread(_render, person_image, garment_images, kind_list)
    return Response(
        content=jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"}
    )
