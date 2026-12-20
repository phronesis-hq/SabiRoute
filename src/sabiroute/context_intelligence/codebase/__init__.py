"""SCIE-09 codebase intelligence package."""

from .index import (
    CodeIndex,
    FileRecord,
    FileSearchResult,
    MapResult,
    SymbolMatch,
    SymbolSearchResult,
)
from .parser import (
    DEFAULT_PARSERS,
    Dependency,
    ParserAdapter,
    ParserError,
    ParseResult,
    PythonAstParser,
    Symbol,
    parser_for,
    safe_parse,
)
from .render import (
    render_file_hits,
    render_full_snapshot,
    render_symbol_block,
    render_symbols,
)
from .service import CodebaseIntelligenceService, CodebaseOutcome

__all__ = [
    "CodeIndex",
    "CodebaseIntelligenceService",
    "CodebaseOutcome",
    "DEFAULT_PARSERS",
    "Dependency",
    "FileRecord",
    "FileSearchResult",
    "MapResult",
    "ParseResult",
    "ParserAdapter",
    "ParserError",
    "PythonAstParser",
    "Symbol",
    "SymbolMatch",
    "SymbolSearchResult",
    "parser_for",
    "render_file_hits",
    "render_full_snapshot",
    "render_symbol_block",
    "render_symbols",
    "safe_parse",
]
