# CLI / API parameter reference

Reference for the bundled CLI `scripts/gpt_image_2.py`. This skill is CLI-only —
there is no built-in tool, so all execution controls listed here are the normal
way to drive the script.

## Configuration

`.env` in the skill directory is optional. When not set, the script reuses the
Codex CLI config on this machine (see resolution order below).

| Variable | Default | Meaning |
| --- | --- | --- |
| `IMAGE_API_BASE_URL` | auto | Relay station (中转站) endpoint, e.g. `https://your-relay.example.com/v1`. Defaults to the current provider's `base_url` in `~/.codex/config.toml`; last resort `https://api.openai.com/v1`. |
| `IMAGE_API_KEY` | auto | API key. Defaults to `~/.codex/auth.json` (keyed by the provider's `env_key`, falling back to `OPENAI_API_KEY`) or the process environment. |
| `IMAGE_MODEL` | `gpt-image-2` | Model name. Relay stations may expose it under different names (`gpt-image-2` / `gpt-image-1` / `gpt-image` / `dalle-3`); check your station's docs. |
| `IMAGE_API_TIMEOUT` | `420` | Request timeout in seconds |

Resolution order for base URL / key: `.env` file → process environment → Codex
config (`~/.codex/config.toml` provider `base_url` + `~/.codex/auth.json`
key, honoring `CODEX_HOME` and `CODEX_PROFILE`) → OpenAI default endpoint.

Every config value can be overridden per-run with `--base-url`, `--api-key`,
`--model`, `--timeout`.

## Endpoints

- Generate: `POST /v1/images/generations` (`client.images.generate(...)`)
- Edit: `POST /v1/images/edits` (`client.images.edit(...)`)

## Generate options

| Flag | Default | Meaning |
| --- | --- | --- |
| `--prompt` | *(required)* | Text prompt |
| `--size` | `auto` | `auto` or explicit dimensions such as `1024x1024` |
| `--quality` | `medium` | `low`, `medium`, `high`, or `auto` |
| `--output-format` | `png` | `png`, `jpeg`, `webp` |
| `--background` | `auto` | `auto`, `opaque`, `transparent` — output transparency behavior, not the visual scene backdrop |
| `--n` | `1` | Number of images to generate (multi-image runs get numbered filenames) |

## Batch generation options

`generate-batch` runs distinct prompts concurrently and saves each result under `--output-dir`.

| Flag | Default | Meaning |
| --- | --- | --- |
| `--prompt` | — | Repeatable prompt; at least one is required unless `--prompts-file` is used |
| `--prompts-file` | — | UTF-8 text file with one prompt per non-empty line |
| `--workers` | `4` | Maximum concurrent API requests |
| `--n` | `1` | Number of variants per prompt |
| `--output-dir` | current directory | Destination directory; each prompt gets its own filename |
| `--output` | unsupported | Omitted intentionally to prevent collisions |

Batch requests preserve prompt order in the printed output paths. A failed worker
returns a normal API error and aborts the batch; retry the incomplete batch after
checking the relay station's rate limit.

## Edit options

| Flag | Default | Meaning |
| --- | --- | --- |
| `--image` | *(required, repeatable)* | Input image path(s); repeat for multi-image edits |
| `--prompt` | *(required)* | Editing instructions |
| `--mask` | — | Optional mask image path |
| `--input-fidelity` | — | `low` (default behavior) or `high`; high can materially increase input token usage |
| `--size` | `auto` | Same as generate |
| `--quality` | `medium` | Same as generate |
| `--output-format` | `png` | Same as generate |
| `--background` | `auto` | Same as generate |
| `--n` | `1` | Same as generate |

## Shared options

| Flag | Meaning |
| --- | --- |
| `--output` | Explicit output path; for multi-image runs numbered suffixes are added (`name-2.png`) |
| `--output-dir` | Directory for default output paths (default: current working directory) |
| `--paths-only` | Print only saved file paths, one per line (machine-friendly for Codex) |

## Output behavior

- Response items are written from `b64_json` when present, otherwise downloaded from `url`.
- Default filename: `<slugified-prompt>_<timestamp>.<format>` (slug is a readable prompt-derived name; timestamp includes microseconds).
- `generate --n N` appends `_<index>` to filenames.
- `generate-batch` prefixes each distinct prompt with its batch index and writes into `--output-dir`.
- Existing files are never overwritten by default (timestamps keep names unique).

## Limits and notes

- Input images and masks must be under the provider's size limit (typically 50MB).
- Use the `edit` subcommand when the user requests changes to an existing image; `generate` is for new images.
- Masking is prompt-guided; exact shapes are not guaranteed.
- Large sizes and high quality increase latency and cost.
- If a request fails because a specific option is unsupported by the provider/model, retry without that option instead of assuming the model failed.
- If the response looks like a Cloudflare/block page (server header `cloudflare` or `cf-ray` present), report the headers and body summary — the endpoint is being blocked, not the model failing.
- If the relay reports an unknown model, check the station's docs for the actual image-model name and update `IMAGE_MODEL`.
