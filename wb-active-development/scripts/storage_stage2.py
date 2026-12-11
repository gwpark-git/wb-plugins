#!/usr/bin/env python3
"""Local same-filesystem preservation of completed quarantine archives."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import lzma
import os
from pathlib import Path
import stat
import sys
import tarfile

sys.dont_write_bytecode = True
import storage_grouped as grouped
import storage_quarantine as quarantine
from ad_common import Refusal, below, digest, encoded, locked, now, safe_name, write
from ad_storage import open_directory, route


REQUEST = "wb.storage-grouped.stage2.request.v1"
SINGLE_REQUEST = "wb.storage-quarantine.stage2.request.v1"
AUTHORITY = "wb.storage-grouped.stage2.authority.v1"
RECEIPT = "wb.storage-grouped.stage2.receipt.v1"
STAGE = "SECOND_STAGE_QUARANTINE"
EXTERNAL_PENDING = "PENDING_EXTERNAL_TRANSFER"
PHASES = ("INTENT", "PUBLISHED", "COMMITTED")
FROZEN_022_PINS = {
    "ad_common.py": "4e58aa68a120ae35cc19adb3dc75d7147f2cbb64277a249bde35355742a996ad",
    "ad_memory.py": "6a91cae2f1cc9225b86c74e9e6d4c63a3d9a6692ade1f71bc37df1edf7c0d4ce",
    "ad_resources.py": "2631bd659932ba6a232fecb2261035e0da1b1ae947922f4219a5830396a34ada",
    "ad_storage.py": "acd23fb796b030160302f3eb4ec8af35bcebae0dd26675509353340248331592",
    "storage_grouped.py": "fcad543b4b8f9b72883feac7b77f76059e3e00899d2c8090317c3d946b835c99",
    "storage_quarantine.py": "61aca8c7f03cf75e8b6f92b4ac72d530959aa70f86c7f66fc3d13a1b4662d454",
}
LIMITS = [
    "Completed grouped v2 units and single-file v1 items on one filesystem. First-stage controls and indexes remain the provenance route.",
    "A cooperating owner and quiescent selected routes are required. Publication requires filesystem hard-link and directory sync support.",
    "An interrupted placement is discoverable and recoverable with the exact original request.",
    "Stage 2 release needs separate selected-member permission. External custody requires a separate handoff.",
]


def absolute_group(value):
    if not isinstance(value, str) or not Path(value).is_absolute() or str(route(value)) != value:
        raise Refusal("Canonical absolute group required")
    if ".git" in Path(value).parts:
        raise Refusal("Git path excluded")
    return Path(value)


def group_load(group):
    controls, state = grouped.load(group, additional_source_pins=(FROZEN_022_PINS,))
    if state["input_sha256"] != controls["input_sha256"]:
        raise Refusal("First-stage state/input binding has changed")
    return controls, state


def overlaps(first, second):
    return below(first, second) or below(second, first)


def workspace_path(manifest, relative):
    path = grouped.path(manifest, relative)
    if ".git" in path.parts:
        raise Refusal("Git path excluded")
    return path


def preservation_path(manifest, relative):
    path = workspace_path(manifest, relative)
    workspace = Path(manifest["workspace"])
    blocked = [manifest["control_root"], manifest["archive_only_authority"]["path"]]
    blocked.extend(source_roots(manifest) + manifest["protected_paths"] + manifest["excluded_paths"])
    if any(overlaps(path, workspace / rel) for rel in blocked):
        raise Refusal("Preservation root overlaps an existing source, control or excluded scope")
    return path


def source_roots(manifest):
    return manifest.get("allowed_source_roots", manifest.get("source_roots", []))


def metadata_at(path):
    """Look at a single name with a no-follow parent route, including dangling links."""
    try:
        _, parent_fd = open_directory(path.parent)
        try:
            return quarantine.snapshot(os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False))
        finally:
            os.close(parent_fd)
    except FileNotFoundError:
        return None


def selected_unit(group, controls, state, unit_id):
    safe_name(unit_id)
    selected = next((entry for entry in controls["manifest"]["units"] if entry["id"] == unit_id), None)
    if selected is None:
        raise Refusal("Unknown Stage 2 unit")
    status = state["units"][unit_id]
    if (status["state"] != "ISOLATED" or status.get("retirement_started") is not True
            or status.get("new_original_paths_present") != []
            or {key for key, data in status.get("roots", {}).items() if data["phase"] == "RETIRED"}
            != set(selected["roots"])):
        raise Refusal("Stage 2 requires completed first-stage retirement of the selected unit")
    directory, unit = grouped.unit_record(group, controls, state, selected)
    if unit["plan"] != controls["plans"][unit_id]:
        raise Refusal("First-stage member plan binding has changed")
    return selected, directory, unit


def binding_for(group, controls, state, unit_id, root):
    selected, directory, unit = selected_unit(group, controls, state, unit_id)
    manifest = controls["manifest"]
    workspace = Path(manifest["workspace"])
    preservation = preservation_path(manifest, root)
    unit_pin = quarantine.directory_pin(directory, [], workspace, True)
    root_pin = quarantine.directory_pin(preservation, [], workspace, True)
    if unit_pin["dev"] != root_pin["dev"]:
        raise Refusal("Stage 2 source and destination must share one filesystem")
    token = digest(encoded([str(group.relative_to(workspace)), unit_id]))[:16]
    path = preservation / (unit_id + "--" + token + ".tar.xz")
    archive = unit["receipt"]
    return {
        "group": str(group.relative_to(workspace)), "group_id": manifest["group_id"], "unit_id": unit_id,
        "input_sha256": controls["input_sha256"], "unit_sha256": state["units"][unit_id]["unit_sha256"],
        "original_roots": selected["roots"], "first_stage_archive": str((directory / "payload.tar.xz").relative_to(workspace)),
        "stage2_archive": str(path.relative_to(workspace)), "archive_sha256": quarantine.full_hash(archive["archive_sha256"]),
        "archive_bytes": quarantine.uint(archive["archive_bytes"], "archive size"),
        "preservation_root": root, "preservation_root_pin": root_pin, "first_stage_directory_pin": unit_pin,
        "first_stage_reader_pins": controls["source_pins"],
    }


def receipt_for(group, unit_id):
    return group / ("stage2-" + safe_name(unit_id) + ".json")


def stored_receipt(group, controls, state, unit_id):
    path = receipt_for(group, unit_id)
    try:
        receipt = quarantine.read_json(path, private=True)
    except FileNotFoundError:
        return None
    binding = receipt["binding"]
    manifest = controls["manifest"]
    workspace = Path(manifest["workspace"])
    selected, directory, unit = selected_unit(group, controls, state, unit_id)
    preservation = preservation_path(manifest, binding["preservation_root"])
    token = digest(encoded([str(group.relative_to(workspace)), unit_id]))[:16]
    # Validate the locator without needing the preservation filesystem to be present.
    expected = {
        "group": str(group.relative_to(workspace)), "group_id": manifest["group_id"], "unit_id": unit_id,
        "input_sha256": controls["input_sha256"], "unit_sha256": state["units"][unit_id]["unit_sha256"],
        "original_roots": selected["roots"], "first_stage_archive": str((directory / "payload.tar.xz").relative_to(workspace)),
        "stage2_archive": str((preservation / (unit_id + "--" + token + ".tar.xz")).relative_to(workspace)),
        "archive_sha256": unit["receipt"]["archive_sha256"], "archive_bytes": unit["receipt"]["archive_bytes"],
        "first_stage_reader_pins": controls["source_pins"],
    }
    return validate_receipt(receipt, expected, RECEIPT)


def validate_receipt(receipt, expected, schema):
    binding = receipt["binding"]
    phase = receipt["phase"]
    if (receipt["schema"] != schema or phase not in PHASES or receipt["external_custody"] != EXTERNAL_PENDING
            or receipt["placement_id"] != digest(encoded(binding))
            or any(binding.get(key) != value for key, value in expected.items())
            or [event["phase"] for event in receipt["events"]] != list(PHASES[:PHASES.index(phase) + 1])):
        raise Refusal("Stage 2 receipt has changed or no longer matches first-stage controls")
    if phase == "COMMITTED" and not quarantine.same(receipt["receiving_identity"], receipt["archive_identity"], links=(1,)):
        raise Refusal("Committed Stage 2 receiving identity disagrees with its intent")
    return receipt


def approval_record(binding, schema=AUTHORITY):
    return {"schema": schema, "operations": ["relocate"], "binding": binding}


def authority_path(manifest, binding, reference):
    if not isinstance(reference, dict) or set(reference) != {"path", "sha256"}:
        raise Refusal("Exact pinned transition authority reference required")
    quarantine.full_hash(reference["sha256"])
    path = workspace_path(manifest, reference["path"])
    workspace = Path(manifest["workspace"])
    roots = [manifest["control_root"], binding["preservation_root"], *source_roots(manifest),
             *manifest["protected_paths"]]
    if any(below(path, workspace / root) for root in roots):
        raise Refusal("Transition authority cannot be stored in a source or storage control path")
    return path


def transition_approval(manifest, binding, reference, schema=AUTHORITY):
    path = authority_path(manifest, binding, reference)
    approval, proof = quarantine.read_json(path, limit=65536, with_proof=True)
    expected = approval_record(binding, schema)
    if (proof["sha256"] != reference["sha256"] or set(approval) != set(expected) | {"approval_source"}
            or any(approval.get(key) != value for key, value in expected.items())):
        raise Refusal("Transition approval scope or hash has changed")
    source = approval["approval_source"]
    origin = authority_path(manifest, binding, source)
    if origin == path or source == manifest["archive_only_authority"]:
        raise Refusal("Stage 2 requires original transition authority separate from the archive approval")
    original = quarantine.raw_hash(origin, limit=65536)
    if original["bytes"] == 0 or original["sha256"] != source["sha256"]:
        raise Refusal("Original transition instruction is missing or has changed")
    return {"record": reference, "approval_source": source}


def verify_coverage(group, controls, state, unit_id):
    """Reconcile the pinned original membership, hash shards and full first-stage proof."""
    selected, directory, unit = selected_unit(group, controls, state, unit_id)
    journal = grouped.Journal(group)
    events = [event for event in journal.entries if event.get("unit") == unit_id]
    if (not any(event["event"] == "unit-verified" and event.get("unit_sha256") == state["units"][unit_id]["unit_sha256"]
                for event in events)
            or not any(event["event"] == "unit-isolated" for event in events)
            or {event["root"] for event in events if event["event"] == "root-retired"} != set(selected["roots"])):
        raise Refusal("First-stage journal lacks exact verification and retirement evidence")
    manifest = controls["manifest"]
    for relative in selected["roots"]:
        if metadata_at(workspace_path(manifest, relative)) is not None:
            raise Refusal("An original route has been repopulated")
        slot = state["units"][unit_id]["roots"][relative]["slot"]
        if (not below(workspace_path(manifest, slot), directory / "private")
                or metadata_at(workspace_path(manifest, slot)) is not None):
            raise Refusal("An original detachment slot is unverified or still occupied")
    proof, plan, index = unit["proof"], unit["plan"], unit["index"]
    if (proof["access_classification"] != "internal-archive-maintenance"
            or proof["members"] != plan["members"] or index["records"] != plan["members"]
            or proof["full_decoded_bytes"] != plan["logical_bytes"]
            or proof["full_materialized_bytes"] != plan["logical_bytes"]):
        raise Refusal("Incomplete first-stage original verification")
    verification = grouped.lines(directory / "verification.jsonl", proof["verification_stream"], 128 * quarantine.MIB)
    chunks = {}
    total = 0
    for sequence, entry in enumerate(index["chunks"]):
        if entry["path"] != "members-%04d.jsonl" % sequence:
            raise Refusal("Changed first-stage member chunk route")
        for _ in range(entry["records"]):
            chunks[total] = entry["path"]
            total += 1
            if total > plan["members"]:
                raise Refusal("Changed first-stage chunk membership count")
    hash_members = {}
    member_hash = hashlib.sha256()
    metadata_hash = hashlib.sha256()
    files = directories = logical_bytes = 0
    member_roots = set()
    for sequence, (row, check) in enumerate(zip(grouped.records(directory, index), verification, strict=True)):
        source = row["source"]
        if (row["id"] != unit_id + ":" + source or row["unit_id"] != unit_id or row["member"] != source
                or not any(below(Path(source), Path(root)) for root in selected["roots"])):
            raise Refusal("Changed first-stage member identity or original route")
        attrs = grouped.tar_meta(row)
        expected = {"id": row["id"], "kind": row["kind"], "bytes": row["bytes"],
                    "sha256": row.get("sha256"), "metadata_sha256": digest(encoded(attrs))}
        if any(check.get(key) != value for key, value in expected.items()):
            raise Refusal("First-stage original differs from its full verification record")
        member_hash.update(encoded({"id": row["id"], "sha256": row.get("sha256"), "metadata": attrs}))
        metadata_hash.update(encoded(grouped.record_identity(row)))
        if row["kind"] == "file":
            files += 1
            logical_bytes += row["bytes"]
            sha256 = quarantine.full_hash(row["sha256"])
            hash_members[row["id"]] = {"sha256": sha256, "id": row["id"], "source": source,
                                       "unit_id": unit_id, "chunk": chunks[sequence]}
        elif row["kind"] == "directory":
            directories += 1
            if source in selected["roots"]:
                member_roots.add(source)
        else:
            raise Refusal("Unsupported first-stage original type")
    if (files != plan["files"] or directories != plan["directories"] or logical_bytes != plan["logical_bytes"]
            or member_roots != set(selected["roots"]) or total != files + directories
            or member_hash.hexdigest() != proof["member_set_sha256"]
            or metadata_hash.hexdigest() != plan["metadata_sha256"]):
        raise Refusal("First-stage verified member set has changed")
    for prefix, shard in index["hash_shards"].items():
        if prefix not in "0123456789abcdef" or len(prefix) != 1 or shard["path"] != "hash-" + prefix + ".jsonl":
            raise Refusal("Changed first-stage hash shard route")
        for row in grouped.lines(directory / shard["path"], shard, 128 * quarantine.MIB):
            if row["sha256"][0] != prefix or hash_members.pop(row["id"], None) != row:
                raise Refusal("First-stage original hash alias does not match its member")
    if hash_members:
        raise Refusal("First-stage hash index is missing original aliases")
    return {"members": files + directories, "files": files, "original_logical_bytes": logical_bytes,
            "member_set_sha256": proof["member_set_sha256"], "verification_sha256": proof["verification_stream"]["sha256"]}


def check_archive(path, binding, links):
    proof = quarantine.raw_hash(path, limit=binding["archive_bytes"], links=links)
    metadata = proof["metadata"]
    if (proof["sha256"] != binding["archive_sha256"] or proof["bytes"] != binding["archive_bytes"]
            or stat.S_IMODE(metadata["mode"]) != 0o600 or metadata["uid"] != os.geteuid()):
        raise Refusal("Archive bytes, permissions or owner differ from the selected Stage 2 identity")
    return metadata


def save_phase(path, receipt, phase, **fields):
    receipt = {**receipt, **fields, "phase": phase, "events": receipt["events"] + [{"phase": phase, "at_utc": now()}]}
    write(path, receipt)
    quarantine.sync_dir(path.parent)
    return receipt


def snapshot_at(fd, name):
    try:
        return quarantine.snapshot(os.stat(name, dir_fd=fd, follow_symlinks=False))
    except FileNotFoundError:
        return None


def check_directory(fd, expected):
    metadata = os.fstat(fd)
    if ({"dev": metadata.st_dev, "ino": metadata.st_ino} != expected
            or stat.S_IMODE(metadata.st_mode) != 0o700 or metadata.st_uid != os.geteuid()):
        raise Refusal("Stage 2 directory changed after planning")


def ensure_archive_identity(observed, expected, links):
    if observed is None or not quarantine.same(observed, expected, links=links):
        raise Refusal("Stage 2 archive identity or link count changed")


def publish(source_fd, source_name, destination_fd, destination_name):
    """Publish a second name atomically and refuse collisions without overwriting."""
    capacity = os.fstatvfs(destination_fd)
    if capacity.f_bavail <= 0 or (capacity.f_files > 0 and capacity.f_favail <= 0):
        raise Refusal("Preservation filesystem lacks directory allocation headroom")
    os.link(source_name, destination_name, src_dir_fd=source_fd,
            dst_dir_fd=destination_fd, follow_symlinks=False)
    os.fsync(destination_fd)


def relocate(group, controls, state, request):
    unit_id = request["unit_id"]
    manifest = controls["manifest"]
    binding = binding_for(group, controls, state, unit_id, request["preservation_root"])
    path = receipt_for(group, unit_id)
    receipt = stored_receipt(group, controls, state, unit_id)
    return relocate_bound(manifest, binding, request, path, receipt,
                          lambda: verify_coverage(group, controls, state, unit_id))


def relocate_bound(manifest, binding, request, path, receipt, coverage_for, *, authority_schema=AUTHORITY,
                   receipt_schema=RECEIPT):
    if binding != request.get("expected_binding"):
        raise Refusal("Stage 2 differs from the exact reviewed plan")
    authority = transition_approval(manifest, binding, request.get("transition_authority"), authority_schema)
    if receipt is not None and (receipt["binding"] != binding or receipt["authority"] != authority):
        raise Refusal("An existing Stage 2 intent has different scope or authority")
    source = workspace_path(manifest, binding["first_stage_archive"])
    destination = workspace_path(manifest, binding["stage2_archive"])
    with ExitStack() as stack:
        _, source_fd = open_directory(source.parent)
        stack.callback(os.close, source_fd)
        _, destination_fd = open_directory(destination.parent)
        stack.callback(os.close, destination_fd)
        check_directory(source_fd, binding["first_stage_directory_pin"])
        check_directory(destination_fd, binding["preservation_root_pin"])
        source_info = snapshot_at(source_fd, source.name)
        destination_info = snapshot_at(destination_fd, destination.name)
        if receipt is None:
            if destination_info is not None:
                raise Refusal("Stage 2 destination collision before source payload open")
            if source_info is None:
                raise Refusal("Original staged archive is unavailable")
            coverage = coverage_for()
            pinned = check_archive(source, binding, (1,))
            if pinned["dev"] != binding["first_stage_directory_pin"]["dev"]:
                raise Refusal("Archive path crosses a filesystem boundary")
            ensure_archive_identity(snapshot_at(source_fd, source.name), pinned, (1,))
            os.fsync(source_fd)
            os.fsync(destination_fd)
            receipt = save_phase(path, {
                "schema": receipt_schema, "placement_id": digest(encoded(binding)), "binding": binding,
                "authority": authority, "archive_identity": pinned, "coverage": coverage, "events": [],
                "external_custody": EXTERNAL_PENDING,
            }, "INTENT")
        elif receipt["phase"] != "COMMITTED" and receipt["coverage"] != coverage_for():
            raise Refusal("First-stage original recovery evidence changed during Stage 2 placement")
        pinned = receipt["archive_identity"]
        phase = receipt["phase"]
        if phase == "COMMITTED":
            if source_info is not None:
                raise Refusal("Original staged archive name unexpectedly reappeared")
            current = check_archive(destination, binding, (1,))
            ensure_archive_identity(current, receipt["receiving_identity"], (1,))
            if current["ctime_ns"] != receipt["receiving_identity"]["ctime_ns"]:
                raise Refusal("Committed Stage 2 archive identity changed")
            return receipt
        if phase == "INTENT":
            if source_info is None:
                raise Refusal("Stage 2 source absent before the durable publication receipt")
            if destination_info is None:
                ensure_archive_identity(source_info, pinned, (1,))
                if source_info["ctime_ns"] != pinned["ctime_ns"]:
                    check_archive(source, binding, (1,))
                ensure_archive_identity(snapshot_at(source_fd, source.name), pinned, (1,))
                publish(source_fd, source.name, destination_fd, destination.name)
            ensure_archive_identity(snapshot_at(source_fd, source.name), pinned, (2,))
            ensure_archive_identity(snapshot_at(destination_fd, destination.name), pinned, (2,))
            check_archive(destination, binding, (2,))
            os.fsync(destination_fd)
            receipt = save_phase(path, receipt, "PUBLISHED")
        source_info = snapshot_at(source_fd, source.name)
        links = (2,) if source_info is not None else (1,)
        ensure_archive_identity(snapshot_at(destination_fd, destination.name), pinned, links)
        if phase == "PUBLISHED":
            check_archive(destination, binding, links)
        # Only the original name of the exact, durably published archive is retired.
        if source_info is not None:
            transition_approval(manifest, binding, request["transition_authority"], authority_schema)
            ensure_archive_identity(snapshot_at(source_fd, source.name), pinned, (2,))
            ensure_archive_identity(snapshot_at(destination_fd, destination.name), pinned, (2,))
            os.unlink(source.name, dir_fd=source_fd)
        os.fsync(source_fd)
        receiving = check_archive(destination, binding, (1,))
        ensure_archive_identity(receiving, pinned, (1,))
        return save_phase(path, receipt, "COMMITTED", receiving_identity=receiving)


def locator_status(manifest, receipt):
    binding = receipt["binding"]
    stage2_path = workspace_path(manifest, binding["stage2_archive"])
    source_path = workspace_path(manifest, binding["first_stage_archive"])
    source_info = metadata_at(source_path)
    try:
        pin = quarantine.directory_pin(stage2_path.parent, [], manifest["workspace"], True)
        if pin != binding["preservation_root_pin"]:
            return "preservation-root-changed", False
        metadata = metadata_at(stage2_path)
    except FileNotFoundError:
        return "missing", False
    except (OSError, Refusal):
        return "preservation-root-unavailable", False
    if metadata is None:
        return "missing", False
    if receipt["phase"] != "COMMITTED":
        return "placement-in-progress", False
    expected = receipt["receiving_identity"]
    if (source_info is not None or not quarantine.same(metadata, expected, links=(1,))
            or metadata["ctime_ns"] != expected["ctime_ns"]):
        return "recorded-identity-changed", False
    return "recorded-path-present", True


def lookup(group, controls, state, request):
    result = grouped.lookup(group, controls, state, request)
    manifest = controls["manifest"]
    by_unit = {}
    for match in result["matches"]:
        unit_id = match["unit_id"]
        if unit_id not in by_unit:
            receipt = stored_receipt(group, controls, state, unit_id)
            by_unit[unit_id] = (receipt, locator_status(manifest, receipt)) if receipt else (None, None)
        receipt, local = by_unit[unit_id]
        if receipt is None:
            continue
        committed = receipt["phase"] == "COMMITTED"
        recovery_route = "storage_stage2.py restore with separate exact member permission"
        match.update(
            archive=receipt["binding"]["stage2_archive"], archive_availability=local[0],
            first_stage_archive=receipt["binding"]["first_stage_archive"], recorded_state=receipt["phase"],
            quarantine_stage=STAGE if committed else "STAGE2_PLACEMENT_PENDING",
            stage2_placement_id=receipt["placement_id"],
            archive_hash_status="Receiving SHA-256 verified at placement" if committed else "First-stage recorded SHA-256",
            first_stage_recovery_route=match["recovery_route"], recovery_route=recovery_route,
            local_recovery_route=recovery_route,
            local_recovery_available=local[1], external_custody=receipt["external_custody"],
        )
    result["allowed"] = all(match["archive_availability"] == "recorded-path-present" for match in result["matches"])
    return result


def restore(group, controls, state, request):
    manifest = controls["manifest"]
    selection = request.get("destinations")
    if not isinstance(selection, dict) or not selection or len(selection) > 256:
        raise Refusal("Exact second-stage member and destination selection required")
    unit_ids = {ident.split(":", 1)[0] for ident in selection}
    receipts = {unit_id: stored_receipt(group, controls, state, unit_id) for unit_id in unit_ids}
    if any(receipt is None or receipt["phase"] != "COMMITTED" for receipt in receipts.values()):
        raise Refusal("Stage 2 restore requires committed placements for all selected members")
    locations = {}
    group_receipts = [receipts.get(unit["id"]) or stored_receipt(group, controls, state, unit["id"])
                      for unit in manifest["units"]]
    protected_roots = [workspace_path(manifest, item["binding"]["preservation_root"])
                       for item in group_receipts if item is not None]
    protected_roots.append(workspace_path(manifest, manifest["control_root"]))
    for relative in selection.values():
        target = workspace_path(manifest, relative)
        if any(overlaps(target, root) for root in protected_roots):
            raise Refusal("Restore destination overlaps preservation or storage controls")
    permission = request.get("access_authority")
    if not isinstance(permission, dict):
        raise Refusal("Separate second-stage member permission required")
    for receipt in receipts.values():
        if not locator_status(manifest, receipt)[1]:
            raise Refusal("Recorded local Stage 2 recovery copy unavailable")
        locations[receipt["binding"]["unit_id"]] = workspace_path(manifest, receipt["binding"]["stage2_archive"])
    authority_roots = protected_roots + [workspace_path(manifest, root) for root in
                                        manifest["protected_paths"] + manifest["allowed_source_roots"]]
    transition_evidence = {workspace_path(manifest, reference["path"])
                           for receipt in group_receipts if receipt is not None
                           for reference in receipt["authority"].values()}

    def approval_path_check(path):
        if ".git" in path.parts or any(below(path, root) for root in authority_roots):
            raise Refusal("Stage 2 approval cannot use protected, preservation or storage control paths")
        if path in transition_evidence:
            raise Refusal("Stage 2 transition permission is separate from release permission")

    scope = {"quarantine_stage": STAGE, "stage2_placement_ids": {uid: r["placement_id"] for uid, r in receipts.items()}}
    return grouped.restore(group, controls, state, request, archive_locations=locations, approval_scope=scope,
                           approval_path_check=approval_path_check)


def run(command, request, execute=False):
    if not isinstance(request, dict) or request.get("schema") not in (REQUEST, SINGLE_REQUEST) or len(encoded(request)) > quarantine.MAX_JSON:
        raise Refusal("Bounded Stage 2 request required")
    if request["schema"] == SINGLE_REQUEST:
        import storage_stage2_single
        return storage_stage2_single.run(sys.modules[__name__], command, request, execute)
    group = absolute_group(request["group"])
    controls, state = group_load(group)
    if command == "lookup":
        return lookup(group, controls, state, request)
    if command == "plan":
        binding = binding_for(group, controls, state, request["unit_id"], request["preservation_root"])
        receipt = stored_receipt(group, controls, state, request["unit_id"])
        if receipt is not None and receipt["binding"] != binding:
            raise Refusal("Selected plan conflicts with the existing Stage 2 placement")
        return {"allowed": True, "state": "PLANNED" if receipt is None else receipt["phase"],
                "metadata_only": True, "binding": binding, "approval": approval_record(binding)}
    if not execute:
        raise Refusal("Explicit --execute required")
    control = workspace_path(controls["manifest"], controls["manifest"]["control_root"])
    with locked(control, "group-manager.lock"):
        controls, state = group_load(group)
        if command == "relocate":
            receipt = relocate(group, controls, state, request)
            return {"allowed": True, "state": receipt["phase"], "receipt": receipt}
        if command == "restore":
            return restore(group, controls, state, request)
    raise Refusal("Unsupported Stage 2 operation")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["plan", "relocate", "lookup", "restore", "evaluate"])
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    try:
        request = quarantine.read_json(route(args.request))
        result = run(args.command, request, args.execute)
    except (OSError, ValueError, KeyError, TypeError, lzma.LZMAError, tarfile.TarError) as exc:
        result = {"allowed": False, "state": "HOLD", "reason": str(exc)}
    result.update(command=args.command, limitations=LIMITS, permanent_disposal_authorized=False)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0 if result["allowed"] else 2


if __name__ == "__main__":
    sys.exit(main())
