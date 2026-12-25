"""Check what an answer says a product is made of against the text of its record.

Only what can be read out of the makers' wording is checked: the kind of brakes and fork,
the material of the frame, the number of gears and the names of makers and their parts.
"""

import re

from tori.assistant_rules import clauses, negated

# What an answer calls it, and what a record says where that is true.
_features = [
    (re.compile(claim, re.IGNORECASE), re.compile(evidence))
    for claim, evidence in {
        r"\bphanh (?:vành|càng)\b|\brim.?brakes?\b|\bv-?brakes?\b": (
            r"rim.?brake|v-?brake|phanh vành|phanh càng|linear.?pull|dual.?pivot"
        ),
        r"\bphanh đĩa\b|\bdisc brakes?\b": (
            r"\bdisc\b|phanh đĩa|đĩa (?:phanh|dầu|cơ|thủy lực|thuỷ lực)|hydraul|rotor"
        ),
        r"\bphanh (?:đĩa )?(?:dầu|thủy lực|thuỷ lực)\b|\bhydraulic\b": (
            r"hydraul|thủy lực|thuỷ lực|phanh dầu"
        ),
        r"\bphuộc (?:nhún|hơi|lò xo|giảm)\b|\bgiảm xóc\b|\bsuspension\b": (
            # Some makers list a rigid fork under the heading "Suspension".
            r"suspension (?:fork|travel|block)|\btravel\b|giảm xóc|hành trình|rockshox|suntour"
            r"|future shock|rear shock|\bfox\b|\bspring\b|lò xo|nhún"
        ),
        r"\bphanh (?:đĩa )?cơ\b|\bmechanical (?:disc )?brakes?\b": (
            r"mechanical[^',]{0,12}brake|phanh (?:đĩa )?cơ|v-?brake|linear.?pull"
        ),
        r"\b(?:phuộc|giảm xóc) sau\b|\brear (?:shock|suspension)\b|\bfull.suspension\b": (
            r"rear (?:shock|travel)|giảm xóc[^',]{0,16}sau|full.suspension"
        ),
        r"\bdi2\b|\baxs\b|\betap\b|\bđiện tử\b|\belectronic\b": (
            r"\bdi2\b|\baxs\b|etap|electronic|điện tử"
        ),
        r"\bkhóa chữ U\b|\bu-?lock\b": r"u-?lock|chữ u",
        r"\bphuộc hơi\b|\bair (?:fork|suspension)\b": r"\bair\b|\bhơi\b",
        r"\btrợ lực\b|\bđộng cơ\b|\belectric\b|\bmotor\b": (
            r"electric|e-bike|battery|motor|bosch|motiq|trợ lực|động cơ"
        ),
    }.items()
]
_materials = {
    "carbon": r"carbon|composite|\bcfr?\b|\bfact\b",
    "aluminium": r"nhôm|alum|alloy|alux+|\bal\b|\balr\b",
    "steel": r"thép|steel",
    "titanium": r"titan",
}
_made_of = re.compile(
    r"\bkhung (?:xe )?(?:(?:được )?(?:bằng|làm bằng|là|chất liệu|hợp kim) )*"
    r"(?P<vi>carbon|nhôm|thép|titan)"
    r"|\b(?P<en>carbon|alumini?um|alloy|steel|titanium)(?: fib(?:er|re))? frame\b",
    re.IGNORECASE,
)
_frame = re.compile(
    r"'(?:khung(?: xe| sườn)?|material|[^':]*\bframe(?:set)?)': (?:'([^']*)'|\"([^\"]*)\")"
)
# "It stops better than a rim brake" says nothing of its own kind.
_compared = re.compile(
    r"\b(?:hơn|kém|bằng|so với|như|khác|than|like|unlike|to)\s+(?:(?:loại|a|an|the)\s+)?$",
    re.IGNORECASE,
)
_gears = re.compile(
    r"\b(\d{1,2})[\s-]*(?:tốc độ|speeds?|spd)\b|\b[1-3]\s?[x×]\s?(\d{1,2})\b(?!\s*mm|[.,/]\d)",
    re.IGNORECASE,
)
_two_rings = re.compile(r"\b[2-5]\d/[2-5]\d(?!\d)|number of chainrings': '?2")
part_makers = (
    r"shimano|sram|tektro|rockshox|suntour|fox|bosch|schwalbe|maxxis|kenda|bontrager"
    r"|magura|microshift|kmc|fizik|vittoria|continental"
)
# "Shimano 105": a maker, and a name that has a capital or a number.
_component = re.compile(
    rf"\b(?i:({part_makers}))\b(?:\s+((?=\w*[A-Z\d])[A-Za-z\d][\w-]*))?"
)


def specs_hold(text: str, told: str, *, alone: bool = True) -> bool:
    """Whether a sentence says of a product what its record, in small letters, says."""
    if "'specs': {'" not in told:
        return True
    return all(
        _clause_holds(clause, told)
        for clause in clauses.split(text)
        # "We have no e-bike with three wheels" denies nothing of one product.
        if alone or not negated.search(clause)
    )


def _clause_holds(clause: str, told: str) -> bool:
    denied = negated.search(clause)
    for claim, evidence in _features:
        said = claim.search(clause)
        if said is None or _compared.search(clause[: said.start()]):
            continue
        # "It has no disc brakes" is a claim, too.
        absent = denied is not None and denied.start() < said.start()
        if absent == bool(evidence.search(told)):
            return False
    if denied:
        return True
    frame = " ".join(
        filter(None, (part for two in _frame.findall(told) for part in two))
    )
    made_of = {name for name, words in _materials.items() if re.search(words, frame)}
    for match in _made_of.finditer(clause):
        material = (match["vi"] or match["en"]).casefold()
        name = next(
            name for name, words in _materials.items() if re.search(words, material)
        )
        if made_of and name not in made_of:
            return False
    gears = _numbers(told)
    rings = 2 if _two_rings.search(told) else 1
    if gears and not _numbers(clause) <= gears | {rings * one for one in gears}:
        return False
    return all(
        maker.casefold() in told
        and re.search(rf"\b{re.escape(name.casefold())}(?![a-z\d])", told)
        for maker, name in _component.findall(clause)
    )


def _numbers(text: str) -> set[int]:
    return {int(one or other) for one, other in _gears.findall(text)}
