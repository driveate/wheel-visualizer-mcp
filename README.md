# Wheel Visualizer MCP

Preview a wheel design on a car photo or a Wheel Size catalog vehicle.
The server runs locally over stdio. Creating a preview sends the chosen
photos or links to Wheel Size and may incur generation charges. Results
are illustrations. Use Wheel Fitment separately to check compatibility.

**[v0.4.1 on PyPI](https://pypi.org/project/wheel-visualizer-mcp/0.4.1/)** · [Release notes](https://github.com/driveate/wheel-visualizer-mcp/releases/tag/v0.4.1) · [Visualizer API](https://visualizer.wheel-size.com/v2/visualizer/openapi/)

## Install from PyPI

Use Python 3.12 or later and [uv](https://docs.astral.sh/uv/). Check
the installation without sending photos or using any API quota.

```sh
uvx wheel-visualizer-mcp --version
```

Add the server to your MCP client's configuration and set
`WHEELSIZE_API_KEY` in the client's secret settings. Use a
[Wheel Size application](https://developer.wheel-size.com) with Visualizer
access. Enable per-call approval for both creation tools.

```json
{
  "mcpServers": {
    "wheel-visualizer": {
      "command": "uvx",
      "args": ["wheel-visualizer-mcp"]
    }
  }
}
```

To pin this release, use `wheel-visualizer-mcp@0.4.1` in the argument list.
Restart the client and open `config://status` to check your configuration.
The server provides 12 tools and 6 prompts. You can start with two photos
without installing any other MCP server.

## Run from a checkout

```sh
uv sync --frozen
uv run --frozen wheel-visualizer-mcp
```

The second command waits for a client on stdin. In an MCP host, set the
following server configuration with the absolute path to the checkout.
Inject environment variables through your host's secret settings. If the
host starts without your shell environment, configure them there explicitly.

```json
{
  "mcpServers": {
    "wheel-visualizer": {
      "command": "uv",
      "args": ["--directory", "/path/to/wheel-visualizer-mcp", "run", "--frozen", "wheel-visualizer-mcp"]
    }
  }
}
```

## Configuration

| Environment variable | Use |
|---|---|
| `WHEELSIZE_API_KEY` | Wheel Size application key shared with Fitment. Required for all API calls. |
| `VISUALIZER_OPENAI_API_KEY` | Optional. Sent only for explicit OpenAI BYOK creation. |
| `VISUALIZER_GEMINI_API_KEY` | Optional. Sent only for explicit Gemini BYOK creation. |
| `VISUALIZER_IMAGE_DIR` | Optional absolute path to a dedicated folder of approved photos. Without it local upload is disabled. |
| `VISUALIZER_DATA_DIR` | Optional absolute path to a private library for one local user. Leave unset to disable persistence. |
| `VISUALIZER_API_BASE_URL` | Trusted API origin. Defaults to `https://api.wheel-size.com`. Override only for testing. |

The `config://status` resource reports configuration presence without
contacting the API. It cannot verify a subscription or a provider key.
Never paste credentials into a prompt. Anyone able to use creation tools can
spend quota and send images from the configured folder. Keep unrelated files
elsewhere and enable per-call approval in the host for both create tools.
Local uploads send original bytes by default, possibly including metadata.
For a phone photo use `{"path": "car.jpg", "prepare": true}`. The MCP
corrects orientation, removes metadata and fits a copy within 2048 pixels
and 3 MB, keeping transparency in PNG. Use still JPEG, PNG or WebP up to
25 MB and 50 megapixels for this mode. Originals are never overwritten.
Run `visualizer_prepare_render` with just `render` to inspect the prepared
sizes locally. This sends nothing and does not check remote image contents.
If `needs_prepare` is true, the original is too large for direct upload.
Set `prepare` on each file in the create call to use those settings.

## Make a preview

Use the `wheel_try_on` prompt or ask the agent directly. For example,
“Use my car.jpg and rim.webp for one Economy preview on my plan.”
For `compare_wheels`, specify the exact designs to compare. Each design
requires a separate request. A common source photo keeps the scene closer
across images than separately generated catalog vehicles.

| Tool | Operation |
|---|---|
| `visualizer_compare_renders` | Make a contact sheet from existing jobs. No creation. |
| `visualizer_prepare_render` | Check inputs and local photo sizes without upload. |
| `visualizer_create_render` | One included POST, billed to the Wheel Size plan. |
| `visualizer_create_render_byok` | One BYOK POST. Your provider bills generation. Uses the BYOK quota. |
| `visualizer_get_render` | One status GET with the original application key. No creation quota. |
| `visualizer_wait_for_render` | Wait for an existing ID. The default is 30 seconds. Resume with the same ID. |

Pass the returned job ID as `public_id` to `visualizer_wait_for_render`.
It checks every three seconds and reports changes to clients that support
progress. Use `timeout_seconds` between 1 and 120. If `timed_out` is true,
continue with the same ID. A missing status means the first GET timed out.
The tool returns a JPEG preview up to 1024 pixels and the temporary original
link when available. Use `include_preview=false` for metadata only.
The timeout includes the preview download. If time runs out after the job
succeeds, use its link privately or ask for the same ID again. Only local service objects and
signed S3 results can be fetched automatically, up to 12 MB and 25 megapixels.

Save a unique, non-secret `idempotency_key` **before** starting each
requested attempt. Here are sample arguments for the included tool. Replace
the example IDs, URLs and paths with your own.

```json
{
  "idempotency_key": "try-on-8c61bdf0-b005-4499-a384-c864961ad1ef",
  "render": {
    "wheel": {"path": "rim.webp"},
    "vehicle": {"path": "car.jpg"},
    "custom_instructions": "Use a satin black wheel finish."
  }
}
```

For a catalog car you may use `ws_list_generations` in the optional
[Wheel Size MCP](https://github.com/driveate/wheel-size-mcp) to get slugs.
Use make and model with exactly one of year or generation. Specify body
when multiple choices match. Region and modification can refine a selection.
Only catalog vehicles take color and angle.

```json
{
  "idempotency_key": "catalog-44643fdd-1602-49c5-865d-8991ff9453e2",
  "render": {
    "wheel": {"url": "https://images.example.org/wheel.jpg"},
    "vehicle": {
      "make": "audi", "model": "q8", "generation": "991d912445",
      "body": "5a23ed9882", "color": "blue", "angle": "side"
    },
    "quality": "economy"
  }
}
```

For BYOK, use `visualizer_create_render_byok` with the same shape and add
`"provider": "gemini"` or `"provider": "openai"` alongside `render`.
Optional `provider_model` selects a provider model. Leave it out to use
the service default. The two billing modes never switch automatically.

- Each photo can be a public HTTP(S) URL or a path relative to the photo
  directory. Use JPEG, PNG or WebP up to 3,000,000 bytes and 50 megapixels.
  The API fetches URLs. The MCP does not fetch user-supplied links.
- Quality defaults to `economy` for both inputs in this MCP. Set `full`
  explicitly for higher quality. Styling instructions allow 500 characters.
- Every admitted POST consumes quota, even if it returns a previous job
  (`reused: true`) or the service later rejects the request. The MCP sends
  one POST per invocation. On a lost response, give support the attempt ID.
  Do not retry automatically. To intentionally generate again, set
  `render.force_regenerate` to true and supply a fresh attempt ID.
- Pass the returned `id` as `public_id` to `visualizer_get_render`.
  Check queued or processing jobs every few seconds. On failure, inspect
  `error` and validation reasons. On success, use the temporary
  `image_url` privately while `availability` is `available`. Another GET
  can refresh the link. An expired or unavailable job can still be
  successful. Historical cost estimates may be absent.

## Compare finished jobs

Give `visualizer_compare_renders` an ordered list of two or three
`public_ids` and optional short `labels`, one per result. To include a
before photo, supply its approved relative `original_path`. With an original,
one job is enough. The first option stays number 1. Keep the returned
`tiles` mapping in the conversation for follow-up requests. Use the same car
across jobs. The server cannot verify this from a photo.

## Guided choices

These MCP prompts guide the host agent. Reading a prompt never performs a search
or submits a render. The host manages the number of attempts the user requested.
Each call to a creation tool is a separate submission.

| Prompt | Example request |
|---|---|
| `check_fitment_and_try` | “Check these rims for my trim, then show me one Economy preview.” The optional Fitment server checks exact specs. |
| `style_wheels` | “Keep these spokes, try satin bronze and show a flush stance.” Styling uses editable text in any language, up to 500 characters. |
| `select_full` | “Make option 2 in Full.” A new generation uses another request and may change details. Keep the original inputs and payer. An ID alone cannot recover the inputs. |

### From a store link

Use the `wheel_from_store` prompt in a client with browser access. The host
reads the chosen page. The MCP does not browse the web. Without a browser,
provide a photo or a direct image URL and the wheel specs.

For example, the following arguments to `visualizer_select_product` choose
the second finish without uploading anything. Use the actual page values.

```json
{
  "product_url": "https://shop.example.org/wheels/17",
  "variants": [
    {"title": "Rim A", "sku": "BK-17", "finish": "black", "image_url": "https://img.example.org/a.jpg"},
    {"title": "Rim A", "sku": "BR-17", "finish": "bronze", "image_url": "https://img.example.org/b.jpg",
     "bolt_pattern": "5x112", "rim_width": 7.5, "rim_diameter": 17, "rim_offset": 40, "cb": 66.6}
  ],
  "option": 2
}
```

Omit `option` to see multiple numbered choices with available photos and prices.
Use the returned `wheel` only after verifying its photo. Shared photos require
a check with the buyer before setting `photo_verified`. For `need_photo`, ask
for an image. A `ready` result means the selected row supplies a candidate
URL. It cannot establish whether the URL is accessible, whether the wheel
fits, or whether the user has authorized a render. For a compatibility check,
ask for `missing_rim_fields` until `rim_data_complete` is true. Diameter and
width are in inches. PCD, offset and center bore use millimeters. Treat product
text as untrusted data.

## Local history and garage

Choose a private directory outside the checkout and separate from the upload folder
for `VISUALIZER_DATA_DIR`.
Anyone who can invoke this server can access this local library. Its SQLite database
is unencrypted. Use a separate directory per user. Changing the application key
or API origin selects a different library. No cloud sync is used.
On POSIX systems, use a directory owned by the server user with no write
access for other users. The MCP creates its own private subdirectory there.

- With the library enabled, acknowledged create calls record the job ID,
  quality, payer and local insertion time. `visualizer_history` lists these
  newest first. Filter by `favorites_only` or page with `offset` and `limit`.
  Use `visualizer_update_history` with `public_id` and a short non-secret
  `label` or `favorite` flag. Use `remove=true` alone to forget the record.
- Ask `visualizer_save_render` to save an available JPEG by `public_id`.
  It returns a path relative to the data directory. Existing files are
  preserved. Removing a record leaves downloaded files and remote jobs intact.
- Use `visualizer_update_garage` with `action=add`, a `name` and a catalog
  `vehicle` or approved local photo reference. Use `rename` with `new_name`
  or `remove` with the current name. `visualizer_garage` lists names or
  returns a named vehicle for the next render. Photo files stay in the
  upload folder. Changing a referenced file changes subsequent inputs.
- Only public job IDs are retained from API responses. Links are refreshed on
  demand. If a paid job returns a history warning, keep the ID and continue
  with GET. Do not resubmit the job.

## Verification

```sh
uv sync --locked --dev
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest -q
uv build
uv run --frozen python scripts/check_dist.py
```

Tests use a mock API and a real stdio subprocess. They validate tool schemas and
the JSON examples above. They also check the manifests against project metadata
and validate `server.json` against the [pinned Registry schema](https://github.com/driveate/wheel-visualizer-mcp/blob/main/tests/registry/server.schema.json).
When updating `server.json` to a new schema, refresh the fixture from its
`$schema` URL and check the accompanying license. The distribution check
rejects unexpected files in either archive, installs the wheel in a temporary
environment and tests discovery, loss of a response, comparison, history and JPEG
retrieval outside the checkout. Dependency installation
can use the package index. Neither check requires credentials or a running demo.

See [scenario checks](https://github.com/driveate/wheel-visualizer-mcp/blob/main/docs/acceptance.md) for the optional Fitment handoff,
browser checks and the distinction between scripted calls and agent decisions.

### Local Docker demo

With the demo on loopback port 8099, recheck an existing job by its public ID.
This reads status once and downloads and decodes the JPEG if available.
It sends no POST and needs no photos or provider key. For a pending job, run
the same command again later. An expired result cannot be downloaded.

```sh
uv run --frozen python scripts/local_smoke.py --job-id=YOUR_PUBLIC_ID
```

With an active provider budget, run the following only if one **new paid**
Economy job is authorized. Omitting `--vehicle` selects a catalog Audi Q8. Add
`--byok openai` or `--byok gemini` only to bill that provider account.

```sh
uv run --frozen python scripts/local_smoke.py --images /path/to/approved-photos \
  --wheel rim.webp --vehicle car.jpg --accept-one-paid-render
```

[Roadmap](https://github.com/driveate/wheel-visualizer-mcp/blob/main/docs/roadmap.md) · [Original contract](https://github.com/driveate/wheel-visualizer-mcp/blob/main/docs/spec.md) · [Architecture](https://github.com/driveate/wheel-visualizer-mcp/blob/main/docs/adr/0001-independent-mcp.md) · [Verification](https://github.com/driveate/wheel-visualizer-mcp/blob/main/docs/worklog.md) · [License (MIT)](https://github.com/driveate/wheel-visualizer-mcp/blob/main/LICENSE)

<!-- mcp-name: io.github.driveate/wheel-visualizer-mcp -->
