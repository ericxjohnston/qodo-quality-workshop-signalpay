# Workshop Payment Workflow Plan

## Summary
Add a refund workflow to the SignalPay payments API while preserving every payment safety guarantee the repo already enforces for capture.

Chosen path: **refund** (the task allows refund or capture-retry; pick one). Refund is the right choice here because the codebase is already scaffolded for it but the endpoint does not exist yet:
- `contracts.py` already lists `"refunded"` in `PaymentStatus` and `"payment.refunded"` in `PaymentEventType`.
- `contracts.py` already defines the `sp_live_payments_refund` token with the `payments:refund` scope.
- `app.py` has a `capture_payment` endpoint (`app.py:93`) that is the exact template to mirror, and a shared `idempotency_results` cache keyed by `(operation, payment_id, idempotency_key)`.

The new endpoint is `POST /payments/{payment_id}/refund`. The teaching value is that this is a payment mutation with production-shaped risk: a wrong move can emit a duplicate event, skip the auth check, drift the JSON contract, or mutate state on a retry. The point is to make the agent work inside the quality system before writing code, not to ship a large feature.

## Selected Repo-Local Rule IDs
From the "Add refund workflow" row of the matrix in `rules/README.md`:

- `PAY-001` — the refund endpoint mutates state, so it must reject any request missing an `Idempotency-Key` with `400` before changing anything.
- `PAY-002` — validate the bearer token and the `payments:refund` scope before any mutation, idempotency write, or event. A wrong-scope token changes no state.
- `PAY-003` — the idempotency cache key must be `("refund", payment_id, idempotency_key)` so a refund retry can never replay a capture result.
- `PAY-004` — a repeated refund with the same key returns the first response and emits no second event.
- `PAY-005` — the response stays camelCase (`paymentId`, `customerId`) via `response_model=Payment, response_model_by_alias=True`.
- `PAY-006` — the refund event is built with `build_payment_event(event_type="payment.refunded", ...)` and keeps the stable keys `eventId, type, paymentId, customerId, amount, currency, status`.
- `PAY-007` — this is a behavior change: write success and failure-path tests first.
- `PAY-009` — done means `make verify` passes with no gate weakened.
- `PAY-010` — refund introduces the `captured -> refunded` transition; it must be explicit and tested (and `"refunded"` already exists in the `PaymentStatus` type).

`PAY-008` is not selected for the feature code: it governs credential handling, which was the setup step. Keep honoring it (no secrets in the diff).

## Optional Qodo Rule Status
- Loaded: **no**. The `qodo-get-rules` call during setup succeeded (HTTP 200, key valid) but the Qodo portal returns zero hosted rules for this repo scope and org-wide.
- Action: proceed on the repo-local `PAY-*` rules as the source of truth. Re-run `qodo-get-rules` later if rules get hosted; treat any result as enrichment, not a gate.

## Skill Routing
- Planning skill used: `workshop-plan-from-task` (this step).
- Implementation entry skill: **`workshop-tdd-bdd`** (run first, before any production code).
- Conditional implementation skills, kept active during the build:
  - `payment-idempotency` because refund is a payment mutation path (idempotency key, auth-before-mutation, stable event shape, one outcome per key).
  - `workshop-failure-path-testing` because missing key, missing scope, unknown payment, and invalid transition must fail closed and prove no state or event changed.
- Pre-PR review skills:
  - `workshop-guidelines-audit` before committing or opening the PR.
  - optional `workshop-pythonic-review` for the changed Python.
- Post-review skill: optional `qodo-pr-resolver`, only after Qodo posts PR findings.
- Exact next prompt after planning (the TDD handoff):
  ```text
  Use the workshop TDD/BDD skill.

  Use the plan files in .plan/workshop-payment-task/.
  Implement the refund path: POST /payments/{payment_id}/refund.
  Write the smallest failing tests first, covering one happy path and at least
  these failure paths: missing Idempotency-Key (400), missing payments:refund
  scope (403), and a same-key retry that must not emit a second event.
  Do not implement production code until the failing tests prove the behavior gap.
  ```
- Local verification gates: `make lint`, `make typecheck`, `make security`, `make test`, `make semgrep`, `make verify`.

## Scope
In scope:
- One new endpoint `POST /payments/{payment_id}/refund` in `src/signalpay_api/app.py`, mirroring `capture_payment`.
- Behavior tests in `tests/test_payments_api.py` written before the endpoint.
- The explicit `captured -> refunded` transition rule.

Out of scope:
- Database persistence (state stays in the in-memory `payments` dict).
- Frontend dashboard (the UI is FastAPI `/docs`).
- External payment processor integration.
- Docker, deployment, or CI changes beyond what already exists.
- Capture-retry work (the other task path; not both).

## Behavior Scenarios (Given / When / Then)
1. Successful refund
   - Given a captured payment and a token with the `payments:refund` scope,
   - When the client calls refund with a new `Idempotency-Key`,
   - Then the response status is `refunded`, the body is camelCase, and exactly one `payment.refunded` event is emitted.
2. Idempotent retry
   - Given a refund already succeeded for an idempotency key,
   - When the same operation, payment ID, and key are sent again,
   - Then the original response is returned and no second event is appended.
3. Missing idempotency key
   - Given a valid refund token,
   - When the client calls refund without an `Idempotency-Key` header,
   - Then the API returns `400`, mutates no state, and emits no event.
4. Missing scope
   - Given a token that lacks `payments:refund` (for example `sp_live_payments_capture`),
   - When the client calls refund,
   - Then the API returns `403` before mutation, and no state or event changes.
5. Invalid transition
   - Given a payment that is not `captured` (for example `pay_1002`, `pending`),
   - When the client calls refund,
   - Then the API returns `409`, mutates no state, and emits no event.

## Rule-Driven Test Expectations
- `PAY-001` → test: missing `Idempotency-Key` returns `400`; `payment_events` stays empty.
- `PAY-002` → test: `sp_live_payments_capture` token (no refund scope) returns `403`; payment status unchanged; no event.
- `PAY-003` → test: a capture and a refund using the same idempotency key string do not collide, because the cache key includes the operation name.
- `PAY-004` → test: second refund with the same key returns an identical body and `len(payment_events)` stays `1`.
- `PAY-005` → test: response JSON contains `paymentId` and `customerId` (camelCase), not snake_case.
- `PAY-006` → test: the emitted event equals the `build_payment_event` shape with `type == "payment.refunded"` and `status == "refunded"`, keys exactly `eventId, type, paymentId, customerId, amount, currency, status`.
- `PAY-007` → all of the above are written before the endpoint and fail first.
- `PAY-010` → test: refunding a non-captured payment returns `409`; refunding a captured payment moves status `captured -> refunded`.

## Verification Gates
- `make lint` (Ruff)
- `make typecheck` (Pyright)
- `make security` (Bandit)
- `make test` (Pytest, including the new refund tests)
- `make semgrep` (workshop payment-mutation patterns)
- `make verify` (full ladder)
- `workshop-guidelines-audit` against the diff
- Qodo PR review (or the documented fallback if review is unavailable)

## Failure and Recovery Rules
- Fail closed before any mutation: auth/scope check, then idempotency-key presence, then payment existence, then transition validity. Order matters so a bad request never mutates state or emits an event.
- Recovery messages should guide the caller:
  - `400` — "Idempotency-Key header is required" (mirror the capture message).
  - `401` — "Bearer session token is required" / "unknown session token".
  - `403` — "payments:refund scope is required".
  - `404` — "payment not found".
  - `409` — a clear message that only captured payments can be refunded.
- Store a deep copy of the response in `idempotency_results` so a later mutation cannot alter a cached result (mirror `capture_payment`).

## Commit Plan
- `test(payments): add failing refund workflow behavior tests`
- `feat(payments): add refund endpoint preserving idempotency and auth`
- `docs(payments): record refund plan and verification evidence` (if plan/notes change)

Use Conventional Commits (enforced by the commit-msg hook). Keep tests in their own commit so the red-then-green story is visible.

## Definition of Done
- Refund tests cover the happy path and the failure paths above, and they failed before the endpoint existed.
- `make verify` passes with no gate disabled or weakened (`PAY-009`).
- The diff contains no secrets (`PAY-008` still honored).
- A PR is open with the selected rules, the optional-Qodo status, and the verification evidence written down.
- Qodo findings are fixed or explicitly deferred with rationale, or the documented fallback path is recorded if review is unavailable.

## Assumptions
- Refund is allowed only from `captured`. This is a design decision to make `PAY-010` concrete and testable; a reviewer may challenge whether `authorized` should also be refundable. If the team disagrees, adjust the transition test and the `409` branch together.
- The successful-refund test will first capture `pay_1001` (which starts `authorized`) so a captured payment exists to refund, since the seed data has no `captured` payment.
- In-memory state is reset between tests via `reset_state()`, matching the existing test suite.
- The `payments:refund` scope and the `sp_live_payments_refund` token already exist in `contracts.py`, so no auth wiring changes are needed.
