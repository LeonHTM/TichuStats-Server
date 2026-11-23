import secrets
from datetime import datetime, timedelta
from extensions import db

DEFAULT_SHARE_SECONDS = 604800  # 7 days
MAX_SHARE_SECONDS = 365 * 24 * 3600  # 365 days cap


def _new_token():
    return secrets.token_urlsafe(16)  


class ShareLink(db.Model):
    __tablename__ = "share_links"

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(32), unique=True, index=True, nullable=False, default=_new_token)
    game_id = db.Column(db.Integer, db.ForeignKey("games.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by = db.Column(db.Integer, nullable=True)  # profile id of the user who shared it
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)

    game = db.relationship("Game", back_populates="share_links")

    @property
    def is_expired(self):
        return datetime.utcnow() >= self.expires_at

    def to_dict(self):
        return {
            "token": self.token,
            "game_id": self.game_id,
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "expired": self.is_expired,
        }


# Create new share link 
def create_share_link(game_id, created_by=None, seconds=DEFAULT_SHARE_SECONDS):
    if seconds is None or seconds <= 0:
        raise ValueError("Duration must be positive")
    seconds = min(int(seconds), MAX_SHARE_SECONDS)

    link = ShareLink(
        game_id=game_id,
        created_by=created_by,
        expires_at=datetime.utcnow() + timedelta(seconds=seconds),
    )
    db.session.add(link)
    db.session.commit()
    return link


# Return the link if it exists and has not expired, otherwise nnone
def get_valid_link(token):
    if not token:
        return None
    link = ShareLink.query.filter_by(token=token).first()
    if link is None or link.is_expired:
        return None
    return link



def get_active_links(game_id):
    return (
        ShareLink.query
        .filter(ShareLink.game_id == game_id, ShareLink.expires_at > datetime.utcnow())
        .order_by(ShareLink.created_at.desc())
        .all()
    )


# Revoke a single link (
def revoke_link(token, game_id=None):
    query = ShareLink.query.filter_by(token=token)
    if game_id is not None:
        query = query.filter_by(game_id=game_id)  # make sure it belongs to that game
    deleted = query.delete()
    db.session.commit()
    return deleted > 0




# Delete expired rows (
def cleanup_expired():
    deleted = ShareLink.query.filter(ShareLink.expires_at <= datetime.utcnow()).delete()
    db.session.commit()
    return deleted