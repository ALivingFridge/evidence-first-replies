# Handling private material

Run checks on copies of files you are authorized to read in a dedicated
working directory. Review plans before execution. Use a trusted installation
and a maintained Python runtime. Treat untrusted documents as untrusted code
when choosing an isolated environment. These checks do not sandbox the host
or detect malware. Never run the tool as an administrator.

Input paths in a plan are relative to the chosen root. The plan itself, probe
paths and explicit output paths are separate command-line arguments. Use a
stable directory without concurrent writers. Keep originals and credentials
out of the checkout. Archive limits are in [archive_guard.py](scripts/archive_guard.py).
Large, complex, encrypted or unsupported packages may require manual review.

The directory budget is 1,024 entries for a PPTX, 512 for a DOCX or
XLSX (including an embedded workbook), and 256 for a delivery ZIP.
PPTX files inside a delivery use the same presentation budget. It counts
internal parts and directory entries regardless of slide count. Each archive still has
a 1 MiB central directory limit, a 32 MiB input limit and a 96 MiB
declared expansion limit. The 16 MiB per-member read limit, compression
ratio checks and embedded Office budgets still apply. A limit leaves
the affected content unverified.

JSON output and full HTML may reveal document contents, file names and hashes.
`--redact` limits the HTML receipt only. A repaired copy retains unrelated
document contents, embedded files and metadata. Inspect it before sharing.
Avoid editing signed or legally sensitive documents.

Use the repository's private vulnerability reporting option if enabled.
Otherwise request a private contact channel without disclosing sensitive
details. Do not attach private files to public issues.

The installed demo uses three bundled synthetic files. Its data are pinned to
the release. A real check should use independent input records. Use a new HTML
path without symlink parents. Redaction only controls the HTML report, never
terminal output, machine-readable output or the contents of a saved copy.
