---
name: gpt-image-2
description: Use when the user wants Codex to create, generate, draw, make, render, remix, or edit an image with `gpt-image-2`, including natural requests such as "帮我画一张图", "生成配图", "做一张海报草图", "改这张图片", "换背景", "扩图", or "按这张图继续修改". Prefer this skill when a real image file should be produced through the configured OpenAI-compatible endpoint instead of only returning sample code.
---

# GPT Image 2

Generates or edits raster images through the configured OpenAI-compatible image API
(website assets, game assets, UI mockups, product mockups, posters, illustrations,
logos, photorealistic images, infographics, transparent cutouts).

## Execution model

This skill has exactly one execution path: the bundled CLI `scripts/gpt_image_2.py`.
There is no built-in tool — always drive the CLI.

Rules:
- Always use the bundled script. Do not create one-off SDK runners.
- Never hand-edit the script to work around a request; if something is missing, ask the user first.
- Default output goes to the current working directory, using a readable prompt-derived name plus a timestamp.
- If the user names a destination, pass `--output` (single file) or `--output-dir` (directory).
- Do not overwrite an existing asset unless the user explicitly asked for replacement; otherwise pick a sibling versioned filename such as `hero-v2.png`.

Save-path precedence:
1. If the user names a destination, save there (`--output` / `--output-dir`).
2. Otherwise keep the default `./<slug>_<timestamp>.png` in the current working directory.
3. Always report the final saved path(s), plus the final prompt and the key parameters used.

## When to use
- Generate a new image (concept art, product shot, cover, website hero, poster)
- Edit an existing image (background replacement, object removal, style change, text replacement, transparent background)
- Produce many assets or variants for one task

## When not to use
- Extending or matching an existing SVG/vector icon set or logo system already in the repo
- Simple shapes, diagrams, wireframes, or icons better produced in SVG/HTML/CSS/canvas
- Any task where the user clearly wants deterministic code-native output instead of a generated bitmap

## Decision tree

1. **Intent** — new image or edit?
   - User wants to modify an existing image while preserving parts of it → **edit**.
   - User provides images only as style/composition/mood references → **generate** with references.
   - No images provided → **generate**.
   - For an edit, if the user did not give an input image path, stop and ask for the path. Do not guess.
2. **Execution strategy** — one asset or many?
   - One asset → single CLI run.
   - Many variants of one prompt → `generate --n <count>`.
   - Many distinct prompts → `generate-batch` with repeated `--prompt` or `--prompts-file`.

For edits, label every input image by role: edit target / style reference / supporting insert.

## Workflow

1. Decide intent: `generate` or `edit`.
2. Collect inputs up front: prompt, exact text (verbatim), constraints/avoid list, input image paths.
3. Build a structured spec using the shared prompt schema below (details in `references/prompting.md`).
4. Run the bundled script with `--paths-only` so the saved path is easy to capture.
5. Inspect the output and validate: subject, style, composition, text accuracy, invariants.
6. If it misses, iterate with a single targeted change, then re-check. Re-state invariants on every edit iteration.
7. Report the final saved path(s), the final prompt, and the key parameters used.

## Shared prompt schema

Use these labeled lines as scaffolding (not a closed schema; use only the lines that help):

```text
Use case: <taxonomy slug>
Asset type: <where the asset will be used>
Primary request: <user's main prompt>
Input images: <Image 1: role; Image 2: role> (optional)
Scene/backdrop: <environment>
Subject: <main subject>
Style/medium: <photo/illustration/3D/etc>
Composition/framing: <wide/close/top-down; placement>
Lighting/mood: <lighting + mood>
Color palette: <palette notes>
Materials/textures: <surface details>
Text (verbatim): "<exact text>"
Constraints: <must keep / must avoid>
Avoid: <negative constraints>
```

- Keep it short. Add only details that materially improve the output.
- For edits, explicitly list invariants (`change only X; keep Y unchanged`).
- If a critical detail is missing and blocks success, ask a question; otherwise proceed.

## Use-case taxonomy

Classify each request into one bucket and keep the slug consistent.

Generate:
- `photorealistic-natural` — candid/editorial lifestyle scenes with real texture and natural lighting
- `product-mockup` — product/packaging shots, catalog imagery, merch concepts
- `ui-mockup` — app/web interface mockups and wireframes; specify fidelity
- `infographic-diagram` — diagrams/infographics with structured layout and text
- `logo-brand` — logo/mark exploration, vector-friendly
- `illustration-story` — comics, children's book art, narrative scenes
- `stylized-concept` — style-driven concept art, 3D/stylized renders
- `historical-scene` — period-accurate scenes

Edit:
- `text-localization` — translate/replace in-image text, preserve layout
- `identity-preserve` — try-on, person-in-scene; lock face/body/pose
- `precise-object-edit` — remove/replace a specific element
- `lighting-weather` — time-of-day/season/atmosphere changes only
- `background-extraction` — transparent background / clean cutout
- `style-transfer` — apply reference style while changing subject/scene
- `compositing` — multi-image insert/merge with matched lighting/perspective
- `sketch-to-render` — drawing/line art to photoreal render

## Prompt augmentation policy

- If the prompt is already specific and detailed, normalize it into a clean spec without adding creative requirements.
- If the prompt is generic, add tasteful augmentation only when it materially improves the result.

Allowed: composition/framing hints; intended-use or polish-level hints; practical layout guidance; reasonable scene concreteness that supports the request.

Not allowed: extra characters/props not implied; brand palettes, slogans, or story beats not implied; arbitrary side-specific placement unless the layout supports it.

## CLI reference

Runtime setup:
- Skill directory is the parent of this `SKILL.md`; paths below resolve relative to it.
- Install dependencies with `uv sync` inside the skill directory.
- Credentials resolve automatically, in this order: `.env` (`IMAGE_API_BASE_URL` / `IMAGE_API_KEY` / `IMAGE_MODEL` / `IMAGE_API_TIMEOUT`) → process environment → Codex CLI config (`~/.codex/config.toml` current provider's `base_url` + `~/.codex/auth.json` key) → OpenAI default endpoint. In most setups no `.env` is needed: the same relay station that serves Codex chat is reused for images.
- If no key resolves, the script exits with setup instructions instead of a traceback.

Generate one prompt:
```bash
uv run --project "<skill-dir>" python "<skill-dir>/scripts/gpt_image_2.py" generate --prompt "<prompt>" --paths-only
```
Options: `--size` (default `auto`), `--quality` (default `medium`), `--output-format` (`png|jpeg|webp`, default `png`), `--background` (`auto|opaque|transparent`, default `auto`), `--n` (default 1).

Generate multiple distinct prompts concurrently:
```bash
uv run --project "<skill-dir>" python "<skill-dir>/scripts/gpt_image_2.py" generate-batch \\
  --prompt "<prompt 1>" \\
  --prompt "<prompt 2>" \\
  --output-dir ./generated --paths-only
```
Or put one prompt per line in a UTF-8 file and pass `--prompts-file`. Use `--workers` to limit concurrency (default 4). `generate-batch` intentionally does not accept `--output`; it always creates separate files under `--output-dir`.

Edit:
```bash
uv run --project "<skill-dir>" python "<skill-dir>/scripts/gpt_image_2.py" edit --image "<input.png>" --prompt "<prompt>" --paths-only
```
Options: `--image` (repeatable), `--mask` (optional), `--input-fidelity` (`low|high`), plus the same `--size`, `--quality`, `--output-format`, `--background`, `--n`.

Shared: `--base-url`, `--api-key`, `--model`, `--timeout`, `--output`, `--output-dir`, `--paths-only`.

Notes:
- `--background` controls output transparency behavior; it is not the visual scene backdrop in the prompt.
- `--input-fidelity high` can materially increase input token usage.
- If a request fails because the provider rejects an option, retry without that option rather than assuming the model failed.
- Full parameter reference: `references/image-api.md`.

## Safety rules

- Never store the user's API key in `SKILL.md`, chat, or checked-in source files.
- Never ask the user to paste the full API key in chat; ask them to set it in `.env` and confirm when ready.
- Treat `edit` as destructive to input intent: preserve the original input file and write output to a new path.
- Prefer `size=auto` for both generate and edit unless the user clearly asks for a fixed size.
- If the provider returns a block page or Cloudflare response, report the headers and body summary instead of pretending the model failed normally.

## Reference map

- `references/prompting.md` — prompting principles: structure, specificity, invariants, iteration.
- `references/sample-prompts.md` — copy/paste prompt recipes per use case and asset type.
- `references/image-api.md` — CLI/API parameter reference for the bundled script, including multi-image generation.
