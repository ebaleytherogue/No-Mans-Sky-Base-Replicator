import hashlib
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from duplicate_base_repair import (analyze_gamesave, repair_gamesave,
                                   write_analysis_reports, write_repair_outputs)
from replicator import load_json


def base(name="Example", *, objects=2, timestamp=10, uid="owner", address="0xA", position=None):
    return {
        "Name": name,
        "RID": "rid-1",
        "GalacticAddress": address,
        "Position": position if position is not None else [1.0, 2.0, 3.0],
        "Forward": [0.0, 0.0, 1.0],
        "Owner": {"UID": uid},
        "LastUpdateTimestamp": timestamp,
        "BaseType": {"PersistentBaseTypes": "HomePlanetBase"},
        "Objects": ([{"ObjectID": "^BASE_FLAG"}] +
                    [{"ObjectID": "^WALL"} for _ in range(objects - 1)]),
    }


def save_with(bases, endpoints=None, expedition=None):
    return {
        "ActiveContext": "Main",
        "BaseContext": {"PlayerStateData": {
            "PersistentPlayerBases": bases,
            "TeleportEndpoints": endpoints if endpoints is not None else [{"Name": "Endpoint", "TeleporterType": "Base"}],
        }},
        "ExpeditionContext": {"PlayerStateData": {
            "PersistentPlayerBases": expedition if expedition is not None else [],
            "TeleportEndpoints": [{"Name": "expedition endpoint"}],
        }},
        "Unrelated": {"value": 42},
    }


class DuplicateBaseRepairTests(unittest.TestCase):
    def test_revision_group_includes_exact_pair_and_recommends_latest_complete(self):
        older = base(objects=2, timestamp=10)
        duplicate = json.loads(json.dumps(older))
        newer = base(objects=4, timestamp=20)
        data = save_with([older, duplicate, newer])
        findings = analyze_gamesave(data)
        self.assertEqual(len(findings), 1)
        finding = findings[0]
        self.assertEqual(finding.classification, "Duplicate revision")
        self.assertEqual([item.index for item in finding.members], [0, 1, 2])
        self.assertEqual(finding.recommended_keeper, 2)
        self.assertTrue(finding.repair_eligible)

    def test_names_alone_are_informational(self):
        first = base(address="0xA")
        second = base(address="0xB", position=[9, 8, 7])
        first["RID"] = second["RID"] = ""
        data = save_with([first, second])
        findings = analyze_gamesave(data)
        self.assertEqual([item.classification for item in findings], ["Duplicate name only"])
        self.assertFalse(findings[0].repair_eligible)

    def test_owner_conflict_is_not_repairable(self):
        data = save_with([base(uid="owner-a"), base(uid="owner-b")])
        findings = analyze_gamesave(data)
        self.assertEqual(findings[0].classification, "Ownership conflict")
        self.assertFalse(findings[0].repair_eligible)
        self.assertIsNone(findings[0].recommended_keeper)

    def test_integer_and_hex_galactic_addresses_share_a_location_group(self):
        first = base(address="0xA", timestamp=1)
        second = base(address=10, timestamp=2)
        second["RID"] = ""
        data = save_with([first, second])
        finding = analyze_gamesave(data)[0]
        self.assertEqual(finding.classification, "Duplicate revision")
        self.assertEqual([item.index for item in finding.members], [0, 1])

    def test_cross_context_candidates_are_not_merged_and_expedition_is_read_only(self):
        first = base()
        data = save_with([first], expedition=[json.loads(json.dumps(first))])
        findings = analyze_gamesave(data)
        self.assertEqual(findings, [])

    def test_repair_removes_only_approved_indexes_and_preserves_endpoints(self):
        older = base(objects=2, timestamp=10)
        duplicate = json.loads(json.dumps(older))
        newer = base(objects=4, timestamp=20)
        endpoints = [{"Name": "Same base", "TeleporterType": "Base", "Location": [1, 2, 3]}]
        data = save_with([older, duplicate, newer], endpoints)
        finding = analyze_gamesave(data)[0]
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source.json"
            source.write_text(json.dumps(data), encoding="utf-8")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            output, removed = repair_gamesave(data, source, digest, {finding.group_id: 2})
            self.assertEqual(output["BaseContext"]["PlayerStateData"]["PersistentPlayerBases"], [newer])
            self.assertEqual(output["BaseContext"]["PlayerStateData"]["TeleportEndpoints"], endpoints)
            self.assertEqual(output["ExpeditionContext"], data["ExpeditionContext"])
            self.assertEqual(output["Unrelated"], data["Unrelated"])
            self.assertEqual([row["array_index"] for row in removed], [0, 1])
            self.assertEqual(json.loads(source.read_text(encoding="utf-8")), data)

    def test_repair_refuses_source_changed_after_analysis(self):
        data = save_with([base(), base()])
        finding = analyze_gamesave(data)[0]
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source.json"
            source.write_text(json.dumps(data), encoding="utf-8")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            source.write_text(json.dumps({"changed": True}), encoding="utf-8")
            with self.assertRaisesRegex(Exception, "changed after analysis"):
                repair_gamesave(data, source, digest, {finding.group_id: 0})

    def test_reports_and_repair_files_are_valid_new_outputs(self):
        data = save_with([base(), base()])
        findings = analyze_gamesave(data)
        finding = findings[0]
        now = datetime(2026, 12, 7, 12, 0, 0)
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            source = directory / "source.json"
            source.write_text(json.dumps(data), encoding="utf-8")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            csv_path, md_path = write_analysis_reports(findings, source, directory, digest, now)
            output, removed = repair_gamesave(data, source, digest, {finding.group_id: 0})
            save_path, archive_path = write_repair_outputs(output, removed, source, directory, now)
            self.assertEqual(load_json(save_path), output)
            self.assertEqual(load_json(archive_path)["removed_records"], removed)
            self.assertTrue(csv_path.exists())
            self.assertTrue(md_path.exists())
            self.assertTrue(source.exists())


if __name__ == "__main__":
    unittest.main()
