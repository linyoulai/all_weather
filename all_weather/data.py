"""CSV import adapters and checksummed local snapshots."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import posixpath
import re
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from .calendar import month_end

SERIES = {
    "ndx": "Nasdaq-100",
    "fx": "USD/CNY",
    "deposit": "PBOC five-year deposit benchmark",
    "cba02551": "ChinaBond CBA02551",
    "cba05201": "ChinaBond CBA05201",
    "au9999": "SGE Au99.99",
    "imci": "SHFE IMCI",
    "gold": "Gold USD/troy ounce",
    "copper": "Copper USD/tonne",
    "aluminum": "Aluminum USD/tonne",
    "lead": "Lead USD/tonne",
    "zinc": "Zinc USD/tonne",
}
COMMODITIES = ("gold", "copper", "aluminum", "lead", "zinc")
FRED_IDS = {"ndx": "NASDAQ100", "fx": "DEXCHUS"}
OBSERVATION_COLUMNS = ("date", "value", "observation_date")


class DataError(ValueError):
    """The inputs do not support the requested calculation."""


@dataclass(frozen=True)
class Observation:
    day: date
    value: float
    observed: date | None


@dataclass(frozen=True)
class Snapshot:
    kind: str
    series: dict[str, list[Observation]]
    sources: dict
    sha256: str


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def value_from(raw: str, key: str) -> float:
    value = float(raw.strip().replace(",", ""))
    if key == "deposit":
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise DataError("deposit must be a decimal rate between 0 and 1")
    elif not math.isfinite(value) or value <= 0:
        raise DataError("price or index level must be positive and finite")
    return value


def csv_rows(path: Path, fields: set[str]) -> Iterator[tuple[int, dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not fields.issubset(reader.fieldnames or ()):
            raise DataError(f"{path}: required columns {', '.join(sorted(fields))}")
        for line, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                raise DataError(f"{path}:{line}: CSV row does not match the header")
            yield line, row


def canonical_csv(path: Path, key: str) -> Iterator[Observation]:
    for line, row in csv_rows(path, {"date", "value"}):
        try:
            day = date.fromisoformat(row["date"].strip())
            default = "" if key in COMMODITIES else day.isoformat()
            stamp = row.get("observation_date", default).strip()
            observed = date.fromisoformat(stamp) if stamp else None
            yield Observation(day, value_from(row["value"], key), observed)
        except ValueError as exc:
            raise DataError(f"{path}:{line}: {exc}") from exc


def fred_csv(path: Path, key: str) -> Iterator[Observation]:
    if key not in FRED_IDS:
        raise DataError(f"{key}: the FRED adapter supports ndx and fx")
    identifier = FRED_IDS[key]
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header = next(csv.reader(stream), [])
    date_column = "observation_date" if "observation_date" in header else "DATE"
    for line, row in csv_rows(path, {date_column, identifier}):
        raw = row[identifier].strip()
        if raw in ("", "."):
            continue
        try:
            day = date.fromisoformat(row[date_column].strip())
            yield Observation(day, value_from(raw, key), day)
        except ValueError as exc:
            raise DataError(f"{path}:{line}: {exc}") from exc


def nasdaq_csv(path: Path, key: str) -> Iterator[Observation]:
    if key != "ndx":
        raise DataError(f"{key}: the Nasdaq adapter supports ndx")
    result = []
    for line, row in csv_rows(path, {"Trade Date", "Index Value"}):
        try:
            day = datetime.strptime(row["Trade Date"].strip(), "%m/%d/%Y").date()
            result.append(Observation(day, value_from(row["Index Value"], key), day))
        except ValueError as exc:
            raise DataError(f"{path}:{line}: {exc}") from exc
    if len(result) > 1 and result[0].day > result[-1].day:
        result.reverse()
    yield from result


def pink_sheet_csv(path: Path, key: str) -> Iterator[Observation]:
    if key not in COMMODITIES:
        raise DataError(f"{key}: the Pink Sheet adapter supports {', '.join(COMMODITIES)}")
    column = key.title()
    for line, row in csv_rows(path, {"Month", column}):
        raw = row[column].strip()
        if raw in ("", "..", "…"):
            continue
        try:
            day = month_end(datetime.strptime(row["Month"].strip(), "%YM%m").date())
            yield Observation(day, value_from(raw, key), None)
        except ValueError as exc:
            raise DataError(f"{path}:{line}: {exc}") from exc


def pink_sheet_xlsx(path: Path, key: str) -> Iterator[Observation]:
    if key not in COMMODITIES:
        raise DataError(f"{key}: the Pink Sheet adapter supports {', '.join(COMMODITIES)}")
    sheet_ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rel_id = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"

    def xml(book: ZipFile, filename: str):
        return ElementTree.fromstring(book.read(filename))

    def cell_text(cell, shared: list[str]) -> str:
        tag = cell.get("t")
        if tag == "inlineStr":
            return "".join(node.text or "" for node in cell.iter(sheet_ns + "t")).strip()
        value = cell.findtext(sheet_ns + "v", default="").strip()
        return shared[int(value)].strip() if tag == "s" else value

    try:
        with ZipFile(path) as book:
            workbook = xml(book, "xl/workbook.xml")
            sheet = next(s for s in workbook.iter(sheet_ns + "sheet")
                         if s.get("name", "").strip().casefold() == "monthly prices")
            links = xml(book, "xl/_rels/workbook.xml.rels")
            target = next(link.attrib["Target"] for link in links if link.get("Id") == sheet.attrib[rel_id])
            filename = target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
            shared = []
            if "xl/sharedStrings.xml" in book.namelist():
                shared = ["".join(t.text or "" for t in item.iter(sheet_ns + "t"))
                          for item in xml(book, "xl/sharedStrings.xml").iter(sheet_ns + "si")]
            values = xml(book, filename)
            column = None
            for row in values.iter(sheet_ns + "row"):
                cells = {cell.attrib["r"].rstrip("0123456789"): cell_text(cell, shared)
                         for cell in row.iter(sheet_ns + "c")}
                period = cells.get("A", "")
                if re.fullmatch(r"\d{4}M\d{2}", period):
                    if column is None:
                        raise DataError(f"{path}: no {key} column in the Monthly Prices header")
                    raw = cells.get(column, "")
                    if raw not in ("", "..", "…"):
                        day = month_end(datetime.strptime(period, "%YM%m").date())
                        yield Observation(day, value_from(raw, key), None)
                elif column is None:
                    aliases = {"aluminum", "aluminium"} if key == "aluminum" else {key}
                    column = next((col for col, label in cells.items()
                                   if label.split() and label.split()[0].casefold() in aliases), None)
    except (BadZipFile, ElementTree.ParseError, KeyError, IndexError, StopIteration) as exc:
        raise DataError(f"{path}: invalid Pink Sheet workbook or missing Monthly Prices sheet") from exc


ADAPTERS: dict[str, Callable[[Path, str], Iterator[Observation]]] = {
    "csv": canonical_csv,
    "fred": fred_csv,
    "nasdaq": nasdaq_csv,
    "pink-sheet": pink_sheet_csv,
    "pink-sheet-xlsx": pink_sheet_xlsx,
}


def checked(rows: Iterator[Observation], key: str) -> list[Observation]:
    result = []
    previous = None
    for point in rows:
        if previous and point.day <= previous:
            raise DataError(f"{key}: duplicate or out-of-order date {point.day}")
        if point.observed and point.observed > point.day:
            raise DataError(f"{key}: observation {point.observed} is later than row date {point.day}")
        if key not in (*COMMODITIES, "deposit"):
            if not point.observed or month_end(point.observed) != month_end(point.day):
                raise DataError(f"{key}: {point.day} requires an observation date in the same month")
        if key == "deposit" and point.observed != point.day:
            raise DataError(f"{key}: {point.day} requires the actual effective date")
        if key in COMMODITIES and previous and month_end(point.day) == month_end(previous):
            raise DataError(f"{key}: multiple monthly averages for {month_end(point.day)}")
        result.append(point)
        previous = point.day
    if not result:
        raise DataError(f"{key}: source contains no usable observations")
    return result


def monthly(rows: list[Observation]) -> dict[date, Observation]:
    result: dict[date, Observation] = {}
    for point in rows:
        label = month_end(point.day)
        previous = result.get(label)
        if previous and point.observed and previous.observed and point.observed <= previous.observed:
            raise DataError(f"{label}: conflicting observation dates in the same series")
        result[label] = point
    return result


@contextmanager
def staged_directory(destination: Path):
    """Publish a complete directory and keep an existing run intact."""
    if destination.exists() or destination.is_symlink():
        raise DataError(f"{destination}: output already exists; choose a new path")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".all-weather-", dir=destination.parent) as staging:
        work = Path(staging) / "content"
        work.mkdir()
        yield work
        if destination.exists() or destination.is_symlink():
            raise DataError(f"{destination}: output already exists; choose a new path")
        work.rename(destination)


def write_csv(path: Path, fields, rows) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, record: dict) -> None:
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def read_object(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise DataError(f"{path}: expected a JSON object")
    return value


def freeze_snapshot(config_path: Path, destination: Path) -> None:
    config = read_object(config_path)
    kind = config.get("kind", "historical")
    if kind not in ("historical", "synthetic"):
        raise DataError("snapshot kind must be historical or synthetic")
    inputs = config.get("series")
    if not isinstance(inputs, dict) or not inputs:
        raise DataError("import configuration must contain a non-empty series object")
    with staged_directory(destination) as work:
        entries = {}
        for key, spec in sorted(inputs.items()):
            if key not in SERIES or not isinstance(spec, dict):
                raise DataError(f"{key}: unrecognized series or invalid configuration")
            adapter = spec.get("format", "csv")
            source = spec.get("source")
            filename = spec.get("path")
            if adapter not in ADAPTERS or not isinstance(source, str) or not source.strip():
                raise DataError(f"{key}: provide a supported format and a source citation")
            if not isinstance(filename, str) or not filename.strip():
                raise DataError(f"{key}: provide an input path")
            raw = config_path.parent / filename
            raw_hash = file_hash(raw)
            points = checked(ADAPTERS[adapter](raw, key), key)
            if file_hash(raw) != raw_hash:
                raise DataError(f"{raw}: input changed during snapshot creation")
            out = work / f"{key}.csv"
            write_csv(out, OBSERVATION_COLUMNS, (
                {"date": p.day, "value": p.value, "observation_date": p.observed}
                for p in points
            ))
            entries[key] = {
                "file": out.name,
                "sha256": file_hash(out),
                "raw_sha256": raw_hash,
                "source": source.strip(),
                "format": adapter,
                "first_date": str(points[0].day),
                "last_date": str(points[-1].day),
                "observations": len(points),
            }
        write_json(work / "manifest.json", {"schema_version": 1, "kind": kind, "series": entries})


def open_snapshot(directory: Path) -> Snapshot:
    path = directory / "manifest.json"
    manifest = read_object(path)
    kind = manifest.get("kind")
    entries = manifest.get("series")
    if manifest.get("schema_version") != 1 or kind not in ("historical", "synthetic"):
        raise DataError(f"{path}: unsupported snapshot schema or kind")
    if not isinstance(entries, dict) or not entries:
        raise DataError(f"{path}: snapshot needs at least one series")
    series = {}
    for key, spec in entries.items():
        if key not in SERIES or not isinstance(spec, dict) or spec.get("file") != f"{key}.csv":
            raise DataError(f"{path}: invalid manifest entry for {key}")
        source_file = directory / spec["file"]
        if file_hash(source_file) != spec.get("sha256"):
            raise DataError(f"{source_file}: checksum mismatch")
        series[key] = checked(canonical_csv(source_file, key), key)
        if file_hash(source_file) != spec["sha256"]:
            raise DataError(f"{source_file}: snapshot changed while reading")
    return Snapshot(kind, series, entries, file_hash(path))
