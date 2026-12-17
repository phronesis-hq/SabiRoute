"""`sabiroute registry list|get|verify` (PL-11 Tiers 1–3).

Lives in the existing setup/config CLI (``commands.dispatch``), per the
owner's CLI-ownership decision recorded in ``docs/planning/APPROVALS.md``.
Read-only: it reads a static index, prints entries, and recomputes an
artifact digest. It never installs, executes, fetches a provider, or
writes anything.

Exit codes match ``commands.py``: 0 ok, 1 verification/defect failure,
2 refusal (unknown id, unreadable index), 64 usage.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .harness.errors import ManifestLoadError, ManifestValidationError
from .harness.plugin_registry import (
    DEFAULT_CACHE_MAX_AGE_SECONDS,
    DEFAULT_SIGNING_KEY_ID,
    INDEX_DIGEST_SUFFIX,
    RegistryError,
    RegistryFetchError,
    RegistryIndex,
    apply_listing,
    is_stale,
    load_entries_dir,
    load_listing,
    load_private_key,
    load_public_key,
    load_revocations,
    read_index,
    read_index_cached,
    registry_state,
    render_index_digest,
    render_listing_row,
    sign_entry,
    verify_artifact,
    verify_index_signatures,
    write_index,
)

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_REFUSED = 2
EXIT_USAGE = 64

USAGE = (
    "usage:\n"
    "  sabiroute registry list [--json] [--index PATH] [--category C] [--name N]\n"
    "                        [--listing PATH] [--cache PATH] [--max-age SECONDS]\n"
    "  sabiroute registry get <plugin-id> [--json] [--index PATH]\n"
    "  sabiroute registry verify <plugin-id> --artifact-path PATH [--json] [--index PATH]\n"
    " sabiroute registry verify-index [--json] [--index PATH] [--digest PATH]\n"
    " [--public-key PATH]\n"
    " sabiroute registry sign [--entries DIR] [--out PATH] [--key PATH] [--key-id ID]\n"
    " sabiroute registry publish-digest [--index PATH] [--out PATH]\n"
    " sabiroute registry revocations [--json] [--revocations PATH]\n"
)


def registry_root(explicit: str | Path | None = None) -> Path:
    """Repo ``registry/`` folder, pinned and verified (R2-P02).

    The pyproject.toml walk alone could resolve to another checkout's
    registry and read the wrong catalogue. Resolution honours an explicit
    path and ``SABIROUTE_REGISTRY_ROOT``, and raises when the result is not
    a registry root.
    """
    from .harness.repo_roots import registry_root as _pinned

    return _pinned(explicit)


def _option(args: list[str], name: str) -> str | None:
    if name in args:
        index = args.index(name)
        if index + 1 < len(args):
            return args[index + 1]
    return None


def _positional(args: list[str], flags_with_values: set[str]) -> list[str]:
    out: list[str] = []
    skip = False
    for arg in args:
        if skip:
            skip = False
            continue
        if arg in flags_with_values:
            skip = True
            continue
        if arg.startswith("-"):
            continue
        out.append(arg)
    return out


def _load(args: list[str]) -> RegistryIndex:
    source = _option(args, "--index") or str(registry_root() / "index.json")
    return read_index(source)


def _entry_line(entry: dict[str, Any], *, today: Any = None) -> str:
    stale = "yes" if is_stale(entry, today=today) else "no"
    return (
        f"{entry.get('id')} {entry.get('version')} {entry.get('kind')} "
        f"{entry.get('category')} stale={stale}"
    )


def _list(args: list[str]) -> int:
    as_json = "--json" in args
    listing_path = _option(args, "--listing")
    cache_path = _option(args, "--cache")
    try:
        if cache_path is not None:
            max_age = int(
                _option(args, "--max-age") or DEFAULT_CACHE_MAX_AGE_SECONDS
            )
            cached = read_index_cached(
                _option(args, "--index") or str(registry_root() / "index.json"),
                cache_path=cache_path,
                max_age_seconds=max_age,
            )
            index = cached.index
        else:
            index = _load(args)
    except RegistryFetchError as exc:
        print(f"registry list: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except RegistryError as exc:
        print(f"registry list: {exc}", file=sys.stderr)
        return EXIT_FAIL
    entries = index.query(
        name=_option(args, "--name"), category=_option(args, "--category")
    )
    state = registry_state(index)
    listing = None
    if listing_path is not None:
        try:
            listing = load_listing(listing_path)
        except (ManifestLoadError, ManifestValidationError) as exc:
            print(f"registry list: {exc}", file=sys.stderr)
            return EXIT_FAIL
    if as_json:
        payload: dict[str, Any] = {
            "source": index.source,
            "entries": entries,
            "stale": state["stale"],
            "defects": state["defects"],
        }
        if listing is not None:
            payload["listing"] = {
                "upstream_tag": listing.upstream_tag,
                "verified_at": listing.verified_at,
                "entries": list(listing.entries),
            }
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        if listing is not None:
            for row in apply_listing(index, listing):
                print(render_listing_row(listing, row))
        else:
            for entry in entries:
                print(_entry_line(entry))
        if state["stale"]:
            print(f"stale: {', '.join(state['stale'])}")
        for defect in state["defects"]:
            print(f"! {defect}", file=sys.stderr)
    return EXIT_OK if state["ok"] else EXIT_FAIL


def _get(args: list[str]) -> int:
    as_json = "--json" in args
    positional = _positional(args, {"--index"})
    if len(positional) != 1:
        print(USAGE, file=sys.stderr)
        return EXIT_USAGE
    try:
        index = _load(args)
    except RegistryFetchError as exc:
        print(f"registry get: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except RegistryError as exc:
        print(f"registry get: {exc}", file=sys.stderr)
        return EXIT_FAIL
    try:
        entry = index.get(positional[0])
    except RegistryError as exc:
        print(f"registry get: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    if as_json:
        print(json.dumps(entry, indent=2, sort_keys=True))
    else:
        for key in sorted(entry):
            print(f"{key}: {entry[key]}")
        if is_stale(entry):
            print("stale: yes (verification past cadence)")
    return EXIT_OK


def _verify(args: list[str]) -> int:
    as_json = "--json" in args
    positional = _positional(args, {"--index", "--artifact-path"})
    if len(positional) != 1:
        print(USAGE, file=sys.stderr)
        return EXIT_USAGE
    try:
        index = _load(args)
    except RegistryFetchError as exc:
        print(f"registry verify: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except RegistryError as exc:
        print(f"registry verify: {exc}", file=sys.stderr)
        return EXIT_FAIL
    try:
        entry = index.get(positional[0])
    except RegistryError as exc:
        print(f"registry verify: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    artifact = _option(args, "--artifact-path")
    if artifact is None:
        print(
            "registry verify: --artifact-path is required "
            "(no download or install is performed)",
            file=sys.stderr,
        )
        return EXIT_USAGE
    result = verify_artifact(entry, artifact)
    if as_json:
        print(
            json.dumps(
                {"ok": result.ok, "reasons": list(result.reasons)},
                indent=2,
                sort_keys=True,
            )
        )
    elif result.ok:
        print(f"ok: {entry.get('id')} matches checksum_sha256")
    else:
        for reason in result.reasons:
            print(f"registry verify: {reason}", file=sys.stderr)
    return EXIT_OK if result.ok else EXIT_FAIL


def _verify_index(args: list[str]) -> int:
    """PL11-T5-02: validate the published index; an invalid index exits 1.

    SEC-01: ``--digest PATH`` also checks the out-of-band digest, and
    ``--public-key PATH`` requires every entry to carry a valid signature.
    """
    as_json = "--json" in args
    source = _option(args, "--index") or str(registry_root() / "index.json")
    digest = _option(args, "--digest")
    public_key_path = _option(args, "--public-key")
    try:
        index = read_index(source, digest_source=digest)
    except RegistryFetchError as exc:
        print(f"registry verify-index: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except RegistryError as exc:
        print(f"registry verify-index: {exc}", file=sys.stderr)
        return EXIT_FAIL
    state = registry_state(index)
    if public_key_path is not None:
        try:
            key = load_public_key(public_key_path)
        except (OSError, ValueError, RegistryError) as exc:
            print(
                f"registry verify-index: cannot load public key: {exc}",
                file=sys.stderr,
            )
            return EXIT_REFUSED
        signatures = verify_index_signatures(index, public_key=key)
        state["signatures_ok"] = signatures.ok
        state["signature_defects"] = list(signatures.reasons)
        state["ok"] = bool(state["ok"] and signatures.ok)
    if as_json:
        print(json.dumps(state, indent=2, sort_keys=True))
    elif state["ok"]:
        print(f"ok: {state['count']} entries, index_sha256 verified")
    else:
        for defect in state["defects"]:
            print(f"registry verify-index: {defect}", file=sys.stderr)
        for defect in state.get("signature_defects", []):
            print(f"registry verify-index: {defect}", file=sys.stderr)
    return EXIT_OK if state["ok"] else EXIT_FAIL


def _sign(args: list[str]) -> int:
    """SEC-01: sign every entry in a directory and rebuild the index.

    The private key is read from ``--key`` (or ``SABIROUTE_REGISTRY_SIGNING_KEY``)
    and never written anywhere. Each entry is signed over its canonical
    body minus ``signature``; the index and its out-of-band digest are then
    rebuilt from the signed entries.
    """
    import os

    entries_dir = _option(args, "--entries") or str(registry_root() / "entries")
    out = _option(args, "--out") or str(registry_root() / "index.json")
    key_path = _option(args, "--key") or os.environ.get(
        "SABIROUTE_REGISTRY_SIGNING_KEY"
    )
    key_id = _option(args, "--key-id") or DEFAULT_SIGNING_KEY_ID
    if not key_path:
        print(
            "registry sign: --key PATH or SABIROUTE_REGISTRY_SIGNING_KEY is "
            "required (the private key is never stored in the repo)",
            file=sys.stderr,
        )
        return EXIT_USAGE
    try:
        private_key = load_private_key(key_path)
    except (OSError, ValueError, TypeError) as exc:
        print(f"registry sign: cannot use signing key: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    try:
        entries = load_entries_dir(entries_dir)
        signed = [
            sign_entry(entry, private_key=private_key, key_id=key_id)
            for entry in entries
        ]
        for entry in signed:
            path = Path(entries_dir) / f"{entry['id']}.json"
            path.write_text(
                json.dumps(entry, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        write_index(entries_dir, out)
    except (RegistryError, ManifestLoadError, ManifestValidationError) as exc:
        print(f"registry sign: {exc}", file=sys.stderr)
        return EXIT_FAIL
    print(f"ok: signed {len(signed)} entries with key {key_id}; wrote {out}")
    return EXIT_OK


def _publish_digest(args: list[str]) -> int:
    """SEC-01: write the out-of-band index digest (``<index>.sha256``)."""
    source = _option(args, "--index") or str(registry_root() / "index.json")
    out = _option(args, "--out") or source + INDEX_DIGEST_SUFFIX
    try:
        index = read_index(source)
    except RegistryFetchError as exc:
        print(f"registry publish-digest: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except RegistryError as exc:
        print(f"registry publish-digest: {exc}", file=sys.stderr)
        return EXIT_FAIL
    Path(out).write_text(render_index_digest(index), encoding="utf-8")
    print(f"ok: wrote {out}")
    return EXIT_OK


def _revocations(args: list[str]) -> int:
    """PL11-T5-03: list the explicit removal records; a bad record exits 1."""
    as_json = "--json" in args
    path = _option(args, "--revocations") or str(
        registry_root() / "revocations.json"
    )
    try:
        records = load_revocations(path)
    except (ManifestLoadError, ManifestValidationError) as exc:
        print(f"registry revocations: {exc}", file=sys.stderr)
        return EXIT_FAIL
    if as_json:
        print(
            json.dumps(
                [
                    {
                        "id": record.id,
                        "reason": record.reason,
                        "revoked_at": record.revoked_at,
                    }
                    for record in records
                ],
                indent=2,
                sort_keys=True,
            )
        )
    elif records:
        for record in records:
            print(f"{record.id} revoked={record.revoked_at} reason={record.reason}")
    else:
        print("ok: no revocations recorded")
    return EXIT_OK


def run_registry_command(argv: Sequence[str] | None = None) -> int:
    """Dispatch ``sabiroute registry ...``. Read-only; never installs."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return EXIT_OK if args else EXIT_USAGE
    command, rest = args[0], args[1:]
    if command == "list":
        return _list(rest)
    if command == "get":
        return _get(rest)
    if command == "verify":
        return _verify(rest)
    if command == "verify-index":
        return _verify_index(rest)
    if command == "sign":
        return _sign(rest)
    if command == "publish-digest":
        return _publish_digest(rest)
    if command == "revocations":
        return _revocations(rest)
    print(USAGE, file=sys.stderr)
    return EXIT_USAGE
