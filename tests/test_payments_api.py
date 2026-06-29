from fastapi.testclient import TestClient

from signalpay_api.app import app, payment_events, reset_state


def client() -> TestClient:
    reset_state()
    return TestClient(app)


def auth(token: str = "sp_live_payments_capture") -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_get_payment_returns_contract_shape() -> None:
    response = client().get("/payments/pay_1001", headers=auth("sp_live_payments_reader"))

    assert response.status_code == 200
    assert response.json() == {
        "paymentId": "pay_1001",
        "customerId": "cus_9001",
        "amount": 12500,
        "currency": "USD",
        "status": "authorized",
    }


def test_capture_requires_an_idempotency_key() -> None:
    response = client().post("/payments/pay_1001/capture", headers=auth())

    assert response.status_code == 400
    assert response.json()["detail"] == "Idempotency-Key header is required"


def test_capture_is_idempotent_and_emits_one_event() -> None:
    api = client()
    headers = auth() | {"Idempotency-Key": "cap-pay-1001-001"}

    first = api.post("/payments/pay_1001/capture", headers=headers)
    second = api.post("/payments/pay_1001/capture", headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["status"] == "captured"
    assert len(payment_events) == 1
    assert payment_events[0]["customerId"] == "cus_9001"
    assert payment_events[0]["type"] == "payment.captured"


def test_capture_requires_capture_scope() -> None:
    response = client().post(
        "/payments/pay_1001/capture",
        headers=auth("sp_live_payments_reader") | {"Idempotency-Key": "cap-denied-001"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "payments:capture scope is required"


def test_rejects_sessions_for_other_token_families() -> None:
    response = client().get(
        "/payments/pay_1001",
        headers=auth("sp_live_settlement_reader"),
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "session token is not valid for audience payments-api"


def capture_first(api: TestClient, payment_id: str = "pay_1001") -> None:
    """Move a payment to captured so a refund has a valid prior state."""
    response = api.post(
        f"/payments/{payment_id}/capture",
        headers=auth("sp_live_payments_capture") | {"Idempotency-Key": f"cap-{payment_id}-setup"},
    )
    assert response.status_code == 200


def refund_events() -> list[dict[str, object]]:
    return [event for event in payment_events if event["type"] == "payment.refunded"]


def status_of(api: TestClient, payment_id: str) -> str:
    response = api.get(f"/payments/{payment_id}", headers=auth("sp_live_payments_reader"))
    return response.json()["status"]


def test_refund_succeeds_and_emits_one_event() -> None:
    # Given a captured payment and a token with the payments:refund scope,
    # When the client refunds with a new Idempotency-Key,
    # Then the response is the refunded payment and exactly one refund event is emitted.
    api = client()
    capture_first(api)
    headers = auth("sp_live_payments_refund") | {"Idempotency-Key": "ref-pay-1001-001"}

    response = api.post("/payments/pay_1001/refund", headers=headers)

    assert response.status_code == 200
    assert response.json() == {
        "paymentId": "pay_1001",
        "customerId": "cus_9001",
        "amount": 12500,
        "currency": "USD",
        "status": "refunded",
    }
    events = refund_events()
    assert len(events) == 1
    assert events[0] == {
        "eventId": "payment.refunded:pay_1001",
        "type": "payment.refunded",
        "paymentId": "pay_1001",
        "customerId": "cus_9001",
        "amount": 12500,
        "currency": "USD",
        "status": "refunded",
    }


def test_refund_requires_an_idempotency_key() -> None:
    # Given a valid refund token but no Idempotency-Key,
    # Then the API fails closed with 400 and emits no refund event.
    api = client()
    capture_first(api)

    response = api.post("/payments/pay_1001/refund", headers=auth("sp_live_payments_refund"))

    assert response.status_code == 400
    assert response.json()["detail"] == "Idempotency-Key header is required"
    assert refund_events() == []


def test_refund_is_idempotent_and_emits_one_event() -> None:
    # Given a refund already succeeded for an idempotency key,
    # When the same operation, payment, and key are sent again,
    # Then the original response is returned and no second event is appended.
    api = client()
    capture_first(api)
    headers = auth("sp_live_payments_refund") | {"Idempotency-Key": "ref-pay-1001-002"}

    first = api.post("/payments/pay_1001/refund", headers=headers)
    second = api.post("/payments/pay_1001/refund", headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["status"] == "refunded"
    assert len(refund_events()) == 1


def test_refund_requires_refund_scope() -> None:
    # Given a token that lacks payments:refund (capture-only),
    # Then the API returns 403 before mutation and changes no state or event.
    api = client()
    capture_first(api)

    response = api.post(
        "/payments/pay_1001/refund",
        headers=auth("sp_live_payments_capture") | {"Idempotency-Key": "ref-denied-001"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "payments:refund scope is required"
    assert refund_events() == []
    assert status_of(api, "pay_1001") == "captured"


def test_refund_rejects_non_captured_payment() -> None:
    # Given a payment that was never captured (pay_1002 is pending),
    # Then refund returns 409, mutates no state, and emits no event.
    api = client()
    headers = auth("sp_live_payments_refund") | {"Idempotency-Key": "ref-pay-1002-001"}

    response = api.post("/payments/pay_1002/refund", headers=headers)

    assert response.status_code == 409
    assert refund_events() == []
    assert status_of(api, "pay_1002") == "pending"
