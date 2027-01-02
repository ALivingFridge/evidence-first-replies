"""Standalone JSON entry point for the project-scoped Skill."""
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from . import table_diff, sql_checks
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import table_diff
    import sql_checks


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = p.add_subparsers(dest="command", required=True)
    methods = {"diff": table_diff, "sql": sql_checks}
    for cmd, module in methods.items():
        child = commands.add_parser(cmd, allow_abbrev=False)
        child.add_argument("--json", action="store_true", help="JSON is the default")
        module.arguments(child, lambda en, zh: en)
    args = p.parse_args()
    report, code = methods[args.command].evaluate(args)
    print(json.dumps(report, ensure_ascii=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
