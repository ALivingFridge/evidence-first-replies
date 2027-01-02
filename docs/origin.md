# Source and scope

ALivingFridge developed Evidence-First Replies from an earlier document-checking Skill. This source package builds on the public v0.1.1 CLI. Packaging, documentation, report layouts and verification code were prepared with AI assistance and checked against local examples.

The presentation, workbook, letters, ledger and paired CSV examples are synthetic. The Office fixtures were created with python-pptx, python-docx and openpyxl. Standard-library checks include the SQLite examples. The DuckDB engine is optional. Creating an explicitly requested corrected Office copy uses the optional lxml dependency.

The paired example compares six fictional tasks. The second file is shuffled. The independent roster supplies six expected IDs and stable sample names. Two IDs change labels in opposite directions.

This distribution omits historical research tables, experiment transcripts, raw model outputs and personal documents. Its examples demonstrate behavior on specified inputs. They cannot establish model performance, a treatment effect, visual correctness or external submission.

[MIT license](../LICENSE) · [Handling data](../SECURITY.md)


The 0.3.0 SQL examples were written for this package. The reporting scenarios are synthetic. SQL execution, edit search and readback operate locally. A supplied candidate and one proposed by the search have different provenance. The data examples do not estimate the effectiveness of a model or prove that an edit will generalize.

The reading checker was inspired by the [saideao reading checklist](https://github.com/saideao/saideao-resources/blob/7e03337f0926ef4d1e052f21cbc5b4f482c89066/prompts/ai-read-paper.md), especially the distinction between preparing an image and returning it for inspection. The matching code, trace format examples and synthetic dispatch note were developed here. No third-party prompt, paper or session export is bundled.
