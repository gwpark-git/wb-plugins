"""Contract checks for the host journal and independent receiving owners."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from agent_visits import VisitStore


class VisitTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = pathlib.Path(directory.name)
        self.forbidden = set()
        self.source_readers = {"B"}
        self.receiver_writes = []
        self.native = []
        self.owner = self.reopen()
        self.members = [{"individual": label, "background": {"catalogue": "lab", "edition": 1,
                         "edge_revision": 5, "group_basis": "matched pairs", "individual_method": method}}
                        for label, method in (("A-0001", "difference"), ("A-0002", "join"))]

    @contextmanager
    def guard(self, action, scope):
        if (action, scope["individual"]) in self.forbidden:
            raise PermissionError("Current scope withdrawn")
        if action in ("episode-write", "account-write"):
            if "private-host-marker" in scope["content"]:
                raise PermissionError("Return content not cleared")
            self.receiver_writes.append((action, scope["individual"]))
        if action in ("recall", "accounts") and scope["source"] not in self.source_readers:
            raise PermissionError("Unapproved reader")
        yield

    def reopen(self):
        return VisitStore(self.root / "host-records", self.guard,
                          episode_root=self.root / "person-records", account_root=self.root / "profile-records")

    def invite(self, owner=None, *, host="A", source="B", thread="one", operation="invitation"):
        return (owner or self.owner).invite(host, thread, source, operation, self.members, "Which change was measured?")

    def run_turn(self, member, operation="q", result=None):
        target = (member["host"], member["thread"], member["visit"], operation)
        self.assertTrue(self.owner.begin(*target, {"question": "paired?", "context": "private-host-marker"})["claimed"])
        self.owner.bind_worker(*target, {"thread": "worker-" + member["visit"]})
        self.owner.dispatch(*target, lambda: self.native.append(target))
        self.owner.finish(*target, result or {"answer": "4 for the local data", "readback": operation})
        return target

    def test_explicit_partial_return_and_fresh_two_owner_recall(self):
        group = self.invite()
        math, data = group["visits"]
        for visit in group["visits"]:
            self.run_turn(visit)
        self.assertEqual(self.owner.accounts("B"), [])
        self.assertEqual(self.owner.recall("B", "A-0001"), [])
        self.assertEqual(self.owner.lookup_group("A", "one", "invitation")["group"], group["group"])
        episode = "Differenced three matched units; the fixed offsets cancel."
        account = "A asked about calibration; B's matched-unit premise identified a mean change of 4."
        m = ("A", "one", math["visit"])
        d = ("A", "one", data["visit"])
        returned = self.owner.return_visit(*m, "return-math", episode, account)
        self.assertEqual(returned["state"], "returned")
        with self.assertRaisesRegex(ValueError, "fenced"):
            self.owner.begin(*m, "again", {})
        self.assertEqual(self.owner.get(*d)["state"], "open")
        self.assertEqual(self.owner.lookup(*m, "q")["result"]["answer"], "4 for the local data")
        self.assertEqual(self.owner.return_visit(*m, "group-return", episode, account), returned)
        self.owner.return_visit(*d, "group-return", "Join by physical unit; duplicate keys void this result.",
                                "Verified the calibration study's paired keys and uncertainty.")
        reopened = self.reopen()
        self.assertEqual([x["episode"] for x in reopened.recall("B", "A-0001", host="A")], [episode])
        self.assertEqual(reopened.recall("B", "A-0002", host="Other"), [])
        self.assertEqual(len(reopened.recall("B", "A-0002")), 1)
        groups = reopened.accounts("B")
        self.assertEqual(len(groups), 1)
        self.assertEqual([p["individual"] for p in groups[0]["participants"]], ["A-0001", "A-0002"])
        self.assertIn("calibration", groups[0]["participants"][0]["account"])
        self.assertNotIn("private-host-marker", str(groups) + str(reopened.recall("B", "A-0001")))
        self.assertEqual(len(self.receiver_writes), 4)
        later = self.invite(reopened, thread="new", operation="reinvite")["visits"][0]
        self.assertNotEqual(math["visit"], later["visit"])
        self.assertEqual(math["individual"], later["individual"])
        self.assertEqual(len(self.native), 2)
        self.source_readers.clear()
        self.assertEqual(reopened.accounts("B"), [])
        self.assertEqual(reopened.recall("B", "A-0001"), [])

    def test_return_after_partial_commit_replay_avoids_redisclosure(self):
        row = self.invite()["visits"][0]
        self.run_turn(row)
        params = ("A", "one", row["visit"], "op", "A paired-offset exercise", "Two measurements in A used B's premise")
        self.forbidden.add(("account-write", row["individual"]))
        pending = self.owner.return_visit(*params)
        self.assertEqual((pending["state"], pending["pending"]), ("return_pending", "account"))
        self.assertEqual(len(self.owner.recall("B", row["individual"])), 1)
        self.assertEqual(self.owner.accounts("B"), [])
        with self.assertRaisesRegex(ValueError, "different content"):
            self.owner.return_visit(*params[:-1], "Different account")
        self.forbidden.add(("episode-write", row["individual"]))
        self.forbidden.remove(("account-write", row["individual"]))
        same_visit = self.reopen().return_visit(*params)
        self.assertEqual(same_visit["state"], "returned")
        self.assertEqual(self.receiver_writes, [("episode-write", row["individual"]), ("account-write", row["individual"])])
        self.assertNotIn("pending", same_visit)

    def test_uncertain_turn_blocks_return_and_duplicate_dispatch(self):
        row = self.invite()["visits"][0]
        key = ("A", "one", row["visit"], "operation")
        self.owner.begin(*key, {"q": "work"})
        self.owner.bind_worker(*key, {"thread": "native"})
        def lost_reply():
            self.native.append("accepted")
            raise TimeoutError("lost ack")
        with self.assertRaises(TimeoutError):
            self.owner.dispatch(*key, lost_reply)
        recovered = self.reopen()
        self.assertFalse(recovered.begin(*key, {"q": "work"})["claimed"])
        with self.assertRaisesRegex(ValueError, "reconcile"):
            recovered.dispatch(*key, lost_reply)
        ret = (*key[:3], "return", "P1 investigated the calibration offset.", "A asked about calibration.")
        self.assertEqual(recovered.return_visit(*ret)["pending"], "turn")
        self.assertEqual(recovered.accounts("B"), [])
        recovered.finish(*key, {"observed_native_result": "fixed offset cancels"})
        self.assertEqual(recovered.return_visit(*ret)["state"], "returned")
        self.assertEqual(self.native, ["accepted"])

    def test_concurrent_same_invite_and_return_and_new_operation(self):
        def invite(_):
            return self.invite(self.reopen())["visits"][0]
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(invite, range(8)))
        self.assertEqual(len({r["visit"] for r in rows}), 1)
        row = rows[0]
        self.run_turn(row)
        def return_once(i):
            return self.reopen().return_visit("A", "one", row["visit"], f"return-{i}", "P1 studied pairing.",
                                              "The group investigated A's experiment.")
        with ThreadPoolExecutor(max_workers=4) as pool:
            states = [r["state"] for r in pool.map(return_once, range(8))]
        self.assertEqual(states, ["returned"] * 8)
        self.assertEqual(len(self.owner.recall("B", row["individual"])), 1)
        self.assertEqual(len(self.receiver_writes), 2)
        new = self.invite(operation="second")["visits"][0]
        self.assertNotEqual(new["visit"], row["visit"])

    def test_scope_identity_and_separate_host_direction(self):
        row = self.invite()["visits"][0]
        with self.assertRaises(KeyError):
            self.owner.get("A", "sibling", row["visit"])
        with self.assertRaises(KeyError):
            self.owner.lookup_group("A", "sibling", "invitation")
        self.forbidden.add(("read", row["individual"]))
        with self.assertRaises(PermissionError):
            self.owner.get("A", "one", row["visit"])
        self.assertEqual(len(self.owner.list_visits("A", "one")), 1)
        self.forbidden.clear()
        self.forbidden.add(("invite", "A-0002"))
        with self.assertRaises(PermissionError):
            self.invite(operation="forbidden")
        with self.assertRaises(KeyError):
            self.owner.lookup_group("A", "one", "forbidden")
        self.forbidden.clear()
        opposite = self.invite(host="B", source="A", thread="B-sub")["visits"][1]
        self.run_turn(opposite)
        self.source_readers.add("A")
        done = self.owner.return_visit("B", "B-sub", opposite["visit"], "r", "Independent key checks.",
                                       "The B host tested missing keys from a new specimen.")
        self.assertEqual(done["state"], "returned")
        self.assertEqual(self.owner.accounts("A")[0]["host"], "B")
        self.assertEqual(self.owner.accounts("B"), [])

    def test_context_and_result_replay_remain_authorized(self):
        math, data = self.invite()["visits"]
        key = self.run_turn(math)
        self.forbidden.add(("lookup", math["individual"]))
        with self.assertRaises(PermissionError):
            self.owner.begin(*key, {"question": "paired?", "context": "private-host-marker"})
        with self.assertRaises(PermissionError):
            self.owner.lookup(*key)
        with self.assertRaisesRegex(ValueError, "different request"):
            self.owner.begin(*key, {"question": "changed"})
        dk = ("A", "one", data["visit"], "turn")
        self.owner.begin(*dk, {})
        with self.assertRaisesRegex(ValueError, "dispatch"):
            self.owner.finish(*dk, {"answer": "unobserved"})
        self.owner.bind_worker(*dk, {"thread": "data-worker"})
        self.forbidden.add(("dispatch", data["individual"]))
        with self.assertRaises(PermissionError):
            self.owner.dispatch(*dk, lambda: self.native.append("unauthorized"))
        self.assertNotIn("unauthorized", self.native)
        self.assertEqual(self.owner.return_visit(*dk[:3], "ret", "private-host-marker", "A group task.")["pending"],
                         "episode")
        self.assertEqual(self.owner.recall("B", data["individual"]), [])
        self.assertEqual(self.owner.lookup(*dk)["result"], {"reason": "returned_before_dispatch"})

    def test_group_lookup_and_invite_replay_filter_withdrawn_peer(self):
        group = self.invite()
        hidden, allowed = group["visits"]
        self.forbidden.add(("read", hidden["individual"]))
        expected = {"group":group["group"],"visits":[allowed]}
        self.assertEqual(self.owner.lookup_group("A","one","invitation"),expected)
        self.assertEqual(self.invite(),expected)
        self.assertEqual(self.run_turn(allowed)[2],allowed["visit"])
        self.assertEqual(self.owner.get("A","one",allowed["visit"]),self.owner.list_visits("A","one")[0])
        self.assertNotIn(hidden["individual"],str(self.invite()))

    def test_worker_history_is_exclusive_and_settlement_can_outlive_result_access(self):
        math, data = self.invite()["visits"]
        m = ("A", "one", math["visit"], "q")
        d = ("A", "one", data["visit"], "q")
        for key in (m, d):
            self.owner.begin(*key, {"q": "paired changes"})
        self.owner.bind_worker(*m, {"thread": "first-native-worker"})
        with self.assertRaisesRegex(ValueError, "another visit"):
            self.owner.bind_worker(*d, {"thread": "first-native-worker", "cwd": "different"})
        self.owner.dispatch(*m, lambda: self.native.append("q"))
        self.forbidden.add(("lookup", math["individual"]))
        settlement = self.owner.finish(*m, {"answer": "classified"})
        self.assertEqual(settlement, {"visit": math["visit"], "operation": "q", "state": "completed"})
        with self.assertRaises(PermissionError):
            self.owner.lookup(*m)
        self.forbidden.clear()
        self.assertEqual(self.owner.lookup(*m)["result"], {"answer": "classified"})

    def test_distinct_source_and_individual_receiving_directories(self):
        row = self.invite()["visits"][0]
        self.run_turn(row)
        args = ("A", "one", row["visit"], "return", "Analyzed paired offsets.", "A consulted B's experiment note.")
        self.owner.return_visit(*args)
        independent = VisitStore(self.root / "fresh-host", self.guard, episode_root=self.root / "person-records",
                                 account_root=self.root / "profile-records")
        self.assertEqual(independent.list_visits("A", "one"), [])
        self.assertEqual(independent.recall("B", row["individual"])[0]["episode"], args[-2])
        self.assertEqual(independent.accounts("B")[0]["participants"][0]["account"], args[-1])

    def test_native_allocation_tool_fences_and_settlement_readback(self):
        first, second = self.invite()["visits"]
        key = ("A", "one", first["visit"], "q")
        self.owner.begin(*key, {"input": "private-host-marker"})
        def create(previous):
            self.native.append(previous)
            return {"thread": "first-native"}
        self.owner.bind_worker_factory(*key, create)
        self.owner.bind_worker_factory(*key, create)
        self.assertEqual(self.native, [None, {"thread":"first-native"}])
        with self.assertRaises(ValueError), self.owner.tool_effect(*key): self.fail("Before submission")
        self.owner.dispatch(*key, lambda: None)
        with self.owner.tool_effect(*key): pass
        self.forbidden.add(("tool", first["individual"]))
        with self.assertRaises(PermissionError), self.owner.tool_effect(*key): self.fail("Tool revoked")
        self.forbidden.clear()
        returned = self.owner.return_visit(*key[:3], "return", "episode", "account")
        self.assertEqual(returned["pending"], "turn")
        with self.assertRaises(ValueError), self.owner.tool_effect(*key): self.fail("After fencing")
        self.forbidden.add(("lookup", first["individual"]))
        recovery = self.owner.lookup(*key, settlement=True)
        self.assertEqual(recovery["input_sha256"], hashlib.sha256(b"private-host-marker").hexdigest())
        self.assertNotIn("private-host-marker", str(recovery))
        self.assertEqual(self.owner.return_status(*key[:3])["state"], "return_pending")
        second_key = ("A", "one", second["visit"], "q")
        self.owner.begin(*second_key, {"input": "private"})
        def lose_ack(_):
            raise TimeoutError("lost native acknowledgement")
        with self.assertRaises(TimeoutError): self.owner.bind_worker_factory(*second_key, lose_ack)
        with self.assertRaisesRegex(ValueError, "original worker allocation"):
            self.reopen().bind_worker_factory(*second_key, lambda _: self.fail("duplicate native allocation"))
        self.owner.bind_worker(*second_key, {"thread": "independently-recovered"})

    def test_cross_host_recall_requires_original_return_and_current_permissions(self):
        first, second = self.invite()["visits"]
        for row, readers in ((first, ["A","C"]), (second, ["A"])):
            self.run_turn(row)
            self.owner.return_visit("A","one",row["visit"],"r","Released experience","Source account",
                                    experience_hosts=readers)
        with self.assertRaisesRegex(ValueError, "different audiences"):
            self.owner.return_visit("A","one",first["visit"],"r","Released experience","Source account",
                                    experience_hosts=["A","D"])
        self.assertEqual(len(self.owner.recall("B",first["individual"],host="C")),1)
        self.assertEqual(self.owner.recall("B",second["individual"],host="C"),[])
        for action in ("recall", "cross-host-reuse"):
            self.forbidden.add((action,first["individual"]))
            self.assertEqual(self.owner.recall("B",first["individual"],host="C"),[])
            self.forbidden.clear()

    def test_approved_reassignment_preserves_old_receipts_and_starts_fresh_generation(self):
        old = {"host":"A", "thread":"one", "activation":1}
        new = {"host":"A", "thread":"two", "activation":2}
        self.members[0]["background"]["origin"] = old
        first, second = self.invite()["visits"]
        key = self.run_turn(first)
        def reassign(**changes):
            args = dict(expected_origin=old,new_origin=new,checkpoint="Reviewed paired measurement")
            return self.owner.reassign("A","two",first["visit"],"transfer",**(args | changes))
        self.forbidden.add(("reassign",first["individual"]))
        with self.assertRaises(PermissionError): reassign()
        self.forbidden.clear()
        with self.assertRaisesRegex(ValueError, "generation changed"): reassign(expected_generation=2)
        pending = (*key[:3],"pending")
        self.owner.begin(*pending,{})
        with self.assertRaisesRegex(ValueError, "Settle"): reassign()
        self.owner.finish(*pending, {"reason":"not submitted"}, failed=True)
        moved = reassign()
        self.assertEqual(moved,reassign())
        self.assertEqual(moved["background"]["generation"],2)
        self.assertIsNone(moved["worker"])
        self.assertEqual(self.owner.lookup_group("A","one","invitation")["visits"], [second])
        with self.assertRaises(KeyError): self.owner.get(*key[:3])
        self.assertEqual(self.owner.lookup(*key)["result"]["answer"],"4 for the local data")
        with self.assertRaises(KeyError): self.owner.lookup("A","two",first["visit"],key[3])
        with self.assertRaisesRegex(ValueError,"prior generation"):
            self.owner.begin("A","two",first["visit"],key[3],{})
        fresh = ("A","two",first["visit"],"next")
        self.owner.begin(*fresh,{})
        with self.assertRaisesRegex(ValueError,"retired generation"):
            self.owner.bind_worker(*fresh,{"thread":"worker-"+first["visit"]})
        self.owner.bind_worker_factory(*fresh,lambda _:{"thread":"fresh-native"})
        self.owner.dispatch(*fresh,lambda:None)
        self.owner.finish(*fresh,{"answer":"new"})
        self.assertEqual(self.owner.return_visit(*fresh[:3],"r","Continued study","New evidence")["state"],"returned")

    def test_partial_return_reassigned_replays_only_uncommitted_receipt(self):
        old = {"host":"A","thread":"one","activation":1}
        new = {**old,"activation":2}
        self.members[0]["background"]["origin"] = old
        row = self.invite()["visits"][0]
        self.run_turn(row)
        params = ("A","one",row["visit"],"r","Released episode","Account")
        self.forbidden.add(("account-write",row["individual"]))
        self.assertEqual(self.owner.return_visit(*params)["pending"], "account")
        self.owner.reassign("A","one",row["visit"],"claim",expected_origin=old,new_origin=new,
                            checkpoint="Verify the already accepted episode")
        self.forbidden.clear()
        self.forbidden.add(("episode-write",row["individual"]))
        self.assertEqual(self.owner.return_visit(*params)["state"],"returned")
        self.assertEqual(len(self.receiver_writes),2)


if __name__ == "__main__":
    unittest.main()
