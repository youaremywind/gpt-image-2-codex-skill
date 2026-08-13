#!/usr/bin/env python3

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import mimetypes
import os
import re
import urllib.error
import urllib.request
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 compatibility
    import tomli as tomllib

from openai import APIConnectionError
from openai import APIStatusError
from openai import APITimeoutError
from openai import OpenAI

# Last-resort default used only when a key was found (Codex config or env) but
# no base URL was configured anywhere. Relay users normally get their base URL
# from ~/.codex/config.toml or .env.
DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-image-2"
DEFAULT_GENERATE_SIZE = "auto"
DEFAULT_EDIT_SIZE = "auto"
DEFAULT_QUALITY = "medium"
DEFAULT_OUTPUT_FORMAT = "png"
DEFAULT_TIMEOUT = 420.0


def load_dotenv(dotenv_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not dotenv_path.is_file():
        return values

    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not (value.startswith(("'", '"')) and value.endswith(("'", '"'))):
            value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value

    return values


def _load_json_dict(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _parse_codex_toml(path: Path) -> tuple[dict[str, dict[str, str]], str]:
    """Read the Codex config fields needed for provider resolution."""
    try:
        with path.open("rb") as config_file:
            data = tomllib.load(config_file)
    except (OSError, tomllib.TOMLDecodeError):
        return {}, ""

    providers: dict[str, dict[str, str]] = {}
    raw_providers = data.get("model_providers", {})
    if isinstance(raw_providers, dict):
        for provider_id, raw_provider in raw_providers.items():
            if not isinstance(raw_provider, dict):
                continue
            provider: dict[str, str] = {}
            for field in ("base_url", "env_key"):
                value = raw_provider.get(field)
                if isinstance(value, str):
                    provider[field] = value
            providers[str(provider_id)] = provider

    active_provider = data.get("model_provider")
    if not isinstance(active_provider, str):
        active_provider = ""

    profile = os.environ.get("CODEX_PROFILE", "")
    profiles = data.get("profiles", {})
    if profile and isinstance(profiles, dict):
        profile_config = profiles.get(profile, {})
        if isinstance(profile_config, dict):
            profile_provider = profile_config.get("model_provider")
            if isinstance(profile_provider, str):
                active_provider = profile_provider

    return providers, active_provider


def resolve_codex_api_config() -> tuple[str, str]:
    """Best-effort read of the Codex CLI config on this machine.

    Returns (base_url, api_key); empty strings mean not found. Keys live in
    ~/.codex/auth.json keyed by env-var name (or in the process environment);
    base URLs live in ~/.codex/config.toml under `[model_providers.<id>]`.
    Honors CODEX_HOME.
    """
    config_home = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))
    auth = _load_json_dict(config_home / "auth.json")
    providers, active_provider = _parse_codex_toml(config_home / "config.toml")

    def key_for(provider: dict) -> str:
        env_key = provider.get("env_key") or "OPENAI_API_KEY"
        env_value = os.environ.get(env_key)
        if env_value:
            return env_value
        auth_value = auth.get(env_key)
        return auth_value if isinstance(auth_value, str) else ""

    candidates: list[dict] = []
    if active_provider and active_provider in providers:
        candidates.append(providers[active_provider])
    elif len(providers) == 1:
        candidates.append(next(iter(providers.values())))
    else:
        candidates = [p for p in providers.values() if p.get("base_url") and key_for(p)]

    for provider in candidates:
        api_key = key_for(provider)
        if api_key:
            return provider.get("base_url", ""), api_key

    api_key = os.environ.get("OPENAI_API_KEY") or ""
    if not api_key:
        auth_value = auth.get("OPENAI_API_KEY")
        api_key = auth_value if isinstance(auth_value, str) else ""
    if api_key:
        return "", api_key
    return "", ""


def resolve_config(script_dir: Path) -> dict[str, str]:
    env = load_dotenv(script_dir.parent / ".env")
    codex_base_url, codex_api_key = resolve_codex_api_config()
    return {
        "base_url": (
            env.get("IMAGE_API_BASE_URL")
            or os.environ.get("IMAGE_API_BASE_URL")
            or codex_base_url
            or DEFAULT_BASE_URL
        ),
        "api_key": env.get("IMAGE_API_KEY") or os.environ.get("IMAGE_API_KEY") or codex_api_key or "",
        "model": (
            env.get("IMAGE_MODEL")
            or os.environ.get("IMAGE_MODEL")
            or DEFAULT_MODEL
        ),
        "timeout": (
            env.get("IMAGE_API_TIMEOUT")
            or os.environ.get("IMAGE_API_TIMEOUT")
            or str(DEFAULT_TIMEOUT)
        ),
    }


def build_client(base_url: str, api_key: str, timeout: float) -> OpenAI:
    if not api_key.strip():
        raise SystemExit(
            "No API key found. The script reads your Codex config "
            "(~/.codex/config.toml and auth.json) by default. To override, set "
            "IMAGE_API_KEY (and optionally IMAGE_API_BASE_URL) in skill/.env. "
            "See .env.example."
        )

    return OpenAI(api_key=api_key.strip(), base_url=base_url.strip(), timeout=timeout)


def extension_from_content_type(content_type: str) -> str:
    extension = mimetypes.guess_extension(content_type.split(";", 1)[0].strip()) or ".png"
    return ".jpg" if extension == ".jpe" else extension


def extension_from_output_format(output_format: str) -> str:
    return {"png": ".png", "jpeg": ".jpg", "webp": ".webp"}[output_format]


def print_error_context(err: APIStatusError, base_url: str, model: str) -> None:
    response = err.response
    request = err.request

    print("Request failed.")
    print(f"Base URL: {base_url}")
    print(f"Model: {model}")
    print(f"HTTP status: {response.status_code}")
    print(f"Request URL: {request.url}")
    print(f"Method: {request.method}")

    request_id = response.headers.get("x-request-id")
    if request_id:
        print(f"OpenAI request id: {request_id}")

    server = response.headers.get("server")
    if server:
        print(f"Server header: {server}")

    cf_ray = response.headers.get("cf-ray")
    if cf_ray:
        print(f"cf-ray: {cf_ray}")

    content_type = response.headers.get("content-type", "")
    print(f"Content-Type: {content_type}")
    print("Response body:")

    response_text = response.text
    if "application/json" in content_type:
        try:
            print(json.dumps(json.loads(response_text), indent=2, ensure_ascii=False))
        except json.JSONDecodeError:
            print(response_text)
    else:
        print(response_text[:4000])


def call_with_friendly_errors(call, base_url: str, model: str):
    try:
        return call()
    except APIStatusError as err:
        print_error_context(err, base_url, model)
        raise SystemExit(1)
    except APITimeoutError:
        raise SystemExit(
            "The request timed out. Image generation is slow; increase "
            "IMAGE_API_TIMEOUT / --timeout and retry, or check the relay station."
        )
    except APIConnectionError as err:
        cause = getattr(err, "__cause__", None)
        detail = f"{cause}" if cause else "connection refused or unreachable"
        raise SystemExit(
            f"Could not reach the image API at {base_url}.\n"
            f"Check that IMAGE_API_BASE_URL is your relay station address "
            f"(including /v1) and that the station is reachable.\nDetail: {detail}"
        )


def fetch_url(url: str, timeout: float) -> tuple[bytes, str]:
    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            content_type = response.headers.get("Content-Type", "image/png")
    except urllib.error.URLError as err:
        raise SystemExit(f"Failed to download generated image from {url}: {err.reason}")

    if not content_type.startswith("image/"):
        snippet = body[:200].decode("utf-8", errors="replace")
        raise SystemExit(
            f"Downloaded response is not an image (Content-Type: {content_type}).\n"
            f"The endpoint may be blocked by a proxy or Cloudflare. Body preview: {snippet}"
        )
    return body, content_type


def default_output_dir(script_dir: Path) -> Path:
    del script_dir
    return Path.cwd()


def slugify_prompt(prompt: str, max_length: int = 10) -> str:
    text = prompt.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[-\s]+", "-", text).strip("-_")
    if not text:
        return "image"
    return text[:max_length].rstrip("-_") or "image"


def resolve_target_path(
    output: str | None,
    output_dir: Path,
    index: int,
    total: int,
    default_suffix: str,
    base_name: str,
) -> Path:
    if output:
        path = Path(output)
        if total == 1:
            return path if path.suffix else path.with_suffix(default_suffix)

        stem = path.stem if path.suffix else path.name
        suffix = path.suffix or default_suffix
        return path.with_name(f"{stem}-{index + 1}{suffix}")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    if total == 1:
        return output_dir / f"{base_name}_{timestamp}{default_suffix}"
    return output_dir / f"{base_name}_{timestamp}_{index + 1}{default_suffix}"


def save_result_images(
    result,
    output: str | None,
    output_dir: Path,
    timeout: float,
    base_name: str,
    default_suffix: str,
) -> list[Path]:
    items = result.data or []
    if not items:
        raise SystemExit("The provider returned no image data.")

    saved_paths: list[Path] = []
    output_dir.mkdir(parents=True, exist_ok=True)

    for index, item in enumerate(items):
        target = resolve_target_path(
            output, output_dir, index, len(items), default_suffix, base_name
        )

        if getattr(item, "b64_json", None):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(base64.b64decode(item.b64_json))
            saved_paths.append(target.resolve())
            continue

        if getattr(item, "url", None):
            body, content_type = fetch_url(item.url, timeout)
            final_target = target if target.suffix else target.with_suffix(
                extension_from_content_type(content_type)
            )
            final_target.parent.mkdir(parents=True, exist_ok=True)
            final_target.write_bytes(body)
            saved_paths.append(final_target.resolve())
            continue

        raise SystemExit(f"Unsupported image item: {item}")

    return saved_paths


def run_generate(
    args: argparse.Namespace,
    script_dir: Path,
    config: dict[str, str],
    prompt: str | None = None,
    batch_index: int | None = None,
) -> list[Path]:
    del script_dir
    actual_prompt = prompt or args.prompt
    timeout = float(args.timeout or config["timeout"])
    model = args.model or config["model"]
    base_url = args.base_url or config["base_url"]
    client = build_client(base_url, args.api_key or config["api_key"], timeout)

    request = {
        "model": model,
        "prompt": actual_prompt,
        "size": args.size,
        "quality": args.quality,
        "output_format": args.output_format,
        "n": args.n,
    }
    if args.background != "auto":
        request["background"] = args.background

    result = call_with_friendly_errors(
        lambda: client.images.generate(**request), base_url, model
    )

    base_name = slugify_prompt(actual_prompt)
    if batch_index is not None:
        base_name = f"{base_name}-{batch_index}"
    return save_result_images(
        result,
        args.output,
        Path(args.output_dir),
        timeout,
        base_name,
        extension_from_output_format(args.output_format),
    )


def load_batch_prompts(args: argparse.Namespace) -> list[str]:
    prompts = [prompt.strip() for prompt in args.prompt if prompt.strip()]
    if args.prompts_file:
        try:
            file_prompts = Path(args.prompts_file).read_text(encoding="utf-8").splitlines()
        except OSError as err:
            raise SystemExit(f"Could not read prompts file {args.prompts_file}: {err}") from err
        prompts.extend(prompt.strip() for prompt in file_prompts if prompt.strip())
    if not prompts:
        raise SystemExit("Provide at least one --prompt or --prompts-file.")
    return prompts


def run_generate_batch(
    args: argparse.Namespace, script_dir: Path, config: dict[str, str]
) -> list[Path]:
    if args.output:
        raise SystemExit("generate-batch uses --output-dir; omit --output to avoid filename collisions.")
    prompts = load_batch_prompts(args)
    worker_count = min(args.workers, len(prompts))

    def generate_one(item: tuple[int, str]) -> list[Path]:
        index, prompt = item
        return run_generate(args, script_dir, config, prompt=prompt, batch_index=index)

    saved_paths: list[Path] = []
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        for paths in executor.map(generate_one, enumerate(prompts, start=1)):
            saved_paths.extend(paths)
    return saved_paths


def run_edit(args: argparse.Namespace, script_dir: Path, config: dict[str, str]) -> list[Path]:
    timeout = float(args.timeout or config["timeout"])
    model = args.model or config["model"]
    base_url = args.base_url or config["base_url"]
    client = build_client(base_url, args.api_key or config["api_key"], timeout)

    with ExitStack() as stack:
        images = [stack.enter_context(open_input_file(path)) for path in args.image]
        mask = stack.enter_context(open_input_file(args.mask)) if args.mask else None

        request = {
            "model": model,
            "image": images if len(images) > 1 else images[0],
            "prompt": args.prompt,
            "size": args.size,
            "quality": args.quality,
            "output_format": args.output_format,
            "n": args.n,
        }
        if args.background != "auto":
            request["background"] = args.background
        if mask:
            request["mask"] = mask
        if args.input_fidelity:
            request["input_fidelity"] = args.input_fidelity

        # Keep the API call inside the ExitStack: the SDK reads file objects
        # while building the multipart request body.
        result = call_with_friendly_errors(
            lambda: client.images.edit(**request), base_url, model
        )

    return save_result_images(
        result,
        args.output,
        Path(args.output_dir),
        timeout,
        slugify_prompt(args.prompt),
        extension_from_output_format(args.output_format),
    )


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as err:
        raise argparse.ArgumentTypeError("must be an integer") from err
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return parsed


def open_input_file(path: str):
    try:
        return open(path, "rb")
    except FileNotFoundError as err:
        raise SystemExit(f"Input file not found: {path}") from err
    except OSError as err:
        raise SystemExit(f"Could not open input file {path}: {err}") from err


def build_parser(script_dir: Path, config: dict[str, str]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate or edit images with gpt-image-2 using a skill-local .env config."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    generate = subparsers.add_parser("generate", help="Generate a new image.")
    add_shared_arguments(generate, script_dir, config)
    generate.add_argument("--prompt", required=True, help="Prompt used to generate the image.")
    generate.add_argument("--size", default=DEFAULT_GENERATE_SIZE)
    generate.add_argument("--quality", default=DEFAULT_QUALITY)
    generate.add_argument(
        "--output-format",
        default=DEFAULT_OUTPUT_FORMAT,
        choices=("png", "jpeg", "webp"),
    )
    generate.add_argument(
        "--background",
        default="auto",
        choices=("auto", "opaque", "transparent"),
    )
    generate.add_argument("--n", type=positive_int, default=1)

    batch = subparsers.add_parser(
        "generate-batch", help="Generate multiple distinct prompts concurrently."
    )
    add_shared_arguments(batch, script_dir, config)
    batch.add_argument(
        "--prompt",
        action="append",
        default=[],
        help="Prompt to generate. Repeat for multiple distinct images.",
    )
    batch.add_argument(
        "--prompts-file",
        help="UTF-8 text file with one prompt per non-empty line.",
    )
    batch.add_argument(
        "--workers",
        type=positive_int,
        default=4,
        help="Maximum concurrent requests. Defaults to 4.",
    )
    batch.add_argument("--size", default=DEFAULT_GENERATE_SIZE)
    batch.add_argument("--quality", default=DEFAULT_QUALITY)
    batch.add_argument(
        "--output-format",
        default=DEFAULT_OUTPUT_FORMAT,
        choices=("png", "jpeg", "webp"),
    )
    batch.add_argument(
        "--background",
        default="auto",
        choices=("auto", "opaque", "transparent"),
    )
    batch.add_argument("--n", type=positive_int, default=1)

    edit = subparsers.add_parser("edit", help="Edit an existing image.")
    add_shared_arguments(edit, script_dir, config)
    edit.add_argument(
        "--image",
        action="append",
        required=True,
        help="Input image path. Repeat to provide multiple images.",
    )
    edit.add_argument("--prompt", required=True, help="Editing instructions for the model.")
    edit.add_argument("--mask", help="Optional mask image path.")
    edit.add_argument("--size", default=DEFAULT_EDIT_SIZE)
    edit.add_argument("--quality", default=DEFAULT_QUALITY)
    edit.add_argument(
        "--output-format",
        default=DEFAULT_OUTPUT_FORMAT,
        choices=("png", "jpeg", "webp"),
    )
    edit.add_argument(
        "--background",
        default="auto",
        choices=("auto", "opaque", "transparent"),
    )
    edit.add_argument(
        "--input-fidelity",
        choices=("low", "high"),
        help="Optional fidelity hint for image editing.",
    )
    edit.add_argument("--n", type=positive_int, default=1)

    return parser


def add_shared_arguments(
    parser: argparse.ArgumentParser, script_dir: Path, config: dict[str, str]
) -> None:
    base_default = config["base_url"]
    parser.add_argument(
        "--base-url",
        default=base_default,
        help=(
            f"Override the image API base URL. Defaults to {base_default}."
            if base_default != DEFAULT_BASE_URL
            else "Override the image API base URL. By default it comes from your Codex config (~/.codex/config.toml) or .env."
        ),
    )
    parser.add_argument(
        "--api-key",
        default=config["api_key"],
        help="Override IMAGE_API_KEY from .env.",
    )
    parser.add_argument(
        "--model",
        default=config["model"],
        help=f"Override the model name. Defaults to {config['model']}.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=float(config["timeout"]),
        help=f"Request timeout in seconds. Defaults to {config['timeout']}.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(default_output_dir(script_dir)),
        help="Directory used for default generated output paths. Defaults to the current working directory.",
    )
    parser.add_argument(
        "--output",
        help="Explicit output path. For multi-image runs, numbered suffixes are added.",
    )
    parser.add_argument(
        "--paths-only",
        action="store_true",
        help="Print only saved file paths, one per line.",
    )


def main() -> None:
    script_dir = Path(__file__).resolve().parent
    config = resolve_config(script_dir)
    parser = build_parser(script_dir, config)
    args = parser.parse_args()

    if args.command == "generate":
        saved_paths = run_generate(args, script_dir, config)
    elif args.command == "generate-batch":
        saved_paths = run_generate_batch(args, script_dir, config)
    else:
        saved_paths = run_edit(args, script_dir, config)

    if args.paths_only:
        for path in saved_paths:
            print(path)
        return

    for path in saved_paths:
        print(f"Saved image to {path}")


if __name__ == "__main__":
    main()
