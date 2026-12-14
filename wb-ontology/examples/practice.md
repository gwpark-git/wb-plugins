# Check a figure handoff

Dry worksheet. Rendering only displays planned actions and reference material. Every outcome below is blank.

## Trace a missing register

`caption`
**Mode** `offline` · Work with local reference material or fixtures without a live runtime.
**Planned evidence kind** `fixture`

### Prerequisites

~~~text
Run the figure handoff in README.md from the package root with Python 3.11 or later on POSIX. Retain the same shell.
~~~

### Action

~~~text
Remove the label key for one reading and inspect the path from the missing entry.
~~~

### Reference input or prompt

~~~text
python3 -IB "$tool" impact "$work/first" --without index
~~~

### Expected observation and pass criterion

~~~text
The caption connects index to inspect. The question changes from review to unresolved.
~~~

### Refusal or recovery

~~~text
An unknown key is refused. Recheck the first edition without a simulated loss.
~~~

### Record after a run or review

- Status (PASS, FAIL, ERROR, TIMEOUT, INCOMPLETE, NOT_RUN or SKIP) ____________________
- Tester and time ____________________
- Runtime and source edition ____________________
- Observed result ____________________
- Evidence location ____________________

## Return to a known edition

`correct`
**Mode** `offline` · Work with local reference material or fixtures without a live runtime.
**Planned evidence kind** `fixture`

### Prerequisites

~~~text
Run the figure handoff in README.md from the package root with Python 3.11 or later on POSIX. Retain the same shell.
~~~

### Action

~~~text
Run the correction example, check both directories and record their digests.
~~~

### Reference input or prompt

~~~text
python3 -IB "$tool" diff "$work/first" "$work/second"
~~~

### Expected observation and pass criterion

~~~text
Only index changes. The first reading retains one review and the second has one unresolved question.
~~~

### Refusal or recovery

~~~text
A repeated destination is refused. Choose a new one and verify the original digest.
~~~

### Record after a run or review

- Status (PASS, FAIL, ERROR, TIMEOUT, INCOMPLETE, NOT_RUN or SKIP) ____________________
- Tester and time ____________________
- Runtime and source edition ____________________
- Observed result ____________________
- Evidence location ____________________
