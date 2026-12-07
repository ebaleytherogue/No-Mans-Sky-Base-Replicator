# NMS Base Metadata and Duplicate-Repair Reference

## Scope

The duplicate analyzer treats `PersistentPlayerBases` as authoritative and reads each save context independently. It inspects `BaseContext.PlayerStateData.PersistentPlayerBases` and `ExpeditionContext.PlayerStateData.PersistentPlayerBases` when present. It never deduplicates across those contexts: the paired context sections are expected in current exports. Findings in `BaseContext` may be repaired; `ExpeditionContext` findings remain informational and read-only. This follows the known player-facing `BaseContext` behavior and avoids treating expedition persistence as a second copy of the live base list.

`TeleportEndpoints` is supplemental and read-only. Endpoints can be stale, renamed, deleted-base remnants, or visited-player records. Their names, coordinates, array order, and count do not authorize deleting a persistent base. Repairs preserve every endpoint exactly.

## Finding categories

| Finding | Evidence | Repair policy |
| --- | --- | --- |
| Exact duplicate | Complete JSON base records are identical within the same context. | A user selects which array entry to retain. |
| Duplicate revision | Same exact `GalacticAddress` and `Position`, same nonempty owner UID, but different record content. | Review required; recommendation only. Never merge construction arrays. |
| Location conflict | A shared nonempty RID joins records whose exact saved locations differ. | Read-only; manual review. RID alone is not enough to decide. |
| Ownership conflict | Same location or RID candidate has differing, missing, or inconsistent owner UIDs. | Read-only; no keeper suggested. |
| Duplicate name only | Same normalized name without stronger identity evidence. | Informational; never repair. |

Exact position matching is intentional. Saved position vectors use floating-point values; nearby positions can represent different sites. Approximate proximity must not be used to authorize a removal. Hexadecimal strings and integer encodings of a galactic address are normalized to the same numeric address, while position coordinates require exact numeric equality. `Forward` and name are reported where useful but are not identity keys.

The current recommendation orders same-owner, same-location revisions by `LastUpdateTimestamp`, then by presence of `^BASE_FLAG`, then by object count, with original array order as a final stable tie-breaker. This is a review aid only. It does not imply that a later timestamp or larger object list is always the desired copy.

## Repair safety

1. The selected source is SHA-256 checked again immediately before repair. If it changed, the operation stops and requires a fresh analysis.
2. Only explicitly selected groups and explicitly chosen keeper indices are accepted. CLI users must provide `--keep GROUP=INDEX` for each approved group.
3. Only other records in the selected group are removed from a deep copy, by descending array index.
4. The source is never overwritten. New output files are created with exclusive-create semantics; existing outputs are not replaced.
5. A structural comparison verifies that no unapproved data changed. Teleporter endpoint arrays receive an additional equality check.
6. The repaired JSON is parsed back and compared to the intended object. Removed records are preserved with group, context, original index, keeper index, and full record data.
7. No automatic link is made between a teleporter endpoint and a base record. Endpoint repair remains out of scope until the game’s linkage rules are established.

Four outputs are produced: analysis CSV, analysis Markdown summary, repaired gamesave JSON, and removed-record archive JSON. Analysis files can also be produced without a repair. The source path and source hash are included in the Markdown report.

## Dataset discovery (December 6, 2026)

The authorized folder contained 20 JSON gamesaves/Replicator outputs, each approximately 49–64 MB. All 20 parsed as JSON. Typical files contained 396–402 `BaseContext` base entries, 290 `ExpeditionContext` entries, and 554–560 `BaseContext` teleporter endpoints. Endpoint types included `Base`, `Spacestation`, `ExternalBase`, `Settlement`, and `Freighter`.

The ordinary snapshots generally had no exact duplicate records or exact same-location groups in `BaseContext`; repeated names and RID patterns in `ExpeditionContext` were present but were not used to infer cross-context duplication. Five `BaseContext` snapshots/derived files showed the known duplicate-base case. In `2026-12-06_Gamesave_Afternoon.json`, `2026-12-06_Gamesave_Morning_Base_Duplication.json`, `2026-12-06_Gamesave_Morning_Base_After Teleporting there and list sort to top.json`, `2026-12-06_Gamesave_Night_Early.json`, and `NMS_Base_Replicator_2026-12-06_153200_728954.json`, two records at array indexes 2 and 3 were structurally identical. A third record at index 5 had the same exact galactic address, position, name, type, and owner, but a later timestamp and 58 objects versus 17. This demonstrates why the analyzer must group revisions as well as byte-for-byte duplicates, recommend a candidate keeper transparently, and require an explicit decision.

The repaired example `2026-12-06_2029_Gamesave_Duplicate_Base_Repaired.json` contained 398 `BaseContext` records and no exact duplicates or exact same-location groups under these rules. Its 560 teleporter endpoints remained present. This is consistent with the earlier user-confirmed repair, but does not establish that arbitrary endpoint records should be deleted or rewritten.

## Limits and retained risks

- `RID` is useful as a candidate link, but blank RIDs and stale or reused identifiers exist; it is not treated as a standalone deletion key.
- Position equality and owner UID equality are conservative, testable rules. This discovery did not establish all Hello Games identity/linkage semantics.
- The analyzer does not merge records, deduplicate construction objects, rewrite teleporter endpoints, or infer ownership from names.
- `BaseContext` repair eligibility reflects known player-facing behavior in these saves. The tool leaves ExpeditionContext untouched pending stronger evidence.
- The user should test a generated copy in NMSE and in-game before treating it as a final save. Keep the original backup.
