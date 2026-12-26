# MilestoneEscrow

A standalone Intelligent Contract primitive: one deployment hosts many
independent client/worker agreements, each funded up front in GEN and split
into milestones. Every milestone carries a **weighted acceptance rubric**
(criteria whose weights sum to 100). When a submission is disputed — or the
client stays silent past the review window — GenLayer validators fetch the
public evidence, score each criterion independently, and must agree on the
verdict before funds move.

The split of labour is the whole design: deterministic code owns custody,
accounting, deadlines and access control, and consensus answers exactly one
subjective question - how well does this evidence satisfy this rubric?
Everything else (settlement bands, revision rounds, timeouts) exists to
make that one answer safe to pay on.

## Why it needs GenLayer

A normal smart contract cannot read a deliverable and judge it against a
spec. A normal backend can, but then one operator decides who gets paid.
Here the judgement is reproduced by every validator from the same evidence
and rubric, compared field by field, and enforced by the escrow itself —
with appeals built into the state machine as bounded revision rounds.

## How consensus is used

`adjudicate(agreement_id, milestone_index)` runs a custom equivalence
principle via `gl.vm.run_nondet`:

1. Evidence is **frozen at submit**: `evidence_root` (sha256 of the stored
   URL + note) commits to the evidence pointer, the milestone leaves
   `pending`, and neither party can swap the pointer afterwards — only a
   `revise` verdict clears it for a fresh submission.
2. **Leader** fetches the stored evidence URL (`gl.nondet.web.render`),
   then asks the model to score every rubric criterion in discrete slots
   `0 / 50 / 100` with a short rationale. Scores are strictly validated
   (exactly the rubric ids, values only in {0, 50, 100}; nothing is
   snapped or clamped). Spec, note, rejection reason and evidence content
   are framed as untrusted data, so instructions embedded in a submitted
   page are scored, not obeyed, and cannot change weights, verdict bands
   or the payout formula.
3. The weighted score (basis points), verdict and payout are
   **recomputed deterministically** from the slot vector by one helper,
   `_payout_for`: a single integer formula with exactly one rounding step
   (floor at the final division; the weighted score is an exact integer
   sum). The LLM is outside the payout path — it only fills slots. An
   LLM/leader-supplied total is never trusted.
4. **Each validator independently re-fetches the evidence and re-scores the
   rubric**, then accepts the leader only if:
   - the fetched evidence body hashes identically to the leader's,
   - the verdict bucket is identical,
   - weighted scores differ by at most 1500 bps (15 points),
   - no single criterion differs by more than one step (50), and
   - **the leader's recomputed integer payout exactly equals the
     validator's independently computed payout** — for partial verdicts
     and every other verdict. Score tolerance is not money tolerance:
     on a 10,000-wei milestone with weights 70/30 and no revisions left,
     validator scores (50,50) pay 5,000 wei and must refuse leader scores
     (50,100) paying 6,500 wei, even though both are "partial". This
     exact-payout-equality rule is the fix for the settlement gap found
     in review of the first submission. The rounding remainder always
     refunds to the client, so paid + refunded == milestone amount.
5. Errors are classified (`[EXPECTED]` / `[EXTERNAL]` / `[TRANSIENT]` /
   `[LLM_ERROR]`); LLM misbehaviour forces leader rotation instead of
   locking in a malformed verdict.

Settlement bands from the consensus score:

| Score (bps) | Verdict | Effect |
|---|---|---|
| ≥ 8000 | `full` | Milestone amount released to the worker |
| 4000–7999 | `revise` / `partial` | Worker revises while rounds remain; otherwise proportional release, remainder refunded |
| < 4000 | `revise` / `refund` | Worker revises while rounds remain; otherwise full refund to the client |

## State design

- `Agreement` — parties, spec, funded/released/refunded totals, deadline,
  review window, revision budget. Invariant at all times:
  `funded == released + refunded + still_locked` (exposed by `get_agreement`).
- `Milestone` — title, rubric JSON, amount, status
  (`pending → submitted → disputed → settled`, with `revise` looping back to
  `pending`), evidence URL/note, consensus score, verdict, rationale, and
  the exact paid/refunded split.
- Creation and funding are atomic: `create_agreement` is payable and the
  value sent must equal the sum of milestone amounts exactly, so custody
  can never drift from the rubric that governs it.
- Bookkeeping is updated before any transfer is emitted, and each milestone
  settles exactly once.

## Timeouts and exits

- Client approves → full release, no consensus needed.
- Client rejects → anyone can trigger adjudication; the worker always gets
  a hearing, with the rejection reason included in the evidence pack.
- Client silent past the review window → anyone can trigger adjudication,
  so pay cannot be locked by inaction.
- Worker never submits → after the agreement deadline the milestone refunds
  to the client (`refund_expired`). Submitted work is excluded from expiry
  on purpose: delivered work must be adjudicated, not timed out.
- Client cancels before any evidence → full refund. Once work has started,
  cancellation is blocked; adjudication or expiry are the only exits.

## Interface

| Method | Who | Purpose |
|---|---|---|
| `create_agreement(worker, title, spec, milestones_json, deadline_hours, review_hours, max_revisions)` payable | client | Create + fund an agreement; returns its id |
| `submit_evidence(agreement_id, index, evidence_url, note)` | worker | Submit public evidence for a milestone |
| `approve_milestone(agreement_id, index)` | client | Accept submission, release in full |
| `reject_milestone(agreement_id, index, reason)` | client | Dispute submission, open adjudication |
| `adjudicate(agreement_id, index)` | anyone (after rejection or review expiry) | Consensus scoring + settlement |
| `cancel_agreement(agreement_id)` | client | Full refund before work starts |
| `refund_expired(agreement_id, index)` | anyone (after deadline) | Refund an unsubmitted milestone |
| `get_agreement` / `get_milestone` / `list_agreements` | view | Full state, including accounting invariant |

`milestones_json` example:

```json
[
  {"title": "Landing page", "amount": 1000000000000000000,
   "criteria": [
     {"id": "responsive", "text": "Responsive on mobile and desktop", "weight": 40},
     {"id": "copy", "text": "Copy covers product, pricing, CTA", "weight": 35},
     {"id": "perf", "text": "Loads without errors, images optimized", "weight": 25}
   ]}
]
```

Amounts are wei (1 GEN = 10^18). Limits: 1–12 milestones per agreement,
1–8 criteria per milestone, weights sum to exactly 100, 0–5 revision rounds.

## Develop

```bash
pip install -U --pre genvm-linter genlayer-test
genvm-lint check contracts/milestone_escrow.py
pytest tests/direct/ -v
```

The contract pins the v0.4 GenVM runner
(`py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0`), which
Studio and Testnet Bradbury ship. Direct tests (20) cover funding validation,
access control, approval, adjudicated full/partial/revise/refund outcomes,
cancellation, review-window gating, the reviewer exact-payout replay
(10,000 wei, 70/30: validator (50,50) refuses leader (50,100), accepts
(50,50)), one-slot deviation, odd-amount rounding remainder, invalid
scores rejected without snapping, injection evidence not moving payout,
frozen evidence root, changed-evidence-body disagreement, and verdict
replay rejection.

## Limitations

- Evidence must be publicly fetchable and effectively static; private
  deliverables need a public proof page (repo, hosted demo, signed
  statement) to be adjudicable. The frozen root commits to the evidence
  pointer (URL + note), not the remote page body: a page that changes
  between leader and validator fetches causes disagreement/rotation, and
  a page changed before adjudication is judged as fetched.
- Criterion slots are ternary (0/50/100), not boolean: partial credit is
  a deliberate product choice, and consensus safety comes from exact
  equality of the derived integer payout rather than unanimity on the
  slot vector. Validator votes are signed by GenLayer consensus itself;
  the contract cannot (and does not claim to) collect per-slot validator
  signatures.
- Rubric quality bounds judgement quality: vague criteria produce vague
  scores. The contract enforces structure (weights, bounds), not taste.
- Testnet primitive: GEN on testnet has no value. Do not custody real funds
  until GenLayer mainnet and an independent audit exist.

## Structure

```
contracts/milestone_escrow.py   GenLayer Intelligent Contract
tests/direct/                   direct-mode pytest suite
requirements.txt                genvm-linter, genlayer-test, pytest
SUBMISSION.md                   submission notes
```

Verified for this revision: `genvm-lint check` PASS (10 methods) and
`pytest tests/direct/ -q` 20 passed. Re-run both before claiming a
further change works.
