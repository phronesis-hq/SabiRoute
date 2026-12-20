"""SCIE-06 developer output integration contract (phase 69, spec §6.3).

The integration contract is a pure wrapper: it accepts one command's captured
output together with its exit status and returns
``(exit_status, stdout, stderr, transform_record)``.

* the exit status is passed through **unchanged** — every value, including a
  negative signal status, is returned as given;
* ``stdout`` and ``stderr`` are returned as separate fields and are never
  concatenated or merged;
* ``transform_record`` is a JSON-serialisable description of what happened
  (adapter, optimizer, token estimates, recovery reference, redacted command)
  and is metadata only — it never carries output content.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = ["CommandOutput", "DeveloperOutputResult"]


@dataclass(frozen=True)
class CommandOutput:
    """Captured output of one developer command. Input is never mutated."""

    command: str
    args: tuple[str, ...] = ()
    exit_status: int = 0
    stdout: str = ""
    stderr: str = ""
    #: Optional explicit command family ("git", "tests", "build", "packages").
    runner: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.args, list):
            object.__setattr__(self, "args", tuple(self.args))


@dataclass(frozen=True)
class DeveloperOutputResult:
    """What the wrapper returns: four fields, streams never merged."""

    exit_status: int
    stdout: str
    stderr: str
    transform_record: dict[str, Any] = field(default_factory=dict)
