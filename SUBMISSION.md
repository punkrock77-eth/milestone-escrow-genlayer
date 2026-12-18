# Contribution submission — copy-paste

## Title

MilestoneEscrow: rubric-scored milestone escrow with validator adjudication

## Description

MilestoneEscrow is a standalone Intelligent Contract primitive for staged,
evidence-based payment: freelance milestones, grant tranches, bounties, or
any deliverable that is paid when work is shown to meet a spec. One
deployment hosts many independent client/worker agreements. Each agreement
is funded up front in GEN (creation and funding are atomic — the value sent
must equal the sum of milestone amounts exactly) and split into milestones,
where every milestone carries a weighted acceptance rubric: named criteria
whose weights sum to 100.

The contract draws a deliberate boundary around consensus. Deterministic
code owns custody, accounting (funded == released + refunded + still_locked
at all times), deadlines, access control and settlement. GenLayer consensus
owns exactly one subjective question: how well does the public evidence at
the submitted URL satisfy each rubric criterion?

When the client rejects a submission — or stays silent past the review
window, so pay cannot be locked by inaction — anyone can trigger
adjudication. The leader fetches the evidence and scores every criterion
0/50/100; the weighted score is then recomputed deterministically from
those per-criterion scores, never taken from the model. Each validator
independently re-fetches the same evidence and re-scores the same rubric,
accepting the leader only if the verdict bucket is identical, weighted
scores are within 15 points, and no single criterion differs by more than
one step. Evidence pages are framed as untrusted data in the prompt, so
instructions embedded in a submitted page are evaluated, not obeyed, and
LLM errors are classified so malformed verdicts force leader rotation
instead of locking in.

Settlement follows published bands: at least 80% releases the milestone in
full; 40–80% sends the worker back for a bounded revision round, or settles
proportionally with the remainder refunded once revisions are exhausted;
below 40% refunds the client after the same revision opportunity. The
client can always approve directly without consensus, cancel for a full
refund before work starts, and unsubmitted milestones refund after the
deadline — while submitted work can never be timed out, only adjudicated.

The package includes readable single-file source pinned to the v0.4 GenVM
runner, a README explaining the state design and consensus rule, and
direct-mode tests covering funding validation, access control, approval,
adjudicated full/revise/partial outcomes, cancellation, review-window
gating, and validator replay showing that a validator whose independent
scoring disagrees refuses the leader's verdict. Known limits are stated in
the README: evidence must be publicly fetchable, rubric quality bounds
judgement quality, and this is a testnet primitive not yet audited for real
funds.
