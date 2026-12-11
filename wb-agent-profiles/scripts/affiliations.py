"""Private Agent Profiles owner API. Call only with an operator-authenticated Access.

The caller supplies current Session and resource authority under Access.guard().
No endpoint, provider, policy, account or filesystem permission is inferred here.
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import uuid

try:
    from .agent_profiles import SCHEMA, digest, encoded, name_field, validate_persona
except ImportError:  # standalone installed scripts directory, including spec_from_file_location
    _spec = importlib.util.spec_from_file_location("wb_affiliations_global", Path(__file__).with_name("agent_profiles.py"))
    _global_owner = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_global_owner)
    SCHEMA, digest, encoded = _global_owner.SCHEMA, _global_owner.digest, _global_owner.encoded
    name_field, validate_persona = _global_owner.name_field, _global_owner.validate_persona

APP = 0x57424146
FENCE = 0x5742464E
VERSION = 1
MAX_INT = 2**63 - 1
MAX_PACKET = 65536
MAX_SECTIONS = 24
MAX_SECTION = 16384
SUBJECT_FIELDS = ('principal', 'profile', 'activation', 'sub', 'caller', 'destination')
METHOD_FIELDS = {'text', 'purpose', 'domain', 'assumptions', 'counterexample', 'evidence',
                 'uncertainty', 'status', 'author'}


class Unavailable(ValueError):
    def __init__(self):
        super().__init__('Unavailable in this scope')


class Conflict(ValueError):
    pass


def _text(value, limit=256):
    if not isinstance(value, str) or not value.strip() or len(value.encode()) > limit or '\x00' in value:
        raise ValueError('Invalid bounded text')
    return value


def _integer(n, minimum=1):
    if type(n) is not int or not minimum <= n <= MAX_INT:
        raise ValueError('Invalid integer')
    return n


def _next(n):
    return _integer(n + 1)


def _person(label):
    if not isinstance(label, str) or not re.fullmatch(r'A-[0-9]{4,19}', label):
        raise Unavailable()
    n = int(label[2:])
    if not 0 < n <= MAX_INT or label != f'A-{n:04d}':
        raise Unavailable()
    return n


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value):
        raise ValueError('Invalid SHA-256 digest')
    return value


def _pin(value):
    if not isinstance(value, dict) or set(value) != {'ref', 'edition', 'digest'}:
        raise ValueError('Expected a pinned reference')
    return {'ref': _text(value['ref']), 'edition': _text(value['edition']), 'digest': _hash(value['digest'])}


def _subject(access):
    return {k: _integer(getattr(access, k)) if k == 'activation' else _text(getattr(access, k))
            for k in SUBJECT_FIELDS}


def _require(access, action, **scope):
    if access.allows(action, **scope) is not True:
        raise Unavailable()


def _safe(path, excluded):
    p = Path(os.path.abspath(path))
    if any(p == root or root in p.parents for root in excluded):
        raise Unavailable()
    if any(part.is_symlink() for part in (*reversed(p.parents), p)):
        raise Unavailable()
    return p


TABLES = (
    'CREATE TABLE namespace (workspace TEXT PRIMARY KEY, catalogue TEXT UNIQUE NOT NULL, root TEXT NOT NULL, next_a INTEGER NOT NULL CHECK(next_a>0), epoch INTEGER NOT NULL CHECK(epoch>=0))',
    'CREATE TABLE individual (a INTEGER PRIMARY KEY CHECK(a>0), edition INTEGER NOT NULL CHECK(edition>0), next_n INTEGER NOT NULL CHECK(next_n>0), retired INTEGER NOT NULL CHECK(retired IN (0,1)))',
    'CREATE TABLE edition (a INTEGER NOT NULL REFERENCES individual, e INTEGER NOT NULL CHECK(e>0), foundation TEXT NOT NULL, topic TEXT NOT NULL, description TEXT NOT NULL, review TEXT NOT NULL, PRIMARY KEY(a,e))',
    'CREATE TABLE membership (a INTEGER NOT NULL REFERENCES individual, profile TEXT NOT NULL, rev INTEGER NOT NULL CHECK(rev>0), active INTEGER NOT NULL CHECK(active IN (0,1)), PRIMARY KEY(a,profile))',
    'CREATE INDEX profile_roster ON membership(profile,active,a)',
    'CREATE TABLE membership_event (a INTEGER NOT NULL, profile TEXT NOT NULL, rev INTEGER NOT NULL, active INTEGER NOT NULL, actor TEXT NOT NULL, decision TEXT NOT NULL, PRIMARY KEY(a,profile,rev), FOREIGN KEY(a,profile) REFERENCES membership(a,profile))',
    'CREATE TABLE invocation (handle TEXT PRIMARY KEY, a INTEGER NOT NULL, n INTEGER NOT NULL CHECK(n>0), e INTEGER NOT NULL, subject TEXT NOT NULL, binding TEXT UNIQUE NOT NULL, task TEXT NOT NULL, selection TEXT NOT NULL, generation INTEGER NOT NULL CHECK(generation>0), state TEXT NOT NULL CHECK(state IN (\'PREPARED\',\'SUBMITTING\',\'ACTIVE\',\'PARKED\',\'IDLE\',\'DONE\')), UNIQUE(a,n), FOREIGN KEY(a,e) REFERENCES edition(a,e))',
    'CREATE TABLE delivery (handle TEXT NOT NULL REFERENCES invocation, generation INTEGER NOT NULL, packet TEXT NOT NULL, runtime TEXT, PRIMARY KEY(handle,generation), UNIQUE(runtime))',
    'CREATE TABLE completion (handle TEXT NOT NULL REFERENCES invocation, generation INTEGER NOT NULL, outcome TEXT NOT NULL, proof TEXT NOT NULL, PRIMARY KEY(handle,generation))',
    'CREATE TABLE method (a INTEGER NOT NULL, e INTEGER NOT NULL, entry TEXT NOT NULL, target TEXT NOT NULL, pin TEXT NOT NULL, handle TEXT NOT NULL, generation INTEGER NOT NULL, candidate TEXT NOT NULL, PRIMARY KEY(a,e,entry,target), UNIQUE(handle,generation,candidate,target), FOREIGN KEY(a,e) REFERENCES edition(a,e), FOREIGN KEY(handle,generation) REFERENCES completion(handle,generation))',
    'CREATE INDEX method_selection ON method(a,target,entry,e)',
    'CREATE TABLE operation (principal TEXT NOT NULL, key TEXT NOT NULL, request TEXT NOT NULL, effect TEXT NOT NULL, PRIMARY KEY(principal,key))',
    'CREATE TABLE fence.anchor (workspace TEXT PRIMARY KEY, catalogue TEXT NOT NULL, device TEXT NOT NULL, inode TEXT NOT NULL, epoch INTEGER NOT NULL CHECK(epoch>=0))',
)


class AffiliationStore:
    """Owner API. A protected config pins root, workspace, catalogue and exclusions."""
    @classmethod
    def initialize(cls, root, workspace, catalogue, *, excluded=()):
        return cls(root, workspace, catalogue, excluded=excluded, _initialize=True)

    def __init__(self, root, workspace, catalogue, *, excluded=(), _initialize=False):
        self.workspace, self.catalogue = _text(workspace), _text(catalogue)
        excluded = tuple(Path(os.path.abspath(p)) for p in excluded)
        self.root = _safe(root, excluded)
        package = Path(__file__).resolve().parents[1]
        if self.root == package or package in self.root.parents:
            raise ValueError('Use a consumer-owned record directory')
        self.global_path = _safe(self.root / 'index.sqlite3', excluded)
        self.path = _safe(self.root / 'affiliations.sqlite3', excluded)
        fence = _safe(self.root / 'affiliations-fence.sqlite3', excluded)
        for path in (self.global_path, self.path, fence):
            for suffix in ('-wal', '-shm', '-journal'):
                _safe(str(path) + suffix, excluded)
        self._global_contract()
        if _initialize:
            for p in (self.path, fence):
                # Leave incomplete initialization for an owner to reconcile.
                fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
        if not all(p.is_file() for p in (self.path, fence)):
            raise ValueError('Catalogue unavailable; reconcile with the owner')
        self.db = sqlite3.connect(self.path.as_uri() + '?mode=rw', uri=True, isolation_level=None, timeout=15)
        self.db.row_factory = sqlite3.Row
        try:
            self.db.execute('ATTACH DATABASE ? AS fence', (fence.as_uri() + '?mode=rw',))
            self.db.execute('PRAGMA foreign_keys=ON')
            for alias in ('main', 'fence'):
                if self.db.execute(f'PRAGMA {alias}.journal_mode').fetchone()[0] != 'delete':
                    raise ValueError('Recovery requires rollback journals')
                self.db.execute(f'PRAGMA {alias}.synchronous=FULL')
            if _initialize:
                with self._transaction(initial=True):
                    for statement in TABLES:
                        self.db.execute(statement)
                    for alias, app in (('main', APP), ('fence', FENCE)):
                        self.db.execute(f'PRAGMA {alias}.application_id={app}')
                        self.db.execute(f'PRAGMA {alias}.user_version={VERSION}')
                    self.db.execute('INSERT INTO namespace VALUES (?,?,?,1,0)', (workspace,catalogue,str(self.root)))
                    stat = self.path.stat()
                    self.db.execute('INSERT INTO fence.anchor VALUES (?,?,?,?,0)', (workspace,catalogue,str(stat.st_dev),str(stat.st_ino)))
            with self._transaction(write=False):
                pass
        except BaseException:
            self.db.close()
            raise

    @contextmanager
    def _global(self):
        if not self.global_path.is_file():
            raise Unavailable()
        db = sqlite3.connect(self.global_path.as_uri() + '?mode=ro', uri=True)
        try:
            yield db
        finally:
            db.close()

    def _global_contract(self):
        required = {'masters': ('name','version','next_id','document'), 'editions': ('name','version','document')}
        with self._global() as db:
            if db.execute('PRAGMA user_version').fetchone()[0] != 1:
                raise ValueError('Unsupported Global store')
            for name, columns in required.items():
                if tuple(row[1] for row in db.execute(f'PRAGMA table_info({name})')) != columns:
                    raise ValueError('Unsupported Global store')

    def _foundation(self, name, version):
        name_field(name)
        _integer(version)
        with self._global() as db:
            row = db.execute('SELECT document FROM editions WHERE name=? AND version=?', (name,version)).fetchone()
        if row is None:
            raise Unavailable()
        doc = json.loads(row[0])
        if (doc['name'], doc['version'], doc['schema']) != (name, version, SCHEMA):
            raise Unavailable()
        validate_persona(doc['persona'])
        return doc

    @contextmanager
    def _transaction(self, *, write=True, initial=False):
        self.db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        try:
            if not initial:
                for alias, app in (('main', APP), ('fence', FENCE)):
                    if (self.db.execute(f'PRAGMA {alias}.application_id').fetchone()[0] != app or
                            self.db.execute(f'PRAGMA {alias}.user_version').fetchone()[0] != VERSION):
                        raise ValueError('Unsupported affiliation catalogue')
                row = self.db.execute('SELECT workspace,catalogue,root,epoch FROM namespace').fetchone()
                guard = self.db.execute('SELECT workspace,catalogue,device,inode,epoch FROM fence.anchor').fetchone()
                stat = self.path.stat()
                expected = (self.workspace,self.catalogue)
                if (row is None or guard is None or tuple(row[:3]) != (*expected,str(self.root)) or
                        tuple(guard) != (*expected,str(stat.st_dev),str(stat.st_ino),row['epoch'])):
                    raise ValueError('Namespace or high-water fence mismatch; owner reconciliation required')
            yield
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise

    def close(self):
        self.db.close()

    @contextmanager
    def _guard(self, access):
        with access.guard():
            if access.workspace != self.workspace:
                raise Unavailable()
            yield

    def _change(self, access, key, action, payload, check, apply):
        _text(key)
        subject = _subject(access)
        request = digest([self.workspace,self.catalogue,subject,action,payload])
        with self._guard(access), self._transaction():
            check()
            row = self.db.execute('SELECT request,effect FROM operation WHERE principal=? AND key=?',
                                  (subject['principal'],key)).fetchone()
            if row is not None:
                if row['request'] != request:
                    raise Conflict('Operation key already used')
                effect = json.loads(row['effect'])
                if action != 'complete':
                    _require(access, 'receipt', action_name=action, effect=effect)
                return effect
            effect = apply()
            if action != 'complete':
                _require(access, 'receipt', action_name=action, effect=effect)
            self.db.execute('INSERT INTO operation VALUES (?,?,?,?)', (subject['principal'],key,request,encoded(effect)))
            self._advance()
            return effect

    def _individual(self, label):
        row = self.db.execute('SELECT * FROM individual WHERE a=? AND retired=0', (_person(label),)).fetchone()
        if row is None:
            raise Unavailable()
        return row

    def _current(self, person):
        return self.db.execute('SELECT * FROM edition WHERE a=? AND e=?', (person['a'],person['edition'])).fetchone()

    def _edition(self, a, e, foundation, topic, description, review):
        self.db.execute('INSERT INTO edition VALUES (?,?,?,?,?,?)',
                        (a,e,encoded(foundation),_text(topic,1024),_text(description,1024),_text(review)))

    def create(self, access, key, foundation, version, topic, description, review):
        spec = dict(foundation=foundation,version=version,topic=topic,description=description,review=review)
        def check():
            _require(access, 'create', **spec)
            _require(access, 'foundation', name=foundation, version=version)
        def apply():
            doc = self._foundation(foundation, version)
            a = self.db.execute('SELECT next_a FROM namespace').fetchone()[0]
            self.db.execute('UPDATE namespace SET next_a=?', (_next(a),))
            self.db.execute('INSERT INTO individual VALUES (?,1,1,0)', (a,))
            self._edition(a, 1, [foundation,version,digest(doc)], topic, description, review)
            return {'individual':f'A-{a:04d}', 'edition':1}
        return self._change(access,key,'create',spec,check,apply)

    def revise(self, access, key, individual, expected, version, topic, description, review):
        """A foundation revision requires a new review. Prior method dependencies need reacceptance."""
        spec = dict(individual=individual,expected=_integer(expected),version=_integer(version),topic=topic,
                    description=description,review=review)
        def check():
            _require(access, 'revise', **spec)
        def apply():
            person = self._individual(individual)
            self._base(person,expected)
            foundation = json.loads(self._current(person)['foundation'])
            _require(access, 'foundation', name=foundation[0],version=version)
            doc = self._foundation(foundation[0],version)
            e = _next(expected)
            self._edition(person['a'],e,[foundation[0],version,digest(doc)],topic,description,review)
            self.db.execute('UPDATE individual SET edition=? WHERE a=?', (e,person['a']))
            return {'individual':individual,'edition':e}
        return self._change(access,key,'revise',spec,check,apply)

    @staticmethod
    def _base(person, expected):
        if person['edition'] != expected:
            raise Conflict('Review the current edition')

    def membership(self, access, key, individual, active, expected, decision):
        if type(active) is not bool:
            raise ValueError('Expected membership state')
        spec = dict(individual=individual,profile=access.profile,active=active,expected=_integer(expected,0),decision=_text(decision))
        def check():
            _require(access, 'profile', profile=access.profile)
            if active:
                _require(access, 'manage-member', **spec)
                _require(access, 'enrol-member', **spec)
            elif not any(access.allows(action, **spec) is True for action in ('withdraw-member','remove-member')):
                raise Unavailable()
        def apply():
            a = self._individual(individual)['a']
            edge = self.db.execute('SELECT rev,active FROM membership WHERE a=? AND profile=?',(a,access.profile)).fetchone()
            if (edge['rev'] if edge else 0) != expected or bool(edge and edge['active']) == active:
                raise Conflict('Review current membership')
            rev = _next(expected)
            self.db.execute('INSERT INTO membership VALUES (?,?,?,?) ON CONFLICT(a,profile) DO UPDATE SET rev=excluded.rev,active=excluded.active',
                            (a,access.profile,rev,active))
            self.db.execute('INSERT INTO membership_event VALUES (?,?,?,?,?,?)', (a,access.profile,rev,active,access.principal,decision))
            return {'individual':individual,'revision':rev,'active':active}
        return self._change(access,key,'membership',spec,check,apply)

    def _member(self, access, label):
        a = self._individual(label)['a']
        _require(access,'profile',profile=access.profile)
        edge = self.db.execute('SELECT rev FROM membership WHERE a=? AND profile=? AND active=1', (a,access.profile)).fetchone()
        if edge is None:
            raise Unavailable()
        return edge['rev']

    def _preferences(self, profile):
        present = self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='profile_preference'").fetchone()
        row = self.db.execute('SELECT rev, default_person, labels FROM profile_preference WHERE profile=?',
                              (profile,)).fetchone() if present else None
        return ({'revision':row['rev'], 'default':row['default_person'], 'labels':json.loads(row['labels'])}
                if row else {'revision':0, 'default':None, 'labels':{}})

    def preferences(self, access):
        with self._guard(access), self._transaction(write=False):
            _require(access, 'profile', profile=access.profile)
            _require(access, 'affiliation-preferences', profile=access.profile)
            data = self._preferences(access.profile)
            default = data['default']
            if default is not None:
                try:
                    _require(access, 'discover', individual=default)
                    self._member(access, default)
                except Unavailable:
                    data.update(default=None, default_unavailable=True)
            data['labels'] = {individual:label for individual,label in data['labels'].items()
                              if access.allows('discover', individual=individual) is True}
            return data

    def set_preferences(self, access, key, expected, default, labels, decision):
        if type(labels) is not dict or len(labels) > 32:
            raise ValueError('A bounded local label list is required')
        updates = {individual:_text(label, 120) for individual,label in labels.items()}
        spec = dict(profile=access.profile, expected=_integer(expected, 0), default=default, labels=updates,
                    decision=_text(decision))

        def check():
            _require(access, 'profile', profile=access.profile)
            _require(access, 'set-affiliation-preferences', **spec)
            individuals = set(updates) | ({default} if default is not None else set())
            for individual in individuals:
                _require(access, 'discover', individual=individual)
                self._member(access, individual)

        def apply():
            current = self._preferences(access.profile)
            if current['revision'] != expected:
                raise Conflict('Review current Profile affiliation preferences')
            revision = _next(expected)
            self.db.execute('CREATE TABLE IF NOT EXISTS profile_preference '
                            '(profile TEXT PRIMARY KEY, rev INTEGER NOT NULL, default_person TEXT, labels TEXT NOT NULL)')
            self.db.execute('INSERT INTO profile_preference VALUES (?,?,?,?) '
                            'ON CONFLICT(profile) DO UPDATE SET rev=excluded.rev, '
                            'default_person=excluded.default_person, labels=excluded.labels',
                            (access.profile, revision, default, encoded(updates)))
            return {'revision':revision, 'default':default, 'labels':updates}

        return self._change(access, key, 'affiliation-preferences', spec, check, apply)

    def roster(self, access, *, directory=False, search='', limit=100, membership_revision=False):
        _subject(access)
        if type(limit) is not int or not 1 <= limit <= 256 or not isinstance(search,str) or len(search)>128:
            raise ValueError('Invalid roster bounds')
        result = []
        with self._guard(access), self._transaction(write=False):
            if membership_revision:
                _require(access, 'membership-revision', profile=access.profile)
                if directory:
                    raise Unavailable()
            _require(access,'directory' if directory else 'roster',profile=access.profile)
            _require(access,'profile',profile=access.profile)
            labels = self._preferences(access.profile)['labels'] if not directory else {}
            sql = ('SELECT DISTINCT i.a,e.foundation,e.topic,e.description FROM individual i JOIN edition e ON i.a=e.a AND i.edition=e.e '
                   'JOIN membership m ON i.a=m.a WHERE i.retired=0 AND m.active=1 ')
            rows = self.db.execute(sql + ('' if directory else 'AND m.profile=? ') + 'ORDER BY i.a', () if directory else (access.profile,))
            for row in rows:
                label = f"A-{row['a']:04d}"
                if access.allows('discover', individual=label) is not True:
                    continue
                if directory and not any(m[0]==access.profile or access.allows('discover-edge',individual=label,profile=m[0]) is True
                        for m in self.db.execute('SELECT profile FROM membership WHERE a=? AND active=1',(row['a'],))):
                    continue
                visible = {'individual':label}
                if label in labels and access.allows('field', individual=label, field='local_label') is True:
                    visible['local_label'] = labels[label]
                if membership_revision:
                    visible['revision'] = self._member(access, label)
                for field in ('foundation','topic','description'):
                    if access.allows('field', individual=label, field=field) is True:
                        visible[field] = json.loads(row[field])[0] if field=='foundation' else row[field]
                profiles = [m[0] for m in self.db.execute('SELECT profile FROM membership WHERE a=? AND active=1 ORDER BY profile',(row['a'],))
                            if access.allows('affiliation-field',individual=label,profile=m[0]) is True]
                if profiles:
                    visible['affiliations'] = profiles
                if search.casefold() in ' '.join(map(str,visible.values())).casefold():
                    result.append(visible)
                    if len(result) == limit:
                        break
        return result

    def retire(self, access, key, individual, expected, review):
        spec = dict(individual=individual,expected=_integer(expected),review=_text(review))
        def check():
            _require(access,'retire',**spec)
        def apply():
            person = self._individual(individual)
            self._base(person,expected)
            if self.db.execute('SELECT 1 FROM membership WHERE a=? AND active=1',(person['a'],)).fetchone():
                raise Conflict('Settle active memberships first')
            self.db.execute('UPDATE individual SET retired=1 WHERE a=?',(person['a'],))
            return {'individual':individual,'retired':True}
        return self._change(access,key,'retire',spec,check,apply)

    def _bound_instance(self, access, handle, generation):
        _text(handle)
        row = self.db.execute('SELECT * FROM invocation WHERE handle=? AND subject=? AND generation=?',
                              (handle,encoded(_subject(access)),_integer(generation))).fetchone()
        if row is None:
            raise Unavailable()
        return row

    def _admit_instance(self, access, row):
        label = f"A-{row['a']:04d}"
        current = self._member(access, label)
        # Earlier catalogues did not capture the edge revision at assignment.
        # Revision one is provable without any intervening offboarding. Later
        # ambiguous histories keep their original receipts and can be settled.
        bound = json.loads(row['selection']).get('membership_revision', 1)
        if type(bound) is not int or current != bound:
            raise Unavailable()
        _require(access,'assignment',individual=label,task=row['task'])
        return row

    def _instance(self, access, handle, generation):
        return self._admit_instance(access, self._bound_instance(access, handle, generation))

    def _read_section(self, access, pin, purpose):
        _require(access,'section',pin=pin,purpose=purpose)
        body = access.section(pin, purpose=purpose)
        if (not isinstance(body,dict) or not isinstance(body.get('text'),str) or not body['text'].strip()
                or len(encoded(body).encode()) > MAX_SECTION or digest(body) != pin['digest']):
            raise Unavailable()
        if purpose=='method' and any(not isinstance(body.get(k),str) or not body[k].strip() for k in METHOD_FIELDS):
            raise Unavailable()
        return body

    def _packet(self, access, row):
        label = f"A-{row['a']:04d}"
        sel = json.loads(row['selection'])
        foundation = json.loads(self.db.execute('SELECT foundation FROM edition WHERE a=? AND e=?',
                                                 (row['a'],row['e'])).fetchone()[0])
        name,version,expected = foundation
        _require(access,'foundation',name=name,version=version)
        _require(access,'context',individual=label,task=row['task'])
        doc = self._foundation(name,version)
        if digest(doc) != expected:
            raise Unavailable()
        # Global advisory lessons are separately owned. The complete persona and its limits are mandatory.
        packet = {'task':row['task'], 'foundation':{k:doc[k] for k in ('name','version','persona','authority')},
                  'sections':[], 'methods':[]}
        required = access.requirements(row['task'])
        if not isinstance(required,(list,tuple)) or len(required) + len(sel['sections']) > MAX_SECTIONS:
            raise Unavailable()
        seen = set()
        for ref in (*required,*sel['sections']):
            pin = _pin(ref)
            if encoded(pin) not in seen:
                packet['sections'].append(self._read_section(access,pin,'required'))
                seen.add(encoded(pin))
        # Only selected keys for this target and edition are probed. A changed foundation
        # invalidates inherited methods until individually reviewed again for that foundation.
        for entry in sel['methods']:
            item = self.db.execute('SELECT m.pin,m.handle,m.generation,m.candidate,e.foundation FROM method m '
                'JOIN edition e ON e.a=m.a AND e.e=m.e WHERE m.a=? AND m.e<=? AND m.entry=? AND m.target=? '
                'ORDER BY m.e DESC LIMIT 1',(row['a'],row['e'],entry,access.profile)).fetchone()
            if not item or json.loads(item['foundation']) != foundation:
                continue
            pin = json.loads(item['pin'])
            scope = dict(individual=label,entry=entry,pin=pin,target=access.profile,
                         handle=item['handle'],generation=item['generation'],candidate=item['candidate'])
            if not all(access.allows(a,**scope) is True for a in ('reuse-source','reuse-destination')):
                continue
            try:
                body = self._read_section(access,pin,'method')
            except Unavailable:
                continue
            if encoded(pin) not in seen:
                packet['methods'].append(body)
                seen.add(encoded(pin))
        size = len(encoded(packet).encode())
        if size > min(_integer(access.byte_limit),MAX_PACKET):
            raise Unavailable()
        return {**packet,'bytes':size,'digest':digest(packet)}

    def assign(self, access, operation_key, individual, task, *, sections=(), methods=None):
        task = _text(task,8192)
        if not isinstance(sections,(list,tuple)) or len(sections)>MAX_SECTIONS:
            raise ValueError('Too many sections')
        selected = [_pin(ref) for ref in sections]
        if methods is not None and (not isinstance(methods,(list,tuple)) or len(methods)>MAX_SECTIONS):
            raise ValueError('Too many methods')
        explicit = None if methods is None else list(dict.fromkeys(_text(k) for k in methods))
        spec = dict(individual=individual,task=task,sections=selected,methods=explicit)
        binding = encoded([access.profile,access.activation,access.sub,access.destination])
        def check():
            self._member(access,individual)
            previous = self.db.execute('SELECT * FROM invocation WHERE binding=? AND subject=?',
                                       (binding,encoded(_subject(access)))).fetchone()
            if previous is not None:
                self._admit_instance(access,previous)
            _require(access,'assignment',individual=individual,task=task)
        def apply():
            person = self._individual(individual)
            a,n,e = person['a'],person['next_n'],person['edition']
            keys = access.select_methods(task, individual, MAX_SECTIONS) if explicit is None else explicit
            if not isinstance(keys,(tuple,list)) or len(keys)>MAX_SECTIONS:
                raise Unavailable()
            sel = {'sections':selected,'methods':list(dict.fromkeys(_text(k) for k in keys)),
                   'membership_revision':self._member(access,individual)}
            handle = uuid.uuid4().hex
            if self.db.execute('SELECT 1 FROM invocation WHERE binding=?',(binding,)).fetchone():
                raise Conflict('A fresh independent Sub is required')
            self.db.execute('INSERT INTO invocation VALUES (?,?,?,?,?,?,?,?,1,?)',
                (handle,a,n,e,encoded(_subject(access)),binding,task,encoded(sel),'PREPARED'))
            self.db.execute('UPDATE individual SET next_n=? WHERE a=?',(_next(n),a))
            self._packet(access,self._instance(access,handle,1))
            return {'assignment':handle,'generation':1,'state':'PREPARED'}
        return self._change(access,operation_key,'assign',spec,check,apply)

    def context(self, access, assignment, generation):
        with self._guard(access), self._transaction(write=False):
            row = self._instance(access,assignment,generation)
            if row['state'] not in ('PREPARED','SUBMITTING','ACTIVE'):
                raise Unavailable()
            return self._current_packet(access,row)

    def authorize_retired_result(self, access, assignment, generation):
        """Recheck current membership and disclosure without reopening a finished assignment."""
        with self._guard(access), self._transaction(write=False):
            row = self._instance(access, assignment, generation)
            if row['state'] != 'DONE':
                raise Unavailable()
            delivered = self.db.execute('SELECT packet, runtime FROM delivery WHERE handle=? AND generation=?',
                                        (row['handle'], row['generation'])).fetchone()
            if not delivered or not delivered['runtime'] or delivered['packet'] != self._packet(access, row)['digest']:
                raise Unavailable()

    def _current_packet(self, access, row):
        packet = self._packet(access,row)
        if row['state']=='ACTIVE':
            previous = self.db.execute('SELECT packet FROM delivery WHERE handle=? AND generation=?',
                                       (row['handle'],row['generation'])).fetchone()
            if not previous or previous[0] != packet['digest']:
                raise Unavailable()  # a fresh native context is required
        return packet

    def effect(self, access, assignment, generation, send):
        """Run a currently admitted ACTIVE-turn handoff under the owner and membership fences."""
        with self._guard(access), self._transaction():
            row = self._instance(access,assignment,generation)
            if row['state'] != 'ACTIVE':
                raise Unavailable()
            _require(access,'dispatch',assignment=assignment,generation=generation)
            return send(self._current_packet(access,row))

    def status(self, access, assignment, generation):
        with self._guard(access), self._transaction(write=False):
            row = self._instance(access,assignment,generation)
            _require(access,'status',assignment=assignment,generation=generation)
            result = {'assignment':assignment,'generation':generation,'state':row['state']}
            if row['state'] == 'DONE' and not self.db.execute(
                    'SELECT 1 FROM completion WHERE handle=? AND generation=?',(assignment,generation)).fetchone():
                result['disposition'] = 'never_dispatched'
            if access.allows('ordinal',assignment=assignment) is True:
                result['ordinal'] = f"A-{row['a']:04d}/{row['n']:04d}"
            if access.allows('runtime-field',assignment=assignment) is True:
                d = self.db.execute('SELECT runtime FROM delivery WHERE handle=? AND generation=?',(assignment,generation)).fetchone()
                if d and d[0]:
                    result['runtime'] = d[0]
            return result

    def dispatch(self, access, key, assignment, generation, send):
        """Submit once. A crash/unknown native result leaves a durable SUBMITTING intent.

        send(packet) must be a short trusted transport submission. It verifies the actual
        accepted input and returns {runtime, digest}, or raises. No model-generation wait.
        """
        spec = dict(assignment=assignment,generation=_integer(generation))
        fresh = False
        def check():
            self._instance(access,assignment,generation)
            _require(access,'dispatch',**spec)
        def apply():
            nonlocal fresh
            row = self._instance(access,assignment,generation)
            if row['state'] != 'PREPARED':
                raise Conflict('Consult the original dispatch operation')
            packet = self._packet(access,row)
            self.db.execute('INSERT INTO delivery VALUES (?,?,?,NULL)',(assignment,generation,packet['digest']))
            self.db.execute("UPDATE invocation SET state='SUBMITTING' WHERE handle=?",(assignment,))
            fresh = True
            return spec
        self._change(access,key,'dispatch',spec,check,apply)
        if fresh:
            with self._guard(access), self._transaction():
                check()
                row = self._instance(access,assignment,generation)
                if row['state'] != 'SUBMITTING':
                    raise Conflict('Dispatch disposition changed')
                packet = self._packet(access,row)
                saved = self.db.execute('SELECT packet FROM delivery WHERE handle=? AND generation=?',(assignment,generation)).fetchone()[0]
                if packet['digest'] != saved:
                    raise Conflict('Context changed before dispatch')
                # Current authority stays guarded through the actual handoff. No dispatch on a replay.
                receipt = send(packet)
                if not isinstance(receipt,dict) or receipt.get('digest') != saved:
                    raise Unavailable()
                self._accept_delivery(assignment,generation,_text(receipt.get('runtime')))
                self._advance()
        return self.status(access,assignment,generation)

    def _advance(self):
        self.db.execute('UPDATE namespace SET epoch=epoch+1')
        self.db.execute('UPDATE fence.anchor SET epoch=epoch+1')

    def _accept_delivery(self, handle, generation, runtime):
        self.db.execute('UPDATE delivery SET runtime=? WHERE handle=? AND generation=? AND runtime IS NULL',
                        (runtime,handle,generation))
        self.db.execute("UPDATE invocation SET state='ACTIVE' WHERE handle=?",(handle,))

    def observe(self, access, operation_key, assignment, generation, runtime, delivered_digest):
        spec = dict(assignment=assignment,generation=_integer(generation),runtime=_text(runtime),digest=_hash(delivered_digest))
        def check():
            self._instance(access,assignment,generation)
            _require(access,'verify-delivery',**spec)
        def apply():
            row = self._instance(access,assignment,generation)
            receipt = self.db.execute('SELECT packet,runtime FROM delivery WHERE handle=? AND generation=?',(assignment,generation)).fetchone()
            if not receipt or receipt['packet'] != delivered_digest or row['state'] != 'SUBMITTING':
                raise Conflict('Reconcile with the accepted native input')
            self._accept_delivery(assignment,generation,runtime)
            return {'assignment':assignment,'generation':generation,'state':'ACTIVE'}
        return self._change(access,operation_key,'observe',spec,check,apply)

    def checkpoint(self, access, key, assignment, generation, state, proof):
        if state not in ('IDLE','PARKED'):
            raise ValueError('Invalid checkpoint')
        spec = dict(assignment=assignment,generation=_integer(generation),state=state,proof=_text(proof))
        def check():
            self._instance(access,assignment,generation)
            _require(access,'checkpoint',**spec)
        def apply():
            if self._instance(access,assignment,generation)['state'] not in ('ACTIVE','PREPARED','IDLE','PARKED'):
                raise Conflict('Reconcile the current assignment first')
            self.db.execute('UPDATE invocation SET state=? WHERE handle=?',(state,assignment))
            return {'assignment':assignment,'generation':generation,'state':state}
        return self._change(access,key,'checkpoint',spec,check,apply)

    def resume(self, access, key, assignment, generation):
        spec = dict(assignment=assignment,generation=_integer(generation))
        def check():
            # Exact original binding survives a replay after the generation changed.
            _require(access,'resume',**spec)
            row = self.db.execute('SELECT * FROM invocation WHERE handle=? AND subject=?',(assignment,encoded(_subject(access)))).fetchone()
            if not row:
                raise Unavailable()
            self._admit_instance(access,row)
        def apply():
            row = self._instance(access,assignment,generation)
            if row['state'] not in ('DONE','IDLE','PARKED'):
                raise Conflict('Assignment is already open')
            self._packet(access,row)
            new = _next(generation)
            self.db.execute("UPDATE invocation SET generation=?, state='PREPARED' WHERE handle=?",(new,assignment))
            return {'assignment':assignment,'generation':new,'state':'PREPARED'}
        return self._change(access,key,'resume',spec,check,apply)

    def complete(self, access, key, assignment, generation, outcome, proof):
        spec = dict(assignment=assignment,generation=_integer(generation),outcome=_pin(outcome),proof=_text(proof))
        def check():
            self._bound_instance(access,assignment,generation)
            _require(access,'complete',**spec)
        def apply():
            state = self._bound_instance(access,assignment,generation)['state']
            result = {'assignment':assignment,'generation':generation,'state':'DONE'}
            if state == 'PREPARED':
                delivered = self.db.execute('SELECT 1 FROM delivery WHERE handle=? AND generation=?',
                                            (assignment,generation)).fetchone()
                if delivered is not None:
                    raise Conflict('A recorded delivery requires reconciliation')
                result['disposition'] = 'never_dispatched'
            elif state == 'ACTIVE':
                self.db.execute('INSERT INTO completion VALUES (?,?,?,?)',(assignment,generation,encoded(outcome),proof))
            else:
                raise Conflict('Resolve the current assignment generation before completion')
            self.db.execute("UPDATE invocation SET state='DONE' WHERE handle=?",(assignment,))
            return result
        return self._change(access,key,'complete',spec,check,apply)

    def settlement(self, access, key, assignment, generation, outcome, proof):
        """Return the exact committed close under the current event-specific grant."""
        spec = dict(assignment=assignment,generation=_integer(generation),outcome=_pin(outcome),proof=_text(proof))
        with self._guard(access), self._transaction(write=False):
            _require(access,'complete',**spec)
            row = self._bound_instance(access,assignment,generation)
            request = digest([self.workspace,self.catalogue,_subject(access),'complete',spec])
            receipt = self.db.execute('SELECT effect FROM operation WHERE principal=? AND key=? AND request=?',
                                      (access.principal,_text(key),request)).fetchone()
            if row['state'] != 'DONE' or receipt is None:
                raise Unavailable()
            effect = json.loads(receipt['effect'])
            if (effect.get('assignment'),effect.get('generation'),effect.get('state')) != (assignment,generation,'DONE'):
                raise Unavailable()
            return effect

    def accept(self, access, key, individual, expected, assignment, generation, candidate, entry, pin, review, *, target=None):
        """Accept only the named verified slice, under source release and receiving review."""
        target = _text(target if target is not None else access.profile)
        spec = dict(individual=individual,expected=_integer(expected),assignment=assignment,generation=_integer(generation),
                    candidate=_text(candidate),entry=_text(entry),pin=_pin(pin),review=_text(review),target=target)
        def check():
            person = self._individual(individual)
            r = self.db.execute('SELECT i.a,i.generation,i.state,i.subject,c.outcome,c.proof FROM invocation i JOIN completion c '
                'ON i.handle=c.handle AND i.generation=c.generation WHERE i.handle=? AND i.generation=? AND i.state=\'DONE\' ',(assignment,generation)).fetchone()
            if r is None or r['a'] != person['a']:
                raise Unavailable()
            if not self.db.execute('SELECT 1 FROM membership WHERE a=? AND profile=? AND active=1',(person['a'],target)).fetchone():
                raise Unavailable()
            scope = {**spec,'source':json.loads(r['subject'])['profile'],'outcome':json.loads(r['outcome']),'proof':r['proof']}
            for authority in ('release-candidate','accept-destination','review-index'):
                _require(access,authority,**scope)
        def apply():
            person = self._individual(individual)
            self._base(person,expected)
            self._read_section(access,pin,'method')
            prior = self._current(person)
            e = _next(expected)
            self._edition(person['a'],e,json.loads(prior['foundation']),prior['topic'],prior['description'],review)
            self.db.execute('INSERT INTO method VALUES (?,?,?,?,?,?,?,?)', (person['a'],e,entry,target,encoded(pin),assignment,generation,candidate))
            self.db.execute('UPDATE individual SET edition=? WHERE a=?',(e,person['a']))
            return {'individual':individual,'edition':e}
        return self._change(access,key,'accept',spec,check,apply)

# These decisions attest a specific event. A blanket permission cannot be evidence of it.
EXACT_PROOF = {'verify-delivery':{'assignment','generation','runtime','digest'},
               'complete':{'assignment','generation','outcome','proof'},
               'release-candidate':{'assignment','generation','candidate','pin','target','outcome','proof'},
               'accept-destination':{'individual','expected','candidate','pin','target','review'},
               'review-index':{'individual','expected','assignment','generation','candidate','pin','target','review'}}


def _read_file(path, *, limit=1048576, private=True):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        m = os.fstat(fd)
        if (not stat.S_ISREG(m.st_mode) or m.st_size > limit or
                (private and (m.st_uid not in (0,os.geteuid()) or m.st_mode & 0o077))):
            raise Unavailable()
        raw = f.read(limit+1)
    if len(raw)>limit:
        raise Unavailable()
    return raw


class OperatorAccess:
    """Finite POSIX operator policy. Never expose this object or its config to a client.

    All writers of this policy/source scope honor the sibling .lock file exclusively.
    The endpoint holds the outer Session/binding fence for the actual operation.
    """
    def __init__(self, path, workspace, subject):
        self.path = _safe(path,())
        self.workspace = _text(workspace)
        for k in SUBJECT_FIELDS:
            setattr(self,k,subject[k])
        self.subject = _subject(self)
        self.owner = None
        self.policy = None
        self.local_completion = None

    @contextmanager
    def guard(self):
        if self.policy is not None:
            raise RuntimeError('Nested policy guard')
        lock = _safe(str(self.path)+'.lock',())
        fd = os.open(lock, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            m = os.fstat(fd)
            if not stat.S_ISREG(m.st_mode) or m.st_mode & 0o077 or m.st_uid not in (0,os.geteuid()):
                raise Unavailable()
            fcntl.flock(fd,fcntl.LOCK_SH)
            doc = json.loads(_read_file(self.path,limit=1048576))
            if doc.get('schema') != 'wb.affiliation-policy.v1' or doc['workspace'] != self.workspace:
                raise Unavailable()
            if not isinstance(doc['excluded'],list) or not all(Path(p).is_absolute() for p in (doc['root'],*doc['excluded'])):
                raise Unavailable()
            owner = (doc['root'],self.workspace,_text(doc['catalogue']),tuple(doc['excluded']))
            if self.owner is not None and owner != self.owner:
                raise Unavailable()
            self.owner = owner
            matches = [r for r in doc['subjects'] if isinstance(r['subject'],dict)
                       and {'principal','profile','destination'} <= r['subject'].keys() <= set(SUBJECT_FIELDS)
                       and all(self.subject[k]==v for k,v in r['subject'].items())]
            if len(matches) != 1:
                raise Unavailable()
            self.policy = matches[0]
            self.byte_limit = min(_integer(self.policy['byte_limit']),MAX_PACKET)
            yield
        finally:
            self.policy = None
            os.close(fd)

    def allows(self, action, **scope):
        if self.policy is None:
            raise Unavailable()
        if action=='profile' and scope.get('profile') != self.profile:
            return False
        for grant in self.policy['grants']:
            if grant.get('action') != action:
                continue
            match = grant['match']
            if not isinstance(match,dict) or not all(k in scope and scope[k]==v for k,v in match.items()):
                continue
            if EXACT_PROOF.get(action,set()) <= match.keys():
                return True
            if action=='complete' and self.local_completion == scope:
                return True
        return False

    def attest_completion(self, assignment, generation, outcome, proof):
        """Trusted transport only, after independently verifying the frozen, settled work."""
        self.local_completion = dict(assignment=_text(assignment),generation=_integer(generation),outcome=_pin(outcome),proof=_text(proof))

    def requirements(self, task):
        return self.policy['required']

    def select_methods(self, task, individual, limit):
        result = []
        for rule in self.policy.get('select',[]):
            if (rule['individual']==individual and _text(rule['phrase']).casefold() in task.casefold()
                    and rule['entry'] not in result):
                result.append(_text(rule['entry']))
                if len(result)==limit:
                    break
        return result

    def section(self, pin, *, purpose):
        if not self.allows('section',pin=pin,purpose=purpose):
            raise Unavailable()
        source = self.policy.get('sources',{}).get(pin['ref'])
        return _pinned_section(source, pin, self.owner[3])


def _pinned_section(source, pin, excluded_paths):
    excluded = tuple(Path(os.path.abspath(p)) for p in excluded_paths)
    if not source or source['edition'] != pin['edition']:
        raise Unavailable()
    if not Path(source['path']).is_absolute():
        raise Unavailable()
    path = _safe(source['path'],excluded)
    # Bounded by source, then by the selected section and final destination packet.
    try:
        raw = _read_file(path,limit=262144,private=False).decode('utf-8')
    except (OSError,UnicodeError):
        raise Unavailable() from None
    if 'heading' in source:
        title = _text(source['heading'])
        lines = raw.splitlines(keepends=True)
        hits = [(i,len(m[1])) for i,line in enumerate(lines) if (m:=re.fullmatch(r'(\*+) (.+)',line.rstrip('\r\n'))) and m[2]==title]
        if len(hits)!=1:
            raise Unavailable()
        start,level = hits[0]
        end = next((i for i in range(start+1,len(lines)) if (m:=re.match(r'^(\*+) ',lines[i])) and len(m[1])<=level),len(lines))
        raw = ''.join(lines[start:end])
    body = {**source.get('metadata',{}),'text':raw}
    if len(encoded(body).encode())>MAX_SECTION or digest(body)!=pin['digest']:
        raise Unavailable()
    return body


@contextmanager
def affiliated_session(config_path, *, workspace, profile, activation, sub, caller, destination, principal):
    """Open a scoped owner connection inside the endpoint's independently validated binding."""
    access = OperatorAccess(config_path,workspace,dict(profile=profile,activation=activation,sub=sub,caller=caller,
                                                        destination=destination,principal=principal))
    with access.guard():
        root,ws,catalogue,excluded = access.owner
        store = AffiliationStore(root,ws,catalogue,excluded=excluded)
    try:
        yield store,access
    finally:
        store.close()


@contextmanager
def released_visit(policy_path, *, host, source, individual, provider, action="visit", origin_host=None):
    """Read an explicit source release under its policy and current membership fences.

    The caller independently authenticates the execution Profile and checks the
    destination audience. Hold this guard for a short receiving effect, never
    for the duration of a model turn. Policy writers exclusively flock the same
    permanent sibling .lock before replacing a version of this document.
    """
    if action not in ("visit", "return", "recall", "episode-write", "account-write", "experience-reuse"):
        raise Unavailable()
    path = _safe(policy_path, ())
    lock_path = _safe(str(path) + ".lock", ())
    fd = os.open(lock_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid not in (0, os.geteuid()):
            raise Unavailable()
        fcntl.flock(fd, fcntl.LOCK_SH)
        policy = json.loads(_read_file(path, limit=1048576))
        if policy.get("schema") != "wb.agent-visit-release.v1":
            raise Unavailable()
        group = policy.get("sources", {}).get(source)
        grant = (group or {}).get("individuals", {}).get(individual)
        if not isinstance(grant, dict):
            raise Unavailable()
        for key, selected in (("hosts", host), ("providers", provider)):
            values = grant.get(key)
            if (not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values)
                    or selected not in values):
                raise Unavailable()
        actions = grant.get("actions")
        aliases = {"episode-write": "return", "account-write": "return"}
        if (not isinstance(actions, list) or not all(isinstance(v, str) and v.strip() for v in actions)
                or (action not in actions and aliases.get(action) not in actions)):
            raise Unavailable()
        if origin_host is not None and origin_host != host:
            routes = grant.get("experience_routes", {})
            readers = routes.get(origin_host) if isinstance(routes, dict) and isinstance(origin_host, str) else None
            if (action != "experience-reuse" or origin_host not in grant["hosts"] or not isinstance(readers, list)
                    or not all(isinstance(name, str) and name.strip() for name in readers) or host not in readers):
                raise Unavailable()
        if (any(type(grant.get(key)) is not int or grant[key] < 1
                for key in ("membership_revision", "individual_edition"))
                or not isinstance(grant.get("sections"), list)):
            raise Unavailable()
        excluded = policy["excluded"]
        if not all(Path(p).is_absolute() for p in (policy["root"], *excluded)):
            raise Unavailable()
        store = AffiliationStore(policy["root"], policy["workspace"], policy["catalogue"], excluded=excluded)
        try:
            with store._transaction(write=False):
                person = store._individual(individual)
                edge = store.db.execute(
                    "SELECT rev FROM membership WHERE a=? AND profile=? AND active=1",
                    (person["a"], group["profile_id"]),
                ).fetchone()
                if (not edge or edge["rev"] != grant["membership_revision"]
                        or person["edition"] != grant["individual_edition"]):
                    raise Unavailable()
                edition = store._current(person)
                name, version, expected = json.loads(edition["foundation"])
                foundation = store._foundation(name, version)
                if digest(foundation) != expected or expected != grant["foundation_sha256"]:
                    raise Unavailable()
                sections = []
                for item in grant["sections"]:
                    pin = _pin(item["pin"])
                    body = _pinned_section(item["resource"], pin, excluded)
                    sections.append({"pin": pin, "body": body})
                yield {
                    "source": source, "profile_id": group["profile_id"], "individual": individual,
                    "workspace_id": store.workspace, "catalogue_id": store.catalogue,
                    "membership_revision": edge["rev"], "individual_edition": person["edition"],
                    "foundation_sha256": expected,
                    "foundation": {key: foundation[key] for key in ("name", "version", "persona", "authority")},
                    "topic": edition["topic"], "sections": sections,
                }
        finally:
            store.close()
    finally:
        os.close(fd)
