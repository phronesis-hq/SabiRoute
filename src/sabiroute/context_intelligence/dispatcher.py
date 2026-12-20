"""Optimizer registry keyed by ``(name, version)`` (spec §3.3, §9 SCIE-01).

Unknown names must fail at config load, never at request time: config
validation checks names against :data:`KNOWN_OPTIMIZER_NAMES` (config.py),
and this registry only ever serves descriptors that were registered at
startup. A lookup miss is a bug, reported as ``OptimizerUnavailable``.
"""

from __future__ import annotations

from .contracts import OptimizerDescriptor
from .errors import OptimizerUnavailable

RegistryKey = tuple[str, str]


class OptimizerRegistry:
    """Startup-time registry of optimizer descriptors."""

    def __init__(self) -> None:
        self._by_key: dict[RegistryKey, OptimizerDescriptor] = {}

    def register(self, descriptor: OptimizerDescriptor) -> None:
        key = (descriptor.name, descriptor.version)
        if key in self._by_key:
            raise OptimizerUnavailable(
                f"SCIE optimizer already registered: {descriptor.name}@{descriptor.version}"
            )
        self._by_key[key] = descriptor

    def get(self, name: str, version: str) -> OptimizerDescriptor:
        key = (name, version)
        try:
            return self._by_key[key]
        except KeyError:
            raise OptimizerUnavailable(
                f"unknown SCIE optimizer: {name}@{version}"
            ) from None

    def latest(self, name: str) -> OptimizerDescriptor:
        """The highest registered version of ``name``; misses raise."""

        versions = sorted(
            (key[1] for key in self._by_key if key[0] == name),
            key=_version_sort_key,
        )
        if not versions:
            raise OptimizerUnavailable(f"unknown SCIE optimizer: {name}") from None
        return self._by_key[(name, versions[-1])]

    def known_names(self) -> frozenset[str]:
        return frozenset(key[0] for key in self._by_key)

    def all_descriptors(self) -> tuple[OptimizerDescriptor, ...]:
        return tuple(self._by_key[key] for key in sorted(self._by_key))


def _version_sort_key(version: str) -> tuple[tuple[int, object], ...]:
    """Total-ordered key: numeric segments sort before alphabetic ones."""

    return tuple(
        (0, int(part)) if part.isdigit() else (1, part)
        for part in version.split(".")
    )
