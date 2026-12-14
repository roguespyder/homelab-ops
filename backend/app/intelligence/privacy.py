"""Remove common credential forms at every conversation boundary."""

import re


def safe_text(value: str, state=None) -> str:
    if state is not None:
        for secret in (state.api_token, state.settings.openai_api_key):
            if secret:
                raw = secret.get_secret_value()
                if len(raw) >= 8:
                    value = value.replace(raw, "[redacted]")
                elif raw:
                    value = re.sub(
                        r"(?<![\w-])" + re.escape(raw) + r"(?![\w-])", "[redacted]", value
                    )
    value = re.sub(
        r"-----BEGIN [^-\n]*PRIVATE KEY-----[\s\S]*?(?:-----END [^-\n]*PRIVATE KEY-----|$)",
        "[redacted]",
        value,
    )
    value = re.sub(r"(?i)\b(Bearer|Basic)\s+[\w./+=~-]+", r"\1 [redacted]", value)
    value = re.sub(
        r"""(?i)(api[_-]?key|access[_-]?key|authorization|token|pass(?:word|wd)|secret|credential)["']?\s*[:=]\s*(?:"[^"]*"|'[^']*'|[^\s,;]+)""",
        r"\1=[redacted]",
        value,
    )
    value = re.sub(r"(://)[^\s/@]+@", r"\1[redacted]@", value)
    value = re.sub(
        r"\b(?:sk-[\w-]{12,}|gh[pousr]_[\w]{12,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)\b", "[redacted]", value
    )
    return "".join(c for c in value if c.isprintable() or c in "\n\t").strip()
