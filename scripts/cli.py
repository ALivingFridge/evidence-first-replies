"""One entry point for the isolated Evidence-First Replies commands."""
import argparse
from pathlib import Path
import subprocess
import sys

COMMANDS = {
    "check": ("delivery.py", "compare files against a JSON plan"),
    "chart": ("quick.py", "compare a PowerPoint chart and its workbook to CSV"),
    "form": ("quick.py", "check filled Word or PowerPoint template fields"),
    "copies": ("quick.py", "compare a directory or ZIP with an originals manifest"),
    "probe": ("ooxml_probe.py", "inspect stored Office or ZIP structure and evidence"),
}


def main():
    parser = argparse.ArgumentParser(
        prog="efr", description=__doc__,
        epilog="Use efr COMMAND --help for options. Paths default to the working directory.",
    )
    parser.add_argument("--version", action="version", version="%(prog)s 0.1.0rc1")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, (_, description) in COMMANDS.items():
        commands.add_parser(name, help=description, add_help=False)
    args = parser.parse_args(sys.argv[1:2])
    script, _ = COMMANDS[args.command]
    flags = sys.argv[1:] if script == "quick.py" else sys.argv[2:]
    return subprocess.call([sys.executable, "-I", "-B",
                            str(Path(__file__).with_name(script)), *flags])


if __name__ == "__main__":
    sys.exit(main())
