import copy
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


PACKAGE = Path(__file__).resolve().parents[1]
GATE = PACKAGE / "scripts/stage_gate.py"
DEFAULT_HELPER = PACKAGE.parent / "wb-multiagent-system/scripts/coordinate.py"
CASE_HELPER = Path(os.environ.get("WB_CASE_HELPER", DEFAULT_HELPER)).resolve()
STAGES = (
    "II.1", "II.2", "II.3", "III.1", "III.2", "III.3", "IV.1", "IV.2", "IV.3",
    "V.1", "V.2", "V.3", "VI.1", "VI.2", "VI.3",
)
LENSES = ("incremental", "reconciliation", "retrospective")
ROLES = ("monitor", "historian")


class StageGateTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / "local-case").mkdir(mode=0o700)
        (self.root / "admitted").mkdir()
        self.helper = self.root / "coordinate.py"
        shutil.copyfile(CASE_HELPER, self.helper)
        self.ledger = self.root / "local-case/periodic-audit.json"
        self.coordination = self.root / "local-case/coordination.json"
        self.scope = self.write("admitted/scope.json", {"cycle": "cycle-a", "entry": "II.1", "read_roots": ["admitted"]})
        self.first_authority = self.write("admitted/first-authority.txt", "Current decision for the first bounded sample")
        self.layers = {
            "generic": self.write("admitted/generic.org", "Generic reviewed procedure edition"),
            "local": self.write("admitted/local.org", "Local reviewed procedure and additional requirements"),
        }
        self.assignments = {
            role: {"profile": f"P-{role.capitalize()}", "instance": index + 1, "caller": "fixture-thread",
                   "runtime": f"fixture-role-{role}"}
            for index, role in enumerate(ROLES)
        }
        self.authorize("first-audit", self.first_authority)

    def write(self, ref, value):
        contents = json.dumps(value, sort_keys=True) if isinstance(value, dict) else value
        target = self.root / ref
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(contents, encoding="utf-8")
        return {"ref": ref, "sha256": sha256(contents.encode()).hexdigest()}

    def command(self, script, command, request=None):
        args = [sys.executable, "-B", str(script), "--workspace", str(self.root), "--case", "local-case",
                "--exclude", "admitted/excluded"]
        if script == GATE:
            args.extend(("--case-helper", str(self.helper)))
        return subprocess.run([*args, command], input=None if request is None else json.dumps(request),
                              capture_output=True, text=True, check=False, timeout=20)

    def run_gate(self, command, request=None):
        result = self.command(GATE, command, request)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def refuse(self, command, request, reason):
        before = self.ledger.read_bytes() if self.ledger.exists() else None
        coordination = self.coordination.read_bytes()
        result = self.command(GATE, command, request)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(reason, json.loads(result.stderr)["reason"])
        if before is None:
            self.assertFalse(self.ledger.exists())
        else:
            self.assertEqual(self.ledger.read_bytes(), before)
        self.assertEqual(self.coordination.read_bytes(), coordination)

    def case_event(self, event):
        snapshot = self.command(self.helper, "snapshot")
        self.assertEqual(snapshot.returncode, 0, snapshot.stderr)
        result = self.command(self.helper, "record", {"expected": json.loads(snapshot.stdout)["revision"], "event": event})
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def authorize(self, task, authority, *, scope=None):
        handoff = self.write(f"admitted/{task}-delegation.txt", f"Delegation evidence for {task}")
        self.case_event({"kind": "offer", "actor": "director", "task": task, "recipient": "integrator",
                         "environment": "fixture", "mode": "native", "handoff": handoff,
                         "scope_ref": (scope or self.scope)["ref"], "write_paths": []})
        self.case_event({"kind": "respond", "actor": "integrator", "task": task, "decision": "accepted",
                         "note": "Receiver checked the disposable case", "permission": {
                             "environment": "fixture", "mode": "native", "technical": "supported",
                             "policy": "permitted", "policy_ref": "fixture-policy", "authority_ref": authority["ref"],
                             "approval_ref": None, "checked_at": "2000-01-01T00:00:00Z",
                             "valid_until": "2099-01-01T00:00:00Z",
                         }})

    def role(self, cycle, stage, role, *, variant="", assignment=None, material=None):
        stem = f"admitted/{cycle}-{stage}-{role}{variant}"
        artifact = material or self.write(stem + "-observed.txt", f"Concrete {role} observation {stem}")
        return self.write(stem + ".json", {
            "cycle": cycle, "stage": stage, "role": role, "assignment": assignment or self.assignments[role],
            "observed": f"Observed receiving result for {role} at {cycle} {stage}{variant}", "evidence": [artifact],
        })

    def revision(self, current):
        return {"expected": current["revision"], "case_revision": current["case_revision"]}

    def start(self, *, cycle="cycle-a", task="first-audit", authority=None, bootstrap=None, scope=None):
        state = self.run_gate("snapshot")
        return {**self.revision(state), "cycle": cycle, "task": task, "actor": "integrator",
                "authority": authority or self.first_authority, "scope": scope or self.scope,
                "mode": "establishment" if bootstrap else "recurring", "bootstrap": bootstrap,
                "roles": {role: self.role(cycle, "activation", role) for role in ROLES}}

    def advance(self, state, stage=None, *, variant="", previous=None):
        cycle = state["cycle"]
        stage = stage or state["next_stage"]
        stem = f"admitted/{cycle}-{stage}{variant}"
        previous = state["receipts"][-1] if previous is None and state["receipts"] else previous
        first = self.write(f"admitted/{cycle}-baseline.txt", f"Baseline for {cycle}")
        inputs = [previous["output"] if previous else (state["bootstrap"]["predecessor"] if state["bootstrap"] else first)]
        final = None
        performed = None
        if stage.endswith(".2"):
            final = self.write(stem + "-final.md", f"Reviewed accepted final prompt {stem}")
        if stage.endswith(".3"):
            final = previous["final_prompt"] if previous else state["bootstrap"]["final_prompt"]
            artifact = self.write(stem + "-work.txt", f"Actual fixture result {stem}")
            performed = self.write(stem + "-performed.json", {
                "cycle": cycle, "stage": stage, "operation": f"Created an observed fixture work result at {stem}",
                "evidence": [artifact],
            })
        lenses = None
        if stage in STAGES[:3]:
            basis = {"II.1": "planned", "II.2": "compared", "II.3": "investigated"}[stage]
            lenses = {
                lens: {"basis": basis, "coverage": f"{lens} gives explicit admitted scope and coverage",
                       "disposition": f"{lens} records a separate observed disposition",
                       "evidence": [self.write(stem + "-" + lens + ".txt", f"Distinct {lens} work detail {stem}")],
                       "reuse": None}
                for lens in LENSES
            }
        return {**self.revision(state), "cycle": cycle, "stage": stage, "layers": self.layers, "inputs": inputs,
                "output": self.write(stem + "-output.txt", f"Verified stage output {stem}"),
                "acceptance": self.write(stem + "-acceptance.txt", f"Independent acceptance evidence {stem}"),
                "negative": [self.write(stem + "-negative.txt", f"Observed relevant negative checks {stem}")],
                "roles": {role: self.role(cycle, stage, role, variant=variant,
                                          assignment=state["roles"][role]["assignment"]) for role in ROLES},
                "lenses": lenses, "final_prompt": final, "performed": performed}

    def test_recurring_pipeline_requires_all_stages_and_distinct_new_authority(self):
        coordination = self.coordination.read_bytes()
        state = self.run_gate("start", self.start())
        for index, stage in enumerate(STAGES):
            with self.subTest(stage=stage):
                self.assertEqual(state["next_stage"], stage)
                state = self.run_gate("advance", self.advance(state))
                self.assertEqual([r["stage"] for r in state["receipts"]], list(STAGES[:index + 1]))
        self.assertEqual(state["status"], "done")
        self.assertIsNone(state["next_stage"])
        self.assertEqual(self.coordination.read_bytes(), coordination)
        self.refuse("start", self.start(cycle="cycle-b"), "new Case task and distinct current authority")
        next_authority = self.write("admitted/next-authority.txt", "New current decision explicitly authorizes cycle B")
        next_scope = self.write("admitted/next-scope.json", {"cycle": "cycle-b", "entry": "II.1", "read_roots": ["admitted"]})
        self.authorize("next-audit", next_authority, scope=next_scope)
        request = self.start(cycle="cycle-b", task="next-audit", authority=next_authority, scope=next_scope)
        following = self.run_gate("start", request)
        self.assertEqual(following["next_stage"], "II.1")
        self.assertEqual(following["prior_cycles"][0]["cycle"], "cycle-a")
        following = self.run_gate("advance", self.advance(following))
        compare = self.advance(following)
        self.refuse("advance", compare, "prior comparable final prompt")
        compare["inputs"].append(state["receipts"][1]["final_prompt"])
        self.refuse("advance", compare, "prior comparable outcome")
        compare["inputs"].append(state["receipts"][2]["output"])
        self.assertEqual(self.run_gate("advance", compare)["next_stage"], "II.3")

    def test_establishment_uses_prior_final_and_observed_work(self):
        bootstrap = {"layers": self.layers, "final_prompt": self.write("admitted/accepted.md", "Approved final"),
                     "predecessor": self.write("admitted/predecessor.txt", "Reconciled previous acceptance")}
        self.refuse("start", self.start(cycle="different-cycle"), "exact named cycle and entry stage")
        self.refuse("start", self.start(bootstrap=bootstrap), "exact named cycle and entry stage")
        scope = self.write("admitted/founding-scope.json", {"cycle": "cycle-a", "entry": "VI.3", "read_roots": ["admitted"]})
        self.authorize("founding-audit", self.first_authority, scope=scope)
        state = self.run_gate("start", self.start(task="founding-audit", bootstrap=bootstrap, scope=scope))
        self.assertEqual(state["next_stage"], "VI.3")
        request = self.advance(state)
        wrong = self.write("admitted/draft.md", "Draft edition with a different acceptance record")
        self.refuse("advance", {**request, "stage": "II.1"}, "current stage")
        self.refuse("advance", {**request, "final_prompt": wrong}, "exact reconciled final prompt")
        self.refuse("advance", {**request, "inputs": [wrong]}, "verified predecessor input")
        self.refuse("advance", {**request, "performed": request["output"]}, "Expecting value")
        report = self.write("admitted/report-only.json", {"cycle": state["cycle"], "stage": "VI.3",
                            "operation": "Only summarizes the approval", "evidence": [request["output"]]})
        self.refuse("advance", {**request, "performed": report}, "beyond its input and disposition")
        state = self.run_gate("advance", request)
        self.assertEqual([one["stage"] for one in state["receipts"]], ["VI.3"])
        self.assertEqual(state["status"], "done")

    def test_all_three_perspectives_require_stage_specific_evidence(self):
        state = self.run_gate("start", self.start())
        for stage in STAGES[:3]:
            with self.subTest(stage=stage):
                request = self.advance(state)
                omission = copy.deepcopy(request)
                del omission["lenses"]["retrospective"]
                self.refuse("advance", omission, "Phase II perspective")
                misuse = copy.deepcopy(request)
                reuse = misuse["lenses"]["retrospective"]
                source = request["inputs"][0]
                reuse["reuse"] = {"source": source, "original_coverage": "Earlier source subset was checked",
                                  "assumptions": "Selection predicates are still the same",
                                  "applicability": "The specific subset remains admissible", "verification": source}
                self.refuse("advance", misuse, "Unchanged identity alone")
                misuse["lenses"]["retrospective"]["reuse"]["verification"] = reuse["evidence"][0]
                lost = {**reuse, "evidence": [source]}
                misuse["lenses"]["retrospective"] = lost
                self.refuse("advance", misuse, "reused source alone")
                request["lenses"]["retrospective"] = reuse
                state = self.run_gate("advance", request)
        self.assertEqual(state["next_stage"], "III.1")

    def test_order_expected_revisions_and_exact_retries(self):
        state = self.run_gate("start", self.start())
        first = self.advance(state)
        self.refuse("advance", {**first, "stage": "II.2"}, "current stage")
        self.refuse("advance", {**first, "expected": "0" * 64}, "Stale audit revision")
        self.case_event({"kind": "message", "actor": "integrator", "task": "first-audit",
                         "topic": "review", "note": "Observed an unrelated Case revision advance"})
        self.refuse("advance", first, "Stale Case revision")
        first.update(self.revision(self.run_gate("snapshot")))
        accepted = self.run_gate("advance", first)
        receipt_bytes = self.ledger.read_bytes()
        retry = self.run_gate("advance", first)
        self.assertTrue(retry["idempotent"])
        self.assertEqual(retry["revision"], accepted["revision"])
        self.assertEqual(self.ledger.read_bytes(), receipt_bytes)
        self.refuse("advance", {**first, "cycle": "other"}, "Stale audit revision")
        self.run_gate("advance", self.advance(accepted))
        self.refuse("advance", first, "Stale audit revision")

    def test_both_role_handbacks_are_distinct_and_replaced_only_with_checkpoint(self):
        state = self.run_gate("start", self.start())
        cycle, stage = state["cycle"], state["next_stage"]
        request = self.advance(state)
        self.refuse("advance", {**request, "roles": {"monitor": request["roles"]["monitor"]}}, "role pair")
        same = {role: self.role(cycle, stage, role, variant="-copy", material=request["inputs"][0]) for role in ROLES}
        self.refuse("advance", {**request, "roles": same}, "distinct observed evidence")
        successor = {**self.assignments["monitor"], "instance": 3, "runtime": "successor-monitor"}
        successor_pin = self.role(cycle, "activation", "monitor", variant="-successor", assignment=successor)
        changed = {**request["roles"], "monitor": self.role(cycle, stage, "monitor", variant="-bad",
                                                            assignment=successor)}
        self.refuse("advance", {**request, "roles": changed}, "current role assignments")
        completed = self.write("admitted/checkpoint.txt", "Verified scoped checks before planned interruption")
        continuity = self.write("admitted/continuity.txt", "Both invocations confirmed receipt of scoped work transfer")
        handoff = {"cycle": cycle, "stage": stage, "role": "monitor", "previous": self.assignments["monitor"],
                   "successor": successor, "checkpoint": completed, "evidence": [continuity]}
        swap = {**self.revision(state), "cycle": cycle, "stage": stage, "role": "monitor",
                "successor": successor_pin, "handoff": self.write("admitted/handoff.json", handoff)}
        self.refuse("replace-role", swap, "interrupted checkpoint")
        interrupted = self.run_gate("interrupt", {**self.revision(state), "cycle": cycle, "stage": stage,
                                    "completed": [completed], "blockers": ["Role shift pauses review"],
                                    "role_context": request["roles"]})
        self.assertEqual(interrupted["status"], "interrupted")
        recovered = self.run_gate("snapshot")
        self.assertEqual(recovered["interruption"], interrupted["interruption"])
        swap.update(self.revision(recovered))
        wrong = self.write("admitted/wrong-handoff.json", {**handoff, "previous": successor})
        self.refuse("replace-role", {**swap, "handoff": wrong}, "departing and receiving assignments")
        recovered = self.run_gate("replace-role", swap)
        request.update(self.revision(recovered))
        self.refuse("advance", request, "current role assignments")
        recovered = self.run_gate("advance", self.advance(recovered, variant="-resumed"))
        self.assertEqual(recovered["next_stage"], "II.2")
        self.assertIsNone(recovered["interruption"])

    def test_reconciliation_replaces_only_pending_prompt_and_preserves_stage_count(self):
        state = self.run_gate("start", self.start())
        state = self.run_gate("advance", self.advance(state))
        draft = state["receipts"][-1]
        state = self.run_gate("advance", self.advance(state))
        previous = state["receipts"][-1]
        revision = self.advance(state, "II.2", variant="-amended", previous=draft)
        state = self.run_gate("reconcile", revision)
        self.assertEqual([one["stage"] for one in state["receipts"]], ["II.1", "II.2"])
        execution = self.advance(state)
        self.refuse("advance", {**execution, "final_prompt": previous["final_prompt"]}, "exact reconciled final prompt")
        state = self.run_gate("advance", execution)
        revision.update(self.revision(state))
        self.refuse("reconcile", revision, "immediate pending execution")

    def test_excluded_aliases_drift_and_helper_change_cannot_alter_ledger(self):
        state = self.run_gate("start", self.start())
        request = self.advance(state)
        rejected = {"ref": "external_references/missing.txt", "sha256": "0" * 64}
        self.refuse("advance", {**request, "output": rejected}, "Excluded path")
        rejected = {**rejected, "ref": "admitted/excluded/missing.txt"}
        self.refuse("advance", {**request, "output": rejected}, "Excluded path")
        rejected = {**rejected, "ref": "unadmitted/missing.txt"}
        self.refuse("advance", {**request, "output": rejected}, "outside the pinned scope")
        alias = self.root / "admitted/alias.txt"
        alias.symlink_to(self.root / request["output"]["ref"])
        self.refuse("advance", {**request, "output": {**request["output"], "ref": "admitted/alias.txt"}},
                    "Too many levels of symbolic links")
        state = self.run_gate("advance", request)
        old = (self.root / request["output"]["ref"]).read_bytes()
        self.write(request["output"]["ref"], "An incompatible in-place replacement")
        self.refuse("snapshot", None, "Evidence digest mismatch")
        (self.root / request["output"]["ref"]).write_bytes(old)
        self.assertEqual(self.run_gate("snapshot")["revision"], state["revision"])
        self.helper.write_bytes(self.helper.read_bytes() + b"\n# Another Case helper edition\n")
        self.refuse("snapshot", None, "Case helper edition changed")


if __name__ == "__main__":
    unittest.main()
