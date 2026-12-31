"""NMS Base Replicator CLI — no additional Python packages required."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

from duplicate_base_repair import (analyze_gamesave, repair_gamesave,
                                   write_analysis_reports, write_repair_outputs)
from replicator import (ReplicationError, find_bases, get_at, load_json,
                        parse_nmsbase, replicate, select_base, serialize_json, write_outputs)


def print_bases(bases) -> None:
    for i, base in enumerate(bases, 1):
        print(f'{i:>3}. {base.name} | {base.count} objects | address {base.address}')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Replicate planetary base geometry into an existing destination base.')
    sub = parser.add_subparsers(dest='command', required=True)
    listing = sub.add_parser('list', help='List bases in a JSON gamesave')
    listing.add_argument('save', type=Path)
    cmd = sub.add_parser('replicate', help='Create new .json and .nmsbase outputs')
    cmd.add_argument('--source', required=True, type=Path, help='Source JSON/native gamesave or raw .nmsbase')
    cmd.add_argument('--source-base', help='Source base name or list number (not needed for .nmsbase)')
    cmd.add_argument('--destination', required=True, type=Path, help='Destination JSON/native Steam gamesave copy')
    cmd.add_argument('--destination-base', required=True, help='Destination base name or list number')
    outputs = cmd.add_mutually_exclusive_group(required=True)
    outputs.add_argument('--output-prefix', type=Path, help='Prefix for NEW JSON and base export files')
    outputs.add_argument('--native-output-dir', type=Path, help='NEW directory for verified native pair and companion base export')
    cmd.add_argument('--source-mapping', type=Path, help='Local mapping for native source')
    cmd.add_argument('--destination-mapping', type=Path, help='Local mapping for native destination')
    native = sub.add_parser('native', help='Experimental Steam player-save tools (no native edits)')
    native_actions = native.add_subparsers(dest='native_action', required=True)
    decode = native_actions.add_parser('decode', help='Export raw-key or explicitly mapped JSON')
    decode.add_argument('save', type=Path)
    decode.add_argument('--output', type=Path, required=True)
    mapping = decode.add_mutually_exclusive_group(required=True)
    mapping.add_argument('--mapping', type=Path, help='Complete local JSON native-key to readable-key mapping')
    mapping.add_argument('--raw', action='store_true', help='Retain obfuscated keys (diagnostic only)')
    derive = native_actions.add_parser('derive-map', help='Derive a private candidate map from your matching JSON export')
    derive.add_argument('save', type=Path)
    derive.add_argument('--reference', type=Path, required=True)
    derive.add_argument('--output', type=Path, required=True)
    for action in ('inspect', 'validate', 'backup', 'list'):
        command = native_actions.add_parser(action)
        command.add_argument('save', type=Path)
        if action == 'backup':
            command.add_argument('--output-dir', type=Path, required=True, help='New, non-existing directory')
        elif action == 'list':
            command.add_argument('--mapping', type=Path, required=True)
    encode = native_actions.add_parser('encode', help='Encode template-matched JSON with at most one Objects change')
    encode.add_argument('--template', type=Path, help='Native destination template pair')
    encode.add_argument('--json', type=Path, help='Matching readable JSON, optionally with one construction edit')
    encode.add_argument('--mapping', type=Path, help='Complete local mapping')
    encode.add_argument('--output-dir', type=Path, help='New output directory')
    duplicates = sub.add_parser('duplicates', help='Analyze or repair duplicate base records')
    duplicate_actions = duplicates.add_subparsers(dest='duplicate_action', required=True)
    for action in ('analyze', 'repair'):
        duplicate_cmd = duplicate_actions.add_parser(action)
        duplicate_cmd.add_argument('save', type=Path, help='Readable JSON or native Steam gamesave copy')
        duplicate_cmd.add_argument('--mapping', type=Path, help='Required for native gamesaves; repairs output JSON')
        duplicate_cmd.add_argument('--output-dir', type=Path,
                                    help='Destination for new reports and repair files (default: source folder)')
        if action == 'repair':
            duplicate_cmd.add_argument('--keep', action='append', default=[], metavar='GROUP=INDEX',
                                        help='Explicit keeper decision; repeat for each group to repair')
    args = parser.parse_args(argv)
    try:
        if args.command == 'native':
            from native_gamesave import (WRITE_GATE, NativeSaveError, backup_pair, export_json,
                                         derive_mapping, load_mapping, open_native, readable_data, save_mapping)
            action = args.native_action
            if action == 'encode':
                if not all((args.template, args.json, args.mapping, args.output_dir)):
                    raise NativeSaveError(WRITE_GATE + ' Specify --template, --json, --mapping, --output-dir for construction-only encoding.')
                from native_base_edit import prepare_template_encoding, write_candidate_pair
                from gamesave_input import check_replication_source
                from native_gamesave import _read, MAX_PAYLOAD
                doc = open_native(args.template, require_metadata=True)
                raw = _read(args.json, MAX_PAYLOAD)
                candidate = prepare_template_encoding(doc, load_mapping(args.mapping), args.json, source_bytes=raw)
                folder = write_candidate_pair(doc, candidate, args.output_dir,
                                              check_source=lambda: check_replication_source(args.json, None, raw))
                print(f'Created verified template-matched native pair: {folder}')
                return 0
            doc = open_native(args.save, require_metadata=action in ('inspect', 'validate', 'backup'))
            if action == 'decode':
                mapping = load_mapping(args.mapping) if args.mapping else None
                print(f'Created JSON: {export_json(doc, args.output, mapping)}')
            elif action == 'derive-map':
                print(f'Created private candidate map: {save_mapping(derive_mapping(doc.payload, args.reference), args.output)}')
                print('Inferred from matching key order and values; do not redistribute or assume universal compatibility.')
            elif action == 'list':
                bases = find_bases(readable_data(doc.payload, load_mapping(args.mapping)))
                if not bases:
                    raise NativeSaveError('No recognized bases in mapped payload.')
                print_bases(bases)
            elif action == 'backup':
                print(f'Created backup: {backup_pair(doc, args.output_dir)}')
            else:
                print(json.dumps(doc.summary(), indent=2))
                print('Structural checks only; game compatibility is not established.')
            return 0
        if args.command == 'list':
            bases = find_bases(load_json(args.save))
            if not bases:
                raise ReplicationError('No recognized planetary bases found')
            print_bases(bases)
            return 0

        if args.command == 'duplicates':
            source_path = args.save.resolve()
            raw = source_path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if source_path.suffix.casefold() == '.hg':
                from gamesave_input import load_native_input
                if not args.mapping:
                    raise ReplicationError('Native gamesave requires --mapping.')
                loaded = load_native_input(source_path, args.mapping)
                raw = loaded.document.data
                digest = hashlib.sha256(raw).hexdigest()
                save = loaded.data
            else:
                save = load_json(source_path)
            findings = analyze_gamesave(save)
            output_dir = args.output_dir.resolve() if args.output_dir else source_path.parent
            report_csv, report_md = write_analysis_reports(findings, source_path, output_dir, digest)
            print(f'Finding groups: {len(findings)}')
            for finding in findings:
                indexes = ', '.join(str(member.index) for member in finding.members)
                keeper = 'manual review' if finding.recommended_keeper is None else finding.recommended_keeper
                print(f'{finding.group_id} | {finding.context} | {finding.classification} | '
                      f'indexes {indexes} | suggested keeper {keeper} | {finding.risk}')
            print(f'Analysis CSV: {report_csv}')
            print(f'Analysis Markdown: {report_md}')
            if args.duplicate_action == 'analyze':
                return 0
            if not args.keep:
                raise ReplicationError('Repair requires one or more explicit --keep GROUP=INDEX decisions.')
            keep_by_group = {}
            for value in args.keep:
                if '=' not in value:
                    raise ReplicationError(f'Invalid --keep value {value!r}; use GROUP=INDEX.')
                group, index_text = value.split('=', 1)
                try:
                    keep_by_group[group] = int(index_text)
                except ValueError as exc:
                    raise ReplicationError(f'Invalid keeper index in {value!r}.') from exc
            repaired, removed = repair_gamesave(save, source_path, digest, keep_by_group)
            output_json, removed_archive = write_repair_outputs(
                repaired, removed, source_path, output_dir)
            print(f'Repaired copy: {output_json}')
            print(f'Removed-record archive: {removed_archive}')
            print(f'Removed base records: {len(removed)}')
            return 0

        from gamesave_input import load_native_input, native_candidate, check_replication_source
        from native_gamesave import export_text, _check_unchanged
        from native_base_edit import write_candidate_pair
        dst_native = args.destination.suffix.casefold() == '.hg'
        src_native = args.source.suffix.casefold() == '.hg'
        if args.native_output_dir and not dst_native:
            raise ReplicationError('Native output requires an explicitly selected native destination pair.')
        if dst_native and not args.destination_mapping:
            raise ReplicationError('Native destination requires --destination-mapping.')
        dst = load_native_input(args.destination, args.destination_mapping, destination=True) if dst_native else None
        same = src_native and dst_native and args.source.resolve() == args.destination.resolve()
        if src_native and not (args.source_mapping or same):
            raise ReplicationError('Native source requires --source-mapping.')
        if same and args.source_mapping and args.source_mapping.resolve() != args.destination_mapping.resolve():
            raise ReplicationError('Same native file requires the same mapping.')
        src = (dst if same else load_native_input(args.source, args.source_mapping)) if src_native else None
        source_bytes = args.source.read_bytes() if dst_native and not src_native else None
        source = src.data if src else json.loads(source_bytes.decode('utf-8-sig')) if source_bytes is not None else load_json(args.source)
        destination = dst.data if dst else load_json(args.destination)
        destination_bases = find_bases(destination)
        if not destination_bases:
            raise ReplicationError('No destination planetary bases found')
        dest_info = select_base(destination_bases, args.destination_base)
        if args.source.suffix.lower() == '.nmsbase':
            if args.source_base is not None:
                raise ReplicationError('--source-base must be omitted for .nmsbase input')
            source_base = parse_nmsbase(source)
            source_name = source_base.get('Name', '(unnamed)')
            source_record_path = ()
        else:
            source_bases = find_bases(source)
            if not args.source_base:
                raise ReplicationError('--source-base is required for a JSON gamesave source')
            source_info = select_base(source_bases, args.source_base)
            if args.source.resolve() == args.destination.resolve() and source_info.path == dest_info.path:
                raise ReplicationError('Source and destination must be different base records')
            source_base = get_at(source, source_info.path)
            source_name = source_info.name
            source_record_path = source_info.path
        if dst:
            base_file = deepcopy(get_at(destination, dest_info.path))
            report = {'source_objects': len(source_base['Objects']), 'replaced_objects': len(base_file['Objects'])}
            base_file['Objects'] = deepcopy(source_base['Objects'])
        else:
            output, base_file, report = replicate(destination, dest_info.path, source_base)
        if src:
            src.recheck()
        if dst:
            candidate = native_candidate(dst, dest_info.path, args.source, source_record_path, native_source=src, source_bytes=source_bytes)
            def check_source():
                check_replication_source(args.source, src, source_bytes)
            if args.native_output_dir:
                folder = write_candidate_pair(dst.document, candidate, args.native_output_dir, base_export=serialize_json(base_file), check_source=check_source)
                print(f'Replicated {source_name!r} -> {dest_info.name!r}; verified native pair and base export: {folder}')
                return 0
            check_source()
            _check_unchanged(dst.document)
            output_bytes = export_text(candidate.payload, dst.mapping).encode('utf-8')
        else:
            output_bytes = serialize_json(output)
        json_path = Path(str(args.output_prefix) + '.json')
        nmsbase_path = Path(str(args.output_prefix) + '.nmsbase')
        # Refuse to overwrite either of the input paths regardless of suffix.
        input_paths = {args.source.resolve(), args.destination.resolve()}
        if json_path.resolve() in input_paths or nmsbase_path.resolve() in input_paths:
            raise ReplicationError('Output path must not match an input path')
        write_outputs({json_path: output_bytes, nmsbase_path: serialize_json(base_file)})
        print(f'Replicated {source_name!r} -> {dest_info.name!r}')
        print(f"Source objects: {report['source_objects']}; destination objects replaced: {report['replaced_objects']}")
        print('Verified: destination metadata and all other destination save data unchanged (JSON values).')
        print(f'Created: {json_path}\nCreated: {nmsbase_path}')
        print('CAUTION: .nmsbase NMSE import compatibility has not yet been tested against actual NMSE.')
        print('Before importing: exit NMS and Steam; back up your saves. Use NMSE Import, NOT Import as New.')
        return 0
    except (ReplicationError, OSError, ValueError, TypeError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
