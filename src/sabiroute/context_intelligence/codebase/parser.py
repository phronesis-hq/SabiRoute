"""SCIE-09 parser adapters: AST-derived symbols and dependency edges.

Only the Python standard library is used (``ast``); no parser dependency is
added. Adapters raise :class:`ParserError` on failure so the index can fall
back to ordinary text retrieval without raising on the request path.
"""

from __future__ import annotations

import ast
import hashlib
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Protocol, cast

PYTHON_SUFFIXES = (".py", ".pyi")


class ParserError(ValueError):
    """Raised by a parser adapter when a source cannot be parsed."""


@dataclass(frozen=True)
class Symbol:
    symbol_id: str
    name: str
    qualified_name: str
    kind: str  # "class" | "function" | "method"
    path: str
    start_line: int
    end_line: int
    signature: str = ""
    docstring: str = ""
    language: str = "python"
    text_sha256: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "symbol_id": self.symbol_id,
            "name": self.name,
            "qualified_name": self.qualified_name,
            "kind": self.kind,
            "path": self.path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "signature": self.signature,
            "docstring": self.docstring,
            "language": self.language,
            "text_sha256": self.text_sha256,
        }


@dataclass(frozen=True)
class Dependency:
    source_path: str
    target: str
    kind: str  # "import" | "call"
    line: int

    def to_dict(self) -> dict[str, object]:
        return {
            "source_path": self.source_path,
            "target": self.target,
            "kind": self.kind,
            "line": self.line,
        }


@dataclass
class ParseResult:
    symbols: list[Symbol] = field(default_factory=list)
    dependencies: list[Dependency] = field(default_factory=list)


class ParserAdapter(Protocol):
    language: str
    suffixes: tuple[str, ...]

    def parse(self, path: str, text: str) -> ParseResult: ...


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


class PythonAstParser:
    """Initial adapter: stdlib ``ast`` only. License: Python PSF, no dependency."""

    language = "python"
    suffixes = PYTHON_SUFFIXES

    def parse(self, path: str, text: str) -> ParseResult:
        try:
            tree = ast.parse(text, filename=path)
        except (SyntaxError, ValueError, RecursionError) as exc:
            raise ParserError(f"{path}: {exc}") from exc
        lines = text.split("\n")
        result = ParseResult()
        result.dependencies.extend(parse_module_dependencies(tree, path))
        self._collect_body(tree.body, path, "", lines, result, parent_kind=None)
        seen: set[tuple[str, str, int]] = set()
        unique: list[Dependency] = []
        for dep in result.dependencies:
            key = (dep.target, dep.kind, dep.line)
            if key not in seen:
                seen.add(key)
                unique.append(dep)
        result.dependencies = unique
        return result

    def _snippet(self, lines: list[str], node: ast.AST) -> str:
        start = getattr(node, "lineno", 1)
        end = getattr(node, "end_lineno", start) or start
        return "\n".join(lines[start - 1 : end])

    def _signature(self, lines: list[str], node: ast.AST) -> str:
        start = getattr(node, "lineno", 1)
        line = lines[start - 1].strip() if 0 < start <= len(lines) else ""
        return line.rstrip(":").strip()

    def _collect_body(
        self,
        body: list[ast.stmt],
        path: str,
        prefix: str,
        lines: list[str],
        result: ParseResult,
        parent_kind: str | None,
    ) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "method" if parent_kind == "class" else "function"
                name = f"{prefix}{node.name}" if prefix else node.name
                start = node.lineno
                end = node.end_lineno or node.lineno
                if node.decorator_list:
                    start = min(start, min(d.lineno for d in node.decorator_list))
                doc = (ast.get_docstring(node) or "").strip().split("\n")[0]
                result.symbols.append(
                    Symbol(
                        symbol_id=f"{path}#{node.name}@L{start}",
                        name=node.name,
                        qualified_name=name,
                        kind=kind,
                        path=path,
                        start_line=start,
                        end_line=end,
                        signature=self._signature(lines, node),
                        docstring=doc[:200],
                        text_sha256=_sha(self._snippet(lines, node)),
                    )
                )
                self._collect_calls(node, path, result)
                if parent_kind != "class":
                    self._collect_body_local_imports(node, path, result)
            elif isinstance(node, ast.ClassDef):
                name = f"{prefix}{node.name}" if prefix else node.name
                start = node.lineno
                if node.decorator_list:
                    start = min(start, min(d.lineno for d in node.decorator_list))
                end = node.end_lineno or node.lineno
                doc = (ast.get_docstring(node) or "").strip().split("\n")[0]
                result.symbols.append(
                    Symbol(
                        symbol_id=f"{path}#{node.name}@L{start}",
                        name=node.name,
                        qualified_name=name,
                        kind="class",
                        path=path,
                        start_line=start,
                        end_line=end,
                        signature=self._signature(lines, node),
                        docstring=doc[:200],
                        text_sha256=_sha(self._snippet(lines, node)),
                    )
                )
                self._collect_body(node.body, path, f"{name}.", lines, result, parent_kind="class")

    def _collect_body_local_imports(self, node: ast.AST, path: str, result: ParseResult) -> None:
        for child in ast.walk(node):
            if isinstance(child, ast.Import):
                for alias in child.names:
                    result.dependencies.append(
                        Dependency(path, alias.name, "import", getattr(child, "lineno", 1))
                    )
            elif isinstance(child, ast.ImportFrom):
                target = "." * child.level + (child.module or "")
                for alias in child.names:
                    result.dependencies.append(
                        Dependency(
                            path,
                            f"{target}:{alias.name}" if alias.name != "*" else target,
                            "import",
                            getattr(child, "lineno", 1),
                        )
                    )

    def _collect_calls(self, node: ast.AST, path: str, result: ParseResult) -> None:
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                func = child.func
                target = None
                if isinstance(func, ast.Name):
                    target = func.id
                elif isinstance(func, ast.Attribute):
                    parts: list[str] = []
                    cur: ast.AST = func
                    while isinstance(cur, ast.Attribute):
                        parts.append(cur.attr)
                        cur = cur.value
                    if isinstance(cur, ast.Name):
                        parts.append(cur.id)
                        target = ".".join(reversed(parts))
                    elif parts:
                        target = ".".join(reversed(parts))
                if target:
                    result.dependencies.append(
                        Dependency(path, target, "call", getattr(child, "lineno", 1))
                    )


def parse_module_dependencies(tree: ast.Module, path: str) -> list[Dependency]:
    """Top-level imports of a module (helper for tests and callers)."""

    deps: list[Dependency] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            deps.extend(Dependency(path, alias.name, "import", node.lineno) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            target = "." * node.level + (node.module or "")
            deps.extend(
                Dependency(path, f"{target}:{alias.name}", "import", node.lineno)
                for alias in node.names
            )
    return deps


DEFAULT_PARSERS: tuple[ParserAdapter, ...] = (cast(ParserAdapter, PythonAstParser()),)


def parser_for(
    path: str, parsers: tuple[ParserAdapter, ...] = DEFAULT_PARSERS
) -> ParserAdapter | None:
    suffix = PurePosixPath(path).suffix.lower()
    for parser in parsers:
        if suffix in parser.suffixes:
            return parser
    return None


def safe_parse(
    parser: ParserAdapter, path: str, text: str
) -> tuple[ParseResult | None, str | None]:
    """Return ``(result, None)`` or ``(None, error)``; never raises."""

    try:
        return parser.parse(path, text), None
    except ParserError as exc:
        return None, str(exc)
    except Exception as exc:  # adapter bug: never raise on the request path
        return None, f"{type(exc).__name__}: {exc}"
