# Follow one request through two local tools

[AI-generated text · provenance](DOCUMENTATION_PROVENANCE.json)

Run this exercise from the wb-plugins collection root with Python 3.11 or later
on a POSIX system. It uses synthetic text in a temporary directory. It requires
the User-in-Loop Review 0.2.5 and Active Development 0.2.12 sources in this
collection. You need no live agent, existing Profile, service or network.

## Why preserve two texts?

A researcher may know exactly which quantity to inspect and leave out a unit
already agreed earlier. Retain the supplied words. Use the context to make a
separate working prompt explicit, then check what the reader will actually
receive. When a later correction changes the unit, append that decision and
keep the earlier evidence. Do not silently substitute the agent’s wording for
the researcher’s.

The following example models the caller. It supplies the meaning of the
request and the available tools. The helpers check those inputs. The example
does not run a model or perform a measurement.

```python
import json
from pathlib import Path
import subprocess
import sys
import tempfile

review = [sys.executable, "-B", "wb-user-in-loop-review/scripts/request_records.py"]
development = [sys.executable, "-B", "wb-active-development/scripts/active_development.py"]

def call(argv, data=None):
    text = None if data is None else json.dumps(data)
    result = subprocess.run(argv, input=text, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)

with tempfile.TemporaryDirectory() as work:
    folder = Path(work)
    ledger = review + ["--root", str(folder / "records")]
    original = folder / "input.txt"
    original.write_bytes(b"Inspect the blank measurements.")
    metadata = folder / "source.json"
    metadata.write_text(json.dumps({
        "source": {"key": "training/1", "kind": "live_user_message",
                   "role": "user", "thread_id": "training"},
        "language": "en"
    }), encoding="utf-8")
    capture = ledger + ["capture", "--metadata", str(metadata), "--source-file", str(original)]
    key = call(capture)["id"]
    assert call(capture)["deduplicated"]
    preview = ledger + ["brief", "--id", key, "--thread", "training"]
    flags = call(preview)
    assert flags["needs_draft"] and not flags["skip_tool_review"]
    draft = folder / "draft.json"
    draft.write_text(json.dumps({
        "objective": "Count observations and blanks separately.",
        "context": "The requested time is 4 ms.",
        "scope": "Read only. Keep the original values.",
        "steps": "Select by lag and group by preparation.",
        "acceptance": "Each group total equals its selected row count.",
        "summary": "Checking observed and missing counts at 4 ms."
    }), encoding="utf-8")
    brief = call(preview + ["--draft", str(draft)])
    print(brief["summary"])
    facts = {
        "request": key, "profile": "training",
        "discovery": "Inspected a synthetic reader contract",
        "tools": [{"name": "table reader", "usable": True,
                   "evidence": "The exercise assumes a reader that preserves blanks."}],
        "fallback": "Inspect the rows manually.", "change": None
    }
    decision = call(development + ["assess"], facts)
    assert decision["decision"] == "reuse" and not decision["approval_granted"]
    print(decision["decision"], decision["route"])
    event = folder / "event.json"
    event.write_text(json.dumps({
        "actor": "training caller", "status": "in_progress",
        "treatment": brief["working_prompt"],
        "response": {"language": "en", "text": brief["summary"]}
    }), encoding="utf-8")
    call(ledger + ["event", "--id", key, "--event", str(event)])
    assert call(ledger + ["verify"])["ok"]
```

You should see a summary about 4 ms followed by `reuse ['table reader']`.
The original is captured once. The preview has no side effects on the
record. The event retains the interpretation and response. The example
stops at `in_progress` because no one has inspected the data yet. A production
caller needs an authorized persistent ledger, the actual current user input
and Thread, and evidence from the intended receiving operation.

## Try the two controls

Start a request with `(request bypass)` to skip drafting. To try it in the same example, append the following lines inside the temporary-directory block, after the last assertion. Each input has its own source key.

```python
    for number, (message, skip_draft, urgent) in enumerate([
        ("(request bypass) Inspect the blank measurements.", True, False),
        ("[urgent] Inspect the blank measurements.", False, True),
        ("[urgent] (request bypass) Inspect the blank measurements.", True, True),
        ("Explain (request bypass) and [urgent].", False, False),
    ], start=2):
        original.write_bytes(message.encode("utf-8"))
        source = json.loads(metadata.read_text(encoding="utf-8"))
        source["source"]["key"] = f"training/{number}"
        metadata.write_text(json.dumps(source), encoding="utf-8")
        current = call(capture)["id"]
        flags = call(ledger + ["brief", "--id", current, "--thread", "training"])
        assert flags["skip_prompt"] == skip_draft
        assert flags["skip_tool_review"] == urgent
        assert flags["needs_draft"] == (not skip_draft)
        assert len(flags["notices"]) == int(skip_draft) + int(urgent)
        print(flags["notices"])
    assert call(ledger + ["verify"])["ok"]
```

The four previews produce one, one, two and zero notices respectively. The drafting waiver alone leaves tool review in place. The last request asks about the controls and activates neither. For a quoted example that starts with a control, the caller marks the quotation with `--quoted-prefix`. These previews do not execute the tasks.

## If something changes

- **An interruption.** Find the original ID and inspect its history before
  retrying. Check what the receiver already stored. A repeated capture with
  the same source key and bytes returns the same ID. It cannot establish
  whether another program has already written a result.
- **A different Thread or a changed original.** The preview refuses. Check
  the owner and the preserved source. Keep a damaged record for investigation.
  A manifest rebuild cannot repair modified original bytes.
- **A local display fix.** Tell the user, check the change is authorized,
  reversible and affordable, then test one missing and one populated field.
  Check the existing caller if a direct interface changes.
- **A request to fill blanks.** Follow the effect through the parser, stored
  table and statistical estimator. Defer any optional change affecting later
  consumers. Record the need, owner, current route, data assumptions,
  resources, tests, recovery and revisit condition. Continue with the counts.
  If a requested deliverable really depends on an unresolved assumption,
  identify the remaining decision explicitly.

See the [request controls](wb-user-in-loop-review/references/request-records.org#working-prompt)
and the [assessment input and examples](wb-active-development/references/protocol.org#request-assessment).
A successful decision command does not confer authority, check a dependency
graph automatically or start a Manager.

## Project credit

Gunwoo Park directs the project. See the [documentation credits](DOCUMENTATION_PROVENANCE.json) for the scope of drafting and review assistance.

## Software citations and license records

| Material | Citation or notice to retain |
|---|---|
| User-in-Loop Review | Gunwoo Park’s wb package 0.2.5 supplies the [record helper](wb-user-in-loop-review/scripts/request_records.py) (`71f8bf20`). Retain the [MIT notice](wb-user-in-loop-review/LICENSE) when copying the implementation. |
| Active Development | The [assessment module](wb-active-development/scripts/ad_assessment.py) (`77f831a8`) implements the decision in 0.2.12. Its [MIT notice](wb-active-development/LICENSE) applies to that code. |
| Python | The example uses the standard library. Check the interpreter and bundled notices separately if distributing Python. |

### File identities

| ID | File | Full SHA-256 |
|---|---|---|
| `71f8bf20` | `request_records.py` | `71f8bf20c04c2694d6378a4f15c007324eb92e99393afba81b5c8d80f8e6ddfd` |
| `77f831a8` | `ad_assessment.py` | `77f831a80e3d10ac27fb5cf4469c5846d1abd4f5df575d78dafe396feabaf704` |
