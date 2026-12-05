"""List backend modules the running app can never import, and the tests that still import them.

Roots are the production entry point `backend.api` (uvicorn)
and every module of `backend.vsf`. The closure follows static imports, including relative ones;
the backend has no dynamic imports. `--check` exits 1 while any dead module remains.
"""

import argparse
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
ROOTS = ("backend.api",)


def module_name(path: Path) -> str:
    parts = path.relative_to(ROOT).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def backend_modules() -> dict[str, Path]:
    return {module_name(path): path for path in BACKEND.rglob("*.py") if "__pycache__" not in path.parts}


def imports_of(path: Path, name: str, known: dict[str, Path]) -> set[str]:
    package = name if path.name == "__init__.py" else name.rpartition(".")[0]
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(), str(path))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                base = base[: len(base) - (node.level - 1)]
                target = ".".join([*base, node.module] if node.module else base)
            else:
                target = node.module or ""
            found.add(target)
            # `from pkg import mod` imports a submodule when one exists by that name.
            found.update(f"{target}.{alias.name}" for alias in node.names)
    resolved = set()
    for candidate in found:
        # Importing a.b.c also imports packages a and a.b.
        parts = candidate.split(".")
        resolved.update(".".join(parts[:i]) for i in range(1, len(parts) + 1))
    return {module for module in resolved if module in known}


def closure(known: dict[str, Path], roots: list[str]) -> set[str]:
    seen: set[str] = set()
    pending = [root for root in roots if root in known]
    while pending:
        module = pending.pop()
        if module in seen:
            continue
        seen.add(module)
        pending.extend(imports_of(known[module], module, known) - seen)
    return seen


def orphan_tests(dead: set[str], known: dict[str, Path]) -> dict[str, list[str]]:
    orphans = {}
    for path in sorted((ROOT / "tests").rglob("*.py")):
        name = module_name(path)
        uses = sorted(imports_of(path, name, known) & dead)
        if uses:
            orphans[str(path.relative_to(ROOT))] = uses
    return orphans


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="exit 1 while any dead backend module remains")
    args = parser.parse_args()
    known = backend_modules()
    roots = [*ROOTS, *(name for name in known if name == "backend.vsf" or name.startswith("backend.vsf."))]
    live = closure(known, roots)
    dead = set(known) - live
    for module in sorted(dead):
        print(f"dead module: {known[module].relative_to(ROOT)}")
    for test, uses in orphan_tests(dead, known).items():
        print(f"test imports dead modules: {test}: {', '.join(uses)}")
    if not dead:
        print("no dead backend modules")
    return 1 if args.check and dead else 0


if __name__ == "__main__":
    sys.exit(main())
