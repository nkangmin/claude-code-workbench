#!/usr/bin/env python3
"""PostToolUse(mcp__.*) hook: shorten a connector's JSON result without losing any data.

Two lossless steps, on each text block of 4 KB or more that is JSON as a whole:
  1. whitespace outside strings goes away;
  2. a list of objects with the same keys (at any depth) is written once as {"$cols": [...], "$rows": [[...], ...]}.
     A row with other keys stays an object in its place.
Before answering, the short form is unpacked and compared with the original, key order and number spelling included.
Any difference, a saving under 20% or 1 KB, text that is not JSON, an error result, or any failure: stay silent, so
Claude reads the original. Nothing is written to disk and nothing leaves the machine.
Turn off with WORKBENCH_DISABLED_HOOKS=mcptrim (or all).

Idea (table form, 20% floor, error results left alone) from oh-my-claudecode
scripts/lib/tool-output-compress-json.mjs, MIT, Copyright (c) 2025 Yeachan Heo, which credits headroom (Apache-2.0).
Rewritten in Python; unlike the source it also packs nested lists, never drops items and stores no copy.
"""
import json
import os
import sys

MIN_BYTES = 4096
MAX_BYTES = 2 * 1024 * 1024
MIN_SAVED = 1024
MIN_RATIO = 0.2
MIN_ROWS = 3
SAME_KEYS = 0.9
COLS, ROWS = "$cols", "$rows"
NOTE = ("[workbench: complete data, nothing removed. {\"$cols\": names, \"$rows\": lists} is a list of objects; "
        "each inner list holds the values in $cols order]\n")


class Num(str):
    """A number exactly as it was written (1.0, 1e5 and 20-digit ids survive)."""


class Unsafe(ValueError):
    pass


def _pairs(pairs):
    out = dict(pairs)
    if len(out) != len(pairs) or COLS in out or ROWS in out:
        raise Unsafe("duplicate or reserved key")
    return out


def _constant(name):
    raise Unsafe(name)


def parse(text, pairs=_pairs):
    return json.loads(text, object_pairs_hook=pairs, parse_float=Num, parse_int=Num, parse_constant=_constant)


def dump(value):
    if isinstance(value, Num):
        return str(value)
    if isinstance(value, dict):
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + dump(v) for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ",".join(map(dump, value)) + "]"
    return json.dumps(value, ensure_ascii=False)


def pack(value):
    if isinstance(value, dict):
        return {k: pack(v) for k, v in value.items()}
    if not isinstance(value, list):
        return value
    items = [pack(v) for v in value]
    if len(items) < MIN_ROWS or not all(isinstance(v, dict) for v in value):
        return items
    counts = {}
    for row in value:
        counts[tuple(row)] = counts.get(tuple(row), 0) + 1
    cols = max(counts, key=counts.get)
    if not cols or counts[cols] < len(items) * SAME_KEYS:
        return items
    table = {COLS: list(cols), ROWS: [list(p.values()) if tuple(r) == cols else p for r, p in zip(value, items)]}
    return table if len(dump(table)) < len(dump(items)) else items


def unpack(value):
    if isinstance(value, list):
        return [unpack(v) for v in value]
    if not isinstance(value, dict):
        return value
    if list(value) == [COLS, ROWS]:
        return [dict(zip(value[COLS], map(unpack, r))) if isinstance(r, list) else unpack(r) for r in value[ROWS]]
    return {k: unpack(v) for k, v in value.items()}


def shorten(text):
    """The short form of a JSON text, or None to leave it alone."""
    size = len(text.encode("utf-8", "surrogatepass"))
    if not MIN_BYTES <= size <= MAX_BYTES or text.lstrip()[:1] not in ("{", "["):
        return None
    value = parse(text)
    body = dump(pack(value))
    if dump(unpack(parse(body, dict))) != dump(value):
        return None
    out = (NOTE if '"$cols"' in body else "") + body
    saved = size - len(out.encode("utf-8", "surrogatepass"))
    return out if saved >= max(MIN_SAVED, size * MIN_RATIO) else None


def rewrite(response):
    """The replacement for an MCP tool_response (a string or content blocks), or None."""
    if isinstance(response, str):
        return shorten_or_none(response)
    blocks = response
    if isinstance(response, dict):
        if response.get("isError") or response.get("is_error"):
            return None
        blocks = response.get("content")
    if not isinstance(blocks, list):
        return None
    out, changed = [], False
    for block in blocks:
        short = None
        if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
            short = shorten_or_none(block["text"])
        changed = changed or short is not None
        out.append(block if short is None else dict(block, text=short))
    return out if changed else None


def shorten_or_none(text):
    try:
        return shorten(text)
    except (ValueError, RecursionError):
        return None


def main():
    if {"mcptrim", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(" ", "").split(",")):
        return
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        if not str(data.get("tool_name", "")).startswith("mcp__"):
            return
        new = rewrite(data.get("tool_response"))
    except Exception:  # a hook must never break the tool call
        return
    if new is not None:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": new}}))


if __name__ == "__main__":
    main()
