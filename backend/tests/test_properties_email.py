from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from tori import account_mail
from tori.account import Mailbox
from tori.address import ascii_domain

deterministic = settings(derandomize=True, deadline=None, max_examples=200)
words = st.text("abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=8)
locals_ = st.lists(words, min_size=1, max_size=4).map(".".join)
domains = st.sampled_from(
    ["gmail.com", "googlemail.com", "example.com", "tori.vn", "bücher.de"]
)
# Any text, short enough that lower-casing cannot pass the length limit.
unicode_addresses = st.tuples(
    st.text(min_size=1, max_size=30), st.text(min_size=1, max_size=30)
).map(lambda parts: f"{parts[0]}@{parts[1]}.com")


def cap_key(email: str) -> str:
    keys: list[str] = []

    def count(db: object, key: str, window: datetime) -> int:
        keys.append(key)
        return 1

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(account_mail, "count_attempt", count)
        patch.setattr(
            account_mail, "half_hour", lambda: datetime(2026, 1, 1, tzinfo=UTC)
        )
        assert account_mail.recipient_allowed(Mock(), email)
    return keys[0]


@deterministic
@given(unicode_addresses)
def test_normalising_twice_changes_nothing_and_keeps_the_cap_key(raw: str) -> None:
    try:
        email = Mailbox(email=raw).email
    except ValueError:
        return
    assert Mailbox(email=email).email == email
    assert cap_key(email) == cap_key(raw)


@deterministic
@given(st.integers(1, 242))
@example(121)
@example(122)
@example(242)
def test_an_accepted_address_stays_accepted(length: int) -> None:
    # U+0130 lower-cases to two characters, so a long one passes max_length raw.
    raw = "\u0130" * length + "@example.com"
    try:
        email = Mailbox(email=raw).email
    except ValueError:
        assert len(raw.lower()) > 254
        return
    assert len(email) <= 254
    assert Mailbox(email=email).email == email


@deterministic
@given(locals_, domains)
def test_address_and_cap_key_ignore_case_and_outer_spaces(
    local: str, domain: str
) -> None:
    email = f"{local}@{domain}"
    shouted = f"  {local.upper()}@{domain.upper()} "
    assert Mailbox(email=shouted).email == email
    assert cap_key(shouted) == cap_key(email)


@deterministic
@given(locals_, words, st.sampled_from(["gmail.com", "googlemail.com"]))
def test_gmail_dots_and_tags_fold_in_the_cap_key_only(
    local: str, tag: str, domain: str
) -> None:
    spelled = f"{local}+{tag}@{domain}"
    assert cap_key(spelled) == cap_key(local.replace(".", "") + "@gmail.com")
    # The stored and mailed address keeps its dots, tag and domain.
    assert Mailbox(email=spelled).email == spelled


@deterministic
@given(words, words, words)
def test_other_domains_fold_tags_but_not_dots(a: str, b: str, tag: str) -> None:
    assert cap_key(f"{a}.{b}+{tag}@example.com") == cap_key(f"{a}.{b}@example.com")
    assert cap_key(f"{a}.{b}@example.com") != cap_key(f"{a}{b}@example.com")


stops = st.sampled_from([".", "\u3002", "\uff0e", "\uff61"])
# Each tuple holds spellings of one label.
idn_labels = st.sampled_from(
    [
        ("b\u00fccher", "bu\u0308cher", "B\u00dcCHER", "xn--bcher-kva"),
        ("stra\u00dfe", "xn--strae-oqa"),
        (
            "example",
            "\uff45\uff58\uff41\uff4d\uff50\uff4c\uff45",
            "exam\u034fple",
        ),
        ("\u2615", "xn--53h"),
    ]
)


@deterministic
@given(locals_, st.data())
def test_every_spelling_of_a_domain_has_one_cap_key(
    local: str, data: st.DataObject
) -> None:
    labels = data.draw(st.lists(idn_labels, min_size=1, max_size=3))
    spelled = f"{local}@" + "".join(
        data.draw(st.sampled_from(item)) + data.draw(stops) for item in labels
    )
    plain = f"{local}@" + "".join(f"{item[0]}." for item in labels)
    email = Mailbox(email=f"{spelled}com").email
    assert cap_key(email) == cap_key(f"{spelled}com") == cap_key(f"{plain}com")


@deterministic
@given(locals_, words, stops)
def test_an_ideographic_stop_is_read_as_a_dot(local: str, name: str, stop: str) -> None:
    email = Mailbox(email=f"{local}@{name}{stop}com").email
    assert email == f"{local}@{name}.com"


def test_sharp_s_is_its_own_domain() -> None:
    # Non-transitional: IDNA2003 folded these into one.
    assert cap_key("a@stra\u00dfe.de") != cap_key("a@strasse.de")


@deterministic
@given(
    st.sampled_from(["\x00", "\x01", "\x7f", "\u200b", "\u200d", "\u2028", " "]),
    stops,
    words,
)
def test_unsafe_characters_and_shapes_stay_refused(
    bad: str, stop: str, word: str
) -> None:
    for email in (
        f"a@{word}{bad}x{stop}com",
        f"a{bad}b@{word}{stop}com",
        f"a@{word}{stop}com{stop}",
        f"a@{word}{stop}{stop}com",
        f"a@{stop}{word}.com",
        f"a@{'a' * 64}{stop}com",
        f"{'a' * 250}@{word}{stop}com",
        f"a@{word}{stop}com\u2024",
    ):
        with pytest.raises(ValueError):
            Mailbox(email=email)


def test_an_overlong_label_is_refused_in_its_dns_form() -> None:
    with pytest.raises(UnicodeError):
        ascii_domain("\u00fc" * 60 + ".com")
