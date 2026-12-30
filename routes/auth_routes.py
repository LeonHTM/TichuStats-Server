from flask import Blueprint, jsonify, request, session, redirect, render_template, current_app
from itsdangerous import URLSafeTimedSerializer, BadSignature
from flask_jwt_extended import get_jwt_identity, decode_token,create_access_token, verify_jwt_in_request
from logic.profileLogic import Profile
from logic.authLogic import generate_and_send_code, verify_code, too_many_codes
from functools import wraps
from config import APP_SECRET_TOKEN, SIGNUP_TOKEN_MAX_AGE
from extensions import limiter, db

auth_bp = Blueprint("auth", __name__)


def _signup_serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="signup-email")

def make_signup_token(email):
    return _signup_serializer().dumps({"email": email})

def read_signup_token(token):
    # Returns the verified email, or None if the token is missing, forged or expired
    if not token or not isinstance(token, str):
        return None
    try:
        return _signup_serializer().loads(token, max_age=SIGNUP_TOKEN_MAX_AGE)["email"]
    except (BadSignature, KeyError, TypeError):
        return None

#When first login in the App does not have an authToken yet, it uses appToken which is a Sectret String
def app_token_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer ") or auth_header[7:] != APP_SECRET_TOKEN:
            return jsonify({"error": "Unauthorized"}), 401
        return f(*args, **kwargs)
    return decorated

#JWT for Client or Session for webpage requeired
def jwt_or_session_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        # Client: JWT header
        try:
            verify_jwt_in_request()
            return fn(*args, **kwargs)
        except Exception:
            pass

        # Browser: session cookie
        if session.get("jwt"):
            return fn(*args, **kwargs)

        # No valid auth
        if request.accept_mimetypes.accept_html:
            return render_template("error.html"), 401  
        return jsonify({"error": "Unauthorized"}), 401  

    return wrapper

def current_identity():
    try:
        return int(get_jwt_identity())
    except Exception:
        pass
    token = session.get("jwt")
    if token:
        try:
            decoded = decode_token(token)
            return int(decoded["sub"])
        except Exception:
            return None
    return None

def is_dashboard_session():
    # Set only after the dashboard password was entered (/dashlogin)
    return bool(session.get("jwt"))

def caller_is_admin():
    if is_dashboard_session():
        return True
    current_id = current_identity()
    if current_id is None:
        return False
    caller = Profile.query.get(current_id)
    return bool(caller and caller.is_admin)

def issue_token(profile):
    # Every app login token carries the profile's current token_version
    return create_access_token(identity=str(profile.id), additional_claims={"ver": profile.token_version or 0})


def is_token_revoked(jwt_payload):
    # True if the token was revoked (logout_all) or its profile no longer exists (deleted account).
    # Used for HTTP requests (token_in_blocklist_loader) and Socket.IO connects.
    sub = str(jwt_payload.get("sub", ""))
    if not sub.isdigit():
        return False  # dashboard token ("browser"), protected by the session instead
    profile = db.session.get(Profile, int(sub))
    return profile is None or jwt_payload.get("ver", 0) != profile.token_version


def admin_required(fn):
    @wraps(fn)
    @jwt_or_session_required
    def wrapper(*args, **kwargs):
        if not caller_is_admin():
            if request.accept_mimetypes.accept_html:
                return render_template("error.html"), 403
            return jsonify({"error": "forbidden"}), 403
        return fn(*args, **kwargs)
    return wrapper


@auth_bp.route("/login/request-code", methods=["POST"])
@limiter.limit("5 per minute; 30 per hour")
@app_token_required
def request_login_code():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    language_code = data.get("language_code") or "en"
    if not email:
        return jsonify({"error": "Email required"}), 400

    if too_many_codes(email):
        return jsonify({"error": "too_many_requests"}), 429

    generate_and_send_code(email, language_code)

    return jsonify({"message": "Code sent."}), 200


# New clients send email + code in the JSON body (keeps them out of access logs).
@auth_bp.route("/login/verify-code", methods=["POST"])
@limiter.limit("10 per minute; 60 per hour")
@app_token_required
def verify_login_code(email=None, code=None):
    if email is None or code is None:
        data = request.get_json(silent=True) or {}
        email = data.get("email") or ""
        code = data.get("code") or ""
    email = str(email).strip().lower()
    code = str(code).strip()

    if not email or not code:
        return jsonify({"error": "Email and code required"}), 400

    if not verify_code(email, code):
        return jsonify({"error": "Invalid or expired code SIUUUU 69420"}), 401

    profile = Profile.query.filter_by(email=email).first()

    if profile:
        # Existing user — log them in
        token = issue_token(profile)
        return jsonify({"verified": True, "exists": True, "token": token, "id": profile.id}), 200

    # New user: hand out a short-lived proof that this email was verified
    return jsonify({"verified": True, "exists": False, "signup_token": make_signup_token(email)}), 200