"""Review and safely repair duplicate PersistentPlayerBases records.

Detection is deliberately conservative: teleporter endpoints and base names are
reported as context only and are never used by themselves to remove a record.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from io import StringIO
from pathlib import Path

from replicator import OutputExistsError, ReplicationError, load_json, serialize_json, write_outputs


CONTEXTS = ("BaseContext", "ExpeditionContext")
REPAIR_CONTEXT = "BaseContext"
CSV_FIELDS = (
    "Group", "Context", "Classification", "Risk", "Array Index", "Base Name",
    "Owner UID", "RID", "Galactic Address", "Position", "Base Type",
    "Last Update Timestamp", "Object Count", "Recommended Keeper Index",
    "Recommendation Reason", "Repair Eligible",
)


@dataclass(frozen=True)
class BaseRecord:
    context: str
    index: int
    record: dict


@dataclass(frozen=True)
class Finding:
    group_id: str
    context: str
    classification: str
    risk: str
    members: tuple[BaseRecord, ...]
    recommended_keeper: int | None
    recommendation: str
    repair_eligible: bool


def _compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _owner_uid(record):
    owner = record.get("Owner")
    return str(owner.get("UID", "")).strip() if isinstance(owner, dict) else ""


def _name(record):
    return " ".join(str(record.get("Name") or "").strip().casefold().split())


def _valid_vector(value):
    return (isinstance(value, list) and len(value) == 3
            and all(type(part) in (int, float) for part in value)
            and all(part == part and abs(part) != float("inf") for part in value))


def _address_key(value):
    """Canonicalize the common integer and hexadecimal address encodings."""
    if type(value) is int and value >= 0:
        return f"{value:X}"
    if isinstance(value, str):
        text = value.strip()
        try:
            if text.lower().startswith("0x"):
                return f"{int(text, 16):X}"
            if text and all(char in "0123456789abcdefABCDEF" for char in text):
                return f"{int(text, 16):X}"
            return f"{int(text, 10):X}"
        except ValueError:
            pass
    return _compact(value)


def _location_key(record):
    address = record.get("GalacticAddress")
    position = record.get("Position")
    if address in (None, "") or not _valid_vector(position):
        return None
    # Position uses exact saved values. Rounded proximity is useful for display,
    # but is not sufficient evidence to remove a base record.
    return _address_key(address), tuple(position)


def _same_owner(records):
    uids = {_owner_uid(item.record) for item in records}
    return len(uids) == 1 and "" not in uids


def _timestamp(record):
    value = record.get("LastUpdateTimestamp")
    return value if type(value) in (int, float) else -1


def _completeness(record):
    objects = record.get("Objects")
    if not isinstance(objects, list):
        return -1, -1
    has_computer = int(any(isinstance(obj, dict) and obj.get("ObjectID") == "^BASE_FLAG"
                           for obj in objects))
    return has_computer, len(objects)


def _keeper(records):
    """Recommend a record using timestamp, structure, then original order."""
    ranked = sorted(records, key=lambda item: (
        _timestamp(item.record), _completeness(item.record), -item.index
    ), reverse=True)
    return ranked[0]


def _group_id(context, records):
    material = context + "|" + "|".join(str(item.index) for item in records)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:10].upper()


def analyze_gamesave(data: dict) -> list[Finding]:
    """Classify duplicate candidates inside each context, never across contexts."""
    if not isinstance(data, dict):
        raise ReplicationError("The selected JSON file does not contain a gamesave object.")

    findings = []
    name_occurrences = defaultdict(list)
    for context in CONTEXTS:
        context_data = data.get(context)
        player_state = context_data.get("PlayerStateData") if isinstance(context_data, dict) else None
        bases = player_state.get("PersistentPlayerBases") if isinstance(player_state, dict) else None
        if not isinstance(bases, list):
            continue
        records = [BaseRecord(context, index, record) for index, record in enumerate(bases)
                   if isinstance(record, dict)]
        for item in records:
            normalized = _name(item.record)
            if normalized:
                name_occurrences[(context, normalized)].append(item)

        by_exact = defaultdict(list)
        by_location = defaultdict(list)
        by_rid = defaultdict(list)
        for item in records:
            by_exact[_compact(item.record)].append(item)
            location = _location_key(item.record)
            if location is not None:
                by_location[location].append(item)
            rid = str(item.record.get("RID") or "").strip()
            if rid:
                by_rid[rid].append(item)

        # Locations are the strongest stable key in the current save evidence;
        # a shared RID can connect moved versions for human review, but never
        # overrides contradictory location or ownership data.
        candidate_groups = []
        consumed = set()
        for collection in (by_location, by_rid):
            for members in collection.values():
                if len(members) < 2:
                    continue
                indexes = frozenset(item.index for item in members)
                if indexes.issubset(consumed):
                    continue
                merged = {item.index: item for item in members}
                for previous in candidate_groups:
                    if indexes.intersection(item.index for item in previous):
                        merged.update({item.index: item for item in previous})
                group = tuple(merged[index] for index in sorted(merged))
                candidate_groups = [g for g in candidate_groups
                                    if not indexes.intersection(item.index for item in g)]
                candidate_groups.append(group)
                consumed.update(merged)

        # Identical records are explicitly classified before broader revisions.
        for members in by_exact.values():
            if len(members) > 1:
                indexes = {item.index for item in members}
                if any(indexes.issubset({item.index for item in group}) for group in candidate_groups):
                    # A larger revision group will be reported once below.
                    continue
                keeper = _keeper(members)
                findings.append(Finding(_group_id(context, members), context,
                                        "Exact duplicate", "High", tuple(members), keeper.index,
                                        "Keep one identical record. The tool recommends the lowest original array index when all records tie.",
                                        context == REPAIR_CONTEXT))

        for members in candidate_groups:
            if len(members) < 2:
                continue
            exact_signatures = {_compact(item.record) for item in members}
            owners = {_owner_uid(item.record) for item in members}
            locations = {_location_key(item.record) for item in members}
            if len(owners) > 1 and all(owners):
                classification, risk = "Ownership conflict", "Do not auto-repair"
                keeper = None
                recommendation = "Owner identifiers differ. Inspect ownership before choosing any record to keep."
                eligible = False
            elif len(locations) > 1:
                classification, risk = "Location conflict", "Do not auto-repair"
                keeper = None
                recommendation = "Records share an RID but have different locations. Review manually; the RID alone is insufficient."
                eligible = False
            elif len(exact_signatures) == 1:
                classification, risk = "Exact duplicate", "High"
                best = _keeper(members)
                keeper = best.index
                recommendation = "Records are structurally identical. Keep one copy; ties are resolved by original array order."
                eligible = context == REPAIR_CONTEXT
            elif _same_owner(members):
                classification, risk = "Duplicate revision", "Review required"
                best = _keeper(members)
                keeper = best.index
                recommendation = ("Same owner and exact location, with different record contents. The recommendation favors the newest timestamp, "
                                  "then a base containing ^BASE_FLAG and more objects. Confirm before removal.")
                eligible = context == REPAIR_CONTEXT
            else:
                classification, risk = "Ownership conflict", "Do not auto-repair"
                keeper = None
                recommendation = "Owner information is missing or inconsistent. Resolve ownership manually."
                eligible = False
            findings.append(Finding(_group_id(context, members), context, classification, risk,
                                    tuple(members), keeper, recommendation, eligible))

        # Repeated names without a stronger identity match are informational.
        stronger = {item.index for group in candidate_groups for item in group}
        stronger.update(item.index for members in by_exact.values() if len(members) > 1 for item in members)
        for (name_context, _), members in name_occurrences.items():
            if name_context != context or len(members) < 2:
                continue
            name_only_members = [item for item in members if item.index not in stronger]
            if len(name_only_members) < 2:
                continue
            findings.append(Finding(_group_id(context, name_only_members), context, "Duplicate name only",
                                    "Informational", tuple(name_only_members), None,
                                    "Names are not unique identifiers. No repair is suggested.", False))

    return sorted(findings, key=lambda item: (item.context, min(r.index for r in item.members), item.classification))


def _array_for(data, context):
    try:
        return data[context]["PlayerStateData"]["PersistentPlayerBases"]
    except (KeyError, TypeError):
        raise ReplicationError(f"The {context} PersistentPlayerBases array is not available.")


def repair_gamesave(data: dict, source_path: Path, source_sha256: str,
                    keep_by_group: dict[str, int]) -> tuple[dict, list[dict]]:
    """Remove only explicitly approved BaseContext indexes and validate the diff."""
    source_path = Path(source_path)
    try:
        current_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    except OSError as exc:
        raise ReplicationError(f"Could not recheck the source gamesave: {exc}") from exc
    if current_hash != source_sha256:
        raise ReplicationError("The source gamesave changed after analysis. Reload and analyze it again.")

    findings = {finding.group_id: finding for finding in analyze_gamesave(data)}
    removals = defaultdict(set)
    removed_records = []
    for group_id, keep_index in keep_by_group.items():
        finding = findings.get(group_id)
        if finding is None or not finding.repair_eligible:
            raise ReplicationError(f"Finding {group_id} is not eligible for repair.")
        member_indexes = {member.index for member in finding.members}
        if keep_index not in member_indexes:
            raise ReplicationError(f"The selected keeper for {group_id} is not part of that finding.")
        for member in finding.members:
            if member.index == keep_index:
                continue
            removals[finding.context].add(member.index)
            removed_records.append({"group_id": group_id, "context": finding.context,
                                    "array_index": member.index, "kept_array_index": keep_index,
                                    "record": deepcopy(member.record)})
    if not removed_records:
        raise ReplicationError("No duplicate records were selected for removal.")

    original = deepcopy(data)
    output = deepcopy(data)
    for context, indexes in removals.items():
        bases = _array_for(output, context)
        if any(index < 0 or index >= len(bases) for index in indexes):
            raise ReplicationError("A selected base index is no longer valid. Reload and analyze again.")
        for index in sorted(indexes, reverse=True):
            del bases[index]

    # Structural proof: only selected BaseContext/ExpeditionContext base rows may differ.
    expected = deepcopy(original)
    for context, indexes in removals.items():
        bases = _array_for(expected, context)
        for index in sorted(indexes, reverse=True):
            del bases[index]
    if output != expected:
        raise ReplicationError("Verification failed: the output contains changes beyond approved base removals.")
    # Endpoints are read-only even when a matching name or location exists.
    for context in CONTEXTS:
        before_ps = (original.get(context, {}) or {}).get("PlayerStateData", {}) or {}
        after_ps = (output.get(context, {}) or {}).get("PlayerStateData", {}) or {}
        if before_ps.get("TeleportEndpoints") != after_ps.get("TeleportEndpoints"):
            raise ReplicationError("Verification failed: teleporter endpoints changed.")
    serialize_json(output)
    return output, removed_records


def _safe_stem(path: Path) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', path.stem).strip(" .")[:100] or "Gamesave"


def _csv_text(findings: list[Finding]) -> str:
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for finding in findings:
        for item in finding.members:
            record = item.record
            owner = record.get("Owner") if isinstance(record.get("Owner"), dict) else {}
            writer.writerow({
                "Group": finding.group_id, "Context": finding.context,
                "Classification": finding.classification, "Risk": finding.risk,
                "Array Index": item.index, "Base Name": record.get("Name", ""),
                "Owner UID": owner.get("UID", ""), "RID": record.get("RID", ""),
                "Galactic Address": record.get("GalacticAddress", ""),
                "Position": _compact(record.get("Position")),
                "Base Type": _compact(record.get("BaseType")),
                "Last Update Timestamp": record.get("LastUpdateTimestamp", ""),
                "Object Count": len(record.get("Objects", [])) if isinstance(record.get("Objects"), list) else "",
                "Recommended Keeper Index": finding.recommended_keeper if finding.recommended_keeper is not None else "",
                "Recommendation Reason": finding.recommendation,
                "Repair Eligible": "Yes" if finding.repair_eligible else "No",
            })
    return "\ufeff" + stream.getvalue()


def _markdown(findings: list[Finding], source: Path, digest: str, timestamp: str) -> str:
    counts = defaultdict(int)
    for finding in findings:
        counts[finding.classification] += 1
    lines = ["# Duplicate Base Analysis", "", f"- Source: `{source.name}`",
             f"- Analyzed: `{timestamp}`", f"- Source SHA-256: `{digest}`", "",
             "## Findings", "",
             "| Classification | Groups |", "| --- | ---: |"]
    for name in ("Exact duplicate", "Duplicate revision", "Location conflict",
                 "Ownership conflict", "Duplicate name only"):
        lines.append(f"| {name} | {counts[name]} |")
    lines += ["", "## Review details", ""]
    if not findings:
        lines.append("No duplicate candidates were found.")
    for finding in findings:
        members = ", ".join(f"index {item.index}: {item.record.get('Name') or '(unnamed)'}"
                             for item in finding.members)
        keeper = (f"index {finding.recommended_keeper}" if finding.recommended_keeper is not None
                  else "No keeper recommendation")
        lines += [f"### {finding.group_id} — {finding.classification}", "",
                  f"- Context: `{finding.context}`", f"- Risk: {finding.risk}",
                  f"- Records: {members}", f"- Recommendation: {keeper}",
                  f"- Reason: {finding.recommendation}",
                  f"- Repair eligible: {'Yes' if finding.repair_eligible else 'No'}", ""]
    lines += ["## Interpretation", "",
              "Base names and teleporter endpoints are supplemental information. They never establish duplicate identity or authorize removal.",
              "Records are grouped only within the same save context. `BaseContext` findings may be repaired after explicit keeper selection; `ExpeditionContext` findings are read-only.",
              "Coordinate matching uses exact saved `GalacticAddress` and `Position` values. Nearby coordinates are not treated as duplicate identity.", ""]
    return "\n".join(lines)


def write_analysis_reports(findings: list[Finding], source: Path, output_dir: Path,
                           digest: str, now: datetime | None = None) -> tuple[Path, Path]:
    source, output_dir = Path(source), Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H%M%S")
    stem = f"Duplicate_Base_Analysis_{_safe_stem(source)}_{stamp}"
    suffix = 0
    while True:
        extra = "" if suffix == 0 else f"_{suffix}"
        csv_path = output_dir / f"{stem}{extra}.csv"
        md_path = output_dir / f"{stem}{extra}.md"
        try:
            write_outputs({csv_path: _csv_text(findings).encode("utf-8"),
                           md_path: _markdown(findings, source, digest, stamp).encode("utf-8")})
            break
        except OutputExistsError:
            suffix += 1
    return csv_path, md_path


def write_repair_outputs(output: dict, removed: list[dict], source: Path,
                         output_dir: Path, now: datetime | None = None) -> tuple[Path, Path]:
    source, output_dir = Path(source), Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H%M%S")
    stem = f"Duplicate_Base_Repair_{_safe_stem(source)}_{stamp}"
    archive = {"format_version": 1, "source_file": source.name,
               "created_at": (now or datetime.now()).isoformat(), "removed_records": removed}
    suffix = 0
    while True:
        extra = "" if suffix == 0 else f"_{suffix}"
        save_path = output_dir / f"{stem}{extra}.json"
        archive_path = output_dir / f"{stem}{extra}_Removed_Records.json"
        try:
            write_outputs({save_path: serialize_json(output), archive_path: serialize_json(archive)})
            break
        except OutputExistsError:
            suffix += 1
    if load_json(save_path) != output:
        save_path.unlink(missing_ok=True)
        archive_path.unlink(missing_ok=True)
        raise ReplicationError("Written repair output did not pass JSON read-back verification.")
    if load_json(archive_path) != archive:
        save_path.unlink(missing_ok=True)
        archive_path.unlink(missing_ok=True)
        raise ReplicationError("Written removed-record archive did not pass read-back verification.")
    return save_path, archive_path

