import os
from datetime import datetime, timedelta, timezone
import jwt
from dotenv import load_dotenv
from argon2 import PasswordHasher
from argon2.exceptions import (
    VerifyMismatchError,
    VerificationError,
    InvalidHashError,
)
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import database

load_dotenv()
password_hasher = PasswordHasher()
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30
bearer_scheme = HTTPBearer(auto_error=False)

def get_jwt_secret():
    """Get JWT secret and reject missing or weak configuration."""
    secret = os.getenv("JWT_SECRET")
    if not secret or len(secret) < 32:
        raise RuntimeError(
            "JWT_SECRET is missing or too weak. Check your .env file."
        )
    return secret

# ---------- Authentication helpers ----------
def hash_password(password: str) -> str:
    if not password or len(password) < 12:
        raise ValueError("Password must contain at least 12 characters.")
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    try:
        return password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
):
    """Validate Bearer token, fetch user row, and return dict.

    Row access uses positional indexes to work with standard SQLite connections
    (no sqlite3.Row). Column order: id, tenant_id, email, role, tenant_status.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication."
        )
    token = credentials.credentials
    secret = get_jwt_secret()
    try:
        payload = jwt.decode(token, secret, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired."
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token."
        )
    user_id = payload.get("sub")
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload."
        )
    conn = database.get_db_connection()
    cur = conn.execute(
        """
    SELECT
        users.id,
        users.tenant_id,
        users.email,
        users.role,
        tenants.status AS tenant_status
    FROM users
    JOIN tenants ON tenants.id = users.tenant_id
    WHERE users.id = ?
    """,
    (user_id,),
    )
    user = cur.fetchone()
    conn.close()
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized"
    )
    if user is None or user[4] != "ACTIVE":
        raise unauthorized
    return {"id": user[0], "tenant_id": user[1], "email": user[2], "role": user[3]}

