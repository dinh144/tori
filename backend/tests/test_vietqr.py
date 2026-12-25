import pytest

from tori.vietqr import crc, transfer_qr


def test_checksum_of_a_code_published_with_the_napas_format() -> None:
    # The sample in the README of the npm package napas-qr 1.0.4.
    published = (
        "00020101021238530010A0000007270123000697041601092245284790208QRIBFTTA"
        "53037045405100005802VN62340107NPS68690819TRANSFER TO SOMEONE6304"
    )
    assert crc(published) == "AC13"


def test_the_code_names_the_account_the_amount_and_the_order() -> None:
    code = transfer_qr("970422", "0123456789", 6_500_125, "TORI0123456789AB")
    assert (
        code[:-4]
        == (
            "000201"  # version
            "010212"  # for one payment
            "3854"
            "0010A000000727"
            "0124" + "0006970422" + "01100123456789" + "0208QRIBFTTA"
            "5303704"  # VND
            "54076500125"
            "5802VN"
            "6220" + "0816TORI0123456789AB"
            "6304"
        )
    )
    assert code[-4:] == crc(code[:-4])


@pytest.mark.parametrize("amount", [0, -1])
def test_a_code_without_an_amount_is_refused(amount: int) -> None:
    with pytest.raises(ValueError):
        transfer_qr("970422", "0123456789", amount, "TORI0123456789AB")
