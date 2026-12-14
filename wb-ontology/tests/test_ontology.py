"""Contract controls using the bundled invented caption and independent edits."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from wb_ontology import Model, Reading, empty, load
from wb_ontology.contract import decode, encode


class ReadingTests(unittest.TestCase):
    def setUp(self):
        self.t = load(ROOT / "examples/template.json")
        self.d = load(ROOT / "examples/records.json")
        self.q = self.d["questions"][0]
        self.link = self.d["links"][0]

    def read(self, *loss):
        return Reading(Model(self.t, self.d), loss)

    def test_loss_propagates_only_as_declared(self):
        result = self.read("index").impact()
        self.assertEqual(result["changes"]["inspect"]["via"][0]["path"], ["index", "caption", "inspect"])
        self.assertFalse(result["changes"]["inspect"]["after"]["evidence_complete"])
        self.assertEqual(self.read().results["inspect"]["status"], "review")

    def test_navigation_does_not_add_a_premise(self):
        self.q["uses"][0]["ref"] = "map"
        self.assertEqual(self.read("index").impact()["changes"], {})
        self.assertEqual(self.read().walk("index", direction="in")["edges"][0]["record"]["subject"], "map")
        self.assertEqual(self.read().walk("index")["edges"], [])

    def test_direction_and_optional_endpoints(self):
        self.link.update(subject="index", object="map")
        with self.assertRaisesRegex(ValueError, "direction"):
            self.read()
        self.link.update(subject="map", object="lost", missing_kind="record")
        with self.assertRaisesRegex(ValueError, "required target"):
            self.read()
        self.t["predicates"]["cites"]["optional"] = True
        self.assertEqual(self.read().states["caption"], "unresolved")
        self.assertEqual(self.read().results["inspect"]["status"], "unresolved")
        self.link["missing_kind"] = "figure"
        with self.assertRaisesRegex(ValueError, "direction"):
            self.read()

    def test_cycle_in_navigation_and_strict_order(self):
        p = self.t["predicates"]["cites"]
        p["pairs"].append(["record", "figure"])
        self.d["links"].append(dict(self.link, id="reverse", subject="index", object="map"))
        self.assertEqual(len(self.read().walk("map", 16)["edges"]), 2)
        self.assertTrue(self.read().walk("map", 16, limit=1)["truncated"])
        p.update(strict=True)
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.read()

    def test_proof_cycle_even_when_navigation_is_open(self):
        self.d["items"][0].update(depends=["inspect"])
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.read()

    def test_advice_is_never_an_evidence_path(self):
        self.t["roles"]["consult"] = "advice"
        self.d["items"].append(dict(self.d["items"][0], id="desk"))
        self.q["uses"].append(dict(ref="desk", role="consult", reason="Ask the desk.", restriction="Advice only."))
        impact = self.read("desk").impact()["changes"]["inspect"]
        self.assertEqual(impact["via"], [])
        self.assertEqual(impact["advisory"], [self.q["uses"][-1]])
        self.assertEqual(impact["after"]["lost_advice"], ["desk"])
        self.assertTrue(impact["after"]["evidence_complete"])
        self.assertEqual(impact["after"]["status"], "review")

    def test_alternatives_and_joint_loss(self):
        self.t["roles"].update(check="alternative")
        for code in ("a", "b", "c"):
            self.d["items"].append(dict(self.d["items"][0], id=code))
            self.q["uses"].append(dict(ref=code, role="check", route=code, reason="Use this independent route."))
        self.assertEqual(self.read("b", "a").results["inspect"]["available_routes"], ["c"])
        self.assertEqual(self.read("a", "b", "c").results["inspect"]["status"], "unresolved")
        self.assertEqual(self.read("terms").results["inspect"]["mandatory_gaps"], ["terms"])
        self.assertEqual(self.read("caption").results["inspect"]["available_routes"], [])

    def test_withdrawing_challenge_does_not_settle_it(self):
        self.t["roles"].update(dissent="challenge")
        self.q["uses"].append(dict(ref="index", role="dissent", reason="Ambiguous edition."))
        self.assertTrue(self.read().results["inspect"]["evidence_complete"])
        actual = self.read("index").results["inspect"]
        self.assertEqual(actual["withdrawn_challenges"], ["index"])
        self.assertEqual(actual["status"], "conflict")
        self.assertFalse(actual["evidence_complete"])

    def test_question_and_context_do_not_register_a_record(self):
        before = deepcopy(self.d)
        reader = self.read()
        packet = {k: self.q[k] for k in ("text", "scope", "limit", "uses")}
        expected = reader.ask(packet, 9999)
        size = len(encode(expected["preview"]))
        self.assertEqual(reader.ask(packet, size)["used_bytes"], size)
        self.assertIsNone(reader.ask(packet, size - 1)["preview"])
        self.assertEqual(before, self.d)
        packet = deepcopy(packet)
        packet.update(needs=["need:edition"])
        packet["uses"][0]["ref"] = "need:edition"
        self.assertEqual(reader.ask(packet)["assessment"]["status"], "unresolved")
        self.assertNotIn("need:edition", reader.model.entries)

    def test_record_scope_and_directed_comparison(self):
        for name in ("red", "blue"):
            self.d["scopes"][name] = dict(purpose="Inspect labels", limit="Local reading.")
            self.d["items"].append(dict(self.d["items"][0], id=name, scope=name))
            self.d["aliases"].append(dict(term="map", within=name, ref=name, use="label", limit="local"))
        self.d["bridges"].append(dict(origin="red", target="blue", topic="label", left="red", right="blue",
                                     relation="distinct", basis="red", allowed="Compare labels.", limit="Keep both."))
        r = self.read()
        self.assertEqual(len(r.comparison("red", "blue")), 1)
        self.assertEqual(r.comparison("blue", "red"), [])
        self.assertEqual(r.find("MAP", within="blue")["matches"], ["blue"])
        self.assertTrue(r.find("map")["ambiguous"])
        self.q.update(scope="red")
        self.q["uses"][0]["ref"] = "blue"
        with self.assertRaisesRegex(ValueError, "cross-scope"):
            self.read()

    def test_edition_inputs_are_copied(self):
        reading = self.read()
        self.q["uses"].clear()
        self.assertEqual(len(reading.model.questions["inspect"]["uses"]), 2)

    def test_premises_are_mandatory(self):
        self.q["uses"].pop()
        with self.assertRaisesRegex(ValueError, "mandatory"):
            self.read()
        self.t["minimum"] = []
        self.q["uses"][0]["role"] = "boundary"
        with self.assertRaisesRegex(ValueError, "premise"):
            self.read()

    def test_empty_template_instance(self):
        d = empty(self.t, "collection", "staff")
        self.assertEqual(Reading(Model(self.t, d)).matrix("citations")["rows"], [])

    def test_untrusted_declarations(self):
        for data in (b'{"x":1,"x":2}', b'{"x": NaN}', b'{"x":"\xff"}', b'["\\ud800"]', b"[" * 2000):
            with self.subTest(data=data[:16]), self.assertRaises(ValueError):
                decode(data)
        for override in (dict(domain="scientific"), dict(run="echo undeclared"), dict(roles={"rule": "approve"}),
                         dict(views={"new": {"title": "Bad", "from": "source.path"}})):
            with self.subTest(override=override), self.assertRaises(ValueError):
                Model(dict(self.t, **override), self.d)
        for loss in (["map", "map"], ["unknown"]):
            with self.subTest(loss=loss), self.assertRaises(ValueError):
                self.read(*loss)

    def test_filter_types_and_unmatched_text(self):
        view = self.t["views"]["citations"]
        view["where"] = {"state": True}
        with self.assertRaises(ValueError):
            self.read()
        view["where"] = {"objections": "none"}
        with self.assertRaisesRegex(ValueError, "scalar"):
            self.read()
        view["where"] = {"state": "unavailable"}
        self.assertEqual(self.read().matrix("citations")["matched"], 0)
        view["where"] = {"state": "observed"}
        self.assertEqual(self.read().matrix("citations")["matched"], 1)

    def test_invalid_identity_and_table(self):
        self.d["items"].append(dict(self.d["items"][0]))
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.read()
        self.d["items"].pop()
        self.t["tables"]["entries"] = dict(fields={"target": "kind:record"}, key=["target"])
        self.d["tables"]["entries"] = [dict(target="map")]
        with self.assertRaisesRegex(ValueError, "kind"):
            self.read()
        self.d["tables"]["entries"] = [dict(target="index")] * 2
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.read()


if __name__ == "__main__":
    unittest.main()
