import threading
import time
from types import SimpleNamespace

import httpx
import jwt
from flask import current_app

from logic.profileLogic import UserDeviceToken, FriendRequest, Profile, public_image_url
from config import (
    APNS_TEAM_ID,
    APNS_KEY,
    APNS_KEY_ID,
    APNS_BUNDLE_ID,
    APNS_HOST,
    BASE_URL,
)


_cached_token = None
_cached_token_time = 0
_TOKEN_TTL_SECONDS = 55 * 60

# One shared client, so the connection to Apple is reused between pushes.
# The lock keeps background threads from using it at the same time.
_apns_client = httpx.Client(http2=True, timeout=5.0)
_apns_lock = threading.Lock()


def get_apns_token():
    global _cached_token, _cached_token_time

    now = int(time.time())
    if _cached_token and (now - _cached_token_time) < _TOKEN_TTL_SECONDS:
        return _cached_token

    payload = {
        "iss": APNS_TEAM_ID,
        "iat": now
    }

    _cached_token = jwt.encode(
        payload,
        APNS_KEY,
        algorithm="ES256",
        headers={"kid": APNS_KEY_ID}
    )
    _cached_token_time = now
    return _cached_token


def get_pending_request_count(profile_id: int) -> int:
    return FriendRequest.query.filter_by(receiver_id=profile_id, status="pending").count()


def build_alert(
    title_loc_key: str,
    loc_key: str,
    title_loc_args: list = None,
    loc_args: list = None,
):
    return {
        "title-loc-key": title_loc_key,
        "title-loc-args": title_loc_args or [],
        "loc-key": loc_key,
        "loc-args": loc_args or [],
    }


def _log_apns_debug(device_token: str, response: httpx.Response):
    # Helpful when diagnosing BadDeviceToken: confirms exactly what host,
    # topic, and token prefix were used for this request.
    token_preview = f"{device_token[:8]}...{device_token[-4:]}" if len(device_token) > 12 else device_token
    print(f"APNs host: {APNS_HOST}")
    print(f"APNs topic: {APNS_BUNDLE_ID}")
    print(f"APNs device token: {token_preview} (len={len(device_token)})")
    print(f"APNs status: {response.status_code}")
    print(f"APNs response: {response.text}")


def _delete_device_token(device_token: str):
    UserDeviceToken.query.filter_by(device_token=device_token).delete()
    UserDeviceToken.query.session.commit()


def _post_to_apns(device_token: str, payload: dict, collapse_id: str) -> bool:
    url = f"https://{APNS_HOST}/3/device/{device_token}"
    headers = {
        "authorization": f"bearer {get_apns_token()}",
        "apns-topic": APNS_BUNDLE_ID,
        "apns-push-type": "alert",
        "apns-priority": "10",
        "apns-collapse-id": collapse_id,
    }

    start = time.perf_counter()
    response = None

    # A reused connection can go stale, so try once more on a network error
    for attempt in range(2):
        try:
            with _apns_lock:
                response = _apns_client.post(url, json=payload, headers=headers)
            break
        except httpx.TransportError as error:
            print(f"APNs network error (attempt {attempt + 1}): {error!r}")

    if response is None:
        return False

    _log_apns_debug(device_token, response)
    print(f"APNs time: {time.perf_counter() - start:.2f}s")

    # 410 means the token is no longer valid for this app
    if response.status_code == 410:
        _delete_device_token(device_token)

    return response.status_code == 200


def _build_payload(
    sender_name: str,
    sender_id: str,
    receiver_id: str,
    conversation_id: str,
    notification_id: str,
    title_loc_key: str,
    loc_key: str,
    title_loc_args: list = None,
    loc_args: list = None,
    image_url: str = None,
    data: dict = None,
):
    payload = {
        "aps": {
            "alert": build_alert(
                title_loc_key=title_loc_key,
                loc_key=loc_key,
                title_loc_args=title_loc_args,
                loc_args=loc_args,
            ),
            "sound": "default",
            # The badge belongs to the user receiving the push
            "badge": get_pending_request_count(int(receiver_id)),
            "mutable-content": 1,
            "category": "com.apple.developer.usernotifications.communication"
        },
        "sender_name": sender_name,
        "sender_id": sender_id,
        "conversation_id": conversation_id,
        "notification_id": notification_id,
        **(data or {}),
    }

    if image_url:
        payload["image_url"] = image_url

    return payload


def send_push_notification(
    device_token: str,
    sender_name: str,
    sender_id: str,
    receiver_id: str,
    conversation_id: str,
    title_loc_key: str,
    loc_key: str,
    title_loc_args: list = None,
    loc_args: list = None,
    image_url: str = None,
    data: dict = None,
    collapse_id: str = None,
    notification_id: str = None,
):
    # Defaults keep the existing friend-request behaviour
    default_id = f"friend-request-{sender_id}"

    payload = _build_payload(
        sender_name, sender_id, receiver_id, conversation_id,
        notification_id or default_id,
        title_loc_key, loc_key, title_loc_args, loc_args, image_url, data,
    )
    return _post_to_apns(device_token, payload, collapse_id or default_id)


def send_accepted_notification(
    device_token: str,
    sender_name: str,
    sender_id: str,
    receiver_id: str,
    conversation_id: str,
    title_loc_key: str,
    loc_key: str,
    title_loc_args: list = None,
    loc_args: list = None,
    image_url: str = None,
):
    accepted_id = f"friend-request-accepted-{receiver_id}"

    payload = _build_payload(
        sender_name, sender_id, receiver_id, conversation_id, accepted_id,
        title_loc_key, loc_key, title_loc_args, loc_args, image_url,
    )
    return _post_to_apns(device_token, payload, accepted_id)


def send_push_notifications_to_user(
    device_tokens: list[str],
    sender_name: str,
    sender_id: str,
    receiver_id: str,
    conversation_id: str,
    title_loc_key: str,
    loc_key: str,
    title_loc_args: list = None,
    loc_args: list = None,
    image_url: str = None,
    data: dict = None,
    collapse_id: str = None,
    notification_id: str = None,
):
    results = []
    for token in device_tokens:
        result = send_push_notification(
            device_token=token,
            sender_name=sender_name,
            sender_id=sender_id,
            receiver_id=receiver_id,
            conversation_id=conversation_id,
            title_loc_key=title_loc_key,
            loc_key=loc_key,
            title_loc_args=title_loc_args,
            loc_args=loc_args,
            image_url=image_url,
            data=data,
            collapse_id=collapse_id,
            notification_id=notification_id,
        )
        results.append(result)
    return all(results)


def notify_accepted(profile_id: int, sender_name: str, sender_id: str,
                    conversation_id: str, title_loc_key: str, loc_key: str,
                    title_loc_args: list = None, loc_args: list = None,
                    image_url: str = None):
    for token in get_device_tokens(profile_id):
        send_accepted_notification(
            device_token=token,
            sender_name=sender_name,
            sender_id=sender_id,
            receiver_id=str(profile_id),
            conversation_id=conversation_id,
            title_loc_key=title_loc_key,
            loc_key=loc_key,
            title_loc_args=title_loc_args,
            loc_args=loc_args,
            image_url=image_url
        )


# Helper to get all tokens for a user
def get_device_tokens(profile_id: int) -> list[str]:
    tokens = UserDeviceToken.query.filter_by(user_id=profile_id).all()
    return [t.device_token for t in tokens]


# Helper to notify a user on all devices
def notify_user(profile_id: int, sender_name: str, sender_id: str,
                conversation_id: str, title_loc_key: str, loc_key: str,
                title_loc_args: list = None, loc_args: list = None,
                image_url: str = None, data: dict = None,
                collapse_id: str = None, notification_id: str = None):
    tokens = get_device_tokens(profile_id)
    if tokens:
        send_push_notifications_to_user(
            device_tokens=tokens,
            sender_name=sender_name,
            sender_id=sender_id,
            receiver_id=str(profile_id),
            conversation_id=conversation_id,
            title_loc_key=title_loc_key,
            loc_key=loc_key,
            title_loc_args=title_loc_args,
            loc_args=loc_args,
            image_url=image_url,
            data=data,
            collapse_id=collapse_id,
            notification_id=notification_id,
        )


def notify_added_players(game, creator_id: int):
    creator = Profile.query.get(creator_id)
    if not creator:
        return

    # Guests have negative IDs, so only real profiles other than the creator are notified
    recipients = {
        pid for pid in (
            game.team1_player1_id, game.team1_player2_id,
            game.team2_player1_id, game.team2_player2_id,
        )
        if pid is not None and pid > 0 and pid != creator_id
    }

    image_url = (
        f"{BASE_URL}{public_image_url(creator.profile_image_url)}"
        if creator.profile_image_url else None
    )

    for pid in recipients:
        try:
            notify_user(
                profile_id=pid,
                sender_name=creator.name,
                sender_id=str(creator_id),
                conversation_id=f"game-{game.id}",
                title_loc_key="notification.gameAdded.title",
                loc_key="notification.gameAdded.body",
                loc_args=[creator.name],
                image_url=image_url,
                data={"type": "game_added", "game_id": game.id},
                collapse_id=f"game-added-{game.id}",
                notification_id=f"game-added-{game.id}",
            )
        except Exception:
            # A failed push must never break game creation
            current_app.logger.exception(f"Push failed for user {pid}, game {game.id}")


def run_in_background(func, *args, **kwargs):
    # Pass only plain values (IDs, strings), not database objects
    app = current_app._get_current_object()

    def run():
        with app.app_context():
            try:
                func(*args, **kwargs)
            except Exception:
                app.logger.exception(f"{func.__name__} failed")

    threading.Thread(target=run, daemon=True).start()


def notify_added_players_in_background(game, creator_id: int):
    # Copy the values now, so the thread doesn't use the request's database object
    snapshot = SimpleNamespace(
        id=game.id,
        team1_player1_id=game.team1_player1_id,
        team1_player2_id=game.team1_player2_id,
        team2_player1_id=game.team2_player1_id,
        team2_player2_id=game.team2_player2_id,
    )
    run_in_background(notify_added_players, snapshot, creator_id)