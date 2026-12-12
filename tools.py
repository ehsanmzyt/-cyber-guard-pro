import base64
import hashlib
import string
from collections import Counter

def caesar(text, shift, decrypt=False):
    if decrypt:
        shift = -shift
    out = []
    for ch in text:
        if ch.isalpha() and ch.isascii():
            base = ord('A') if ch.isupper() else ord('a')
            out.append(chr((ord(ch) - base + shift) % 26 + base))
        else:
            out.append(ch)
    return "".join(out)

def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def base64_encode(text):
    return base64.b64encode(text.encode("utf-8")).decode("ascii")

def base64_decode(text):
    return base64.b64decode(text.encode("ascii"), validate=True).decode("utf-8")

def analyze_logs(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    failed = [line for line in lines if "failed" in line.lower() or "denied" in line.lower()]
    errors = [line for line in lines if "error" in line.lower()]
    ips = []
    for line in lines:
        for token in line.replace(",", " ").split():
            if token.count(".") == 3 and all(p.isdigit() and 0 <= int(p) <= 255 for p in token.split(".")):
                ips.append(token)
    top_ips = Counter(ips).most_common(5)
    return {"lines": len(lines), "failed": len(failed), "errors": len(errors), "ips": top_ips}

def simulate_rate_limit(request_count, limit):
    # Offline arithmetic only: this function sends no network traffic.
    allowed = min(max(request_count, 0), max(limit, 0))
    blocked = max(request_count - limit, 0)
    return allowed, blocked
