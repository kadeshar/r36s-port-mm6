#!/usr/bin/env python3
"""Bounded MM6 diagnostic-line filter used by graphics_probe --stream."""
import json
import re

MAX_LINE = 4096
_PREFIX = 'MM6_EVENT '
_SAFE = re.compile(r'^[A-Za-z0-9_.:-]{1,64}$')


def validate_event(value):
    if not isinstance(value, dict) or not isinstance(value.get('event'), str):
        return False
    if not _SAFE.fullmatch(value['event']):
        return False
    for key, item in value.items():
        if not isinstance(key, str) or not _SAFE.fullmatch(key):
            return False
        if isinstance(item, str):
            if len(item) > 64 or not _SAFE.fullmatch(item):
                return False
        elif type(item) is not int or not 0 <= item <= 36000000:
            return False
    return True


def parse_line(line):
    line = line.strip()
    if not line.startswith(_PREFIX):
        return None
    try:
        value = json.loads(line[len(_PREFIX):])
    except (TypeError, ValueError):
        return None
    return value if validate_event(value) else None
