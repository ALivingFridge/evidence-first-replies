# Contributing

Useful first contributions include a minimal synthetic document that exposes
an incorrect result, a clearer diagnostic, or a test for a previously
unsupported layout. Describe the authoritative source and the field to check.
A failed extraction should stay visible as an unknown result.

From the repository root run `python3 -IB -m unittest discover -s tests -v`.
Optional repair tests require lxml. Run them in a virtual environment with
`python3 -m pip install '.[repair]'`. Check both the source CLI and the
installed command. Submit one behavior change per pull request, with a test
that covers the failure and the corresponding valid input.

Keep grading data frozen. Use a separately named study for new results.
Use synthetic inputs only and follow [the privacy guidance](SECURITY.md).
Explain relevant AI assistance and how you checked the result.
