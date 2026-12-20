"""Command-family adapters for the SCIE-06 Developer Output Optimizer.

Each adapter recognises one command family from the command/argv and reuses
the SCIE-04 deterministic compactors — there is no second compactor:

* ``git``      — :class:`TerminalCompactor` (status, log, diff, show, ...)
* ``tests``    — :class:`TerminalCompactor` (pytest, jest, go test, cargo test,
  unittest, ...); the only family with a lossy mode (``TestOutputSummarizer``)
* ``build``    — :class:`LogCompactor` (make, cargo/go build, tsc, maven,
  gradle, bazel, ...)
* ``packages`` — :class:`LogCompactor` (pip, uv, npm, yarn, pnpm, poetry,
  cargo, gem, apt, brew, ...)
* ``linters``  — :class:`TerminalCompactor` (ruff, flake8, pylint, mypy,
  pyright, eslint, shellcheck, golangci-lint, ...)
* ``containers`` — :class:`LogCompactor` (docker, docker compose, podman,
  buildah, nerdctl, ...)

Known cloud/deployment CLIs (``kubectl``, ``helm``, ``terraform``, ...) are
deliberately not adapted: the spec admits them "only after careful
command-specific testing".

Unknown commands have no adapter: the wrapper returns them unchanged.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from ..compression.base import DeterministicOptimizer
from ..compression.log_compactor import LogCompactor
from ..compression.terminal_compactor import TerminalCompactor

__all__ = [
    "FAMILIES",
    "Adapter",
    "adapter_for",
    "detect_family",
]

FAMILIES = ("git", "tests", "build", "packages", "linters", "containers")


@dataclass(frozen=True)
class Adapter:
    """One command family bound to its SCIE-04 compactor."""

    family: str
    optimizer: DeterministicOptimizer
    lossy_supported: bool


_GIT = frozenset({"git"})
_TEST_TOOLS = frozenset(
    {
        "pytest",
        "py.test",
        "jest",
        "vitest",
        "mocha",
        "ava",
        "tap",
        "tox",
        "nox",
        "nose2",
        "nosetests",
        "rspec",
        "phpunit",
        "nextest",
    }
)
#: ``<tool> <subcommand>`` pairs that are test runs.
_TEST_SUBCOMMANDS: dict[str, frozenset[str]] = {
    "cargo": frozenset({"test", "nextest"}),
    "go": frozenset({"test"}),
    "dotnet": frozenset({"test"}),
    "mvn": frozenset({"test", "verify"}),
    "gradle": frozenset({"test", "check"}),
    "gradlew": frozenset({"test", "check"}),
    "npm": frozenset({"test", "t"}),
    "yarn": frozenset({"test"}),
    "pnpm": frozenset({"test", "t"}),
    "bun": frozenset({"test"}),
    "make": frozenset({"test", "check"}),
}
#: ``<tool> <subcommand>`` pairs that are builds.
_BUILD_SUBCOMMANDS: dict[str, frozenset[str]] = {
    "cargo": frozenset({"build", "check", "clippy", "run", "doc"}),
    "go": frozenset({"build", "vet", "install", "generate"}),
    "dotnet": frozenset({"build", "publish", "pack", "restore"}),
    "mvn": frozenset({"compile", "package", "install"}),
    "gradle": frozenset({"build", "assemble", "compile"}),
    "gradlew": frozenset({"build", "assemble", "compile"}),
    "npm": frozenset({"run", "run-script", "build"}),
    "yarn": frozenset({"build"}),
    "pnpm": frozenset({"build"}),
    "bun": frozenset({"build"}),
}
_PACKAGE_TOOLS = frozenset(
    {
        "pip",
        "pip3",
        "pipx",
        "uv",
        "pipenv",
        "poetry",
        "pdm",
        "hatch",
        "npm",
        "yarn",
        "pnpm",
        "bun",
        "cargo",
        "gem",
        "bundle",
        "composer",
        "apt",
        "apt-get",
        "brew",
        "conda",
        "mamba",
        "dnf",
        "yum",
        "apk",
        "pacman",
        "dotnet",
        "nuget",
    }
)
_BUILD_TOOLS = frozenset(
    {
        "make",
        "cmake",
        "ninja",
        "bazel",
        "buck",
        "tsc",
        "esbuild",
        "webpack",
        "rollup",
        "vite",
        "gradle",
        "gradlew",
        "mvn",
        "ant",
        "msbuild",
        "xcodebuild",
        "gcc",
        "g++",
        "clang",
        "rustc",
        "javac",
        "sbt",
        "go",
    }
)
_LINTER_TOOLS = frozenset(
    {
        "ruff",
        "flake8",
        "pylint",
        "mypy",
        "pyright",
        "pyre",
        "black",
        "isort",
        "eslint",
        "prettier",
        "stylelint",
        "shellcheck",
        "hadolint",
        "rubocop",
        "golangci-lint",
        "staticcheck",
        "clang-tidy",
        "cppcheck",
    }
)
_CONTAINER_TOOLS = frozenset(
    {
        "docker",
        "docker-compose",
        "docker-buildx",
        "podman",
        "podman-compose",
        "nerdctl",
        "buildah",
        "skopeo",
        "ctr",
    }
)
_DEPLOYMENT_TOOLS = frozenset(
    {
        "kubectl",
        "helm",
        "terraform",
        "tofu",
        "pulumi",
        "ansible",
        "ansible-playbook",
        "aws",
        "gcloud",
        "az",
        "fly",
        "flyctl",
    }
)
_WRAPPERS = frozenset({"sudo", "env", "time", "nice", "command"})
_JS_TEST_RUNS = frozenset({"test", "t"})
_JS_RUN = "run"


def _tool_name(token: str) -> str:
    return os.path.basename(token).lower()


def _positionals(tokens: list[str]) -> list[str]:
    """Non-flag tokens, lower-cased (flag values are not resolved)."""

    return [_tool_name(tok) for tok in tokens if not tok.startswith("-")]


def _strip_leading(tokens: list[str]) -> list[str]:
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if _tool_name(token) in _WRAPPERS:
            index += 1
            continue
        if "=" in token and not token.startswith("-"):
            index += 1
            continue
        break
    return tokens[index:]


def detect_family(
    command: str, args: tuple[str, ...] = (), runner: str | None = None
) -> str | None:
    """Detect the command family, or ``None`` for an unknown command."""

    if runner is not None:
        normalised = runner.strip().lower()
        return normalised if normalised in FAMILIES else None
    tokens = _strip_leading([command, *args])
    if not tokens:
        return None
    tool = _tool_name(tokens[0])
    rest = _positionals(tokens[1:])
    if tool in _GIT:
        return "git"
    # ``python -m pytest`` / ``python -m unittest``.
    if tool in {"python", "python3", "py"}:
        for index, tok in enumerate(tokens[1:]):
            if tok == "-m" and index + 2 < len(tokens):
                if _tool_name(tokens[index + 2]) in {"pytest", "unittest", "nose2", "tox"}:
                    return "tests"
        return None
    if tool in _TEST_TOOLS:
        return "tests"
    # ``uv run <tool> ...`` / ``poetry run <tool> ...``
    if tool in {"uv", "poetry", "pnpm", "yarn", "npm", "bun"} and rest and rest[0] == _JS_RUN:
        if tool in {"uv", "poetry"}:
            if len(tokens) > 2:
                inner = tokens[2:]
                return detect_family(inner[0], tuple(inner[1:]))
            return None
        # ``npm run test`` / ``npm run build``
        if len(rest) > 1:
            script = rest[1]
            if script in _JS_TEST_RUNS or script in {"tests"}:
                return "tests"
            return "build"
    if tool in _DEPLOYMENT_TOOLS:
        return None
    if tool in _LINTER_TOOLS:
        return "linters"
    if tool in _CONTAINER_TOOLS:
        return "containers"
    if rest and rest[0] in _JS_TEST_RUNS and tool in {"npm", "yarn", "pnpm", "bun"}:
        return "tests"
    if rest and rest[0] in _TEST_SUBCOMMANDS.get(tool, frozenset()):
        return "tests"
    if rest and rest[0] in _BUILD_SUBCOMMANDS.get(tool, frozenset()):
        return "build"
    if tool in _BUILD_TOOLS:
        return "build"
    if tool in _PACKAGE_TOOLS:
        return "packages"
    return None


def adapter_for(family: str) -> Adapter:
    """The adapter (family, SCIE-04 compactor, lossy support) for ``family``."""

    if family == "git":
        return Adapter(family="git", optimizer=TerminalCompactor(), lossy_supported=False)
    if family == "tests":
        return Adapter(family="tests", optimizer=TerminalCompactor(), lossy_supported=True)
    if family == "build":
        return Adapter(family="build", optimizer=LogCompactor(), lossy_supported=False)
    if family == "packages":
        return Adapter(family="packages", optimizer=LogCompactor(), lossy_supported=False)
    if family == "linters":
        return Adapter(family="linters", optimizer=TerminalCompactor(), lossy_supported=False)
    if family == "containers":
        return Adapter(family="containers", optimizer=LogCompactor(), lossy_supported=False)
    raise ValueError(f"unknown developer output family: {family}")
