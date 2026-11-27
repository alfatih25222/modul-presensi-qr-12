import io
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Tuple

import jwt
import qrcode

SECRET_KEY = os.getenv("QR_SECRET_KEY", "super-secret-qr-attendance-key-2026")
ALGORITHM = "HS256"


def generate_attendance_qr(schedule_id: int, valid_minutes: int = 15) -> Tuple[Any, str]:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=valid_minutes)
    payload = {
        "schedule_id": schedule_id,
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": expires_at,
    }
    token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
    qr = qrcode.make(token)
    return qr, token


def decode_attendance_token(token: str) -> Dict[str, Any]:
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])


def qr_to_png_bytes(qr: Any) -> bytes:
    buffer = io.BytesIO()
    qr.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer.getvalue()
