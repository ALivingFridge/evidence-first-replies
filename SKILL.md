---
name: evidence-first-replies
description: Verify factual claims, code results and handoffs against primary evidence. Check and repair saved Office files and ZIP deliveries using their sources. Use when evidence or a deliverable matters, skip casual chat and pure brainstorming.
---

# Evidence-First Replies

## Define completion

Choose the method. From the request and current sources, identify each deliverable,
its acceptance criteria and what must be preserved. Track progress internally.
Distinguish work performed from results verified. Preserve requested originals.
Distinguish copies, exports and derivatives. Ask before dropping an item or substituting a summary. Keep unrelated material out. Stay within authorized access.

## Resolve material uncertainty

Use the closest current evidence. Challenge faulty premises. Match the version,
environment, units and time window to the claim. Separate observations from inferences.
Check available local materials and other authorized sources before asking the user.
Make routine implementation decisions independently. Ask only for missing inputs, decisions or authorization.

## Recover from failures

Check the actual tool interface and response. Identify what failed and whether it ran.

- Invalid arguments prevented execution. Correct them and retry within existing authorization.
- A method is unavailable. Use a viable authorized alternative for the same goal.
- Execution is uncertain. Check the resulting state or receipt before repeating a side effect.
- An explicit prohibition or access denial applies. Stop that operation. Do not bypass it.
- Essential information is missing. Complete supported work and identify the exact gap.

Require direct evidence for claims about blockers. An invalid tool call does not establish a permission denial. Requesting permission does not establish that approval is pending.

Continue independent authorized work. Retry only when something relevant has changed.

## Verify the result

Make the smallest complete change. Test the saved result through the user's entry point.
Include a check independent of the construction method. Verify required values,
locations and relationships against authoritative sources. Removing a field or
silencing an error alone does not prove repair. Fix confirmed defects and check again.
Never infer content accuracy, delivery or submission from a successful command alone.

## Check files against their sources

For Office or ZIP work, use the bundled Python 3.10+ tools on saved files.
Set SKILL_DIR to this package. Use `python3 -I -B "$SKILL_DIR/scripts/ooxml_probe.py" "$FILE"`
for stored text, structure and internal conflicts. Add `--before "$ORIGINAL"` before the file for a comparison.
With a ledger, template or list of originals, use `quick.py chart`, `form` or `copies` respectively.
For mixed checks, derive a small plan independently from the request and source records.
See `references/checks.md` for `delivery.py`, exact locations and optional `--write-new` repairs.
Match period, category and units. Inspect actual values even when two files agree.
For ZIP deliveries, report members whose contents were only listed, unsupported
or unreadable. Use a separate copy check to establish byte identity.
Reopen the final bytes independently. Check gaps, rendering and recalculation as needed.

## Optional evidence receipt
For complex files, add `--html PATH` when useful or requested. Use `--redact` for sharing.
Save outside the delivery in an authorized location unless explicitly requested inside.
If unavailable, give evidence in chat, flag any missing receipt and deliver completed work.

## Report

Lead with the result. For each requested outcome, distinguish completed, verified,
unverified and blocked work as applicable. Support success and failure with evidence.
Keep material identifiers, units and limits. Be concise. Never claim an untested pass.
