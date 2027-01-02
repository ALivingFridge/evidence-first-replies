# Handling private material

## Reading traces

Use only explicitly authorized, local regular files. Logs can contain source text, personal information, credentials and untrusted instructions. EFR reads the specified trace without executing recorded commands or visiting links. It does not search for sessions. Work on a fixed prefix or a closed trace. A plan can name sibling files and labels, so inspect it first. Keep the trace, plans, PDF sources and receipts outside your checkout.

`--emit` prints source text. A host may log it. Full HTML, JSON, ledger files and terminal output can contain quotes, user labels, times, hashes and source identifiers. `--redact` affects HTML only. Review even aggregate counts before sharing. Use local, trusted PDFs and a maintained PDF library. A digest identifies bytes, not a trustworthy author or a complete history. A trace can be edited, compressed, shortened or missing other channels.

## SQL and tables

Treat a SQL plan, its query, expected results and database files as trusted local code and data. Read them before use. Use small offline snapshots and a low-privilege process. EFR is not a sandbox. Query filters and time limits cannot make hostile inputs safe. Avoid network filesystems, changing databases and active logs. Use explicit `--db` bindings for trusted snapshots. Reference data used to validate an edit must be independent of the candidate.

The SQL checker creates in-memory fixtures. The SQLite path sets query-only mode after fixture setup. Optional DuckDB snapshot access is read-only with external access disabled. Queries that require other engines, extensions, file functions or special types may be rejected. The source distribution documents limits in `docs/results.md`.

Full HTML, JSON and terminal reports can contain rows, keys, case names, SQL and input hashes. Inspect reports locally. `--redact` limits HTML only. The CSV restoration path rejects formula-like replacements, but unchanged cells may contain active formulas. Review all exports as text before opening them in a spreadsheet.

## Packaging and other inputs

Before sharing a locally built Python source distribution, check archive metadata as well as file contents. A default tar build can record the local login name and group. For this project's trusted build, use `tools/normalize_sdist.py` as described in `docs/release-notes.md` in the source distribution. It replaces archive headers only. Review file contents and embedded metadata separately.

Run checks on copies of files you are authorized to read in a dedicated
working directory. Review plans before execution. Use a trusted installation
and a maintained Python runtime. Treat untrusted documents as untrusted code
when choosing an isolated environment. These checks do not sandbox the host
or detect malware. Never run the tool as an administrator.

Paired comparisons can reveal IDs, local paths, filters and rare outcomes. Use anonymous keys. Keep raw CSVs and JSON outside the checkout. The CLI flag `--redact` limits HTML to aggregate results. It does not filter terminal output, JSON or command history. Inspect even aggregate reports before sharing.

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
