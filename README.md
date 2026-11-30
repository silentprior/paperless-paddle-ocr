# paperless-paddle-ocr

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> Fork of [silentprior/paperless-paddle-ocr](https://github.com/silentprior/paperless-paddle-ocr)
> with a hashed dependency lockfile, Python 3.13, HTTP timeouts, OCR progress
> logging and a liveness-aware health check. Images are published to
> `ghcr.io/upmcplanetracker/paperless-paddle-ocr` (linux/amd64). See [CHANGELOG.md](CHANGELOG.md).

A small, CPU-friendly sidecar worker that OCRs [paperless-ngx](https://github.com/paperless-ngx/paperless-ngx)
documents using **[PaddleOCR PP-OCRv6](https://github.com/PaddlePaddle/PaddleOCR)** and writes the extracted
text back to paperless via its REST API.

It's useful when paperless-ngx's built-in OCR (Tesseract) struggles with a
document, or when you specifically want PaddleOCR's accuracy on scans,
handwriting-adjacent text, or non-Latin scripts.

## Features

- **PP-OCRv6** — the current PaddleOCR model generation, CPU-friendly, with
  optional OpenVINO acceleration on Intel hardware
- **No poppler / system OCR binaries** — PDF pages are rendered with
  [PyMuPDF](https://pymupdf.readthedocs.io/), a pure-Python wheel
- **Tag-driven workflow** — pick up documents by an input tag, mark them
  done/failed with output/error tags, skip anything already processed
- **Fully configurable via environment variables** — no code changes needed
  for day-to-day tuning (language, model tier, DPI, engine, thread count...)
- **Daemon or one-shot** run modes, dry-run mode for safe testing
- **Progress logging** for long PDFs: pages done, elapsed and ETA at
  configurable percentage milestones
- **Runs as non-root**, ships a `HEALTHCHECK` that fails if a run stops
  making progress, `linux/amd64` image on GHCR
- **Reproducible builds**: the image installs a hashed lockfile

## Quickstart

### 1. Docker Compose (recommended)

```bash
git clone https://github.com/upmcplanetracker/paperless-paddle-ocr.git
cd paperless-paddle-ocr
cp .env.example .env
# edit .env and set PAPERLESS_API_TOKEN
# edit docker-compose.yml and set PAPERLESS_BASE_URL to your paperless instance

docker compose up -d
docker compose logs -f
```

### 2. Plain `docker run`

```bash
docker run -d \
  --name paperless-paddle-ocr \
  -e PAPERLESS_BASE_URL="http://paperless-ngx:8000" \
  -e PAPERLESS_API_TOKEN="your_token_here" \
  -e PAPERLESS_INPUT_TAG="to_ocr" \
  -e PAPERLESS_OUTPUT_TAG="ocr_done" \
  -v paddle-ocr-cache:/app/.paddle_cache \
  -p 8081:8080 \
  ghcr.io/upmcplanetracker/paperless-paddle-ocr:latest
```

Then in paperless-ngx, tag any document you want OCR'd with your
`PAPERLESS_INPUT_TAG` (default: `to_ocr`). The worker polls on the interval
you configure and writes extracted text back into the document's content.

### 3. Optional: start OCR instantly with a paperless webhook

By default the worker polls every `PAPERLESS_INTERVAL_SECONDS` (1 hour), so
a newly tagged document can wait up to an hour. If you'd rather it start
right away, switch on the webhook trigger and have a paperless-ngx Workflow
call it whenever a document gets your input tag. Polling stays on as a
fallback, so nothing is missed if the worker was down when the webhook
fired.

**Worker side.** Add to the worker's environment:

```bash
PAPERLESS_TRIGGER_MODE=webhook
PAPERLESS_WEBHOOK_TOKEN=<long random string>   # optional, recommended; e.g. openssl rand -hex 32
# PAPERLESS_INTERVAL_SECONDS=3600              # fallback poll; 0 = webhook only
# PAPERLESS_WEBHOOK_COOLDOWN_SECONDS=60        # min gap after a run before a webhook-triggered run
```

The worker then accepts `POST /trigger` on `PAPERLESS_HEALTH_PORT` (8080
inside the container). paperless-ngx must be able to reach that port. The
simplest way is to put both containers on the same Docker/Podman network
and use the worker's container name as the hostname. No host port mapping
is needed for this.

**Paperless side.** In paperless-ngx go to *Workflows → Create*:

1. **Triggers**: add a **Document Updated** trigger with *Has these tag(s)*
   set to your `PAPERLESS_INPUT_TAG` (e.g. `to_ocr`). This fires when you
   tag an existing document. If documents can get the tag during
   consumption (a mail rule or another workflow), add a second **Document
   Added** trigger with the same tag filter. Model tags from
   `OCR_TAG_MODELS` don't need their own trigger: they ride along with the
   input tag.
2. **Actions**: add a **Webhook** action and fill it in like this:

   | Field | Value |
   |---|---|
   | Webhook url | `http://<worker-container-name>:8080/trigger` (e.g. `http://paperless-paddle-ocr:8080/trigger`) |
   | Use parameters for webhook body | Off |
   | Send webhook payload as JSON | Off (either works; the body is ignored) |
   | Webhook body | Leave empty |
   | Webhook params | Leave empty |
   | Webhook headers | `Authorization` = `Bearer <your PAPERLESS_WEBHOOK_TOKEN>` (only if you set a token; `X-Webhook-Token` = `<token>` also works) |
   | Include document | **Off**. The worker downloads the file itself, and bodies over 1 MiB are rejected with 413 |

That's all the webhook needs. The worker doesn't read anything from the
payload: a webhook only means "poll now", and the worker then finds the
work using the same tag query as a timed poll. This makes it safe for the
webhook to fire more often than necessary. For example, the worker adding
its own processing tag counts as an update and fires the workflow again.
That extra poll just finds the document already claimed and skips it.
Webhooks that arrive while a run is in progress are merged into one
re-poll after that run finishes.

A webhook-triggered run starts no sooner than
`PAPERLESS_WEBHOOK_COOLDOWN_SECONDS` (default 60) after the previous run
ended. This matters because the worker's own tag edits also fire the
workflow. Without the cooldown, a document whose final update keeps
failing (for example the paperless upload-size limit in
[Troubleshooting](docs/CONFIGURATION.md#troubleshooting)) would have its
processing tag removed, which re-triggers the workflow and starts the
next retry immediately, in an endless loop. Stale-claim recovery is
unaffected: it still runs at the start of every run, timed or webhook,
because runs never overlap.

To test it from the paperless container (or any host on the same network):

```bash
curl -i -X POST -H "Authorization: Bearer <token>" http://<worker-container-name>:8080/trigger
# HTTP/1.0 202 Accepted ... queued
```

The worker logs `Run requested via webhook from <ip>` and starts a run.
Responses:

- `202`: queued.
- `401`: token missing or wrong.
- `404`: `PAPERLESS_TRIGGER_MODE` is not `webhook`.
- `413`: body too large; turn off *Include document*.

If paperless logs that it refused to send the webhook to an internal
address or port, check the webhook URL restrictions in the paperless-ngx
configuration docs.

## How it works

1. Release stale claims: any document still carrying both
   `PAPERLESS_INPUT_TAG` and `PAPERLESS_PROCESSING_TAG` was left behind by an
   interrupted worker (restart, OOM kill, image update), so the processing
   tag is removed and the document re-queued. After
   `PAPERLESS_MAX_RECOVERIES` interruptions it gets the error tag instead
   (see [Stale claims](docs/CONFIGURATION.md#documents-stuck-with-the-processing-tag))
2. Poll paperless-ngx for documents matching `PAPERLESS_INPUT_TAG` that
  don't have `PAPERLESS_PROCESSING_TAG` and, unless `PAPERLESS_REPROCESS=true`,
  don't have `PAPERLESS_PROCESSED_TAG`
3. Apply `PAPERLESS_PROCESSING_TAG` to claim the document before OCR
4. Download each matching document
5. If it's a PDF, render each page to an image with PyMuPDF; otherwise use
   the image directly
6. Run PaddleOCR over each page/image with the default model, or with the
   model picked by the document's `OCR_TAG_MODELS` tag if it has one
7. `PATCH` the document's `content` field in paperless-ngx with the
  extracted text, remove the processing tag and the input tag, and apply the
  processed/output tag. On OCR failure, remove the processing tag and apply the error tag; on
  final-update failure, make a best-effort attempt to remove the processing tag.
8. Sleep for `PAPERLESS_INTERVAL_SECONDS` and repeat (daemon mode), or exit
   (oneshot mode). With `PAPERLESS_TRIGGER_MODE=webhook`, a `POST /trigger`
   ends the sleep early (see [webhook trigger](#3-optional-start-ocr-instantly-with-a-paperless-webhook))

## Configuration

All configuration is via environment variables. See
[`docs/CONFIGURATION.md`](docs/CONFIGURATION.md) for the full reference
table, or the docstring at the top of [`ocr_worker.py`](ocr_worker.py).

Having trouble with a large document failing to update after OCR? See
[Troubleshooting](docs/CONFIGURATION.md#troubleshooting).

Most commonly changed:

| Variable | Default | Description |
|---|---|---|
| `PAPERLESS_BASE_URL` | *(required)* | URL of your paperless-ngx instance |
| `PAPERLESS_API_TOKEN` | *(required)* | Paperless API token |
| `PAPERLESS_INPUT_TAG` | *(none, all docs)* | Only process documents with this tag |
| `PAPERLESS_REPROCESS` | `false` | Reprocess completed documents; documents being processed remain excluded |
| `OCR_LANG` | `en` | PaddleOCR language code; non-Latin scripts (e.g. `ar`, `ru`, `hi`) use PaddleOCR's PP-OCRv5 script models, see [docs](docs/CONFIGURATION.md#languages-and-models) |
| `OCR_TIER` | `small` | PP-OCRv6 model tier: `tiny` \| `small` \| `medium` |
| `OCR_REC_MODEL` | *(unset)* | Explicit recognition model, e.g. `arabic_PP-OCRv5_mobile_rec` (optional `OCR_DET_MODEL`) |
| `OCR_TAG_MODELS` | *(unset)* | Per-document model by tag, e.g. `ppocr_ar=ar, ppocr_ru=ru`: a document tagged `to_ocr` + `ppocr_ar` uses the Arabic model. See [docs](docs/CONFIGURATION.md#choosing-a-model-per-document) |
| `OCR_ENGINE` | `paddle` | Backend: `paddle` \| `onnxruntime` \| `openvino` |
| `PAPERLESS_DRY_RUN` | `false` | Log intended changes without writing them |
| `PAPERLESS_RECOVER_STALE_CLAIMS` | `true` | Re-queue documents left with the processing tag by an interrupted worker (single worker only) |
| `PAPERLESS_MAX_RECOVERIES` | `3` | Interruptions per document before giving up with the error tag |
| `OCR_DOC_ORIENTATION` | `true` | Fix whole-page rotation before OCR; `false` if pages are always upright |
| `OCR_DOC_UNWARPING` | `true` | Straighten warped pages (UVDoc); `false` is faster for flat scans |
| `OCR_PROGRESS_PERCENT` | `25` | Log progress every N% of a multi-page PDF; `0` disables |
| `PAPERLESS_HEALTH_STALE_SECONDS` | `1800` | `/health` returns 503 if a run makes no progress this long; `0` disables |
| `PAPERLESS_INTERVAL_SECONDS` | `3600` | Seconds between polls; in webhook mode the fallback poll (`0` = webhook only) |
| `PAPERLESS_TRIGGER_MODE` | `poll` | `poll` (timer only) or `webhook` (`POST /trigger` starts a run immediately) |
| `PAPERLESS_WEBHOOK_TOKEN` | *(none)* | Shared secret required on `POST /trigger` (`Authorization: Bearer …` or `X-Webhook-Token`) |
| `PAPERLESS_WEBHOOK_COOLDOWN_SECONDS` | `60` | Minimum gap between a run ending and a webhook-triggered run; `0` disables |

## Building the image locally

```bash
docker build -t paperless-paddle-ocr:dev .
```

Published images are built by the manually triggered **Build image**
workflow (Actions tab → *Build image* → *Run workflow*). It pushes
`ghcr.io/upmcplanetracker/paperless-paddle-ocr` tagged `latest`, `sha-<short>`, and an optional version you enter.

## Dependencies

`requirements.in` lists the direct runtime dependencies with loose ranges.
`requirements.txt` is a hashed lockfile generated from it, and is what the
image installs (`pip install --require-hashes`). To change or upgrade
dependencies, edit `requirements.in` and regenerate the lock under Python
3.13 on linux x86_64:

```bash
make lock
```

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

ruff check .          # lint
ruff format --check . # formatting
mypy ocr_worker.py    # type check
pytest                # unit tests (heavy OCR deps are stubbed, see tests/conftest.py)
```

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the full workflow, and
[`docs/`](docs) for architecture notes.

## Status / limitations

- CPU-only by design; no GPU support is wired up
- Run **one worker per paperless instance**: stale-claim recovery assumes
  any processing tag it finds at the start of a poll is orphaned. Set
  `PAPERLESS_RECOVER_STALE_CLAIMS=false` if you run more than one
- `linux/amd64` only: paddlepaddle stopped publishing Linux aarch64 wheels
  on PyPI after 3.2.2
- Tested against paperless-ngx's documents/tags API; large paperless
  instances with thousands of matching documents per run haven't been
  load-tested
- OCR quality depends heavily on scan quality and the chosen `OCR_TIER`/`OCR_DPI`


## License

[MIT](LICENSE). This project talks to paperless-ngx over its HTTP API only —
it does not bundle or link against paperless-ngx or PaddleOCR source code, so
their own licenses (GPL-3.0 and Apache-2.0, respectively) are unaffected by
and don't apply to this repository.
