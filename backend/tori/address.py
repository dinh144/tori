"""How an email address is spelled in checks, lookups and keys.

The Unicode and punycode forms of one domain share a mail cap (`ascii_domain`) but
stay two accounts (`normalize_email`).
"""

import idna

# The full stops IDNA reads as "." between labels: U+3002, U+FF0E, U+FF61.
ideographic_stops = "\u3002\uff0e\uff61"


def with_dots(email: str) -> str:
    """The address as typed, but trimmed and with "." between domain labels."""
    local, separator, domain = email.strip().partition("@")
    stops = str.maketrans(ideographic_stops, "...")
    return local + separator + domain.translate(stops)


def normalize_email(email: str) -> str:
    """The account key: `with_dots` in lower case. Punycode is not decoded."""
    return with_dots(email.lower())


def ascii_domain(domain: str) -> str:
    """The one DNS form of a domain (UTS46, non-transitional), for checks and keys.

    Raises UnicodeError. Labels are not held to IDNA2008: emoji domains stay usable.
    """
    mapped = idna.uts46_remap(domain, std3_rules=False, transitional=False)
    labels = [
        label if label.isascii() else "xn--" + label.encode("punycode").decode()
        for label in mapped.split(".")
    ]
    # A last empty label is a trailing dot: Mailbox refuses it, older orders have it.
    if any(len(label) > 63 for label in labels) or "" in labels[:-1]:
        raise UnicodeError("Invalid domain label")
    return ".".join(labels)
