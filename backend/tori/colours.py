"""The plain colours of the shop's filter, and which maker's names stand for each.

A name is listed under every plain colour it says ("Black/Red" is black and red). Names
that say none were looked up in the maker's photos; without a clear photo they are
"other", and so is every name that is not listed here.
"""

import re
from collections.abc import Iterable
from typing import Literal, get_args

from sqlalchemy import ColumnElement, and_

Colour = Literal[
    "black",
    "white",
    "grey",
    "red",
    "orange",
    "yellow",
    "green",
    "blue",
    "purple",
    "pink",
    "brown",
    "other",
]
order: tuple[Colour, ...] = get_args(Colour)

# In small letters. Silver and titanium count as grey; bronze and beige as brown.
names: dict[Colour, tuple[str, ...]] = {
    "black": (
        "black",
        "matt black",
        "matte black",
        "gloss black",
        "space black",
        "matte trek black",
        "abyss black/chrome",
        "black/blue",
        "black/gray",
        "black/red",
        "gloss rusted red / satin black reflective",
        "stealth",  # photo of the Canyon Endurace
    ),
    "white": (
        "white",
        "gloss white",
        "traildust white",
        "white red",
        "satin red tint diffused / fiery red / white",
        "milk",  # photo of the Canyon Grizl
    ),
    "grey": (
        "silver",
        "moon silver",
        "anchor grey",
        "lake grey",
        "matte lithium grey",
        "plasma grey pearl",
        "black/gray",
        "abyss black/chrome",
        "blasted titanium",
        "matte steel",
        "smoke",  # photos of the CamelBak Podium
        "carbon",
        "gloss dolomite metallic",  # photo of the Specialized Tarmac
    ),
    "red": (
        "red",
        "plum red",
        "vivid red",
        "crimson",
        "black/red",
        "white red",
        "gloss rusted red / satin black reflective",
        "satin red tint diffused / fiery red / white",
        "lava",  # photo of the Trek Marlin
    ),
    "orange": ("orange", "adventure orange"),
    "yellow": (
        "yellow",
        "light yellow",
        "gloss ion / smoke liquid metal",  # photo of the Specialized Chisel
    ),
    "green": (
        "green",
        "racing green",
        "forest green",
        "asphalt green",
        "phantom green",
        "dried matcha",
        "gleaming olive",
        "deep fern",
        "fjord blue to miami green fade",
        "spruce",  # photo of the Giant Defy
        "liquid forest",  # photo of the Canyon Strive
        "aloe",  # photo of the Canyon Neuron
    ),
    "blue": (
        "blue",
        "dark blue",
        "navy blue",
        "belgian blue",
        "brompton blue",
        "crystal blue",
        "black/blue",
        "fjord blue to miami green fade",
        "lunar ice",  # photo of the Brompton C Line
        "mercury teal",  # photos of the CamelBak Podium
        "mercury deep sea",
    ),
    "purple": (
        "purple",
        "purpe",  # as CamelBak writes it
        "off berry",  # photo of the Canyon Grizl
    ),
    "pink": (
        "pink",
        "mercury blush",  # photo of the CamelBak Podium
    ),
    "brown": (
        "bronze",
        "bronze age",
        "milk tea",  # photo of the Canyon Endurace
        "doppio",  # photo of the Canyon Neuron, dark coffee
    ),
    # Looked at, and still no plain colour: no photo, or a photo between two.
    "other": ("pacific lacquer", "mercury fog"),
}
# A saddle's width is stored where other products have a colour.
no_colour = r"^(standard|\d+\s*mm|)$"


def plain_colours(finishes: Iterable[str]) -> list[Colour]:
    """The filter's colours for the stored names, in the order of the filter."""
    found: set[Colour] = set()
    for name in (finish.lower() for finish in finishes):
        if not re.match(no_colour, name):
            found |= {colour for colour in order if name in names[colour]} or {"other"}
    return [colour for colour in order if colour in found]


def in_colour(finish: ColumnElement[str], colour: Colour) -> ColumnElement[bool]:
    """The same rule for the database; the finish is in small letters."""
    if colour != "other":
        return finish.in_(names[colour])
    listed = [name for plain in order if plain != "other" for name in names[plain]]
    return and_(finish.not_in(listed), ~finish.regexp_match(no_colour))
