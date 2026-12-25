from threading import BoundedSemaphore

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

# OWASP's recommended Argon2id minimum: 19 MiB per hash.
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)
_UNUSABLE_HASH = _hasher.hash("no account has this hash")
# Many logins at once must not fill a small server. More than two would not be faster there either.
_at_once = BoundedSemaphore(2)


def hash_password(password: str) -> str:
    with _at_once:
        return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Check a password. With no hash, do the same amount of work and return False,
    so response times do not reveal which emails have accounts."""
    try:
        with _at_once:
            matches = _hasher.verify(password_hash or _UNUSABLE_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return matches and password_hash is not None
