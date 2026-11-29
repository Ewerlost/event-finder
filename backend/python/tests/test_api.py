from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient


def test_register_login_and_password_reset(client: TestClient):
    token = _register(client, "alex@example.com")
    profile_id = _profile_id(client, token)

    too_young = client.post(
        "/api/v1.0/auth/register",
        json={
            "email": "young@example.com",
            "password": "Password1!",
            "isAtLeast16": False,
            "personalDataConsent": True,
        },
    )
    assert too_young.status_code == 400

    no_consent = client.post(
        "/api/v1.0/auth/register",
        json={"email": "noconsent@example.com", "password": "Password1!", "isAtLeast16": True},
    )
    assert no_consent.status_code == 400

    me = client.get(f"/api/v1.0/users/{profile_id}", headers=_headers(token))
    assert me.status_code == 200
    assert me.json()["email"] == "alex@example.com"
    assert me.json()["userName"] == "alex"

    duplicate = client.post(
        "/api/v1.0/auth/register",
        json={
            "email": "Alex@example.com",
            "password": "Password1!",
            "isAtLeast16": True,
            "personalDataConsent": True,
        },
    )
    assert duplicate.status_code == 409

    bad_email = client.post(
        "/api/v1.0/auth/register",
        json={"email": "not-an-email", "password": "Password1!"},
    )
    assert bad_email.status_code == 400

    missing = client.post("/api/v1.0/auth/login", json={"email": "none@example.com", "password": "Password1!"})
    assert missing.status_code == 404

    wrong = client.post("/api/v1.0/auth/login", json={"email": "alex@example.com", "password": "wrong-pass"})
    assert wrong.status_code == 401

    logged = client.post("/api/v1.0/auth/login", json={"email": "alex@example.com", "password": "Password1!"})
    assert logged.status_code == 200
    assert logged.json()["token"]

    pending = client.post(
        "/api/v1.0/auth/register",
        json={
            "email": "pending@example.com",
            "password": "Password1!",
            "isAtLeast16": True,
            "personalDataConsent": True,
        },
    )
    assert pending.status_code == 200
    forbidden = client.post(
        "/api/v1.0/auth/login",
        json={"email": "pending@example.com", "password": "Password1!"},
    )
    assert forbidden.status_code == 403

    forgot_missing = client.post("/api/v1.0/auth/forgot-password", json={"email": "ghost@example.com"})
    assert forgot_missing.status_code == 404

    forgot = client.post("/api/v1.0/auth/forgot-password", json={"email": "alex@example.com"})
    assert forgot.status_code == 200
    reset = client.post(
        "/api/v1.0/auth/reset-password",
        json={"token": _last_token(), "newPassword": "NewPassword1!"},
    )
    assert reset.status_code == 200
    assert reset.json()["token"]

    old_password = client.post(
        "/api/v1.0/auth/login",
        json={"email": "alex@example.com", "password": "Password1!"},
    )
    assert old_password.status_code == 401
    new_password = client.post(
        "/api/v1.0/auth/login",
        json={"email": "alex@example.com", "password": "NewPassword1!"},
    )
    assert new_password.status_code == 200


def test_events_reviews_and_profile(client: TestClient):
    owner = _register(client, "owner@example.com")
    guest = _register(client, "guest@example.com")
    owner_id = _profile_id(client, owner)

    created = client.post("/api/v1.0/events", json=_event(), headers=_headers(owner))
    assert created.status_code == 201
    event = created.json()
    assert event["organizerId"] == owner_id
    assert event["organizerName"] == "owner"
    assert event["amIMember"] is False
    assert event["availableSpots"] == 2
    event_id = event["id"]

    listed = client.get("/api/v1.0/events", headers=_headers(guest))
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == event_id
    assert listed.json()[0]["amIMember"] is False

    anonymous = client.get("/api/v1.0/events")
    assert anonymous.status_code == 401

    registered = client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(guest))
    assert registered.status_code == 200
    assert registered.json()["amIMember"] is True
    assert registered.json()["availableSpots"] == 1

    again = client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(guest))
    assert again.status_code == 409

    mine = client.get("/api/v1.0/events/user/registered", headers=_headers(guest))
    assert [item["id"] for item in mine.json()] == [event_id]

    by_organizer = client.get(f"/api/v1.0/events/organizer/{owner_id}", headers=_headers(guest))
    assert by_organizer.status_code == 200
    assert len(by_organizer.json()) == 1

    forbidden_update = client.put(
        f"/api/v1.0/events/{event_id}",
        json=_event(title="Чужое"),
        headers=_headers(guest),
    )
    assert forbidden_update.status_code == 403

    updated = client.put(
        f"/api/v1.0/events/{event_id}",
        json=_event(title="Джаз вечером", availableSpots=1, totalSpots=2),
        headers=_headers(owner),
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Джаз вечером"
    assert updated.json()["organizerId"] == owner_id

    full = client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(owner))
    assert full.status_code == 200
    assert full.json()["availableSpots"] == 0
    third = _register(client, "third@example.com")
    no_spots = client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(third))
    assert no_spots.status_code == 200
    assert no_spots.json()["amIWaitlisted"] is True
    assert no_spots.json()["availableSpots"] == 0

    cancelled = client.delete(f"/api/v1.0/events/{event_id}/register", headers=_headers(guest))
    assert cancelled.status_code == 200
    assert cancelled.json()["amIMember"] is False
    assert cancelled.json()["availableSpots"] == 0

    upload = client.post(
        f"/api/v1.0/events/{event_id}/image",
        headers=_headers(owner),
        files={"file": ("cover.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert upload.status_code == 200
    assert upload.json()["image"].startswith("/images/events/")
    assert upload.json()["image"] in upload.json()["images"]

    guest_upload = client.post(
        f"/api/v1.0/events/{event_id}/image",
        headers=_headers(guest),
        files={"file": ("cover.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert guest_upload.status_code == 403

    image = client.get(f"/api/v1.0/events/{event_id}/image")
    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/png")

    bad_type = client.post(
        f"/api/v1.0/events/{event_id}/image",
        headers=_headers(owner),
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_type.status_code == 400

    current_event = client.get(f"/api/v1.0/events/{event_id}", headers=_headers(owner)).json()
    current_event["availableSpots"] = 1
    current_event["totalSpots"] = max(current_event["totalSpots"], 1)
    assert client.put(f"/api/v1.0/events/{event_id}", json=current_event, headers=_headers(owner)).status_code == 200
    assert client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(guest)).status_code == 200
    finished = client.get(f"/api/v1.0/events/{event_id}", headers=_headers(owner)).json()
    finished["date"] = "2020-01-01"
    finished["time"] = "10:00"
    assert client.put(f"/api/v1.0/events/{event_id}", json=finished, headers=_headers(owner)).status_code == 200

    review = client.post(
        "/api/v1.0/reviews",
        headers=_headers(guest),
        json={
            "userId": "spoofed",
            "eventId": event_id,
            "userName": "Гость",
            "rating": 5,
            "comment": "Отлично",
            "date": "2026-11-03T12:00:00.000Z",
        },
    )
    assert review.status_code == 201
    review_body = review.json()
    assert review_body["userId"] == _profile_id(client, guest)
    assert review_body["userName"] == "Гость"
    assert review_body["rating"] == 5

    organizer_reviews = client.get(f"/api/v1.0/reviews/organizer/{owner_id}", headers=_headers(owner))
    assert len(organizer_reviews.json()) == 1

    user_reviews = client.get(
        f"/api/v1.0/reviews/user/{review_body['userId']}",
        headers=_headers(owner),
    )
    assert len(user_reviews.json()) == 1

    stranger_edit = client.put(
        f"/api/v1.0/reviews/{review_body['id']}",
        headers=_headers(owner),
        json={
            "eventId": event_id,
            "userId": owner_id,
            "userName": "owner",
            "rating": 1,
            "comment": "нет",
            "date": "2026-11-03T12:00:00.000Z",
        },
    )
    assert stranger_edit.status_code == 403

    edited = client.put(
        f"/api/v1.0/reviews/{review_body['id']}",
        headers=_headers(guest),
        json={
            "eventId": event_id,
            "userId": review_body["userId"],
            "userName": "Гость",
            "rating": 4,
            "comment": "Хорошо",
            "date": "2026-11-03T12:30:00.000Z",
        },
    )
    assert edited.status_code == 200
    assert edited.json()["comment"] == "Хорошо"

    profile = client.put(
        f"/api/v1.0/users/{owner_id}",
        headers=_headers(owner),
        json={
            "id": owner_id,
            "userName": "Алексей",
            "alias": "alex",
            "email": "owner@example.com",
            "phone": "+375291112233",
            "biography": "Организую музыку",
            "coordinates": [53.9, 27.56],
            "address": "Минск",
            "avatarUrl": None,
        },
    )
    assert profile.status_code == 200
    assert profile.json()["userName"] == "Алексей"
    assert profile.json()["coordinates"] == [53.9, 27.56]

    other_profile = client.put(
        f"/api/v1.0/users/{owner_id}",
        headers=_headers(guest),
        json={
            "email": "owner@example.com",
            "userName": "взлом",
        },
    )
    assert other_profile.status_code == 403

    removed_review = client.delete(f"/api/v1.0/reviews/{review_body['id']}", headers=_headers(guest))
    assert removed_review.status_code == 204

    removed_event = client.delete(f"/api/v1.0/events/{event_id}", headers=_headers(owner))
    assert removed_event.status_code == 204
    kept_event = client.get(f"/api/v1.0/events/{event_id}", headers=_headers(owner))
    assert kept_event.status_code == 200
    assert kept_event.json()["status"] == "cancelled"
    public_events = client.get("/api/v1.0/events", headers=_headers(owner))
    assert event_id not in [item["id"] for item in public_events.json()]

    bad_password = client.request(
        "DELETE",
        f"/api/v1.0/users/{_profile_id(client, guest)}",
        headers=_headers(guest),
        json={"password": "nope"},
    )
    assert bad_password.status_code == 401

    deleted = client.request(
        "DELETE",
        f"/api/v1.0/users/{_profile_id(client, guest)}",
        headers=_headers(guest),
        json={"password": "Password1!"},
    )
    assert deleted.status_code == 204
    gone = client.get(f"/api/v1.0/users/{_profile_id(client, guest)}", headers=_headers(owner))
    assert gone.status_code == 404


def test_upload_profile_avatar(client: TestClient):
    token = _register(client, "avatar@example.com")
    user_id = _profile_id(client, token)

    uploaded = client.post(
        f"/api/v1.0/users/{user_id}/avatar",
        headers=_headers(token),
        files={"file": ("face.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert uploaded.status_code == 200
    assert uploaded.json()["avatarUrl"].endswith(f"/api/v1.0/users/{user_id}/avatar") or "/avatar?v=" in uploaded.json()["avatarUrl"]

    image = client.get(f"/api/v1.0/users/{user_id}/avatar")
    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/png")

    kept = client.put(
        f"/api/v1.0/users/{user_id}",
        headers=_headers(token),
        json={
            "email": "avatar@example.com",
            "userName": "avatar",
            "avatarUrl": None,
        },
    )
    assert kept.status_code == 200
    assert "/avatar" in kept.json()["avatarUrl"]


def test_author_deletes_own_reviews(client: TestClient):
    owner = _register(client, "review-owner@example.com")
    guest = _register(client, "review-guest@example.com")
    owner_id = _profile_id(client, owner)
    created = client.post("/api/v1.0/events", json=_event(), headers=_headers(owner))
    event_id = created.json()["id"]
    assert client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(guest)).status_code == 200
    finished = client.get(f"/api/v1.0/events/{event_id}", headers=_headers(owner)).json()
    finished["date"] = "2020-01-01"
    finished["time"] = "10:00"
    assert client.put(f"/api/v1.0/events/{event_id}", json=finished, headers=_headers(owner)).status_code == 200

    review = client.post(
        "/api/v1.0/reviews",
        headers=_headers(guest),
        json={
            "eventId": event_id,
            "userId": _profile_id(client, guest),
            "userName": "Гость",
            "rating": 5,
            "comment": "Хорошо",
            "date": "2026-11-05T10:00:00.000Z",
        },
    )
    review_id = review.json()["id"]
    forbidden = client.delete(f"/api/v1.0/reviews/{review_id}", headers=_headers(owner))
    assert forbidden.status_code == 403
    deleted = client.delete(f"/api/v1.0/reviews/{review_id}", headers=_headers(guest))
    assert deleted.status_code == 204

    organizer_review = client.post(
        "/api/v1.0/organizer-reviews",
        headers=_headers(guest),
        json={"organizerId": owner_id, "rating": 4, "comment": "Надёжный организатор"},
    )
    assert organizer_review.status_code == 201
    organizer_review_id = organizer_review.json()["id"]
    forbidden_organizer = client.delete(
        f"/api/v1.0/organizer-reviews/{organizer_review_id}",
        headers=_headers(owner),
    )
    assert forbidden_organizer.status_code == 403
    deleted_organizer = client.delete(
        f"/api/v1.0/organizer-reviews/{organizer_review_id}",
        headers=_headers(guest),
    )
    assert deleted_organizer.status_code == 204


def test_rule_rank_keeps_interest_above_popularity():
    from app.recommendations import rule_rank

    music = SimpleNamespace(
        id="music",
        category="Музыка",
        date="2026-12-01",
        coordinates=[53.9, 27.56],
        registrations=[],
    )
    sport = SimpleNamespace(
        id="sport",
        category="Спорт",
        date="2026-12-01",
        coordinates=[53.9, 27.56],
        registrations=[object()] * 30,
    )
    ranked = rule_rank([sport, music], {"Музыка"}, set(), (53.9, 27.56))
    assert ranked[0] == "music"


def test_recommendations_prefer_selected_interests(client: TestClient):
    user = _register(client, "recs@example.com")
    other = _register(client, "recs-org@example.com")
    headers = _headers(user)
    saved = client.put(
        "/api/v1.0/recommendations/interests",
        headers=headers,
        json={"interests": ["Музыка", "несуществующее"]},
    )
    assert saved.status_code == 200
    assert saved.json()["interests"] == ["Музыка"]

    music = client.post("/api/v1.0/events", json=_event(title="Джаз", category="Музыка"), headers=_headers(other))
    sport = client.post("/api/v1.0/events", json=_event(title="Пробежка", category="Спорт"), headers=_headers(other))
    assert music.status_code == 201
    assert sport.status_code == 201

    response = client.get("/api/v1.0/recommendations", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "rules"
    assert body["events"][0]["category"] == "Музыка"


def test_recommendations_prefer_a_nearby_event(client: TestClient):
    user = _register(client, "recs-near@example.com")
    other = _register(client, "recs-near-org@example.com")
    headers = _headers(user)
    assert client.put(
        "/api/v1.0/recommendations/interests",
        headers=headers,
        json={"interests": ["Музыка"]},
    ).status_code == 200
    near = client.post(
        "/api/v1.0/events",
        json=_event(title="Джаз рядом", category="Музыка", coordinates=[53.9, 27.56]),
        headers=_headers(other),
    )
    far = client.post(
        "/api/v1.0/events",
        json=_event(title="Джаз далеко", category="Музыка", coordinates=[55.4, 27.56]),
        headers=_headers(other),
    )
    assert near.status_code == 201
    assert far.status_code == 201

    response = client.get("/api/v1.0/recommendations", headers=headers, params={"lat": 53.9, "lon": 27.56})
    assert response.status_code == 200
    assert response.json()["events"][0]["id"] == near.json()["id"]


def test_recommendations_follow_model_order_and_fall_back(client: TestClient, monkeypatch):
    user = _register(client, "recs-model@example.com")
    other = _register(client, "recs-model-org@example.com")
    headers = _headers(user)
    client.put(
        "/api/v1.0/recommendations/interests",
        headers=headers,
        json={"interests": ["Музыка"]},
    )
    music = client.post(
        "/api/v1.0/events",
        json=_event(title="Джаз", category="Музыка"),
        headers=_headers(other),
    )
    sport = client.post(
        "/api/v1.0/events",
        json=_event(title="Пробежка", category="Спорт"),
        headers=_headers(other),
    )
    music_id = music.json()["id"]
    sport_id = sport.json()["id"]
    captured: dict = {}

    class _Settings:
        recommendation_model_url = "http://model.test/rank"

    class _Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"eventIds": [sport_id, music_id]}

    def fake_post(url, json, timeout):
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return _Response()

    monkeypatch.setattr("app.recommendations.get_settings", lambda: _Settings())
    monkeypatch.setattr("app.recommendations.httpx.post", fake_post)

    ranked = client.get("/api/v1.0/recommendations", headers=headers, params={"lat": 53.9, "lon": 27.56})
    assert ranked.status_code == 200
    assert ranked.json()["source"] == "model"
    assert [event["id"] for event in ranked.json()["events"][:2]] == [sport_id, music_id]
    assert captured["json"]["origin"] == [53.9, 27.56]
    assert captured["json"]["interests"] == ["Музыка"]
    assert "registrationCount" in captured["json"]["candidates"][0]

    def failing_post(url, json, timeout):
        raise httpx.ConnectError("model is down")

    monkeypatch.setattr("app.recommendations.httpx.post", failing_post)
    fallback = client.get("/api/v1.0/recommendations", headers=headers)
    assert fallback.status_code == 200
    assert fallback.json()["source"] == "rules"
    assert fallback.json()["events"][0]["category"] == "Музыка"


def test_waitlist_promotes_the_latest_person(client: TestClient):
    owner = _register(client, "wait-owner@example.com")
    first = _register(client, "wait-first@example.com")
    second = _register(client, "wait-second@example.com")
    third = _register(client, "wait-third@example.com")
    created = client.post(
        "/api/v1.0/events",
        json=_event(availableSpots=1, totalSpots=1),
        headers=_headers(owner),
    )
    event_id = created.json()["id"]

    assert client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(first)).json()["amIMember"] is True
    second_join = client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(second))
    assert second_join.json()["amIWaitlisted"] is True
    assert second_join.json()["availableSpots"] == 0
    third_join = client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(third))
    assert third_join.json()["waitlistPosition"] == 1

    cancelled = client.delete(f"/api/v1.0/events/{event_id}/register", headers=_headers(first))
    assert cancelled.json()["availableSpots"] == 0

    promoted = client.get(f"/api/v1.0/events/{event_id}", headers=_headers(third))
    assert promoted.json()["amIMember"] is True
    still_waiting = client.get(f"/api/v1.0/events/{event_id}", headers=_headers(second))
    assert still_waiting.json()["amIWaitlisted"] is True

    notes = client.get("/api/v1.0/notifications", headers=_headers(third))
    assert notes.status_code == 200
    assert "Освободилось место" in notes.json()[0]["text"]


def test_event_change_and_cancellation_notify_participants(client: TestClient):
    owner = _register(client, "change-owner@example.com")
    guest = _register(client, "change-guest@example.com")
    created = client.post(
        "/api/v1.0/events",
        json=_event(title="Встреча", date="2026-12-01", time="18:00"),
        headers=_headers(owner),
    )
    event_id = created.json()["id"]
    payload = created.json()
    assert client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(guest)).status_code == 200

    payload["date"] = "2026-12-02"
    payload["time"] = "19:00"
    updated = client.put(f"/api/v1.0/events/{event_id}", json=payload, headers=_headers(owner))
    assert updated.status_code == 200
    notes = client.get("/api/v1.0/notifications", headers=_headers(guest)).json()
    assert any("дату" in item["text"] and "время" in item["text"] for item in notes)

    assert client.delete(f"/api/v1.0/events/{event_id}", headers=_headers(owner)).status_code == 204
    notes = client.get("/api/v1.0/notifications", headers=_headers(guest)).json()
    assert any("отменено" in item["text"] for item in notes)


def test_organizer_announcement_and_chat_image(client: TestClient):
    owner = _register(client, "announce-owner@example.com")
    guest = _register(client, "announce-guest@example.com")
    created = client.post("/api/v1.0/events", json=_event(), headers=_headers(owner))
    event_id = created.json()["id"]
    client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(guest))

    with client.websocket_connect(f"/api/v1.0/events/{event_id}/chat/ws?token={guest}") as guest_socket:
        guest_socket.receive_json()
        guest_socket.send_json({"text": "нельзя", "kind": "announcement"})
        assert guest_socket.receive_json()["type"] == "error"

    with client.websocket_connect(f"/api/v1.0/events/{event_id}/chat/ws?token={owner}") as owner_socket:
        owner_socket.receive_json()
        owner_socket.send_json({"text": "Сбор у входа", "kind": "announcement"})
        announcement = owner_socket.receive_json()["message"]
        assert announcement["kind"] == "announcement"

    uploaded = client.post(
        f"/api/v1.0/events/{event_id}/chat/images",
        headers=_headers(guest),
        files={"file": ("chat.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert uploaded.status_code == 200
    assert uploaded.json()["kind"] == "image"
    image = client.get(
        f"/api/v1.0/events/{event_id}/chat/messages/{uploaded.json()['id']}/image",
        headers=_headers(guest),
    )
    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/png")


def test_event_chat_keeps_history_after_leave(client: TestClient):
    owner = _register(client, "chat-owner@example.com")
    guest = _register(client, "chat-guest@example.com")
    created = client.post("/api/v1.0/events", json=_event(), headers=_headers(owner))
    event_id = created.json()["id"]

    assert client.get(f"/api/v1.0/events/{event_id}/chat", headers=_headers(guest)).status_code == 403

    with client.websocket_connect(f"/api/v1.0/events/{event_id}/chat/ws?token={owner}") as owner_socket:
        assert owner_socket.receive_json()["type"] == "history"
        owner_socket.send_json({"text": "Добро пожаловать"})
        welcome = owner_socket.receive_json()
        assert welcome["message"]["authorIsOrganizer"] is True

    assert client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(guest)).status_code == 200
    with client.websocket_connect(f"/api/v1.0/events/{event_id}/chat/ws?token={guest}") as guest_socket:
        history = guest_socket.receive_json()
        assert any(item["text"] == "Добро пожаловать" for item in history["messages"])
        guest_socket.send_json({"text": "Я буду"})
        assert guest_socket.receive_json()["message"]["text"] == "Я буду"

    assert client.delete(f"/api/v1.0/events/{event_id}/register", headers=_headers(guest)).status_code == 200
    with client.websocket_connect(f"/api/v1.0/events/{event_id}/chat/ws?token={owner}") as owner_socket:
        owner_socket.receive_json()
        owner_socket.send_json({"text": "После выхода"})
        assert owner_socket.receive_json()["message"]["text"] == "После выхода"

    with client.websocket_connect(f"/api/v1.0/events/{event_id}/chat/ws?token={guest}") as guest_socket:
        history = guest_socket.receive_json()
        texts = [item["text"] for item in history["messages"]]
        assert history["access"] == "history"
        assert "Я буду" in texts
        assert "После выхода" not in texts
        guest_socket.send_json({"text": "ещё раз"})
        assert guest_socket.receive_json()["type"] == "error"

    chats = client.get("/api/v1.0/chats", headers=_headers(guest))
    assert chats.status_code == 200
    assert chats.json()[0]["access"] == "history"


def _register(client: TestClient, email: str) -> str:
    from tests.conftest import _register_and_verify

    return _register_and_verify(client, email)


def _last_token() -> str:
    from tests.conftest import _token_from_outbox

    return _token_from_outbox()


def test_past_events_stay_in_history_and_reviews_need_attendance(client: TestClient):
    owner = _register(client, "history-owner@example.com")
    guest = _register(client, "history-guest@example.com")
    stranger = _register(client, "history-stranger@example.com")
    owner_id = _profile_id(client, owner)

    past = client.post(
        "/api/v1.0/events",
        json=_event(title="Уже прошло", date="2020-01-01", time="10:00"),
        headers=_headers(owner),
    )
    assert past.status_code == 201
    past_id = past.json()["id"]

    upcoming = client.post(
        "/api/v1.0/events",
        json=_event(title="Ещё впереди", date="2030-01-01", time="10:00"),
        headers=_headers(owner),
    )
    assert upcoming.status_code == 201
    upcoming_id = upcoming.json()["id"]

    public = client.get("/api/v1.0/events", headers=_headers(stranger))
    public_ids = [item["id"] for item in public.json()]
    assert past_id not in public_ids
    assert upcoming_id in public_ids

    too_early = client.post(
        "/api/v1.0/reviews",
        headers=_headers(guest),
        json={
            "eventId": past_id,
            "userId": _profile_id(client, guest),
            "userName": "Гость",
            "rating": 5,
            "comment": "Рано",
            "date": "2026-11-10T12:00:00.000Z",
        },
    )
    assert too_early.status_code == 403

    assert client.post(f"/api/v1.0/events/{past_id}/register", headers=_headers(guest)).status_code == 200
    assert client.post(f"/api/v1.0/events/{upcoming_id}/register", headers=_headers(guest)).status_code == 200

    attended = client.post(
        "/api/v1.0/reviews",
        headers=_headers(guest),
        json={
            "eventId": past_id,
            "userId": _profile_id(client, guest),
            "userName": "Гость",
            "rating": 5,
            "comment": "Было здорово",
            "date": "2026-11-10T12:00:00.000Z",
        },
    )
    assert attended.status_code == 201

    not_finished = client.post(
        "/api/v1.0/reviews",
        headers=_headers(guest),
        json={
            "eventId": upcoming_id,
            "userId": _profile_id(client, guest),
            "userName": "Гость",
            "rating": 4,
            "comment": "Ещё не было",
            "date": "2026-11-10T12:00:00.000Z",
        },
    )
    assert not_finished.status_code == 400

    organizer_review = client.post(
        "/api/v1.0/organizer-reviews",
        headers=_headers(stranger),
        json={"organizerId": owner_id, "rating": 5, "comment": "Хороший организатор"},
    )
    assert organizer_review.status_code == 201

    visited = client.get("/api/v1.0/events/user/registered", headers=_headers(guest))
    visited_ids = [item["id"] for item in visited.json()]
    assert past_id in visited_ids
    assert upcoming_id in visited_ids

    history = client.get(f"/api/v1.0/events/organizer/{owner_id}", headers=_headers(owner))
    assert {item["id"] for item in history.json()} >= {past_id, upcoming_id}

    removed = client.delete(f"/api/v1.0/events/{upcoming_id}", headers=_headers(owner))
    assert removed.status_code == 204
    cancelled = client.get(f"/api/v1.0/events/{upcoming_id}", headers=_headers(guest))
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    public_after = client.get("/api/v1.0/events", headers=_headers(stranger))
    assert upcoming_id not in [item["id"] for item in public_after.json()]
    organizer_after = client.get(f"/api/v1.0/events/organizer/{owner_id}", headers=_headers(owner))
    assert upcoming_id in [item["id"] for item in organizer_after.json()]
    registered_after = client.get("/api/v1.0/events/user/registered", headers=_headers(guest))
    assert upcoming_id in [item["id"] for item in registered_after.json()]

    cancelled_review = client.post(
        "/api/v1.0/reviews",
        headers=_headers(guest),
        json={
            "eventId": upcoming_id,
            "userId": _profile_id(client, guest),
            "userName": "Гость",
            "rating": 2,
            "comment": "Отменили",
            "date": "2026-11-10T12:00:00.000Z",
        },
    )
    assert cancelled_review.status_code == 400


def test_subscription_notifies_when_organizer_creates_event(client: TestClient):
    owner = _register(client, "follow-owner@example.com")
    fan = _register(client, "follow-fan@example.com")
    owner_id = _profile_id(client, owner)

    self_sub = client.post(f"/api/v1.0/users/{owner_id}/subscription", headers=_headers(owner))
    assert self_sub.status_code == 400

    subscribed = client.post(f"/api/v1.0/users/{owner_id}/subscription", headers=_headers(fan))
    assert subscribed.status_code == 201
    assert subscribed.json()["subscribed"] is True

    created = client.post(
        "/api/v1.0/events",
        json=_event(title="Новая встреча"),
        headers=_headers(owner),
    )
    assert created.status_code == 201
    event_id = created.json()["id"]

    fan_notes = client.get("/api/v1.0/notifications", headers=_headers(fan))
    assert any(item["eventId"] == event_id and "Новая встреча" in item["text"] for item in fan_notes.json())
    owner_notes = client.get("/api/v1.0/notifications", headers=_headers(owner))
    assert all(item["eventId"] != event_id for item in owner_notes.json())

    removed = client.delete(f"/api/v1.0/users/{owner_id}/subscription", headers=_headers(fan))
    assert removed.status_code == 204
    second = client.post(
        "/api/v1.0/events",
        json=_event(title="Без подписки"),
        headers=_headers(owner),
    )
    second_id = second.json()["id"]
    later = client.get("/api/v1.0/notifications", headers=_headers(fan))
    assert all(item["eventId"] != second_id for item in later.json())


def test_chat_replaces_profanity(client: TestClient):
    from app.profanity import censor_text

    assert censor_text("привет блять всем") == "привет *** всем"
    assert censor_text("у корабля") == "у корабля"
    assert censor_text("х у й") == "***"
    assert censor_text("мандарин") == "мандарин"

    owner = _register(client, "censor-owner@example.com")
    guest = _register(client, "censor-guest@example.com")
    created = client.post("/api/v1.0/events", json=_event(), headers=_headers(owner))
    event_id = created.json()["id"]
    client.post(f"/api/v1.0/events/{event_id}/register", headers=_headers(guest))

    with client.websocket_connect(f"/api/v1.0/events/{event_id}/chat/ws?token={guest}") as socket:
        socket.receive_json()
        socket.send_json({"text": "ну блять"})
        saved = socket.receive_json()["message"]
        assert saved["text"] == "ну ***"


def _headers(token: str) -> dict:
    from tests.conftest import _auth

    return _auth(token)


def _profile_id(client: TestClient, token: str) -> str:
    import jwt

    return jwt.decode(token, options={"verify_signature": False}, algorithms=["HS256"])["profileId"]


def _event(**overrides) -> dict:
    from tests.conftest import _event_payload

    return _event_payload(**overrides)
