"""Local-only data reset. Deliberately not importable from the HTTP API package."""

import argparse
from collections.abc import Callable, Mapping, Sequence

from claim_validator.config import Settings
from claim_validator.storage import RemovalScope, SqliteRepository


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claim-reset",
        description="Remove ingested policies and claims from the local database.",
    )
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--all", dest="scope", action="store_const", const=RemovalScope.ALL)
    scope.add_argument(
        "--policies", dest="scope", action="store_const", const=RemovalScope.POLICIES
    )
    scope.add_argument("--claims", dest="scope", action="store_const", const=RemovalScope.CLAIMS)
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    ask: Callable[[str], str] = input,
    out: Callable[[str], None] = print,
) -> int:
    args = _parser().parse_args(argv)
    path = Settings.from_env(env).db_path
    if not path.exists():
        out(f"No database at {path}; nothing to remove.")
        return 0
    repository = SqliteRepository(path)
    scope: RemovalScope = args.scope
    counts = repository.count(scope)
    if not args.yes:
        out(f"This will remove {counts.policies} policies and {counts.claims} claims from {path}.")
        if ask("Proceed? [y/N] ").strip().lower() != "y":
            out("Aborted; nothing was removed.")
            return 1
    removed = repository.remove(scope)
    out(f"Removed {removed.policies} policies, {removed.claims} claims")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
