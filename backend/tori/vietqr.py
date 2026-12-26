"""The text inside a VietQR code: EMVCo merchant-presented fields as NAPAS uses them."""

from binascii import crc_hqx


def field(tag: str, value: str) -> str:
    if not value.isascii() or not 0 < len(value) < 100:
        raise ValueError("A QR field holds 1 to 99 ASCII characters")
    return f"{tag}{len(value):02d}{value}"


def crc(text: str) -> str:
    """CRC-16/CCITT-FALSE over everything before the checksum itself."""
    return f"{crc_hqx(text.encode('ascii'), 0xFFFF):04X}"


def transfer_qr(bank_bin: str, account: str, amount_vnd: int, content: str) -> str:
    """A code for one transfer of exactly this amount to an account, with its text."""
    if amount_vnd <= 0:
        raise ValueError("A transfer needs an amount")
    receiver = field("00", bank_bin) + field("01", account)
    text = (
        field("00", "01")
        + field("01", "12")
        + field(
            "38",
            field("00", "A000000727") + field("01", receiver) + field("02", "QRIBFTTA"),
        )
        + field("53", "704")
        + field("54", str(amount_vnd))
        + field("58", "VN")
        + field("62", field("08", content))
        + "6304"
    )
    return text + crc(text)
