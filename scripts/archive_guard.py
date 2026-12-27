"""Bounded, read-only ZIP access for the course submission checker."""

from io import BytesIO
import re
import stat
import struct
import unicodedata
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
import zlib

MIB = 1024 * 1024
MAX_ZIP_BYTES = 32 * MIB
MAX_MEMBER_BYTES = 16 * MIB
MAX_TOTAL_BYTES = 96 * MIB
MAX_CENTRAL_BYTES = 1 * MIB
MAX_RATIO = 250
MAX_ZIP_ENTRIES = 256
MAX_OFFICE_ENTRIES = 512
# A large template may contribute hundreds of layout/relationship pairs.
# The wider allowance only applies to the presentation, never its spreadsheets.
MAX_PPTX_ENTRIES = 1024
EOCD = struct.Struct("<4sHHHHIIH")


class ArchiveIssue(Exception):
    def __init__(self, level, code, message, *, limit_info=None):
        super().__init__(message)
        self.level = level
        self.code = code
        self.message = message
        self.limit_info = limit_info


def safe_path(name, directory=False):
    """Check exact ZIP paths without normalizing the user-approved spelling."""
    if directory:
        name = name.removesuffix("/")
    if (
        not name or len(name) > 512 or "\\" in name or
        re.match(r"^[A-Za-z]:", name) or
        any(ord(c) < 32 or ord(c) == 127 for c in name) or
        any(part in ("", ".", "..") for part in name.split("/"))
    ):
        raise ArchiveIssue("failure", "unsafe_member_path", "Member name is unsafe or ambiguous.")
    return name


def central_count(data, maximum):
    if len(data) > MAX_ZIP_BYTES:
        raise ArchiveIssue("unknown", "zip_size_limit", "ZIP exceeds the compressed size limit.")
    end = len(data)
    marker = b"PK\x05\x06"
    start = max(0, end - EOCD.size - 65535)
    pos = data.rfind(marker, start)
    if pos == -1 or end - pos < EOCD.size:
        raise ArchiveIssue("failure", "invalid_zip", "ZIP end-of-directory record is missing.")
    _, disk, dirname_disk, on_disk, count, size, offset, comment = EOCD.unpack_from(data, pos)
    if pos + EOCD.size + comment != end:
        raise ArchiveIssue("failure", "invalid_zip", "ZIP end-of-directory record is inconsistent.")
    if disk or dirname_disk or on_disk != count or count == 0xFFFF or size == 0xFFFFFFFF or offset == 0xFFFFFFFF:
        raise ArchiveIssue("unknown", "unsupported_zip_layout", "Split or ZIP64 directory layout needs manual review.")
    for unit, actual, limit in (("entries", count, maximum), ("bytes", size, MAX_CENTRAL_BYTES)):
        if actual > limit:
            raise ArchiveIssue(
                "unknown", "zip_directory_limit",
                f"ZIP directory has {actual} {unit} (limit {limit}).",
                limit_info={"unit": unit, "actual": actual, "maximum": limit},
            )
    if offset + size != pos:
        raise ArchiveIssue("failure", "invalid_zip", "ZIP central directory offset is inconsistent.")
    return count


class CheckedZip:
    def __init__(self, data, *, nested=False, office_kind=None):
        self.members = {}
        maximum = MAX_ZIP_ENTRIES
        if office_kind == "pptx":
            maximum = MAX_PPTX_ENTRIES
        elif nested or office_kind in ("docx", "xlsx"):
            maximum = MAX_OFFICE_ENTRIES
        count = central_count(data, maximum)
        try:
            self.archive = ZipFile(BytesIO(data))
        except (BadZipFile, ValueError, UnicodeError) as error:
            raise ArchiveIssue("failure", "invalid_zip", "ZIP central directory cannot be parsed.") from error
        try:
            self._catalog(count)
        except BaseException:
            self.archive.close()
            raise

    def _catalog(self, expected):
        entries = self.archive.infolist()
        if len(entries) != expected:
            raise ArchiveIssue("failure", "invalid_zip", "ZIP member count disagrees with the directory.")
        names = {}
        files = set()
        size = 0
        for info in entries:
            name = safe_path(info.orig_filename, info.is_dir())
            key = unicodedata.normalize("NFC", name).casefold()
            if key in names:
                raise ArchiveIssue("failure", "duplicate_member", f"Duplicate or case-ambiguous member: {name}")
            names[key] = name
            mode = stat.S_IFMT(info.external_attr >> 16) if info.create_system == 3 else 0
            wanted = stat.S_IFDIR if info.is_dir() else stat.S_IFREG
            if mode not in (0, wanted):
                raise ArchiveIssue("failure", "special_member", f"Non-regular member: {name}")
            if info.is_dir():
                continue
            files.add(key)
            size += info.file_size
            self.members[name] = info
        for key in names:
            parts = key.split("/")
            if any("/".join(parts[:n]) in files for n in range(1, len(parts))):
                raise ArchiveIssue("failure", "member_path_collision", "A file collides with an archive directory.")
        if size > MAX_TOTAL_BYTES:
            raise ArchiveIssue("unknown", "zip_total_limit", "Declared expanded size exceeds the aggregate limit.")

    def read(self, name, limit=None):
        info = self.members[name]
        limit = MAX_MEMBER_BYTES if limit is None else min(limit, MAX_MEMBER_BYTES)
        if info.file_size > limit or (
            info.file_size > 64 * 1024 and info.file_size > MAX_RATIO * max(info.compress_size, 1)
        ):
            raise ArchiveIssue("unknown", "member_limit", "Member exceeds the size or compression ratio limit.")
        if info.flag_bits & 1:
            raise ArchiveIssue("unknown", "encrypted_member", "Encrypted member could not be checked.")
        if info.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
            raise ArchiveIssue("unknown", "unsupported_compression", "Compression is outside the supported set.")
        try:
            with self.archive.open(info) as stream:
                data = stream.read(limit + 1)
                if len(data) > limit or stream.read(1):
                    raise ArchiveIssue("unknown", "member_limit", "Expanded member exceeds the size limit.")
                if len(data) != info.file_size:
                    raise ArchiveIssue("failure", "corrupt_member", "Expanded data length disagrees with the ZIP directory.")
                return data
        except (BadZipFile, EOFError, ValueError, RuntimeError, NotImplementedError, zlib.error) as error:
            raise ArchiveIssue("failure", "corrupt_member", "Member failed local header, decompression or CRC validation.") from error

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.archive.close()
