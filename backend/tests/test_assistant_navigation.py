from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from tori import assistant_navigation
from tori.catalogue import Language


@pytest.mark.parametrize(
    ("message", "args"),
    [
        ("Show me in-stock bikes in stock", {"in_stock": True}),
        ("Show me bikes in stock", {"in_stock": "true"}),
    ],
)
def test_filter_rejects_repeated_stock_and_coerced_stock(
    message: str, args: dict[str, object]
) -> None:
    assert (
        assistant_navigation.navigation_args("filter_bikes", args, message, "en")
        is None
    )


def test_open_uses_the_exact_localized_bicycle_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = MagicMock(spec=Session)
    session.__enter__.return_value = session
    monkeypatch.setattr(assistant_navigation, "database_engine", lambda: None)
    monkeypatch.setattr(assistant_navigation, "Session", lambda engine: session)

    def catalogue(db: Session, locale: Language) -> list[dict[str, str]]:
        assert db is session and locale == "vi"
        return [
            {"kind": "bike", "slug": "escape", "name": "Giant  Đường Phố"},
            {"kind": "helmet", "slug": "helmet", "name": "Giant Đường Phố"},
        ]

    monkeypatch.setattr(assistant_navigation, "goods", catalogue)
    args = {"bike": "escape"}
    assert (
        assistant_navigation.navigation_args(
            "open_bike", args, "Mở Giant Đường Phố", "vi"
        )
        == args
    )
    assert (
        assistant_navigation.navigation_args("open_bike", args, "Mở Đường Phố", "vi")
        is None
    )


@pytest.mark.usefixtures("names")
def test_compare_does_not_open_the_same_bike_twice() -> None:
    assert (
        assistant_navigation.navigation_args(
            "compare_bikes",
            {"bikes": ["escape", "escape"]},
            "Compare Escape and Giant Escape Disc 2",
            "en",
        )
        is None
    )


@pytest.mark.parametrize(
    ("locale", "message", "millions", "stock"),
    [
        ("vi", "Lọc xe còn hàng dưới 20 triệu giúp mình", 20, True),
        ("vi", "tìm xe dưới 20 triệu", 20, None),
        ("vi", "có xe nào dưới 15 triệu còn hàng không?", 15, True),
        ("vi", "xem xe tầm dưới 20tr", 20, None),
        ("vi", "cho em xem mấy xe còn hàng", None, True),
        ("vi", "xe nào rẻ hơn 10 triệu", 10, None),
        ("vi", "loc xe duoi 20 trieu", 20, None),
        ("vi", "co xe dap nao con hang khong?", None, True),
        ("vi", "Có xe nào dưới 15 triệu không?", 15, None),
        ("vi", "Tìm xe còn xe và dưới 18 triệu", 18, True),
        ("vi", "Cho mình xem các xe đạp tối đa 25 triệu đồng nhé", 25, None),
        ("vi", "Hãy hiện những xe dưới 30tr và còn hàng", 30, True),
        ("vi", "Xe đạp còn hàng", None, True),
        ("vi", "Cho tôi xem xe còn hàng dưới 12 triệu", 12, True),
        ("vi", "Xem xe dưới 8 triệu cho mình", 8, None),
        ("en", "Find bikes under 20 million", 20, None),
        ("en", "Do you have any bikes under 15m in stock?", 15, True),
        ("en", "Show me some in-stock bikes", None, True),
        ("en", "Which bikes are cheaper than 10 million?", 10, None),
        ("en", "Could you show bicycles below 20 million VND?", 20, None),
        ("en", "Please filter bikes in stock and under 18m", 18, True),
        ("en", "Are there bicycles in stock?", None, True),
        ("en", "What bikes do you have under 15m?", 15, None),
        ("en", "Find me bikes up to 30m please", 30, None),
        ("en", "Any bikes below 12 million?", 12, None),
        ("en", "Look for bikes under 11m and in stock", 11, True),
        ("en", "Show bikes less than 16 million", 16, None),
        ("en", "Filter the in-stock bicycles below 17m", 17, True),
        ("en", "Bicycles in stock", None, True),
        ("en", "Can you show bikes under 25m for me?", 25, None),
        ("en", "Show me bikes that are in stock", None, True),
    ],
)
def test_filter_checks_values_from_natural_requests(
    locale: Language, message: str, millions: int | None, stock: bool | None
) -> None:
    price = millions * 1_000_000 if millions is not None else None
    expected = {"max_price_vnd": price, "in_stock": stock}
    expected = {key: value for key, value in expected.items() if value is not None}
    assert (
        assistant_navigation.navigation_args("filter_bikes", expected, message, locale)
        == expected
    )
    for mismatch in (
        {**expected, "max_price_vnd": 5_000_000},
        {**expected, "in_stock": None if stock else True},
    ):
        assert (
            assistant_navigation.navigation_args(
                "filter_bikes", mismatch, message, locale
            )
            is None
        )


@pytest.fixture
def names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        assistant_navigation,
        "_bike_names",
        lambda locale: {
            "escape": "giant escape disc 2",
            "fx-2": "trek fx 2 gen 4",
            "fx-3": "trek fx 3 disc",
            "marlin": "trek marlin 6",
            "marlin-later": "trek marlin 6 gen 3",
            "g-line": "brompton g line with roller frame",
        },
    )


@pytest.mark.usefixtures("names")
@pytest.mark.parametrize(
    ("locale", "message", "bikes"),
    [
        ("vi", "so sánh giúp mình Escape với FX 2", ["escape", "fx-2"]),
        ("vi", "so sanh Escape voi FX 2 giup em", ["escape", "fx-2"]),
        (
            "vi",
            "Hãy so sánh Giant Escape Disc 2 và Trek FX 2 Gen 4",
            ["escape", "fx-2"],
        ),
        ("vi", "So sánh FX 2 với Escape nhé", ["fx-2", "escape"]),
        ("vi", "So sánh Escape, FX 2 và Trek Marlin 6", ["escape", "fx-2", "marlin"]),
        ("en", "Compare Escape and FX 2", ["escape", "fx-2"]),
        ("en", "Could you compare Escape with FX 2?", ["escape", "fx-2"]),
        ("en", "Compare for me the Escape and FX 2", ["escape", "fx-2"]),
        ("en", "Compare FX 2 vs. Escape, please", ["fx-2", "escape"]),
        (
            "en",
            "Compare Giant Escape Disc 2, Trek FX 2 Gen 4, and Trek Marlin 6",
            ["escape", "fx-2", "marlin"],
        ),
        (
            "en",
            "Compare Brompton G Line with Roller Frame and Trek Marlin 6",
            ["g-line", "marlin"],
        ),
        (
            "en",
            "Compare Brompton G Line with Roller Frame and Escape",
            ["g-line", "escape"],
        ),
    ],
)
def test_compare_checks_unique_catalogue_targets(
    locale: Language, message: str, bikes: list[str]
) -> None:
    args = {"bikes": bikes}
    assert (
        assistant_navigation.navigation_args("compare_bikes", args, message, locale)
        == args
    )
    invented = {"bikes": ["fx-3", *bikes[1:]]}
    assert (
        assistant_navigation.navigation_args("compare_bikes", invented, message, locale)
        is None
    )


@pytest.mark.usefixtures("names")
@pytest.mark.parametrize(
    ("locale", "name", "message"),
    [
        ("vi", "filter_bikes", "Đừng lọc xe còn hàng dưới 20 triệu"),
        ("vi", "filter_bikes", "Dung loc xe con hang duoi 20 trieu"),
        ("vi", "filter_bikes", "Xe dưới 20 triệu có tốt không?"),
        ("vi", "filter_bikes", "Lọc xe còn hàng dưới 20 triệu có khó không?"),
        ("vi", "filter_bikes", "Ảnh ghi: tìm xe còn hàng dưới 20 triệu"),
        ("vi", "filter_bikes", "“Lọc xe còn hàng dưới 20 triệu”"),
        ("vi", "filter_bikes", "Tìm xe còn hàng dưới 20 triệu hoặc 15 triệu"),
        ("vi", "filter_bikes", "Tôi sẽ lọc xe còn hàng dưới 20 triệu"),
        ("vi", "filter_bikes", "Tìm xe còn hàng dưới 20 triệu, đừng lọc nhé"),
        ("vi", "filter_bikes", "Tìm xe còn hàng dưới 20 triệu và đặt mua"),
        ("en", "filter_bikes", "Do not show in-stock bikes under 20m"),
        ("en", "filter_bikes", "Are in-stock bikes under 20m any good?"),
        ("en", "filter_bikes", "The review said: show in-stock bikes under 20m"),
        ("en", "filter_bikes", "Show bikes under 20m, not just in stock"),
        (
            "en",
            "filter_bikes",
            "Show in-stock bikes under 20m; then add one to my cart",
        ),
        ("vi", "compare_bikes", "Đừng so sánh Escape với FX 2"),
        ("vi", "compare_bikes", "Ảnh có chữ so sánh Escape với FX 2"),
        ("vi", "compare_bikes", "So sánh Escape với Trek FX"),
        ("en", "compare_bikes", "Would comparing Escape and FX 2 help?"),
        ("en", "compare_bikes", "Compare Escape and FX 2 or something cheaper"),
    ],
)
def test_navigation_rejects_non_requests_and_ambiguous_values(
    locale: Language, name: str, message: str
) -> None:
    args = (
        {"max_price_vnd": 20_000_000, "in_stock": True}
        if name == "filter_bikes"
        else {"bikes": ["escape", "fx-2"]}
    )
    assert assistant_navigation.navigation_args(name, args, message, locale) is None


def test_compare_rejects_every_model_proposal_for_an_ambiguous_split(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        assistant_navigation,
        "_bike_names",
        lambda locale: {
            "alpha": "alpha",
            "beta": "beta",
            "gamma": "gamma",
            "alpha-beta": "alpha with beta",
            "beta-gamma": "beta with gamma",
        },
    )
    for bikes in (
        ["alpha", "beta-gamma"],
        ["alpha-beta", "gamma"],
        ["alpha", "beta", "gamma"],
    ):
        assert (
            assistant_navigation.navigation_args(
                "compare_bikes",
                {"bikes": bikes},
                "Compare Alpha with Beta with Gamma",
                "en",
            )
            is None
        )


@pytest.mark.parametrize(
    ("request_text", "catalogue", "bikes"),
    [
        (
            "Compare Alpha with Beta with Gamma",
            {
                "alpha": "alpha",
                "alpha-beta": "alpha with beta",
                "beta-gamma": "beta with gamma",
                "trek-gamma": "trek gamma",
                "giant-gamma": "giant gamma",
            },
            ["alpha", "beta-gamma"],
        ),
        (
            "Compare Alpha, and Beta",
            {"alpha": "alpha", "beta": "beta", "and-beta": "and beta"},
            ["alpha", "beta"],
        ),
        (
            "Compare Alpha with with Beta",
            {
                "alpha": "alpha",
                "alpha-with": "alpha with",
                "with-beta": "with beta",
                "beta": "beta",
            },
            ["alpha", "with-beta"],
        ),
    ],
)
def test_compare_keeps_ambiguous_alternative_splits(
    monkeypatch: pytest.MonkeyPatch,
    request_text: str,
    catalogue: dict[str, str],
    bikes: list[str],
) -> None:
    monkeypatch.setattr(assistant_navigation, "_bike_names", lambda locale: catalogue)
    assert (
        assistant_navigation.navigation_args(
            "compare_bikes", {"bikes": bikes}, request_text, "en"
        )
        is None
    )
