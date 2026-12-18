from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.utils.security import create_access_token
from backend.tests.conftest import USE_MOCK, login


def iso(dt):
    return dt.isoformat()


@pytest.fixture(scope="module")
def setup_data(client):
    op = login(client, "op@test.com")
    r = client.post("/parking", headers=op, json={"parking_name": "Test Parking", "city": "Mysuru",
                                                   "longitude": 76.619, "latitude": 12.2958,
                                                   "price_per_hour": 20, "create_slots": 5})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    slots = client.get(f"/parking-slots/parking/{pid}").json()
    client.post("/auth/register", json={"name": "Ravi", "email": "ravi@test.com", "password": "Ravi@123"})
    user = login(client, "ravi@test.com", "Ravi@123")
    return {"op": op, "user": user, "pid": pid, "slots": slots}


def test_home_and_health(client):
    assert client.get("/").status_code == 200
    h = client.get("/health").json()
    assert h["status"] == "ok"


def test_register_duplicate_and_bad_password(client, setup_data):
    r = client.post("/auth/register", json={"name": "Ravi", "email": "ravi@test.com", "password": "Ravi@123"})
    assert r.status_code == 409
    r = client.post("/auth/login", json={"email": "ravi@test.com", "password": "wrong"})
    assert r.status_code == 401


def test_invalid_and_expired_token(client, setup_data):
    assert client.get("/users/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    me = client.get("/users/me", headers=setup_data["user"]).json()
    expired = create_access_token(me["id"], "user", minutes=-1)
    r = client.get("/users/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401 and "expired" in r.json()["detail"].lower()


def test_role_checks(client, setup_data):
    r = client.post("/parking", headers=setup_data["user"], json={"parking_name": "X", "city": "Y", "longitude": 1,
                                                                  "latitude": 1, "price_per_hour": 10})
    assert r.status_code == 403
    assert client.get("/admin/analytics", headers=setup_data["user"]).status_code == 403
    sid = setup_data["slots"][4]["id"]
    assert client.patch(f"/parking-slots/{sid}/status", json={"status": "occupied"}).status_code == 401
    r = client.patch(f"/parking-slots/{sid}/status", headers=setup_data["op"], json={"status": "occupied"})
    assert r.status_code == 200 and r.json()["status"] == "occupied"


def test_vehicle_crud(client, setup_data):
    u = setup_data["user"]
    r = client.post("/vehicles", headers=u, json={"registration_number": "ka 09 ab 1234", "vehicle_type": "car"})
    assert r.status_code == 201 and r.json()["registration_number"] == "KA09AB1234"
    assert len(client.get("/vehicles", headers=u).json()) == 1
    assert client.delete(f"/vehicles/{r.json()['id']}", headers=u).status_code == 200


def test_reservation_overlap_and_cancel(client, setup_data):
    u, sid = setup_data["user"], setup_data["slots"][0]["id"]
    start = datetime.now(timezone.utc) + timedelta(hours=2)
    body = {"slot_id": sid, "start_time": iso(start), "end_time": iso(start + timedelta(hours=2))}
    r1 = client.post("/reservations", headers=u, json=body)
    assert r1.status_code == 201, r1.text
    assert r1.json()["amount"] == 40
    # overlapping window -> 409
    r2 = client.post("/reservations", headers=u, json={**body, "start_time": iso(start + timedelta(hours=1)),
                                                        "end_time": iso(start + timedelta(hours=3))})
    assert r2.status_code == 409
    # touching window (starts exactly when first ends) -> allowed
    r3 = client.post("/reservations", headers=u, json={**body, "start_time": iso(start + timedelta(hours=2)),
                                                        "end_time": iso(start + timedelta(hours=3))})
    assert r3.status_code == 201
    # invalid window
    r4 = client.post("/reservations", headers=u, json={**body, "end_time": iso(start - timedelta(hours=1))})
    assert r4.status_code == 422
    # cancel frees the window
    rid = r1.json()["id"]
    assert client.patch(f"/reservations/{rid}/cancel", headers=u).json()["status"] == "cancelled"
    assert client.post("/reservations", headers=u, json=body).status_code == 201
    assert len(client.get("/reservations/me", headers=u).json()) == 3


def test_concurrent_booking_only_one_wins(client, setup_data):
    u, sid = setup_data["user"], setup_data["slots"][1]["id"]
    start = datetime.now(timezone.utc) + timedelta(days=1)
    body = {"slot_id": sid, "start_time": iso(start), "end_time": iso(start + timedelta(hours=1))}
    with ThreadPoolExecutor(max_workers=8) as ex:
        codes = list(ex.map(lambda _: client.post("/reservations", headers=u, json=body).status_code, range(8)))
    assert codes.count(201) == 1, codes
    assert all(c == 409 for c in codes if c != 201)


def test_availability_window(client, setup_data):
    start = datetime.now(timezone.utc) + timedelta(days=1)
    r = client.get(f"/parking-slots/parking/{setup_data['pid']}/availability",
                   params={"start_time": iso(start), "end_time": iso(start + timedelta(hours=1))})
    by_id = {s["id"]: s for s in r.json()}
    assert by_id[setup_data["slots"][1]["id"]]["bookable"] is False
    assert by_id[setup_data["slots"][2]["id"]]["bookable"] is True


@pytest.mark.skipif(USE_MOCK, reason="mongomock has no geo support")
def test_nearby(client, setup_data):
    r = client.get("/parking/nearby", params={"lng": 76.62, "lat": 12.296, "radius_km": 2})
    assert r.status_code == 200
    assert any(p["parking_name"] == "Test Parking" for p in r.json())
    far = client.get("/parking/nearby", params={"lng": 0, "lat": 0, "radius_km": 1}).json()
    assert far == []


def test_invalid_coordinates(client):
    assert client.get("/parking/nearby", params={"lng": 200, "lat": 12}).status_code == 422
    assert client.get("/parking/nearby", params={"lng": 76, "lat": 95}).status_code == 422


@pytest.mark.skipif(USE_MOCK, reason="mongomock lacks some aggregation operators")
def test_admin_analytics(client, setup_data):
    a = login(client, "admin@test.com")
    r = client.get("/admin/analytics", headers=a)
    assert r.status_code == 200
    assert r.json()["totals"]["reservations"] >= 3
    assert client.get("/admin/db-info", headers=a).status_code == 200
