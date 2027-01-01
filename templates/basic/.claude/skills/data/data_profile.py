#!/usr/bin/env python3
"""Read-only data profiler: data_profile.py PATH [--json] [--table NAME] [--delimiter D].

data_profile.py --compare SOURCE OUTPUT [--key COL[,COL]] [--sum COL[,COL]]   before and after a cleaning step:
rows, blanks, duplicate rows and keys, exact sums, keys that vanished or appeared, and 5 rows to trace by eye
(largest, smallest, one with a blank, two more). Exit 0 = nothing differs, 1 = differences to explain, 2 = bad input.
"""
import argparse
import csv
import hashlib
import json
import random
import re
import sqlite3
import sys
from decimal import Decimal
from pathlib import Path

JSON_CAP = 50 * 1024 * 1024
LINE_CAP = 10 * 1024 * 1024
DISTINCT_CAP = 1000
RESERVOIR = 5000
TEXT_COLS, JSON_COLS, MAX_TABLES, CELL = 20, 200, 30, 24
NUMBER = re.compile(r"[+-]?(?:(?:0|[1-9]\d*)(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,3})?")
DATE = re.compile(r"\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d)?)?")
SECRET_NAME = re.compile(r"pass|pwd|token|secret|key|e[-_ ]?mail|ssn|credential|auth|cookie"
                         r"|card|iban|acct|account|phone|(?<![a-z])cc(?![a-z])|(?<![a-z])cc_?num", re.I)
DIGIT_RUN = re.compile(r"\d(?:[ -]?\d){12,}")
SECRET_VALUE = re.compile(
    r"[^\s@]+@[^\s@]+\.\w+|\b(?:sk-|sk_|ghp_|gho_|github_pat_|xox[abprs]-|AKIA|AIza|eyJ)[\w\-.]{8,}"
    r"|bearer\s+\S+|-----BEGIN|(?:password|passwd|pwd|token|secret|api_?key)\s*[=:]\s*\S|://[^/\s:@]+:[^/\s@]+@"
    r"|\b\d{3}-\d\d-\d{4}\b|(?=[\w+/=\-]*\d)(?=[\w+/=\-]*[A-Za-z])[\w+/=\-]{24,}", re.I)
BAD_UTF8 = re.compile("[\udc80-\udcff]")


class BadInput(Exception):
    pass


def to_number(value, parse):
    """Exact Decimal for numbers (and numeric text when parse is set), else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        value = Decimal(format(value, ".15g"))  # drops 0.30000000000000004-style artefacts
    elif isinstance(value, int):
        value = Decimal(value)
    elif parse and isinstance(value, str) and len(value) <= 40 and NUMBER.fullmatch(value.strip()):
        value = Decimal(value.strip())
    return value if isinstance(value, Decimal) and value.is_finite() else None


def fmt(number):
    return format(number, "f") if abs(number.adjusted()) <= 30 else str(number)


def luhn(digits):
    doubled = sum(sum(divmod(2 * int(d), 10)) for d in digits[-2::-2])
    return (doubled + sum(map(int, digits[-1::-2]))) % 10 == 0


def has_card(text):
    """A 13-19 digit number passing Luhn, also when followed or preceded by other digit groups."""
    for run in DIGIT_RUN.findall(text):
        groups = re.split(r"[ -]", run)
        for start in range(len(groups)):
            digits = ""
            for group in groups[start:]:
                digits += group
                if len(digits) > 19:
                    break
                if len(digits) >= 13 and luhn(digits):
                    return True
    return False


def clean(value, secret=False, width=CELL):
    """Printable, masked and truncated form of any cell or name."""
    if value is None or value == "":
        return ""
    if secret:
        return "***"
    if isinstance(value, (dict, list)):
        return "<%s of %d>" % ("object" if isinstance(value, dict) else "array", len(value))
    if isinstance(value, bytes):
        return "<blob %d bytes>" % len(value)
    number = to_number(value, False)
    text = fmt(number) if number is not None else str(value)
    if SECRET_VALUE.search(text[:2000]) or has_card(text[:2000]):
        return "***"
    text = "".join(c if c.isprintable() else "?" for c in text[:width + 1])
    return text if len(text) <= width else text[:width - 3] + "..."


class Column:
    def __init__(self, name, parse):
        self.name, self.parse = name, parse
        self.secret = bool(SECRET_NAME.search(name))
        self.filled = self.numbers = 0
        self.kinds, self.seen, self.sample = set(), {}, []
        self.low = self.high = None
        self.capped = False
        self.random = random.Random(0)

    def add(self, value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return
        self.filled += 1
        number = to_number(value, self.parse)
        if number is not None:
            whole = isinstance(value, int) or (isinstance(value, str) and not re.search(r"[.eE]", value))
            self.kinds.add("int" if whole else "float")
            self.numbers += 1
            self.low = number if self.low is None else min(self.low, number)
            self.high = number if self.high is None else max(self.high, number)
            if len(self.sample) < RESERVOIR:
                self.sample.append(number)
            else:
                slot = self.random.randrange(self.numbers)
                if slot < RESERVOIR:
                    self.sample[slot] = number
        elif isinstance(value, bool) or (self.parse and str(value).strip().lower() in ("true", "false")):
            self.kinds.add("bool")
        elif isinstance(value, str):
            self.kinds.add("date" if DATE.fullmatch(value) else "text")
        else:
            self.kinds.add("blob" if isinstance(value, bytes) else "nested")
        raw = json.dumps(value, sort_keys=True, default=repr)
        key = hashlib.sha1(raw.encode("utf-8", "surrogatepass")).digest()
        if key in self.seen:
            self.seen[key][0] += 1
        elif len(self.seen) < DISTINCT_CAP:
            self.seen[key] = [1, clean(value, self.secret)]
        else:
            self.capped = True

    def result(self, rows):
        kinds = {"float"} if self.kinds == {"int", "float"} else self.kinds
        out = {"name": clean(self.name, width=40), "type": "empty" if not kinds else
               next(iter(kinds)) if len(kinds) == 1 else "mixed",
               "nulls": rows - self.filled, "null_rate": round((rows - self.filled) / rows, 4) if rows else 0,
               "distinct": len(self.seen), "distinct_capped": self.capped,
               "top": [[v, n] for n, v in sorted(self.seen.values(), key=lambda s: -s[0])[:3]],
               "top_approximate": self.capped, "masked": self.secret}
        if self.numbers and not self.secret:
            data, mid = sorted(self.sample), len(self.sample) // 2
            median = data[mid] if len(data) % 2 else (data[mid - 1] + data[mid]) / 2
            shown = [fmt(self.low), fmt(median), fmt(self.high)]
            if any(map(has_card, shown)):
                shown = ["***"] * 3  # a median of card numbers is nearly a card number
            out["numeric"] = dict(zip(("min", "median", "max"), shown),
                                  median_approximate=self.numbers > RESERVOIR)
        return out


class Profile:
    def __init__(self, limit, parse=False):
        self.limit, self.parse = limit, parse
        self.columns, self.omitted, self.samples = {}, set(), []
        self.rows = self.ragged = self.bad = self.bad_utf8 = 0

    def column(self, name):
        if name not in self.columns:
            if len(self.columns) >= self.limit:
                if len(self.omitted) < 100000:
                    self.omitted.add(name)
                return None
            self.columns[name] = Column(name, self.parse)
        return self.columns[name]

    def add(self, row):
        self.rows += 1
        if any(isinstance(v, str) and BAD_UTF8.search(v) for v in [*row, *row.values()]):
            self.bad_utf8 += 1
        for name, value in row.items():
            column = self.column(name)
            if column:
                column.add(value)
        if len(self.samples) < 3:
            self.samples.append({clean(n, width=40): clean(row.get(n), c.secret) for n, c in self.columns.items()})

    def result(self):
        notes = [text % count for count, text in (
            (self.ragged, "%d ragged rows (missing cells are null, extra cells ignored)"),
            (self.bad, "%d unreadable rows skipped (not a JSON object)"),
            (self.bad_utf8, "%d rows contain non-UTF-8 bytes; check the file encoding")) if count]
        return {"rows": self.rows, "column_count": len(self.columns) + len(self.omitted),
                "columns_omitted": len(self.omitted), "notes": notes,
                "columns": [c.result(self.rows) for c in self.columns.values()], "samples": self.samples}


def open_text(path):
    return open(path, encoding="utf-8-sig", errors="surrogateescape", newline="")


def read_delimited(path, delimiter, profile):
    csv.field_size_limit(LINE_CAP)
    with open_text(path) as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        names = []
        for i, name in enumerate(next(reader, [])):
            base = unique = name or "col%d" % (i + 1)
            suffix = 1
            while unique in names:
                suffix += 1
                unique = "%s_%d" % (base, suffix)
            names.append(unique)
        for name in names:
            profile.column(name)
        for cells in reader:
            if cells:
                profile.ragged += len(cells) != len(names)
                profile.add({n: cells[i] if i < len(cells) else None for i, n in enumerate(names)})


def read_jsonl(path, profile):
    with open_text(path) as handle:
        for line in iter(lambda: handle.readline(LINE_CAP + 1), ""):
            if len(line) > LINE_CAP:
                raise BadInput("a line is longer than %d MB" % (LINE_CAP // 2**20))
            if not line.strip():
                continue
            try:
                row = json.loads(line, parse_float=Decimal)
            except (ValueError, RecursionError):
                row = None
            if isinstance(row, dict):
                profile.add(row)
            else:
                profile.bad += 1
    if profile.bad and not profile.rows:
        raise BadInput("no line is a JSON object")


def read_json(path, profile):
    if path.stat().st_size > JSON_CAP:
        raise BadInput(".json is over %d MB; convert it to .jsonl (one object per line)" % (JSON_CAP // 2**20))
    with open_text(path) as handle:
        text = handle.read()
    if not text.strip():
        return
    data = json.loads(text, parse_float=Decimal)
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise BadInput(".json must be an array of objects")
    for row in data:
        profile.add(row)


def sqlite_mode(path):
    """URI query that reads without creating -wal or -shm files next to the input."""
    real = path.resolve()  # SQLite looks for the side files next to the link target
    wal, shm = (real.with_name(real.name + suffix) for suffix in ("-wal", "-shm"))
    if wal.exists():
        if shm.exists():
            return "?mode=ro"
        if wal.stat().st_size:
            raise BadInput("a -wal file without -shm holds changes that cannot be read without creating files; "
                           "profile a copy, or checkpoint the database first")
        return "?mode=ro&immutable=1"
    with open(real, "rb") as handle:
        header = handle.read(20)
    return "?mode=ro&immutable=1" if header[18:20] == b"\x02\x02" else "?mode=ro"  # 2 = WAL format


def read_sqlite(path, table, limit):
    db = sqlite3.connect(path.absolute().as_uri() + sqlite_mode(path), uri=True)
    try:
        db.text_factory = lambda raw: raw.decode("utf-8", "surrogateescape")
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') "
                                          "AND name NOT LIKE 'sqlite^_%' ESCAPE '^' ORDER BY name")]
        quote = lambda name: '"%s"' % name.replace('"', '""')
        if table is not None and table not in names:
            raise BadInput("no such table; tables: " + (", ".join(clean(n) for n in names[:10]) or "none"))
        if table is None and len(names) != 1:
            tables = []
            for name in names[:MAX_TABLES]:
                try:
                    cursor = db.execute("SELECT * FROM %s LIMIT 0" % quote(name))
                    count = db.execute("SELECT COUNT(*) FROM %s" % quote(name)).fetchone()[0]
                    tables.append({"name": clean(name, width=40), "rows": count, "columns": len(cursor.description)})
                except sqlite3.Error:
                    tables.append({"name": clean(name, width=40), "rows": None, "columns": None})
            return {"table_count": len(names), "tables_omitted": len(names) - len(tables), "tables": tables}
        cursor = db.execute("SELECT * FROM %s" % quote(table if table is not None else names[0]))
        profile = Profile(limit)
        header = [d[0] for d in cursor.description]
        for name in header:
            profile.column(name)
        for cells in cursor:
            profile.add(dict(zip(header, cells)))
        return dict(profile.result(), table=clean(table if table is not None else names[0], width=40))
    finally:
        db.close()


def profile_file(path, table=None, delimiter=None, limit=TEXT_COLS):
    path = Path(path)
    kind = path.suffix.lower().lstrip(".")
    if not path.is_file():
        raise BadInput("not a file: %s" % path)
    if kind not in ("csv", "tsv", "jsonl", "ndjson", "json", "sqlite", "db"):
        raise BadInput("unsupported format; use csv, tsv, jsonl, ndjson, json, sqlite or db")
    if table is not None and kind not in ("sqlite", "db"):
        raise BadInput("--table only applies to sqlite files")
    if delimiter is not None and kind not in ("csv", "tsv"):
        raise BadInput("--delimiter only applies to csv/tsv files")
    if kind in ("sqlite", "db"):
        result = read_sqlite(path, table, limit)
    else:
        profile = Profile(limit, parse=kind in ("csv", "tsv"))
        if kind in ("csv", "tsv"):
            delimiter = delimiter if delimiter is not None else "\t" if kind == "tsv" else ","
            delimiter = "\t" if delimiter == "\\t" else delimiter
            if len(delimiter) != 1 or delimiter in '\r\n"':
                raise BadInput("--delimiter must be one character (not a quote or newline)")
            read_delimited(path, delimiter, profile)
        elif kind == "json":
            read_json(path, profile)
        else:
            read_jsonl(path, profile)
        result = profile.result()
    return dict({"file": clean(path.name, width=60), "bytes": path.stat().st_size, "format": kind}, **result)


class Rows:
    """Takes the place of Profile for --compare: the same readers, but every row is kept."""

    def __init__(self):
        self.names, self.data, self.ragged, self.bad, self.rows = [], [], 0, 0, 0

    def column(self, name):
        if name not in self.names:
            self.names.append(name)

    def add(self, row):
        for name in row:
            self.column(name)
        self.data.append(row)
        self.rows += 1


def read_rows(path, table=None, delimiter=None):
    path = Path(path)
    kind, rows = path.suffix.lower().lstrip("."), Rows()
    if not path.is_file():
        raise BadInput("not a file: %s" % path)
    if kind in ("csv", "tsv"):
        delimiter = {None: "\t" if kind == "tsv" else ",", "\\t": "\t"}.get(delimiter, delimiter)
        if len(delimiter) != 1:
            raise BadInput("--delimiter must be one character")
        read_delimited(path, delimiter, rows)
    elif kind in ("jsonl", "ndjson"):
        read_jsonl(path, rows)
    elif kind == "json":
        read_json(path, rows)
    else:
        raise BadInput("--compare reads csv, tsv, jsonl, ndjson and json; export a table or sheet to csv first")
    return rows


def blank_cell(value):
    return value is None or (isinstance(value, str) and not value.strip())


def money(value):
    """Decimal from 1,234.50 or a plain number; None for anything else."""
    if isinstance(value, str):
        value = value.strip()
        if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", value):
            value = value.replace(",", "")
    return to_number(value, True)


def compare(source, output, keys=(), sums=()):
    """(table rows, notes, differs) for two Rows objects. Values of secret-looking columns are masked."""
    table, notes = [], []
    for side, rows in (("source", source), ("output", output)):
        for name in list(keys) + [s for s in sums if s not in keys]:
            if name not in rows.names:
                raise BadInput("no column %s in the %s; columns: %s" % (name, side, ", ".join(clean(n) for n in rows.names[:20])))

    def line(what, left, right):
        table.append((what, left, right, left == right))

    line("rows", source.rows, output.rows)
    shared = [n for n in source.names if n in output.names]
    gone, new = [n for n in source.names if n not in shared], [n for n in output.names if n not in shared]
    if gone or new:
        notes.append("columns only in source: %s; only in output: %s" % (", ".join(map(clean, gone)) or "none", ", ".join(map(clean, new)) or "none"))
    line("blank cells in shared columns", *(sum(blank_cell(r.get(n)) for r in rows.data for n in shared) for rows in (source, output)))
    whole = lambda row: tuple(str(row.get(n)) for n in shared)
    line("duplicate rows", *(rows.rows - len({whole(r) for r in rows.data}) for rows in (source, output)))
    for name in shared:
        counts = [sum(blank_cell(r.get(name)) for r in rows.data) for rows in (source, output)]
        if counts[0] != counts[1]:
            line("blank: " + clean(name), *counts)
    key = lambda row: tuple(" ".join(str(row.get(k) if row.get(k) is not None else "").split()) for k in keys)
    index = {}
    if keys:
        seen = [[key(r) for r in rows.data] for rows in (source, output)]
        line("duplicate keys", *(len(s) - len(set(s)) for s in seen))
        sets = [set(s) for s in seen]
        masked = any(SECRET_NAME.search(k) for k in keys)
        for what, diff in (("keys that vanished", sets[0] - sets[1]), ("keys that appeared", sets[1] - sets[0])):
            if diff:
                examples = "" if masked else ": " + "; ".join(clean("/".join(d)) for d in sorted(diff)[:5])
                notes.append("%s: %d%s" % (what, len(diff), examples))
        for row in output.data:
            index.setdefault(key(row), row)
    for name in sums:
        numbers = [[money(r.get(name)) for r in rows.data] for rows in (source, output)]
        line("sum: " + clean(name), *(fmt(sum((n for n in side if n is not None), Decimal(0))) for side in numbers))
        odd = [sum(n is None and not blank_cell(r.get(name)) for n, r in zip(side, rows.data)) for side, rows in zip(numbers, (source, output))]
        if any(odd):
            notes.append("%s: cells that are not numbers and not in the sum: %d in source, %d in output" % (clean(name), *odd))
    if source.ragged or output.ragged:
        notes.append("rows with a wrong number of cells: %d in source, %d in output" % (source.ragged, output.ragged))
    trace = []
    if keys and source.data:
        order = [(money(r.get(sums[0])), i) for i, r in enumerate(source.data) if money(r.get(sums[0])) is not None] if sums else []
        chosen = [max(order)[1], min(order)[1]] if order else []
        chosen += [i for i, r in enumerate(source.data) if any(blank_cell(r.get(n)) for n in shared)][:1]
        chosen += [0, source.rows - 1, source.rows // 2, source.rows // 3, 2 * source.rows // 3]
        for i in list(dict.fromkeys(chosen))[:5]:
            row, twin = source.data[i], index.get(key(source.data[i]))
            if twin is None:
                trace.append("source row %d: no row with this key in the output" % (i + 1))
                continue
            changed = [n for n in shared if str(row.get(n)) != str(twin.get(n))]
            trace.append("source row %d: %s" % (i + 1, "; ".join("%s %s -> %s" % (
                clean(n), clean(row.get(n), bool(SECRET_NAME.search(n))), clean(twin.get(n), bool(SECRET_NAME.search(n)))) for n in changed[:6]) or "same"))
    return table, notes, trace, any(not same for *_, same in table) or bool(notes)


def compare_text(table, notes, trace):
    out = ["| check | source | output | |", "| --- | --- | --- | --- |"]
    out += ["| %s | %s | %s | %s |" % (what, a, b, "" if same else "differs") for what, a, b, same in table]
    return "\n".join(out + ["note: " + n for n in notes] + trace)


def render(result):
    lines = ["%s (%s, %d bytes)" % (result["file"], result["format"], result["bytes"])]
    if "tables" in result:
        lines.append("tables: %d (use --table NAME)" % result["table_count"])
        lines += ["  %s: %s rows, %s columns" % (t["name"], "?" if t["rows"] is None else t["rows"],
                                                "?" if t["columns"] is None else t["columns"])
                  for t in result["tables"]]
        if result["tables_omitted"]:
            lines.append("  ... %d more tables omitted" % result["tables_omitted"])
        return "\n".join(lines)
    if "table" in result:
        lines.append("table: " + result["table"])
    lines.append("rows: %d, columns: %d" % (result["rows"], result["column_count"]))
    lines += ["note: " + note for note in result["notes"]]
    for c in result["columns"]:
        text = "- %s: %s, nulls %d (%.1f%%), distinct %d%s" % (
            c["name"], c["type"], c["nulls"], 100 * c["null_rate"], c["distinct"], "+" if c["distinct_capped"] else "")
        if "numeric" in c:
            n = c["numeric"]
            text += ", min/med/max %s/%s%s/%s" % (
                n["min"], "~" if n["median_approximate"] else "", n["median"], n["max"])
        if c["top"]:
            text += ", top%s %s" % (" (approx)" if c["top_approximate"] else "",
                                    "; ".join("%s x%d" % (v, k) for v, k in c["top"]))
        lines.append(text)
    if result["columns_omitted"]:
        lines.append("... %d more columns omitted" % result["columns_omitted"])
    if result["samples"]:
        lines.append("sample rows:")
    for row in result["samples"]:
        cells = list(row.items())
        more = " | +%d more" % (len(cells) - 8) if len(cells) > 8 else ""
        lines.append("  " + " | ".join("%s=%s" % cell for cell in cells[:8]) + more)
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only data profiler")
    parser.add_argument("path", nargs="?")
    parser.add_argument("--compare", nargs=2, metavar=("SOURCE", "OUTPUT"))
    parser.add_argument("--key", default="")
    parser.add_argument("--sum", default="")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--table")
    parser.add_argument("--delimiter")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if bool(args.path) == bool(args.compare):
        parser.error("give a PATH, or --compare SOURCE OUTPUT")
    if args.compare:
        names = [[n.strip() for n in text.split(",") if n.strip()] for text in (args.key, args.sum)]
        try:
            table, notes, trace, differs = compare(*(read_rows(p, delimiter=args.delimiter) for p in args.compare), *names)
        except (BadInput, OSError, ValueError, RecursionError, csv.Error) as error:
            print("error: %s" % "".join(c if c.isprintable() else "?" for c in str(error))[:300], file=sys.stderr)
            return 2
        print(json.dumps({"checks": [dict(zip(("check", "source", "output", "same"), t)) for t in table], "notes": notes, "trace": trace},
                         ensure_ascii=False) if args.json else compare_text(table, notes, trace))
        return 1 if differs else 0
    try:
        result = profile_file(args.path, args.table, args.delimiter, JSON_COLS if args.json else TEXT_COLS)
    except (BadInput, OSError, ValueError, RecursionError, csv.Error, sqlite3.Error) as error:
        print("error: %s" % "".join(c if c.isprintable() else "?" for c in str(error))[:300], file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=1) if args.json else render(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
