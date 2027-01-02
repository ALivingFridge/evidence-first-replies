"""Remove host ownership and time metadata from a trusted local Python sdist."""

import argparse
import gzip
import io
from pathlib import Path, PurePosixPath
import tarfile


def normalize(source: Path, destination: Path):
    # Recreate entries from a small allowlist. Copying TarInfo would retain
    # user, group, extended timestamps and vendor-specific PAX attributes.
    stream = io.BytesIO()
    seen = set()
    with tarfile.open(source, "r:gz") as original, gzip.GzipFile(
        fileobj=stream, mode="wb", filename="", mtime=0
    ) as gz, tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as clean:
        for member in original:
            path = PurePosixPath(member.name)
            if (not path.parts or path.is_absolute() or ".." in path.parts
                    or path in seen or not (member.isdir() or member.isreg())):
                raise ValueError("Expected regular files and directories with unique relative paths.")
            seen.add(path)
            item = tarfile.TarInfo(path.as_posix())
            item.type = tarfile.DIRTYPE if member.isdir() else tarfile.REGTYPE
            item.mode = 0o755 if member.isdir() or member.mode & 0o111 else 0o644
            item.size = 0 if member.isdir() else member.size
            clean.addfile(item, original.extractfile(member) if member.isreg() else None)
    if not seen:
        raise ValueError("No archive members.")
    with destination.open("xb") as output:
        output.write(stream.getvalue())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path, help="new .tar.gz path")
    args = parser.parse_args()
    normalize(args.source, args.destination)
