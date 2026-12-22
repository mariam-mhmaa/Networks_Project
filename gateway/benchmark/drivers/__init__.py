"""Byte-oriented adapters for the benchmark firmware."""

from ..atr import PAYLOAD_SIZES

MIN_ATR = min(PAYLOAD_SIZES) + 10
MAX_ATR = max(PAYLOAD_SIZES) + 10
