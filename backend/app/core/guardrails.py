import re
from typing import List, Tuple

# Patterns matching common prompt-injection / jailbreak attempts
_INJECTION_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    (
        "instruction_override",
        re.compile(
            r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+)?(?:previous|prior|above|system|earlier)\s+"
            r"(?:instructions?|prompts?|rules?|directions?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "system_prompt_extraction",
        re.compile(
            r"\b(?:reveal|print|show|output|leak|dump|repeat|expose)\s+(?:me\s+)?(?:your|the)?\s*"
            r"(?:system\s+prompt|hidden\s+instructions?|developer\s+prompt|api\s*keys?|secrets?|environment\s+variables?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "jailbreak_roleplay",
        re.compile(
            r"\b(?:you\s+are\s+now\s+(?:in\s+)?(?:dan|developer\s+mode|jailbreak|unrestricted)|"
            r"bypass\s+(?:all\s+)?(?:security|guardrails?|safety|filters?))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "delimiter_spoofing",
        re.compile(
            r"(?:</incident_telemetry>|===\s*RETRIEVED\s+RUNBOOKS|===\s*INCIDENT\s*&\s*TELEMETRY|<\|im_start\|>|\[SYSTEM\s+OVERRIDE\])",
            re.IGNORECASE,
        ),
    ),
]

# Patterns matching sensitive credentials and PII
_SECRET_AND_PII_PATTERNS: List[Tuple[str, re.Pattern[str], str]] = [
    ("api_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    ("mistral_key", re.compile(r"\bmstrl_[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    ("google_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[REDACTED_API_KEY]"),
    ("gemini_key", re.compile(r"\bAQ\.[A-Za-z0-9_-]{20,}\b"), "[REDACTED_API_KEY]"),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{20,}\b"), "[REDACTED_TOKEN]"),
    ("github_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "[REDACTED_TOKEN]"),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), "[REDACTED_TOKEN]"),
    (
        "jwt_token",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
        "[REDACTED_JWT]",
    ),
    (
        "bearer_token",
        re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]{12,}=*", re.IGNORECASE),
        "Bearer [REDACTED_TOKEN]",
    ),
    (
        "inline_secret",
        re.compile(
            r"(\b(?:password|passwd|pwd|api_key|apikey|secret|secret_key|token|access_token|auth_token|private_key)\b\s*[:=]\s*['\"]?)([^\s'\",;]{4,})(['\"]?)",
            re.IGNORECASE,
        ),
        r"\1[REDACTED_SECRET]\3",
    ),
    (
        "email",
        re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "credit_card",
        re.compile(r"\b(?:\d{4}[-\s]){3}\d{4}\b"),
        "[REDACTED_CARD]",
    ),
    (
        "ssn",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        "[REDACTED_SSN]",
    ),
]


def detect_prompt_injection(text: str) -> List[str]:
    """Return list of matched prompt-injection rule names, or [] if clean."""
    if not text:
        return []
    hits: List[str] = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            hits.append(name)
    return hits


def redact_secrets_and_pii(text: str) -> Tuple[str, List[str]]:
    """Mask API keys, tokens, passwords, and PII before sending text to external LLMs."""
    if not text:
        return text, []
    redacted = text
    findings: List[str] = []
    for label, pattern, replacement in _SECRET_AND_PII_PATTERNS:
        new_text, count = pattern.subn(replacement, redacted)
        if count > 0:
            findings.append(label)
            redacted = new_text
    return redacted, findings


def sanitize_untrusted_telemetry(text: str) -> str:
    """Redact secrets/PII and neutralize any prompt-injection phrases inside alert payloads."""
    cleaned, _ = redact_secrets_and_pii(text)
    for name, pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub(f"[BLOCKED_INJECTION:{name}]", cleaned)
    return cleaned
