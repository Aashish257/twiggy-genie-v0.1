import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.passwords import hash_password, verify_password
from app.models import Profile, User
from app.schemas.user import EvalProfile, ProfileCreate, ProfileUpdate


class EmailTaken(Exception):
    pass


def _add_user(session: Session, user: User, profile: ProfileCreate) -> uuid.UUID:
    session.add(user)
    session.flush()
    session.add(Profile(user_id=user.id, **profile.model_dump()))
    session.commit()
    return user.id


def register(session: Session, email: str, password: str, profile: ProfileCreate) -> uuid.UUID:
    user = User(email=email, password_hash=hash_password(password))
    try:
        return _add_user(session, user, profile)
    except IntegrityError as error:
        # Relying on the unique constraint also covers simultaneous sign-ups.
        session.rollback()
        if error.orig.diag.constraint_name == "uq_users_email":
            raise EmailTaken from error
        raise


def create_eval_user(session: Session, profile: EvalProfile) -> uuid.UUID:
    # ".invalid" is reserved, so nobody can sign up with one of these addresses.
    user = User(email=f"eval-{uuid.uuid4()}@eval.invalid")
    values = profile.model_dump(exclude={"budget"})
    return _add_user(session, user, ProfileCreate(**values, default_budget=profile.budget))


def authenticate(session: Session, email: str, password: str) -> uuid.UUID | None:
    user = session.scalar(select(User).where(User.email == email))
    matches = verify_password(user.password_hash if user else None, password)
    return user.id if user and matches else None


def get_profile(session: Session, user_id: uuid.UUID) -> Profile:
    return session.get_one(Profile, user_id)


def update_profile(session: Session, user_id: uuid.UUID, update: ProfileUpdate) -> Profile:
    # Locked so that simultaneous updates are applied one after the other.
    profile = session.get_one(Profile, user_id, with_for_update=True, populate_existing=True)
    changes = update.changes()

    # An address belongs to its city, and coordinates belong to their address.
    if changes.get("city", profile.city) != profile.city:
        changes = {"address": None, "lat": None, "lng": None} | changes
    elif changes.get("address", profile.address) != profile.address:
        changes = {"lat": None, "lng": None} | changes

    changed = {name: value for name, value in changes.items() if getattr(profile, name) != value}
    if changed:
        for name, value in changed.items():
            setattr(profile, name, value)
        if changed.keys() != {"remember_orders"}:
            # The order memory has no effect on an order that is waiting to be confirmed.
            profile.version += 1
    session.commit()
    return profile
