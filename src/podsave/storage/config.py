from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any, Literal, get_args

from pydantic import BaseModel

from podsave.errors import ConfigInvalidError, ConfigMissingError
from podsave.storage import paths

DEFAULT_EXTRACTION_MODEL = "gpt-6.1-terra"
PLACEHOLDER = "REPLACE_ME"

ExtractionAuth = Literal["auto", "api_key", "subscription"]


class ExtractionSettings(BaseModel):
    openai_api_key: str | None
    extraction_auth: ExtractionAuth
    extraction_model: str


class Config(ExtractionSettings):
    assemblyai_api_key: str
    vault_path: Path


def write_skeleton(
    *,
    openai_api_key: str | None = None,
    assemblyai_api_key: str | None = None,
    vault_path: str | None = None,
    overwrite: bool = False,
) -> Path:
    """Write a config.toml skeleton at the configured home directory.

    Missing values are written as PLACEHOLDER so the user (or test) sees what's empty.
    Returns the path written.
    """
    home = paths.get_home()
    home.mkdir(parents=True, exist_ok=True)
    target = paths.config_path()
    if target.exists() and not overwrite:
        return target

    body = (
        "# podsave config — edit api keys before running.\n"
        "# openai is only needed when extraction does not run on a ChatGPT plan through Codex.\n"
        "\n"
        "[api_keys]\n"
        f'openai = "{openai_api_key or PLACEHOLDER}"\n'
        f'assemblyai = "{assemblyai_api_key or PLACEHOLDER}"\n'
        "\n"
        "[paths]\n"
        f'vault = "{vault_path or paths.DEFAULT_VAULT}"\n'
        "\n"
        "[extraction]\n"
        'auth = "auto"\n'
        f'# model = "{DEFAULT_EXTRACTION_MODEL}"\n'
    )
    target.write_text(body)
    return target


def load_config() -> Config:
    """Load and validate config from ~/.podsave/config.toml.

    Environment variables (PODSAVE_OPENAI_API_KEY, PODSAVE_ASSEMBLYAI_API_KEY,
    PODSAVE_VAULT_PATH, PODSAVE_EXTRACTION_AUTH, PODSAVE_EXTRACTION_MODEL) override
    values from the file.
    """
    cfg_path = paths.config_path()
    if not cfg_path.exists():
        raise ConfigMissingError(
            f"config not found at {cfg_path} — run `podsave init` to create it"
        )

    raw = _read_config()
    api_keys = raw.get("api_keys", {})
    paths_section = raw.get("paths", {})

    extraction = _extraction_settings(raw)
    assemblyai_key = os.environ.get("PODSAVE_ASSEMBLYAI_API_KEY", api_keys.get("assemblyai", ""))
    vault = os.environ.get("PODSAVE_VAULT_PATH", paths_section.get("vault", paths.DEFAULT_VAULT))

    missing: list[str] = []
    if extraction.extraction_auth == "api_key" and extraction.openai_api_key is None:
        missing.append("openai")
    if not assemblyai_key or assemblyai_key == PLACEHOLDER:
        missing.append("assemblyai")
    if missing:
        names = ", ".join(missing)
        raise ConfigInvalidError(
            f"missing api keys: {names} — edit {cfg_path} or set "
            "PODSAVE_OPENAI_API_KEY / PODSAVE_ASSEMBLYAI_API_KEY"
        )

    return Config(
        **extraction.model_dump(),
        assemblyai_api_key=assemblyai_key,
        vault_path=Path(vault).expanduser(),
    )


def _read_config() -> dict[str, Any]:
    try:
        return tomllib.loads(paths.config_path().read_text())
    except FileNotFoundError:
        return {}
    except tomllib.TOMLDecodeError as exc:
        raise ConfigInvalidError(f"invalid config at {paths.config_path()}: {exc}") from exc


def _extraction_settings(raw: dict[str, Any]) -> ExtractionSettings:
    section = raw.get("extraction", {})
    model = os.environ.get(
        "PODSAVE_EXTRACTION_MODEL", section.get("model", DEFAULT_EXTRACTION_MODEL)
    )
    if not isinstance(model, str) or not model.strip():
        raise ConfigInvalidError("extraction model must be a nonempty string")
    auth = os.environ.get("PODSAVE_EXTRACTION_AUTH", section.get("auth", "auto"))
    if auth not in get_args(ExtractionAuth):
        raise ConfigInvalidError(
            f"extraction auth must be one of {', '.join(get_args(ExtractionAuth))}; got {auth!r}"
        )
    key = os.environ.get("PODSAVE_OPENAI_API_KEY", raw.get("api_keys", {}).get("openai", ""))
    return ExtractionSettings(
        openai_api_key=key if key and key != PLACEHOLDER else None,
        extraction_auth=auth,
        extraction_model=model,
    )


def preview_extraction_settings() -> ExtractionSettings:
    return _extraction_settings(_read_config())
