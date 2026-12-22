# Virtual try-on spike (Phase 6a)

A throwaway test, run December 2026 on the dev Mac (MacBook Pro M4 Pro, 32 GB) only.
Nothing was deployed and the app was not changed. All photos, inputs and outputs stayed
in `~/tryon-spike/` on the Mac, outside this repo. No cloud APIs were used: model weights were
downloaded once, then every run was offline.

Try-on shows colour and style, not real size or fit.

## Inputs

- My full-length photo (front-facing).
- A top and a bottom, each photographed on its own against a plain background.
- No jacket was available, so the "jacket over the top" test was **not run**. Layering is unproven.

## Tests

1. Top only.
2. Bottom only.
3. Full outfit, as two passes: the top result, then the bottom on top of it.
4. (Jacket over the top: skipped, see above.)

## Models

| | FASHN VTON v1.5 | FLUX.2 Klein 4B |
|---|---|---|
| Source | github.com/fashn-AI/fashn-vton-1.5 | `black-forest-labs/FLUX.2-klein-4B` on Hugging Face |
| Licence | Apache-2.0 | Apache-2.0 |
| Kind | Dedicated try-on model (972M MMDiT, pixel space, no masks) | General image model, multi-reference edit with a text prompt |
| Runtime | Own venv: PyTorch 2.16, onnxruntime (CPU) | Own venv: PyTorch 2.16, diffusers 0.43.0 (`Flux2KleinPipeline`) |
| Settings | MPS, fp32, 30 steps, `garment_photo_type="flat-lay"`, categories `tops` / `bottoms` | MPS, bf16, 4 steps, guidance 1.0, seed 42, output about 1 MP keeping the photo's aspect ratio |
| Download | about 2 GB | about 16 GB (skipped the duplicate single-file checkpoint) |

CatVTON (the planned fallback) was not tried: FLUX.2 Klein already gave good results.

## Timing and memory (my photos)

| Test | FASHN time | FLUX time |
|---|---|---|
| Top | 393.5 s | 168.3 s |
| Bottom | 407.9 s | 185.2 s |
| Outfit (two passes, time of the second) | 395.1 s | 189.1 s |
| Model load | 5 s | 21 s |
| Output size | 486 × 864 | 768 × 1360 |
| Peak GPU memory (`torch.mps.driver_allocated_memory`) | 7.6 GB | 25.8–26.8 GB |
| Peak process RAM (`ru_maxrss`) | 8.2 GB | 0.6 GB (weights live in GPU-mapped memory, so this undercounts) |

A full two-pass outfit is about 6 minutes with FLUX and about 13 minutes with FASHN.

FASHN settings check on the stock example image:

| Device, dtype, steps | Time | Note |
|---|---|---|
| CPU, fp32, 30 | 724 s | |
| MPS, fp32, 30 | 414 s | used for the photo tests |
| MPS, bf16, 30 | 309 s | ran while another job used the GPU, so a rough figure |
| MPS, bf16, 20 | 205 s | |

## Quality

Verdict (mine, from viewing the results side by side on the Mac):

| Test | FASHN VTON v1.5 | FLUX.2 Klein 4B |
|---|---|---|
| Top | no separate verdict | correct |
| Bottom | no separate verdict | correct |
| Outfit | no separate verdict | correct |

With FLUX, everything came out correctly: the same person, and the garments' colour and details
carried over. FASHN was not rated on its own. By design it keeps the person more strictly (it only
redraws the clothing area), but its output is smaller (486 × 864) and it is about twice as slow.

## What broke, and the fixes

- **Claude Code sandbox:** `import torch` aborts inside the sandbox (no writable and executable
  memory for the JIT), so every model run had to be started by hand in the terminal. pip and
  Hugging Face downloads failed the macOS certificate check inside the sandbox; pip worked with
  `--use-deprecated=legacy-certs`, and the weight downloads ran outside it.
- **FASHN on MPS:** MPS has no float64. The only float64 use is the RoPE table in
  `fashn_vton/tryon_mmdit.py` (`rope`). A runtime patch (not a change to the vendor code)
  computes it on the CPU in float64, then moves it to MPS as float32. It must move the tensor
  to the CPU *before* casting: `.to("cpu", torch.float64)` still fails with "Undefined type Double".
  No other op fell back to the CPU.
- **FASHN install:** `onnxruntime-gpu` has no macOS build; plain `onnxruntime` works (pose
  detection and the human parser run on the CPU anyway when the device is not CUDA). FASHN's
  pipeline auto-detects only CUDA or CPU, so `device="mps"` has to be passed in.
- **FLUX.2 Klein through Ollama:** a dead end. The model pulls (`x/flux2-klein`), but Ollama
  0.40.24 and 0.40.25 answer image requests with "image generation models are not currently
  supported", and the OpenAI-style image endpoints return 404. Ollama dropped image
  generation in 0.32.6. Running it through diffusers works with no patches; diffusers already
  avoids float64 on MPS.

## Recommendation for 6b

Go ahead with 6b, using **FLUX.2 Klein 4B through diffusers** as the try-on model.

- Run it as a small local FastAPI service on the Mac (launchd), as planned. Load the pipeline
  once and keep it loaded; the 21 s load should not repeat per request.
- **Memory is the main cost:** about 26 GB of the Mac's 32 GB while it runs. Run one job at a
  time (an arq job with a concurrency of 1) and expect the Mac to be busy for 3 to 6 minutes per
  try-on. Unload the model after a period with no requests so the Mac is usable again, and
  don't run it alongside the Ollama vision model.
- Cache every result, keyed by the person photo and the garment(s), so a repeat view is instant.
- The job is `privacy_class personal`: the body photo goes only to this local service, never
  to a cloud client, with a test proving it.
- It is a general image model, so it can change the face or background. Keep the "same person,
  same face, pose and background" prompt and a fixed seed, and show the note "Shows colour and
  style, not real size or fit."
- Keep FASHN as the fallback: it needs only 7.6 GB and only redraws the clothes.
- Still open: layering (jacket over a top) was not tested; try it before offering it.
  The 4-step setting was not compared with more steps.
