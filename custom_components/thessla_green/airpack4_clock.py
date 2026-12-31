"""AirPack4 real-time clock, holding registers 0-3, always moved as one block.

Layout: [RRMM] [DDTT] [GGmm] [sscc], BCD; TT is the weekday with Monday = 0.
"""

from datetime import datetime

CLOCK_ADDRESS = 0
CLOCK_COUNT = 4
CLOCK_TOLERANCE = 30  # seconds


def _bcd(value):
    return (value // 10) << 4 | value % 10


def _number(value):
    tens, units = value >> 4, value & 15
    if tens > 9 or units > 9:
        raise ValueError(f"Invalid BCD byte: {value:#04x}")
    return tens * 10 + units


def encode_datetime(value):
    return [
        _bcd(value.year % 100) << 8 | _bcd(value.month),
        _bcd(value.day) << 8 | value.weekday(),
        _bcd(value.hour) << 8 | _bcd(value.minute),
        _bcd(value.second) << 8,
    ]


def decode_datetime(registers):
    """Return the local wall-clock time, or None if the unit holds no valid date."""
    try:
        return datetime(
            2000 + _number(registers[0] >> 8), _number(registers[0] & 255), _number(registers[1] >> 8),
            _number(registers[2] >> 8), _number(registers[2] & 255), _number(registers[3] >> 8),
        )
    except ValueError:
        return None


def clock_needs_update(registers, now):
    current = decode_datetime(registers)
    return (current is None or registers[1] & 255 != current.weekday()
            or abs((current - now).total_seconds()) > CLOCK_TOLERANCE)
