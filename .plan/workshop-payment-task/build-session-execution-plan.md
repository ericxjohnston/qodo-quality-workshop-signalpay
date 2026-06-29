# Workshop Payment Workflow Build-Session Plan

## Summary
One short build session to add `POST /payments/{payment_id}/refund` to the SignalPay API under the repo's quality gates, tests first. The session is done when the refund tests pass, `make verify` is green with no weakened gate, and a PR is open with the evidence recorded.

## Starting State
- Branch: create `feat/payment-refund` from `main` before editing.
- Current local verification: clean. `make verify` passes on the starter (Ruff clean, Pyright 0 errors, Bandit clean, 13 tests pass, Semgrep clean).
- Selected repo-local rule IDs: `PAY-001`, `PAY-002`, `PAY-003`, `PAY-004`, `PAY-005`, `PAY-006`, `PAY-007`, `PAY-009`, `PAY-010`.
- Optional Qodo rules status: not loaded. `qodo-get-rules` returned zero hosted rules (HTTP 200, key valid); repo-local rules are the source of truth.
- Key files: implement in `src/signalpay_api/app.py` (mirror `capture_payment` at `app.py:93`); tests in `tests/test_payments_api.py`; contracts already in place in `src/signalpay_api/contracts.py`.

## Implementation Skill Handoff
- Planning skill completed: `workshop-plan-from-task`.
- First implementation skill to run: **`workshop-tdd-bdd`**.
- Required implementation prompt (run this next, before any production code):
  ```text
  Use the workshop TDD/BDD skill.

  Use the plan files in .plan/workshop-payment-task/.
  Implement the refund path: POST /payments/{payment_id}/refund.
  Write the smallest failing tests first, covering one happy path and at least
  these failure paths: missing Idempotency-Key (400), missing payments:refund
  scope (403), and a same-key retry that must not emit a second event.
  Do not implement production code until the failing tests prove the behavior gap.
  ```
- Conditional skills to keep active during implementation:
  - `payment-idempotency` for idempotency key, auth-before-mutation, stable event shape, and one-outcome-per-key.
  - `workshop-failure-path-testing` for the missing-key, missing-scope, unknown-payment, and invalid-transition gates.
- Review/remediation skills:
  - `workshop-guidelines-audit` before committing or opening the PR.
  - optional `workshop-pythonic-review` for the changed Python.
  - optional `qodo-pr-resolver` only after Qodo posts PR findings.

## Execution Steps
1. Create branch `feat/payment-refund` from `main`.
2. Confirm the starter is green: `make verify`.
3. Run the `workshop-tdd-bdd` prompt from the handoff above.
4. Write failing tests in `tests/test_payments_api.py`:
   - successful refund (capture `pay_1001` first, then refund) → `200`, status `refunded`, one `payment.refunded` event;
   - retry with the same key → identical body, event count stays 1;
   - missing `Idempotency-Key` → `400`, no event;
   - missing scope (`sp_live_payments_capture`) → `403`, no mutation, no event;
   - invalid transition (`pay_1002`, pending) → `409`, no event;
   - response and event shape assertions (camelCase fields, stable event keys).
5. Run `make test` and confirm the new tests fail for the right reason (no endpoint yet).
6. Implement the smallest change: add `refund_payment` in `app.py`, mirroring `capture_payment` with operation name `"refund"`, scope `payments:refund`, event type `payment.refunded`, and the `captured -> refunded` transition guard.
7. Run targeted tests: `uv run pytest tests/test_payments_api.py -q`.
8. Run `make verify`.
9. Run `workshop-guidelines-audit` against the diff.
10. Commit with Conventional Commits: tests commit, then implementation commit.
11. Push and open a PR with `gh pr create --fill`.
12. Inspect Qodo findings; run `qodo-pr-resolver` or fix manually; re-run `make verify`.

## Test Plan
- Targeted: `uv run pytest tests/test_payments_api.py -q` (the refund cases above), red before implementation, green after.
- Full: `make verify` (Ruff, Pyright, Bandit, Pytest, Semgrep), and keep the existing capture and contract tests passing.

## Risk Checks
- Idempotency: cache key is `("refund", payment_id, idempotency_key)`; second call returns the stored deep copy; no second event.
- Auth scope: `require_principal(authorization, required_scope="payments:refund")` runs before the missing-key check, the payment lookup, and any mutation.
- Event contract: event built via `build_payment_event(event_type="payment.refunded", ...)`; keys and field names unchanged; status `refunded`.
- Static analysis: response uses `response_model=Payment, response_model_by_alias=True`; no secrets in the diff; Semgrep payment-mutation patterns pass.

## Completion Notes
- What passed:
- What was deferred:
- Which repo rules were applied:
- What Qodo found:
- Remediation:
