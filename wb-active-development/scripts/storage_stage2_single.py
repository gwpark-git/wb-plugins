"""Single-file v1 catalogue and recovery adapter for the Stage 2 CLI."""
from __future__ import annotations

import os
from pathlib import Path
import stat
from typing import NamedTuple

from ad_common import Refusal, below, digest, encoded, safe_name
import storage_grouped as grouped
import storage_quarantine as quarantine
from storage_stage1_access import publish as publish_member


AUTHORITY = "wb.storage-quarantine.stage2.authority.v1"
RECEIPT = "wb.storage-quarantine.stage2.receipt.v1"
RELEASE = "wb.storage-quarantine.stage2.access-authority.v1"
RELEASE_JOURNAL = "stage2-restore.jsonl"


class Batch(NamedTuple):
    path: Path
    core: dict
    state: dict
    verification: dict
    index: dict

    @property
    def manifest(self):
        return self.core["manifest"]

    @property
    def workspace(self):
        return Path(self.manifest["workspace"])


def load(stage2, path):
    compatible = tuple({name: pin for name, pin in pins.items() if name != "storage_grouped.py"}
                       for pins in (stage2.FROZEN_022_PINS, grouped.PREVIOUS_SOURCE_PINS))
    path, core, state = quarantine.load_batch(path, additional_source_pins=compatible)
    verification, index = quarantine.index_records(path, core, state)
    return Batch(path, core, state, verification, index)


def item_for(batch, item_id):
    safe_name(item_id)
    item = next((item for item in batch.index["items"] if item["id"] == item_id), None)
    if item is None:
        raise Refusal("Unknown single-file Stage 2 item")
    return item, batch.verification["units"][item_id]


def expected_binding(stage2, batch, item_id, root):
    item, unit = item_for(batch, item_id)
    preservation = stage2.preservation_path(batch.manifest, root)
    relative_batch = str(batch.path.relative_to(batch.workspace))
    token = digest(encoded([relative_batch, item_id]))[:16]
    source = batch.path / item["archive"]
    destination = preservation / (item_id + "--" + token + ".tar.xz")
    return {
        "batch": relative_batch, "batch_id": batch.manifest["batch_id"], "item_id": item_id,
        "input_sha256": batch.core["input_sha256"], "unit_sha256": digest(encoded(unit)),
        "source": item["source"], "member": item["member"],
        "original_sha256": quarantine.full_hash(item["original_sha256"]),
        "original_bytes": quarantine.uint(item["bytes"], "original size"),
        "first_stage_archive": str(source.relative_to(batch.workspace)),
        "stage2_archive": str(destination.relative_to(batch.workspace)),
        "archive_sha256": quarantine.full_hash(item["archive_sha256"]),
        "archive_bytes": quarantine.uint(item["archive_bytes"], "archive size"),
        "preservation_root": root, "first_stage_reader_pins": batch.core["helper_source_pins"],
    }


def binding_for(stage2, batch, item_id, root):
    binding = expected_binding(stage2, batch, item_id, root)
    source_parent = batch.workspace / Path(binding["first_stage_archive"]).parent
    destination_parent = batch.workspace / binding["preservation_root"]
    old_pin = quarantine.directory_pin(source_parent, [], batch.workspace, True)
    new_pin = quarantine.directory_pin(destination_parent, [], batch.workspace, True)
    if old_pin["dev"] != new_pin["dev"]:
        raise Refusal("Stage 2 source and destination must share one filesystem")
    return {**binding, "first_stage_directory_pin": old_pin, "preservation_root_pin": new_pin}


def stored_receipt(stage2, batch, item_id):
    try:
        receipt = quarantine.read_json(stage2.receipt_for(batch.path, item_id), private=True)
    except FileNotFoundError:
        return None
    binding = expected_binding(stage2, batch, item_id, receipt["binding"]["preservation_root"])
    return stage2.validate_receipt(receipt, binding, RECEIPT)


def verify_coverage(stage2, batch, item_id):
    item, unit = item_for(batch, item_id)
    if batch.state["state"] not in ("ISOLATED", "HOLD"):
        raise Refusal("A completed isolated first-stage item is required")
    history = [row for row in quarantine.logs(batch.path, "journal.jsonl")
               if row.get("id") == item_id and row.get("operation") in ("isolate", "rollback")]
    if (not history or history[-1]["operation"] != "isolate" or history[-1]["event"] != "complete"
            or history[-1].get("archive_sha256") != item["archive_sha256"]):
        raise Refusal("First-stage journal lacks a completed retirement for this archive")
    intents = [row for row in history if row["operation"] == "isolate" and row["event"] == "intent"]
    if not intents:
        raise Refusal("First-stage journal lacks the exact retirement intent")
    intent = intents[-1]
    slot = stage2.workspace_path(batch.manifest, intent["slot"])
    if (slot.parent.parent != batch.path / "detached" or slot.name != "raw"
            or intent["source"] != item["source"] or intent["input_sha256"] != batch.core["input_sha256"]
            or intent["archive_sha256"] != item["archive_sha256"]
            or intent["expected"]["sha256"] != item["original_sha256"] or intent["expected"]["bytes"] != item["bytes"]):
        raise Refusal("First-stage retirement proof changed")
    if stage2.metadata_at(slot) is not None or stage2.metadata_at(stage2.workspace_path(batch.manifest, item["source"])) is not None:
        raise Refusal("Original path or detachment slot is occupied")
    proof = unit["proof"]
    original = {key: item[key] for key in ("id", "member", "bytes", "metadata")}
    original["sha256"] = item["original_sha256"]
    restored = proof["restored"]
    if (len(restored) != 1 or any(restored[0].get(key) != value for key, value in original.items())
            or any(proof["archive"].get(key) != item["archive_" + key] for key in ("bytes", "sha256"))):
        raise Refusal("First-stage restore and original-member evidence disagree")
    return {"members": 1, "files": 1, "original_logical_bytes": item["bytes"],
            "original_sha256": item["original_sha256"], "verification_sha256": batch.state["verification_sha256"],
            "unit_sha256": digest(encoded(unit)), "retirement_receipt_sha256": digest(encoded(history[-1]))}


def available_first(stage2, batch, item):
    metadata = stage2.metadata_at(stage2.workspace_path(batch.manifest, str(
        (batch.path / item["archive"]).relative_to(batch.workspace))))
    if metadata is None:
        return "missing"
    if (not stat.S_ISREG(metadata["mode"]) or stat.S_IMODE(metadata["mode"]) != 0o600
            or metadata["uid"] != os.geteuid() or metadata["nlink"] != 1 or metadata["size"] != item["archive_bytes"]):
        return "recorded-identity-changed"
    return "recorded-path-present"


def lookup(stage2, batch, request):
    if "original_sha256" in request:
        query = {"original_sha256": quarantine.full_hash(request["original_sha256"])}
    elif "source" in request:
        query = {"item": quarantine.rel(request["source"], "lookup source")}
    else:
        query = {"item": safe_name(request.get("item_id"))}
    result = quarantine.mapping(batch.core, batch.index, query, batch.path)
    for match in result["matches"]:
        receipt = stored_receipt(stage2, batch, match["id"])
        prior_archive = str((batch.path / match["archive"]).relative_to(batch.workspace))
        match["quarantine_stage"] = match["recorded_quarantine_stage"]
        if receipt is None:
            match.update(archive_availability=available_first(stage2, batch, match), archive=prior_archive)
            continue
        availability, recoverable = stage2.locator_status(batch.manifest, receipt)
        committed = receipt["phase"] == "COMMITTED"
        stage = stage2.STAGE if committed else "STAGE2_PLACEMENT_PENDING"
        route = "storage_stage2.py restore with separate exact item-and-destination permission"
        match.update(
            archive=receipt["binding"]["stage2_archive"], archive_availability=availability,
            first_stage_archive=prior_archive, first_stage_recovery_route=match["recovery_route"],
            recorded_state=receipt["phase"], quarantine_stage=stage, recorded_quarantine_stage=stage,
            recovery_route=route, stage2_placement_id=receipt["placement_id"],
            archive_hash_status="Receiving SHA-256 verified at placement" if committed else "First-stage recorded SHA-256",
            local_recovery_available=recoverable, local_recovery_route=route, external_custody=receipt["external_custody"],
        )
    result.update(state=batch.state["state"], complete=True,
                  allowed=all(match["archive_availability"] == "recorded-path-present" for match in result["matches"]))
    return result


def resource_gate(batch, ids, size, operation):
    quarantine.resource_gate(quarantine.phase_manifest(batch.core, ids), batch.workspace,
                             batch.workspace / batch.manifest["control_root"],
                             [str(batch.workspace / path) for path in batch.manifest["excluded_paths"]], size, operation)


def evaluate(stage2, batch, request):
    ids = quarantine.selected_ids(batch.core, request)
    items = {item_id: item_for(batch, item_id)[0] for item_id in sorted(ids)}
    archives = {item_id: item["archive_sha256"] for item_id, item in items.items()}
    if request.get("expected_archive_sha256_by_id") != archives:
        raise Refusal("Exact selected archive SHA-256 mapping is required for integrity maintenance")
    checks = []
    for item_id, item in items.items():
        receipt = stored_receipt(stage2, batch, item_id)
        if receipt is None:
            verify_coverage(stage2, batch, item_id)
            if available_first(stage2, batch, item) != "recorded-path-present":
                raise Refusal("First-stage archive unavailable: " + item_id)
            checks.append((item_id, batch.path / item["archive"], item, "FIRST_STAGE_QUARANTINE"))
        else:
            if not stage2.locator_status(batch.manifest, receipt)[1]:
                raise Refusal("Committed local Stage 2 archive unavailable: " + item_id)
            checks.append((item_id, batch.workspace / receipt["binding"]["stage2_archive"],
                           receipt["binding"], stage2.STAGE))
    resource_gate(batch, ids, 0, "evaluate")
    verified = []
    for item_id, path, pin, state in checks:
        stage2.check_archive(path, pin, (1,))
        verified.append({"item_id": item_id, "archive": str(path.relative_to(batch.workspace)),
                         "archive_sha256": pin["archive_sha256"], "archive_bytes": pin["archive_bytes"],
                         "quarantine_stage": state})
    return {"allowed": True, "state": "LOCAL_ARCHIVE_INTEGRITY_VERIFIED", "verified": verified,
            "scope": "Selected compressed archive integrity only", "decoded_payload_bytes": 0}


def release_approval(stage2, batch, selection, receipts, reference, authority_path):
    path = authority_path(reference)
    approved, proof = quarantine.read_json(path, limit=65536, with_proof=True)
    binding = {item_id: receipt["binding"] for item_id, receipt in receipts.items()}
    expected = {
        "schema": RELEASE, "purpose": "explicit-item-release", "operations": ["restore"],
        "quarantine_stage": stage2.STAGE, "batch_id": batch.manifest["batch_id"],
        "input_sha256": batch.core["input_sha256"], "manifest_sha256": digest(encoded(batch.manifest)),
        "destinations": selection, "stage2_placement_ids": {item_id: r["placement_id"] for item_id, r in receipts.items()},
        "archive_sha256_by_id": {item_id: record["archive_sha256"] for item_id, record in binding.items()},
        "original_sha256_by_id": {item_id: record["original_sha256"] for item_id, record in binding.items()},
    }
    if (proof["sha256"] != reference["sha256"] or set(approved) != set(expected) | {"approval_source"}
            or any(approved.get(key) != value for key, value in expected.items())):
        raise Refusal("Separate Stage 2 release approval scope or hash changed")
    source = approved["approval_source"]
    approval_source = authority_path(source)
    if approval_source == path or source == batch.manifest["archive_only_authority"]:
        raise Refusal("The release needs separate original permission")
    evidence = quarantine.raw_hash(approval_source, limit=65536)
    if evidence["bytes"] == 0 or evidence["sha256"] != source["sha256"]:
        raise Refusal("Original Stage 2 release instruction is missing or changed")
    return {"record": reference, "approval_source": source}


def restore(stage2, batch, request):
    selection = request.get("destinations")
    if not isinstance(selection, dict) or not selection or len(selection) > quarantine.MAX_ENTRIES:
        raise Refusal("Exact Stage 2 item and dedicated destination selection required")
    receipts = {item_id: stored_receipt(stage2, batch, item_id) for item_id in selection}
    if any(receipt is None or receipt["phase"] != "COMMITTED" for receipt in receipts.values()):
        raise Refusal("Stage 2 restore requires committed placements for all selected items")
    all_receipts = [receipts.get(item["id"]) or stored_receipt(stage2, batch, item["id"]) for item in batch.index["items"]]
    all_receipts = [receipt for receipt in all_receipts if receipt is not None]
    locations = [batch.manifest["control_root"], *batch.manifest["source_roots"], *batch.manifest["protected_paths"],
                 *(receipt["binding"]["preservation_root"] for receipt in all_receipts)]
    forbidden = [batch.workspace / path for path in locations]
    permission = request.get("access_authority")
    if not isinstance(permission, dict):
        raise Refusal("Separate Stage 2 item release authority required")
    transition_evidence = [reference for receipt in all_receipts for reference in receipt["authority"].values()]
    transition_evidence.append(batch.manifest["archive_only_authority"])
    first_binding = next(iter(receipts.values()))["binding"]

    def authority_path(reference):
        path = stage2.authority_path(batch.manifest, first_binding, reference)
        if (any(below(path, root) for root in forbidden)
                or any(reference["path"] == evidence["path"] or reference["sha256"] == evidence["sha256"]
                       for evidence in transition_evidence)):
            raise Refusal("Stage 2 release authority cannot reuse protected storage or transition evidence")
        return path

    authority = release_approval(stage2, batch, selection, receipts, permission, authority_path)
    exclusions = [str(batch.workspace / path) for path in batch.manifest["excluded_paths"]]
    existing = quarantine.logs(batch.path, RELEASE_JOURNAL)
    ready = []
    destinations = set()
    for item_id, relative in selection.items():
        receipt = receipts[item_id]
        if not stage2.locator_status(batch.manifest, receipt)[1]:
            raise Refusal("Recorded local Stage 2 recovery copy unavailable")
        target = stage2.workspace_path(batch.manifest, relative)
        if target in destinations or any(stage2.overlaps(target.parent, path) for path in forbidden):
            raise Refusal("Restore requires a separate dedicated destination outside preservation and source/control paths")
        destinations.add(target)
        target_parent = quarantine.directory_pin(target.parent, exclusions, batch.workspace, True)
        if target_parent["dev"] != receipt["binding"]["first_stage_directory_pin"]["dev"]:
            raise Refusal("Restore destination is on a different filesystem")
        scope = {"item_id": item_id, "placement_id": receipt["placement_id"], "destination": relative,
                 "destination_parent": target_parent, "authority": authority}
        audit = [row for row in existing if row.get("scope") == scope]
        verified = next((row for row in reversed(audit) if row["event"] == "verified"), None)
        present = stage2.metadata_at(target)
        if present is not None and (verified is None or not quarantine.same(present, verified["proof"]["metadata"], links=(1, 2))):
            raise Refusal("No-overwrite destination collision before archive access")
        ready.append((item_id, target, scope, audit, verified, present is not None))
    for item_id, target, scope, audit, verified, present in ready:
        item, unit = item_for(batch, item_id)
        receipt = receipts[item_id]
        if not audit:
            quarantine.append(batch.path, RELEASE_JOURNAL, {"event": "authorized", "scope": scope})
        staging = batch.path / (".stage2-restore-" + digest(encoded(scope)))
        staged = staging / item_id
        if verified is None:
            resource_gate(batch, {item_id}, item["bytes"], "rollback")
            try:
                quarantine.private_dir(staging)
            except FileExistsError as exc:
                raise Refusal("Unverified private Stage 2 staging requires reconciliation: " + str(staging)) from exc
            located_archive = stage2.workspace_path(batch.manifest, receipt["binding"]["stage2_archive"])
            located_receipt = {**unit["receipt"], "archive_path": str(located_archive)}
            quarantine.verify_archive(batch.path, batch.core, located_receipt, staging)
            proof = quarantine.raw_hash(staged, exclusions, batch.workspace, item["bytes"])
            if proof["sha256"] != item["original_sha256"] or proof["bytes"] != item["bytes"]:
                raise Refusal("Restored content differs from the pinned original")
            quarantine.sync_dir(staging)
            verified = quarantine.append(batch.path, RELEASE_JOURNAL, {"event": "verified", "scope": scope, "proof": proof})
        final = publish_member(quarantine, None, item, batch.manifest, staged, target, verified["proof"],
                               batch.workspace, exclusions, scope["destination_parent"], present)
        if not any(row["event"] == "complete" for row in audit):
            quarantine.append(batch.path, RELEASE_JOURNAL, {"event": "complete", "scope": scope, "proof": final})
    return {"allowed": True, "state": stage2.STAGE, "published_items": sorted(selection),
            "access_classification": "separately-authorized-item/destination-use"}


def run(stage2, command, request, execute):
    path = stage2.absolute_group(request["batch"])
    if command not in ("plan", "lookup") and not execute:
        raise Refusal("Explicit --execute required")
    with quarantine.batch_lock(path, readonly=command in ("plan", "lookup", "evaluate")):
        batch = load(stage2, path)
        if command == "lookup":
            return lookup(stage2, batch, request)
        if command == "restore":
            return restore(stage2, batch, request)
        if command == "evaluate":
            return evaluate(stage2, batch, request)
        item_id = request["item_id"]
        binding = binding_for(stage2, batch, item_id, request["preservation_root"])
        receipt = stored_receipt(stage2, batch, item_id)
        if command == "plan":
            if receipt is not None and receipt["binding"] != binding:
                raise Refusal("Selected plan conflicts with the existing Stage 2 placement")
            if receipt is None:
                verify_coverage(stage2, batch, item_id)
                if available_first(stage2, batch, item_for(batch, item_id)[0]) != "recorded-path-present":
                    raise Refusal("First-stage archive is absent or its recorded identity has changed")
            return {"allowed": True, "state": "PLANNED" if receipt is None else receipt["phase"],
                    "metadata_only": True, "binding": binding, "approval": stage2.approval_record(binding, AUTHORITY)}
        if command == "relocate":
            receipt = stage2.relocate_bound(batch.manifest, binding, request, stage2.receipt_for(path, item_id),
                                            receipt, lambda: verify_coverage(stage2, batch, item_id),
                                            authority_schema=AUTHORITY, receipt_schema=RECEIPT)
            return {"allowed": True, "state": receipt["phase"], "receipt": receipt}
    raise Refusal("Unsupported Stage 2 operation")
