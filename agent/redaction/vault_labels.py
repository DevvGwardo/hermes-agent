"""Labelled Vault secret redaction for prose and CLI init output.

HashiCorp Vault init and recovery workflows emit unprefixed secrets after
multi-word labels in ordinary prose or session titles (``Vault unseal key: …``,
``Unseal Key 1: …``, ``Vault recovery key: …``, ``Vault root token: …``).
Because those labels contain spaces and are not line-anchored, the YAML and
ENV assignment passes never see them (#170947). Matching only after explicit
Vault secret labels preserves unrelated 64-char hex digests such as SHA-256
checksums and commit hashes.
"""

import re

from agent.redact_db_url import _DSN_PW_PLACEHOLDER_RE

_VAULT_LABEL_GATE_RE = re.compile(r"unseal|recovery|root[ \t]+token", re.IGNORECASE)

_VAULT_LABEL_RE = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"((?:vault[ \t]{1,8}|initial[ \t]{1,8})?"
    r"(?:(?:unseal|recovery)[ \t]{1,8}keys?(?:[ \t]{1,8}#?\d{1,3})?|root[ \t]{1,8}token))"
    r"([ \t]{0,8}:[ \t]{0,16})"
    r'("(?:\\[^\r\n]|[^"\\\r\n])++"'
    r"|'(?:''|[^'\r\n])++'"
    r"|`[^`\r\n]++`"
    r'|[^\s"\'`]++)',
    re.IGNORECASE,
)

_ALREADY_MASKED_RE = re.compile(r"[A-Za-z0-9_./+=-]{4,8}\.\.\.[A-Za-z0-9_./+=-]{4}")
_LITERAL_NON_SECRETS = frozenset({"true", "false", "yes", "no", "on", "off", "null", "none"})


def redact_labelled_vault_secrets(text: str, mask, looks_like_opaque, is_reference_value) -> str:
    """Mask opaque values following explicit Vault unseal, recovery, or root-token labels."""
    if ":" not in text or not _VAULT_LABEL_GATE_RE.search(text):
        return text

    def _sub(m: "re.Match[str]") -> str:
        label, sep, raw = m.groups()
        quote = raw[0] if len(raw) >= 2 and raw[0] in "\"'`" and raw[-1] == raw[0] else ""
        suffix = ""
        if quote:
            inner = raw[1:-1]
        else:
            stripped = raw.rstrip(".,;)]")
            suffix = raw[len(stripped):]
            inner = stripped

        if (
            not inner
            or inner == "***"
            or inner.startswith("«redacted")
            or _ALREADY_MASKED_RE.fullmatch(inner)
            or inner.lower() in _LITERAL_NON_SECRETS
            or _DSN_PW_PLACEHOLDER_RE.fullmatch(inner)
            or (inner.startswith("{{") and inner.endswith("}}"))
            or is_reference_value(inner)
            or not looks_like_opaque(inner)
        ):
            return m.group(0)

        return f"{label}{sep}{quote}{mask(inner)}{quote}{suffix}"

    return _VAULT_LABEL_RE.sub(_sub, text)
