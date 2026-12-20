"""الأمان: مفاتيح التشفير، تشفير الحقول الحساسة، كلمات المرور، رموز الوصول."""
import hashlib
import os
import secrets
import string

from cryptography.fernet import Fernet, InvalidToken
from werkzeug.security import check_password_hash, generate_password_hash


def _load_or_create(path, factory, mode=0o600):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    data = factory()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return data


class Keys:
    def __init__(self, data_dir):
        self.secret = _load_or_create(os.path.join(data_dir, "secret.key"), lambda: secrets.token_bytes(48))
        self.field = _load_or_create(os.path.join(data_dir, "field.key"), Fernet.generate_key)
        self._fernet = Fernet(self.field)

    def encrypt(self, text):
        if text is None or text == "":
            return None
        return self._fernet.encrypt(text.encode("utf-8")).decode("ascii")

    def decrypt(self, token):
        if not token:
            return None
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except InvalidToken:
            return None


def hash_password(pw):
    return generate_password_hash(pw, method="scrypt")


def verify_password(pw_hash, pw):
    return check_password_hash(pw_hash, pw)


def password_problem(pw):
    """يعيد نص المشكلة أو None إذا كانت كلمة المرور مقبولة."""
    if len(pw or "") < 8:
        return "كلمة المرور يجب ألا تقل عن 8 أحرف"
    if pw.isdigit() or pw.isalpha():
        return "كلمة المرور يجب أن تجمع بين الأحرف والأرقام"
    return None


_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def student_code():
    return "".join(secrets.choice(_ALPHABET) for _ in range(8))


def share_token():
    return secrets.token_urlsafe(24)


def sha256_text(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def temp_password():
    chars = string.ascii_letters + string.digits
    while True:
        p = "".join(secrets.choice(chars) for _ in range(10))
        if password_problem(p) is None:
            return p
