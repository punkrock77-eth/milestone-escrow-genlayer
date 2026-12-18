"""Direct-mode tests for MilestoneEscrow.

Direct mode runs the leader side only; validator agreement is exercised
explicitly via direct_vm.run_validator() with swapped mocks, which is the
closest local approximation of consensus disagreement.
"""

import json

CONTRACT = "contracts/milestone_escrow.py"
EVIDENCE_URL = "https://example.com/work/milestone-1"


def llm_json(obj) -> str:
    return json.dumps(obj)


def milestones(amount=1_000_000):
    return json.dumps(
        [
            {
                "title": "Landing page",
                "amount": amount,
                "criteria": [
                    {"id": "responsive", "text": "Page is responsive on mobile and desktop", "weight": 40},
                    {"id": "copy", "text": "Copy covers product, pricing and call to action", "weight": 35},
                    {"id": "perf", "text": "Page loads without errors and images are optimized", "weight": 25},
                ],
            },
            {
                "title": "Checkout flow",
                "amount": amount,
                "criteria": [
                    {"id": "payment", "text": "Payment completes end to end in test mode", "weight": 60},
                    {"id": "receipt", "text": "Buyer receives an itemized receipt", "weight": 40},
                ],
            },
        ]
    )


def create(direct_vm, direct_deploy, client, worker, max_revisions=1):
    contract = direct_deploy(CONTRACT)
    direct_vm.deal(client, 10_000_000)
    direct_vm.sender = client
    direct_vm.value = 2_000_000
    agreement_id = contract.create_agreement(
        worker,
        "Storefront build",
        "Build a small storefront: landing page first, then a working checkout flow.",
        milestones(),
        24 * 14,
        48,
        max_revisions,
    )
    direct_vm.value = 0
    return contract, agreement_id


def submit(direct_vm, contract, worker, agreement_id, index=0):
    direct_vm.sender = worker
    contract.submit_evidence(agreement_id, index, EVIDENCE_URL, "Done, see link.")


def mock_judgement(direct_vm, scores, page="Evidence page showing the finished work."):
    direct_vm.mock_web(r".*example\.com/work/.*", {"status": 200, "body": page})
    direct_vm.mock_llm(
        r".*impartial adjudicator.*",
        llm_json({"scores": scores, "rationale": "Evidence assessed against the rubric."}),
    )


def test_create_funds_atomically_and_views_agree(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract, agreement_id = create(direct_vm, direct_deploy, direct_alice, direct_bob)
    agreement = contract.get_agreement(agreement_id)
    assert agreement["status"] == "active"
    assert agreement["funded"] == "2000000"
    assert agreement["still_locked"] == "2000000"
    assert agreement["milestone_count"] == 2
    milestone = contract.get_milestone(agreement_id, 0)
    assert milestone["status"] == "pending"
    assert sum(c["weight"] for c in milestone["criteria"]) == 100
    assert contract.list_agreements() == [agreement_id]


def test_create_rejects_value_mismatch_and_bad_rubric(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract = direct_deploy(CONTRACT)
    direct_vm.deal(direct_alice, 10_000_000)
    direct_vm.sender = direct_alice
    direct_vm.value = 1_999_999  # one wei short of the milestone sum
    with direct_vm.expect_revert("must equal the sum of milestone amounts"):
        contract.create_agreement(
            direct_bob, "T", "A spec that is long enough to pass validation.",
            milestones(), 24, 24, 1,
        )
    bad = json.dumps([{"title": "M", "amount": 100, "criteria": [
        {"id": "x", "text": "Only criterion here", "weight": 90}]}])
    direct_vm.value = 100
    with direct_vm.expect_revert("weights must sum to 100"):
        contract.create_agreement(
            direct_bob, "T", "A spec that is long enough to pass validation.",
            bad, 24, 24, 1,
        )
    direct_vm.value = 0


def test_client_approval_releases_full_milestone(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract, agreement_id = create(direct_vm, direct_deploy, direct_alice, direct_bob)
    submit(direct_vm, contract, direct_bob, agreement_id)
    direct_vm.sender = direct_alice
    contract.approve_milestone(agreement_id, 0)
    milestone = contract.get_milestone(agreement_id, 0)
    assert milestone["status"] == "settled"
    assert milestone["verdict"] == "full"
    assert milestone["paid"] == "1000000"
    agreement = contract.get_agreement(agreement_id)
    assert agreement["released"] == "1000000"
    assert agreement["still_locked"] == "1000000"


def test_only_worker_submits_only_client_reviews(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie):
    contract, agreement_id = create(direct_vm, direct_deploy, direct_alice, direct_bob)
    direct_vm.sender = direct_charlie
    with direct_vm.expect_revert("only the worker"):
        contract.submit_evidence(agreement_id, 0, EVIDENCE_URL, "not mine")
    submit(direct_vm, contract, direct_bob, agreement_id)
    direct_vm.sender = direct_bob
    with direct_vm.expect_revert("only the client can approve"):
        contract.approve_milestone(agreement_id, 0)
    with direct_vm.expect_revert("only the client can reject"):
        contract.reject_milestone(agreement_id, 0, "self-rejection attempt")


def test_adjudication_full_release_after_rejection(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract, agreement_id = create(direct_vm, direct_deploy, direct_alice, direct_bob)
    submit(direct_vm, contract, direct_bob, agreement_id)
    direct_vm.sender = direct_alice
    contract.reject_milestone(agreement_id, 0, "Not convinced this is responsive.")
    mock_judgement(direct_vm, {"responsive": 100, "copy": 100, "perf": 50})
    verdict = contract.adjudicate(agreement_id, 0)
    assert verdict == "full"  # 40*100 + 35*100 + 25*50 = 8750 bps
    milestone = contract.get_milestone(agreement_id, 0)
    assert milestone["score_bps"] == 8750
    assert milestone["paid"] == "1000000"
    assert milestone["status"] == "settled"


def test_adjudication_revise_then_partial_when_revisions_exhausted(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract, agreement_id = create(direct_vm, direct_deploy, direct_alice, direct_bob, max_revisions=1)
    submit(direct_vm, contract, direct_bob, agreement_id)
    direct_vm.sender = direct_alice
    contract.reject_milestone(agreement_id, 0, "Copy is thin and images are heavy.")
    # 40*100 + 35*50 + 25*0 = 5750 bps -> revise while a round remains.
    mock_judgement(direct_vm, {"responsive": 100, "copy": 50, "perf": 0})
    assert contract.adjudicate(agreement_id, 0) == "revise"
    milestone = contract.get_milestone(agreement_id, 0)
    assert milestone["status"] == "pending"
    assert milestone["revisions_used"] == 1
    assert milestone["paid"] == "0"

    # Resubmit; same score now settles proportionally (57.5% paid).
    submit(direct_vm, contract, direct_bob, agreement_id)
    direct_vm.sender = direct_alice
    contract.reject_milestone(agreement_id, 0, "Still not fully there.")
    direct_vm.clear_mocks()
    mock_judgement(direct_vm, {"responsive": 100, "copy": 50, "perf": 0})
    assert contract.adjudicate(agreement_id, 0) == "partial"
    milestone = contract.get_milestone(agreement_id, 0)
    assert milestone["paid"] == "575000"
    assert milestone["refunded"] == "425000"
    agreement = contract.get_agreement(agreement_id)
    assert int(agreement["released"]) + int(agreement["refunded"]) + int(agreement["still_locked"]) == 2_000_000


def test_validator_disagrees_when_its_own_scoring_differs(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract, agreement_id = create(direct_vm, direct_deploy, direct_alice, direct_bob)
    submit(direct_vm, contract, direct_bob, agreement_id)
    direct_vm.sender = direct_alice
    contract.reject_milestone(agreement_id, 0, "Disputed.")
    mock_judgement(direct_vm, {"responsive": 100, "copy": 100, "perf": 100})
    assert contract.adjudicate(agreement_id, 0) == "full"
    # Replay the captured validator against evidence that scores as failing:
    # it must refuse the leader's "full" verdict.
    direct_vm.clear_mocks()
    mock_judgement(direct_vm, {"responsive": 0, "copy": 0, "perf": 0},
                   page="Empty page, nothing delivered.")
    assert direct_vm.run_validator() is False
    # And it must accept when its independent scoring matches the leader's.
    direct_vm.clear_mocks()
    mock_judgement(direct_vm, {"responsive": 100, "copy": 100, "perf": 50})
    assert direct_vm.run_validator() is True


def test_cancel_before_work_refunds_everything(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract, agreement_id = create(direct_vm, direct_deploy, direct_alice, direct_bob)
    direct_vm.sender = direct_alice
    contract.cancel_agreement(agreement_id)
    agreement = contract.get_agreement(agreement_id)
    assert agreement["status"] == "cancelled"
    assert agreement["refunded"] == "2000000"
    assert agreement["still_locked"] == "0"


def test_cancel_blocked_once_evidence_submitted(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract, agreement_id = create(direct_vm, direct_deploy, direct_alice, direct_bob)
    submit(direct_vm, contract, direct_bob, agreement_id)
    direct_vm.sender = direct_alice
    with direct_vm.expect_revert("work has started"):
        contract.cancel_agreement(agreement_id)


def test_adjudicate_blocked_during_review_window(direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie):
    contract, agreement_id = create(direct_vm, direct_deploy, direct_alice, direct_bob)
    submit(direct_vm, contract, direct_bob, agreement_id)
    direct_vm.sender = direct_charlie
    with direct_vm.expect_revert("review window still open"):
        contract.adjudicate(agreement_id, 0)
