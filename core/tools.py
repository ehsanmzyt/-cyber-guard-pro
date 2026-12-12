
import base64
import hashlib
from collections import Counter


def caesar(text, shift, decrypt=False):
    if decrypt:
        shift = -shift

    out = []

    for ch in text:
        if ch.isalpha() and ch.isascii():
            base = ord("A") if ch.isupper() else ord("a")
            out.append(chr((ord(ch) - base + shift) % 26 + base))
        else:
            out.append(ch)

    return "".join(out)


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def base64_encode(text):
    return base64.b64encode(
        text.encode("utf-8")
    ).decode("ascii")


def base64_decode(text):
    return base64.b64decode(
        text.encode("ascii"),
        validate=True
    ).decode("utf-8")


def analyze_logs(text):
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    failed = [
        line for line in lines
        if "failed" in line.lower()
        or "denied" in line.lower()
    ]

    errors = [
        line for line in lines
        if "error" in line.lower()
    ]

    ips = []

    for line in lines:
        for token in line.replace(",", " ").split():
            parts = token.split(".")

            if (
                len(parts) == 4
                and all(
                    part.isdigit()
                    and 0 <= int(part) <= 255
                    for part in parts
                )
            ):
                ips.append(token)

    return {
        "lines": len(lines),
        "failed": len(failed),
        "errors": len(errors),
        "ips": Counter(ips).most_common(5),
    }


def simulate_rate_limit(request_count, limit):
    # شبیه‌سازی آفلاین؛ هیچ درخواستی ارسال نمی‌شود.
    request_count = max(0, int(request_count))
    limit = max(0, int(limit))

    allowed = min(request_count, limit)
    blocked = request_count - allowed

    return allowed, blocked
