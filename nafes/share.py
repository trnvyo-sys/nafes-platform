"""رموز الروابط العامة للاختبارات."""
import secrets


def make_token():
    return secrets.token_urlsafe(24)
