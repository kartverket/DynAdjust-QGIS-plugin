"""Conversions between packed DMS and decimal degree coordinates."""

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def packed_dms_to_decimal_degrees(value: str) -> str:
    """Convert a DD.MMSSssssss coordinate to decimal degrees."""
    match = re.fullmatch(r"([+-]?)(\d+)(?:\.(\d*))?", value.strip())
    if match is None:
        raise ValueError("Invalid DD.MMSSssssss coordinate: {!r}".format(value))

    fractional_digits = match.group(3) or ""
    if len(fractional_digits) > 10:
        raise ValueError(
            "DD.MMSSssssss coordinates must have at most 10 decimal digits: "
            "{!r}".format(value)
        )

    packed = fractional_digits.ljust(10, "0")
    minutes = int(packed[:2])
    seconds = Decimal(packed[2:4] + "." + packed[4:])
    if minutes >= 60 or seconds >= 60:
        raise ValueError("Invalid DD.MMSSssssss coordinate: {!r}".format(value))

    degrees = Decimal(match.group(2))
    decimal_degrees = degrees + Decimal(minutes) / 60 + seconds / 3600
    if match.group(1) == "-":
        decimal_degrees = -decimal_degrees
    return format(decimal_degrees, ".10f")


def decimal_degrees_to_packed_dms(value: str | float) -> str:
    """Convert decimal degrees to DD.MMSSssssss, rounding seconds to 6 places."""
    try:
        decimal_value = Decimal(str(value).strip())
    except InvalidOperation as error:
        raise ValueError(
            "Invalid decimal degree coordinate: {!r}".format(value)
        ) from error
    if not decimal_value.is_finite():
        raise ValueError("Invalid decimal degree coordinate: {!r}".format(value))

    is_negative = decimal_value.is_signed()
    absolute_value = abs(decimal_value)
    degrees = int(absolute_value)
    seconds = ((absolute_value - degrees) * 3600).quantize(
        Decimal("0.000001"),
        rounding=ROUND_HALF_UP,
    )
    if seconds >= 3600:
        degrees += 1
        seconds = Decimal(0)

    minutes = int(seconds // 60)
    seconds -= minutes * 60
    whole_seconds = int(seconds)
    fractional_seconds = int((seconds - whole_seconds) * 1_000_000)
    sign = "-" if is_negative else ""
    return "{}{:02d}.{:02d}{:02d}{:06d}".format(
        sign,
        degrees,
        minutes,
        whole_seconds,
        fractional_seconds,
    )
