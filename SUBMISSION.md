# Contribution submission — copy-paste

## Title

MilestoneEscrow: rubric-scored milestone escrow with validator adjudication

## Description (961 characters, limit 1000)

MilestoneEscrow is a standalone Intelligent Contract for staged, evidence-based payment. One deployment hosts many client/worker agreements, funded atomically in GEN and split into milestones with weighted acceptance rubrics (weights sum to 100). Deterministic code owns custody, accounting, deadlines and settlement; consensus owns one question: how well public evidence meets each criterion. Validators independently re-fetch the frozen evidence pointer, score discrete 0/50/100 slots, and must match the leader's exact integer payout — recomputed deterministically, one rounding step, remainder refunded to the client — not just the verdict bucket. This fixes the reviewed partial-settlement gap (5,000 vs 6,500 wei both passing). Evidence is untrusted data; the LLM only scores criteria, never payout. Bands: ≥80% full, 40–80% revise/proportional, <40% revise/refund. Limits: public static evidence, rubric quality bounds judgement, testnet only, unaudited.

## Evidence

- GitHub Repository: https://github.com/punkrock77-eth/milestone-escrow-genlayer
- GenLayer Explorer Contract: https://explorer-studio.genlayer.com/address/0xb9A20b07385a25b36A561652D012f153F5dF1c02

## What changed in this resubmission

The first submission was rejected for a settlement-equivalence gap: on a
disputed 10,000-wei milestone (weights 70/30, no revisions left), validator
scores (50,50) accepted leader scores (50,50) or (50,100); both partial
verdicts settled, paying the worker 5,000 or 6,500 wei. This revision
requires the leader's recomputed integer payout to exactly equal each
validator's independently computed payout, for partial and all other
verdicts, via one shared deterministic helper (`_payout_for`, single
rounding step, remainder refunded to the client). Also added: strict
0/50/100 slot validation (no snapping), frozen evidence root at submit
with leader/validator evidence-hash equality, hardened untrusted-data
framing, and regression tests replaying the reviewer's exact numbers
(validator (50,50) refuses leader (50,100), accepts (50,50)), plus
one-slot deviation, odd-amount rounding, invalid-score, injection,
changed-evidence and replay tests. 20 direct tests pass; genvm-lint PASS.

Adopted from external settlement review: frozen evidence root, discrete
slots with exact derived-payout equality, single-rounding integer
formula, LLM outside the payout path. Not adopted: boolean-only slots
(partial credit is deliberate; exact payout equality is the consensus
guard) and per-slot validator signatures (GenLayer consensus signs
validator votes; the contract cannot collect slot signatures). The frozen
root commits to the evidence pointer, not the remote page body — stated
plainly in the README limitations.
