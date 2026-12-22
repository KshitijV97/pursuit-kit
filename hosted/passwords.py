"""New password rules shared by hosted forms and the desktop harness."""

MIN_LENGTH = 12
MAX_LENGTH = 1024
REJECTIONS = {
    "weak_password": "This password is too weak. Try a longer, more varied password.",
    "same_password": "Choose a password different from your current password.",
}


def password_error(value):
    if not isinstance(value, str) or len(value) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(value) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH:,} characters."
    return ""
