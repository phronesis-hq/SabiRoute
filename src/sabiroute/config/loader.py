"""Utilities for loading and validating the SabiRoute configuration."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, cast

import yaml
from dotenv import find_dotenv, load_dotenv
from pydantic import ValidationError

from .models import SabiRouteConfig
from .validation import ConfigValidationError, validate_config

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "config.yaml"
DEFAULT_ENV_PATH = REPO_ROOT / ".env"


#: Config-file faults get their own codes rather than borrowing a policy code
#: that does not fit. A wrapped policy failure carries the inner code verbatim.
CODE_CONFIG_MISSING = "config_missing"
CODE_CONFIG_SCHEMA = "config_schema"
CODE_CONFIG_ENV = "config_env"


class ConfigLoadError(ConfigValidationError):
    """Raised when a configuration file cannot be loaded or parsed.

    Carries its own `code` so callers print it directly instead of parsing a
    code out of the message, which broke as soon as a path or message held a
    colon. It subclasses `ConfigValidationError` because callers already
    treat a validation failure as a config-file fault, and a file that
    parses but cannot be used is exactly that.
    """

    def __init__(self, message: str, *, code: str = CODE_CONFIG_SCHEMA) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class _DuplicateAwareDict(dict[str, Any]):
    """A mapping that remembers which of its keys appeared twice.

    ``yaml.safe_load`` keeps the last value of a duplicate key and says
    nothing, so a repeated alias in ``protocol_aliases`` would silently
    override the earlier one. FS-007 requires an in-protocol duplicate to be
    a startup error, which means the duplicate has to survive parsing to be
    seen. Only the ``protocol_aliases`` section is checked against this
    record; every other section keeps its previous last-wins behaviour.
    """

    seen_duplicate_keys: tuple[str, ...] = ()


class _DuplicateAwareLoader(yaml.SafeLoader):  # type: ignore[misc]
    """SafeLoader whose mappings record duplicate keys instead of hiding them.

    Subclasses ``yaml.SafeLoader`` deliberately: only the safe constructors
    are registered, so a ``!!python/object`` tag is refused exactly as it is
    by ``safe_load``. The only change is that a repeated key is recorded.
    """


def _construct_mapping(loader: _DuplicateAwareLoader, node: Any) -> _DuplicateAwareDict:
    loader.flatten_mapping(node)
    mapping = _DuplicateAwareDict()
    duplicates: list[str] = []
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in mapping:
            duplicates.append(key)
        mapping[key] = loader.construct_object(value_node, deep=True)
    mapping.seen_duplicate_keys = tuple(duplicates)
    return mapping


_DuplicateAwareLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)


def _reject_duplicate_protocol_aliases(
    raw_config: dict[str, Any], config_file: Path
) -> None:
    """Fail load on a repeated alias (or protocol key) inside protocol_aliases.

    Naming the file, the protocol and the alias is the point: the operator
    learns which of two values was about to win, not merely that something
    is wrong.
    """
    section = raw_config.get("protocol_aliases")
    if not isinstance(section, dict):
        return
    if isinstance(section, _DuplicateAwareDict):
        for protocol in section.seen_duplicate_keys:
            raise ConfigLoadError(
                f"{config_file}: protocol_aliases declares {protocol!r} twice."
            )
    for protocol, aliases in section.items():
        if not isinstance(aliases, dict):
            continue
        if isinstance(aliases, _DuplicateAwareDict):
            for alias in aliases.seen_duplicate_keys:
                raise ConfigLoadError(
                    f"{config_file}: protocol_aliases.{protocol} declares the "
                    f"alias {alias!r} twice."
                )


def _duplicate_env_keys(env_path: Path) -> list[str]:
    """Return the keys ``env_path`` defines more than once, in file order.

    DSH-04. ``python-dotenv`` is last-wins, so a second ``SABIROUTE_ADMIN_KEY``
    silently replaces the first and the operator's first key is rejected with
    a bare 401. Nothing in the process said so; this makes the duplicate
    visible at load time instead of leaving it to be guessed at.
    """

    seen: dict[str, int] = {}
    try:
        text = env_path.read_text(encoding="utf-8")
    except OSError:
        return []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, sep, _ = line.partition("=")
        if not sep:
            continue
        name = key.strip()
        if not name:
            continue
        seen[name] = seen.get(name, 0) + 1
    return [name for name, count in seen.items() if count > 1]


def _load_environment_file() -> None:
    """Load environment variables from the project root .env file when present."""

    env_path = DEFAULT_ENV_PATH
    if not env_path.exists():
        found = find_dotenv(usecwd=True)
        if not found:
            return
        env_path = Path(found)
    for name in _duplicate_env_keys(env_path):
        logger.warning(
            "%s defines %s more than once; the last definition wins and any "
            "earlier value will be rejected. Remove the duplicate.",
            env_path,
            name,
        )
    load_dotenv(env_path, override=False)


def _resolve_os_environ_value(value: Any) -> Any:
    """Convert strings like 'os.environ/OPENAI_API_KEY' into the real value."""

    if not isinstance(value, str):
        return value

    prefix = "os.environ/"
    if not value.startswith(prefix):
        return value

    env_name = value.removeprefix(prefix)
    if not env_name:
        raise ConfigLoadError(
            "Environment references must include a variable name.", code=CODE_CONFIG_ENV
        )

    resolved = os.getenv(env_name)
    if resolved is None:
        raise ConfigLoadError(
            f"Environment variable '{env_name}' is not set but is required by the config.",
            code=CODE_CONFIG_ENV,
        )

    return resolved


def _resolve_environment_variables(value: Any) -> Any:
    """Recursively resolve environment-variable references in config mappings."""

    if isinstance(value, dict):
        return {
            key: _resolve_environment_variables(item) for key, item in value.items()
        }

    if isinstance(value, list):
        return [_resolve_environment_variables(item) for item in value]

    if isinstance(value, tuple):
        return tuple(_resolve_environment_variables(item) for item in value)

    return _resolve_os_environ_value(value)


def load_raw_config(
    config_path: str | Path | None = None,
    *,
    resolve_env: bool = False,
) -> dict[str, Any]:
    """Load a raw YAML config file and return the parsed mapping.

    By default ``os.environ/NAME`` references are preserved as-is: the
    LiteLLM proxy resolves them in its own config file, and the SDK
    boundary resolves them lazily (``ProviderDeployment.as_litellm_params``).
    Pass ``resolve_env=True`` to resolve them eagerly instead.
    """

    _load_environment_file()

    config_file = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    if not config_file.exists():
        raise ConfigLoadError(
            f"Configuration file not found: {config_file}", code=CODE_CONFIG_MISSING
        )

    with config_file.open("r", encoding="utf-8") as file:
        raw_config = yaml.load(file, Loader=_DuplicateAwareLoader) or {}

    if not isinstance(raw_config, dict):
        raise ConfigLoadError(
            "Configuration file must contain a YAML mapping at the root.",
            code=CODE_CONFIG_SCHEMA,
        )

    # FS-007: a repeated alias would otherwise be silently resolved by YAML
    # last-wins, which is exactly the silent shadow an operator cannot debug.
    _reject_duplicate_protocol_aliases(raw_config, config_file)

    if resolve_env:
        resolved = _resolve_environment_variables(raw_config)
        if not isinstance(resolved, dict):
            raise ConfigLoadError(
                "Resolved configuration must remain a mapping.", code=CODE_CONFIG_SCHEMA
            )
        return cast(dict[str, Any], resolved)

    return raw_config


def load_config(config_path: str | Path | None = None) -> SabiRouteConfig:
    """Load and validate the application config from YAML.

    FS-005: a policy file, when one is configured, is validated and merged here
    rather than read by a side tool. An unusable policy refuses the start
    through `ConfigLoadError`, the same surface invalid YAML already uses, so a
    broken policy cannot be introspected but silently ignored.
    """

    raw_config = load_raw_config(config_path)
    # A config file that parses but cannot be used is still a config-file
    # fault, and callers dispatch on that one type. Folding both stages into
    # ConfigLoadError keeps a malformed field or an empty model_list from
    # escaping as a bare traceback.
    try:
        config = SabiRouteConfig.from_mapping(raw_config)
        config = validate_config(config)
    except (ValidationError, ConfigValidationError) as exc:
        raise ConfigLoadError(str(exc), code=CODE_CONFIG_SCHEMA) from exc

    from ..policy import (
        PolicyError,
        config_routing_table,
        configured_policy_path,
        load_policy,
        policy_routing_table,
    )

    path = configured_policy_path(_default_policy_path())
    if path is None or not path.exists():
        # No policy file configured: the effective table is config.yaml's own.
        return config

    base = config_routing_table(config)
    try:
        from ..gateway import DEFAULT_ROUTES_PATH
        from ..policy import shipped_policy_names

        loaded = load_policy(
            path,
            config_aliases=set(base),
            known_deployments=set(base.values()),
            known_policies=shipped_policy_names(Path(DEFAULT_ROUTES_PATH)),
        )
        merged = policy_routing_table(loaded, base)
    except PolicyError as exc:
        # The code travels on the exception, so it is not repeated in the text.
        raise ConfigLoadError(
            f"policy {path}: {exc.message}", code=exc.code
        ) from exc

    object.__setattr__(config, "policy", loaded)
    object.__setattr__(config, "effective_routes", merged)
    return config


def _default_policy_path() -> Path | None:
    """The repo's policy file, if the caller did not override it."""
    import os

    from ..policy import POLICY_ENV_VAR

    if os.environ.get(POLICY_ENV_VAR, "").strip():
        return None
    candidate = DEFAULT_CONFIG_PATH.parent / "policies.yaml"
    return candidate if candidate.exists() else None


__all__ = [
    "ConfigLoadError",
    "ConfigValidationError",
    "DEFAULT_CONFIG_PATH",
    "REPO_ROOT",
    "load_config",
    "load_raw_config",
]
