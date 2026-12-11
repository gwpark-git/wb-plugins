"""Portable identity refusals and coordinated checks with the Session owner suite."""
import importlib.util
import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / "scripts"))
from visit_binding import binding

SESSION = Path(os.environ.get("WB_SESSION_PROTOCOLS_PACKAGE", PACKAGE.parent / "wb-session-protocols"))


def component(name):
    path = SESSION / "tests" / (name + ".py")
    spec = importlib.util.spec_from_file_location("wb_visit_fixture_" + name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class BindingContract(unittest.TestCase):
    def test_untrusted_or_partial_broker_fields_never_reach_owner_lookup(self):
        owner = Mock()
        owner.configuration.return_value = (".", {})
        owner.THREAD = re.compile(r"[a-z]+")
        sample = dict(profile="host", thread="sub", session="sub", activation=1, endpoint="broker")
        for invalid in ({"role":"Main"}, {**sample,"extra":True}, {**sample,"profile":""},
                        {**sample,"activation":True}, {**sample,"session":"../"}, {**sample,"endpoint":""}):
            with self.subTest(invalid=invalid), self.assertRaises(PermissionError):
                with binding(".", principal="human", session_owner=owner, origin=invalid):
                    self.fail("Invalid broker origin admitted")
        owner.locked.assert_not_called()


@unittest.skipUnless((SESSION / "tests/test_main_authority.py").is_file(), "Session owner test checkout required")
class SessionOwnerBindings(unittest.TestCase):
    def fixture(self, name, cls):
        module = component(name)
        case = getattr(module, cls)()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.api = module.core
        self.root = case.root
        return case

    def native(self, thread, session=None, principal="human"):
        with patch.dict(os.environ, {"CODEX_THREAD_ID":thread, "CODEX_SESSION_ID":session or thread}):
            with binding(self.root, principal=principal, session_owner=self.api) as result:
                return result

    def broker(self, profile, thread, session, activation, endpoint, principal="human"):
        origin = dict(profile=profile,thread=thread,session=session,activation=activation,endpoint=endpoint)
        with binding(self.root, principal=principal, session_owner=self.api, origin=origin) as result:
            return result

    def test_ordinary_parking_replacement_and_stale_binding(self):
        case = self.fixture("test_main_authority", "MainAuthorityTests")
        case.seed_duplicates()
        case.designate("alpha", "alice-old", str(uuid4()))
        self.assertEqual(self.native("alice-old")["role"], "Main")
        with self.assertRaises(PermissionError): self.native("alice-new")
        parked = case.park("alice-old")
        with self.assertRaises(PermissionError): self.native("alice-old")
        case.designate("alpha", "alice-new", str(uuid4()), 1, parked["receipt"])
        self.assertEqual(self.native("alice-new")["activation"], 2)
        with self.assertRaises(PermissionError): self.native("alice-old")
        with self.assertRaises(PermissionError): self.native("alice-new", "other")

    def test_legacy_requires_confirmed_binding_and_rejects_parked_profile(self):
        case = self.fixture("test_main_authority", "MainAuthorityTests")
        case.config["single_main"] = False
        case.setup_config()
        case.bind("legacy", "alpha", create=True)
        self.assertEqual(self.native("legacy")["role"], "Thread")
        with self.assertRaises(PermissionError): self.native("unknown")
        case.park("legacy")
        with self.assertRaises(PermissionError): self.native("legacy")

    def test_command_main_and_real_notebook_sub_ledger(self):
        case = self.fixture("test_main_authority", "MainAuthorityTests")
        case.config["single_main"] = False
        case.setup_config()
        case.bind("main", "alpha", create=True)
        saved = self.api.save(self.root,case.config,"main","body.org","Enrollment baseline")
        enrollment = dict(schema="wb.command-affiliation-enrollment.v1",scope="workbench-commands",
                          profile="alpha",main="main",activation=3,principal="human",profile_id="stable-alpha",
                          workspace="ws",receipt=saved["receipt"],
                          binding_sha256=self.api.binding_digest(self.api.bound(self.root,case.config,"main")))
        self.api.write_json(self.root / "state/enrollment.json", enrollment)
        case.config.update(command_affiliations={"alpha":"state/enrollment.json"}, command_notebook_profiles=["alpha"])
        case.setup_config()
        study = dict(state="ACTIVE",role="Sub",thread="sub",session="worker",activation=3,start="native-launch")
        ledger = dict(profile_id="stable-alpha",main="main",studies={"sub":study})
        path = self.root / "state/notebook-studies.json"
        self.api.write_json(path,ledger)
        self.assertEqual(self.native("main")["role"],"Main")
        with self.assertRaises(PermissionError): self.native("main",principal="stranger")
        args = ("alpha","sub","worker",3,"command-notebook")
        self.assertEqual(self.broker(*args)["role"], "Sub")
        for invalid in (("alpha","main","main",3,"command-notebook"),("alpha","sub","other",3,"command-notebook"),
                        ("alpha","sub","worker",2,"command-notebook"),("alpha","sub","worker",3,"other")):
            with self.subTest(invalid=invalid), self.assertRaises(PermissionError): self.broker(*invalid)
        with self.assertRaises(PermissionError): self.broker(*args, principal="stranger")
        study["state"] = "RETIRED"
        self.api.write_json(path,ledger)
        with self.assertRaises(PermissionError): self.broker(*args)
        study["state"] = "ACTIVE"
        ledger["fence"]={"activation":3}
        self.api.write_json(path,ledger)
        with self.assertRaises(ValueError): self.broker(*args)

    def test_managed_sub_and_native_identity_authorization(self):
        case = self.fixture("test_managed_sessions", "Managed")
        case.sub()
        args = ("study","sub1","sub1-session",1,"native-test")
        sub = self.broker(*args)
        self.assertEqual(sub["role"], "Sub")
        self.assertEqual(self.native("sub1","sub1-session"),sub)
        self.assertEqual(self.native("main","main-session")["role"],"Main")
        with self.assertRaises(PermissionError): self.broker("study","main","main-session",1,"native-test")
        for invalid in (("study","sub1","sub1-session",2,"native-test"),
                        ("study","sub1","other",1,"native-test"),("study","sub1","sub1-session",1,"other")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError): self.broker(*invalid)
        with self.assertRaises(ValueError): self.broker(*args, principal="visitor")
        case.park()
        with self.assertRaises(ValueError): self.broker(*args)


if __name__ == "__main__":
    unittest.main()
