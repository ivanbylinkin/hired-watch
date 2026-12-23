"""Structural sanity checks for the layered architecture (see jobwatch/
presentation/__init__.py for the dependency rule this locks in).

Static AST-based import scanning — no import-linter dependency yet (that's
tracked separately); this is the safety net that keeps the layers honest
until that lands. Each check parses source files directly rather than
importing them, so a rule violation is caught even in a module that would
otherwise import fine.
"""
import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
PKG = ROOT / "jobwatch"


def _module_name(path: pathlib.Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _imports_of(path: pathlib.Path) -> list[str]:
    """Every name this module imports, resolved to an absolute dotted path.

    For `from X import Y, Z` this yields "X.Y" and "X.Z" (over-specific when
    Y/Z are classes/functions rather than submodules, but harmless: a
    dotted-prefix check against an allowed package prefix still matches).
    """
    tree = ast.parse(path.read_text(), filename=str(path))
    mod_parts = _module_name(path).split(".")
    pkg_parts = mod_parts if path.name == "__init__.py" else mod_parts[:-1]

    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                base = node.module or ""
            else:
                base_parts = pkg_parts[: len(pkg_parts) - node.level + 1]
                base = ".".join(base_parts + ([node.module] if node.module else []))
            out.extend(f"{base}.{alias.name}" if base else alias.name
                      for alias in node.names)
    return out


def _violations(layer_dir: str, allowed_prefixes: tuple[str, ...]) -> list[str]:
    errors = []
    for path in (PKG / layer_dir).rglob("*.py"):
        for imp in _imports_of(path):
            if imp.startswith("jobwatch.") and not imp.startswith(allowed_prefixes):
                errors.append(f"{path.relative_to(ROOT)}: imports {imp!r}")
    return errors


def test_domain_imports_nothing_from_jobwatch():
    """domain/ is the innermost layer: stdlib + typing only, no jobwatch.*
    outside itself."""
    errors = _violations("domain", ("jobwatch.domain",))
    assert not errors, "domain must not import outside jobwatch.domain:\n" + "\n".join(errors)


def test_application_imports_only_domain():
    """application/ depends on domain (Protocols/entities/errors) and its
    own siblings (_dto, _security) only — never infrastructure, container,
    or presentation."""
    errors = _violations("application", ("jobwatch.domain", "jobwatch.application"))
    assert not errors, "application must import only jobwatch.domain:\n" + "\n".join(errors)


def test_infrastructure_imports_only_domain_and_config():
    """infrastructure/ adapters depend on domain (the Protocols they
    implement), container.config (env-derived settings), and their own
    infrastructure siblings — never application, container.wiring, or
    presentation (that would invert the dependency direction: wiring
    composes infrastructure, not the reverse)."""
    errors = _violations("infrastructure", (
        "jobwatch.domain", "jobwatch.infrastructure", "jobwatch.container.config"))
    assert not errors, (
        "infrastructure must import only jobwatch.domain / "
        "jobwatch.container.config:\n" + "\n".join(errors))


def test_presentation_imports_only_application_domain_container():
    """presentation/ (routers + html renderers) may depend on application,
    domain, and container (config values + the wiring singletons routers
    resolve their use cases through — see presentation/__init__.py's
    docstring for why wiring is a deliberate exception here). It must never
    import jobwatch.infrastructure directly."""
    errors = _violations("presentation", (
        "jobwatch.application", "jobwatch.domain", "jobwatch.container",
        "jobwatch.presentation"))
    assert not errors, (
        "presentation must import only application/domain/container:\n"
        + "\n".join(errors))


def test_no_stray_top_level_modules():
    """Every old top-level facade (db.py, notify.py, emails.py, scrape.py,
    credit.py, llm.py, poller.py, score.py, tailor.py, cover.py, assist.py,
    resume_import.py, auth.py) is deleted — jobwatch/*.py should be just the
    package marker and the entrypoints (app.py = web, main.py = CLI,
    worker.py = the scheduler/poll worker for the web/worker split)."""
    top_level = {p.name for p in PKG.glob("*.py")}
    assert top_level == {"__init__.py", "app.py", "main.py", "worker.py"}, top_level
