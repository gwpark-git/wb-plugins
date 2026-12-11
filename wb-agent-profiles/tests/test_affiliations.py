"""Disposable cross-owner fixtures. A short worker verifies its actual input bytes."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import uuid

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0,str(SCRIPTS))
import affiliations as af
from agent_profiles import Store, encoded, digest

WORKER = '''import hashlib,json,os,sys
p=json.load(sys.stdin)
claim=p.pop('digest'); size=p.pop('bytes')
raw=json.dumps(p,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
assert hashlib.sha256(raw).hexdigest()==claim and size==len(raw)
assert p['foundation']['persona']['limits']==['Verify units','Keep permission scope']
assert p['sections'][0]['text']=='Use the measured units.\\n'
print(json.dumps({'runtime':str(os.getpid()),'digest':claim,'methods':p['methods'],'bytes':size}))'''


class AffiliationCases(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base/'agents'
        self.global_owner = Store(self.root,create=True)
        self.addCleanup(self.global_owner.close)
        self.global_owner.create('P-Test',{'purpose':'Review units','limits':['Verify units','Keep permission scope']})
        self.ws,self.cat='ws-fixture','cat-fixture'
        self.cfg = self.base/'policy.json'
        self.lock = self.base/'policy.json.lock'
        self.lock.touch(mode=0o600)
        self.store = af.AffiliationStore.initialize(self.root,self.ws,self.cat,excluded=(self.base/'excluded',))
        self.addCleanup(self.store.close)
        self.policy={'schema':'wb.affiliation-policy.v1','root':str(self.root),'workspace':self.ws,'catalogue':self.cat,
                     'excluded':[str(self.base/'excluded')],'subjects':[]}
        self.rule,self.default_pin = self.source('instruction','Use the measured units.\n')
        for profile in ('p1','p2','p3'):
            actions = 'profile create foundation receipt revise manage-member enrol-member remove-member roster directory discover field assignment context section dispatch status ordinal runtime-field checkpoint resume complete retire reuse-source reuse-destination'
            grants = [{'action':a,'match':{}} for a in actions.split()]
            grants.append({'action':'affiliation-field','match':{'profile':profile}})
            self.policy['subjects'].append({'subject':{'principal':'human','profile':profile,'destination':'test-worker'},
                'byte_limit':32000,'required':[self.default_pin],'sources':{'instruction':self.rule},'grants':grants})
        self.write_policy()

    def source(self,name,body,**metadata):
        p = self.base/(name+'.org')
        p.write_text(body)
        p.chmod(0o600)
        return {'path':str(p),'edition':'v1','metadata':metadata},{'ref':name,'edition':'v1','digest':digest({**metadata,'text':body})}

    def write_policy(self):
        with self.lock.open() as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            self.cfg.write_text(json.dumps(self.policy)); self.cfg.chmod(0o600)

    def test_visit_release_source_edge_audience_editions_and_separate_return_owners(self):
        individual = self.create()
        self.join(individual)
        path = self.base / 'release.json'
        path.with_suffix('.json.lock').touch(mode=0o600)
        grant = dict(hosts=['p2','p3'], providers=['model-dest'], actions=['visit','recall','episode-write'],
                     membership_revision=1, individual_edition=1,
                     foundation_sha256=digest(self.store._foundation('P-Test',1)),
                     sections=[dict(pin=self.default_pin,resource=self.rule)])
        policy = dict(schema='wb.agent-visit-release.v1',root=str(self.root),workspace=self.ws,catalogue=self.cat,
                      excluded=[],sources={'p1':dict(profile_id='p1',individuals={individual:grant})})
        def persist():
            path.write_text(json.dumps(policy))
            path.chmod(0o600)
        def read(**changes):
            fields = dict(host='p2',source='p1',individual=individual,provider='model-dest',action='visit')
            with af.released_visit(path, **(fields | changes)) as packet:
                return packet
        persist()
        packet = read()
        self.assertEqual(packet['sections'][0]['body']['text'], 'Use the measured units.\n')
        self.assertEqual(packet['foundation']['name'], 'P-Test')
        self.assertEqual(read(action='episode-write'), packet)
        with self.session('p2') as (store,access):
            self.assertEqual(store.roster(access), [])
        for variant in (dict(host='p'),dict(source='p2'),dict(provider='model'),dict(action='account-write'),
                        dict(action='experience-reuse'),dict(action='invented')):
            with self.subTest(variant=variant), self.assertRaises(af.Unavailable): read(**variant)
        for key,bad in (('hosts','p2,p3'),('providers','model-dest-list'),('actions','visit'),
                        ('membership_revision',True),('individual_edition',True),('foundation_sha256','0'*64)):
            before=grant[key]
            grant[key]=bad
            persist()
            with self.subTest(key=key), self.assertRaises(af.Unavailable): read()
            grant[key]=before
        grant['actions'].append('experience-reuse')
        persist()
        with self.assertRaises(af.Unavailable): read(host='p3',origin_host='p2',action='experience-reuse')
        grant['experience_routes']={'p2':['p3']}
        persist()
        self.assertEqual(read(host='p3',origin_host='p2',action='experience-reuse')['individual'],individual)
        with self.assertRaises(af.Unavailable): read(host='p2',origin_host='p3',action='experience-reuse')
        Path(self.rule['path']).write_text('Changed passage')
        with self.assertRaises(af.Unavailable): read()
        Path(self.rule['path']).write_text('Use the measured units.\n')
        self.join(individual,key='withdraw',expected=1,active=False)
        with self.assertRaises(af.Unavailable): read()
        self.join(individual,key='reenroll',expected=2)
        with self.assertRaises(af.Unavailable): read()
        grant['membership_revision']=3
        persist()
        self.assertEqual(read()['membership_revision'],3)

    def row(self,profile):
        return next(r for r in self.policy['subjects'] if r['subject']['profile']==profile)

    @contextmanager
    def session(self,profile='p1',sub='sub1',**changes):
        fields = dict(workspace=self.ws,profile=profile,activation=1,sub=sub,caller='session:'+sub,
                      destination='test-worker',principal='human') | changes
        with af.affiliated_session(self.cfg,**fields) as session:
            yield session

    def create(self,key='create'):
        with self.session() as (s,x):
            return s.create(x,key,'P-Test',1,'Metrology','Verification references','review-create')['individual']

    def join(self,a,p='p1',key='join',expected=0,active=True):
        with self.session(p) as (s,x):
            return s.membership(x,key+p,a,active,expected,'decision')

    def assign(self,a,p='p1',sub='sub1',key='assign',**options):
        with self.session(p,sub) as (s,x):
            return s.assign(x,key+p+sub,a,'Inspect units',**options)['assignment']

    @staticmethod
    def worker(packet):
        run = subprocess.run([sys.executable,'-I','-c',WORKER],input=encoded(packet),text=True,
                             capture_output=True,check=True,timeout=10)
        return json.loads(run.stdout)

    def start_worker(self,h,p='p1',sub='sub1'):
        captured = []
        def send(pkt):
            captured.append(self.worker(pkt)); return captured[-1]
        with self.session(p,sub) as (s,x):
            r = s.dispatch(x,'dispatch'+h,h,1,send)
            self.assertEqual('ACTIVE',r['state'])
        return captured[0]

    def completion(self,s,x,h):
        outcome = {'ref':'frozen:'+h,'edition':'v1','digest':'a'*64}
        with self.assertRaises(af.Unavailable):
            s.complete(x,'finish'+h,h,1,outcome,'settled:'+h)
        x.attest_completion(h,1,outcome,'settled:'+h)
        self.assertEqual('DONE',s.complete(x,'finish'+h,h,1,outcome,'settled:'+h)['state'])
        return outcome

    def authorize_review(self,profile,a,h,expected=1,entry='method1',target='p1',candidate='slice'):
        row=self.row(profile)
        metadata={'purpose':'Inspect units','domain':'Positive calibration','assumptions':'Use the unit scale',
                  'counterexample':'Missing calibration','evidence':'fixture:calibration','uncertainty':'fixture only',
                  'status':'reviewed fixture','author':'source owner'}
        source,pin=self.source('private-method','PRIVATE-METHOD marker',**metadata)
        row['sources']['private-method']=source
        spec=dict(individual=a,expected=expected,assignment=h,generation=1,candidate=candidate,entry=entry,
                  pin=pin,review='reviewed-slice',target=target)
        scope=spec | {'source':'p1','outcome':{'ref':'frozen:'+h,'edition':'v1','digest':'a'*64},'proof':'settled:'+h}
        for action in ('review-index','accept-destination','release-candidate'):
            row['grants'].append({'action':action,'match':scope})
        self.write_policy()
        return spec

    def accept(self,s,x,key,spec):
        return s.accept(x,key,spec['individual'],spec['expected'],spec['assignment'],spec['generation'],spec['candidate'],
                        spec['entry'],spec['pin'],spec['review'],target=spec['target'])

    def test_unused_assignment_can_retire_without_scientific_evidence(self):
        individual = self.create()
        self.join(individual)
        handle = self.assign(individual)
        spec = self.authorize_review('p1',individual,handle)
        with self.session() as (store,access):
            outcome = self.completion(store,access,handle)
            repeated = store.complete(access,'finish'+handle,handle,1,outcome,'settled:'+handle)
            self.assertEqual('never_dispatched', repeated['disposition'])
            self.assertEqual('never_dispatched', store.status(access,handle,1)['disposition'])
            with self.assertRaises(af.Unavailable):
                self.accept(store,access,'no-scientific-outcome',spec)

    def test_withdrawn_subject_settles_without_research_or_general_receipt_rights(self):
        a=self.create(); self.join(a); h=self.assign(a); self.start_worker(h)
        self.join(a,key='withdraw',expected=1,active=False)
        self.row('p1')['grants']=[{'action':'complete','match':{}}]
        self.write_policy()
        outcome=dict(ref='native-closed',edition='v1',digest='a'*64)
        proof='exact-archived-native-worker'
        with self.session() as (store,access):
            for call in (lambda:store.context(access,h,1), lambda:store.status(access,h,1),
                         lambda:store.effect(access,h,1,lambda _:self.fail('revoked worker dispatched')),
                         lambda:store.complete(access,'close',h,1,outcome,proof)):
                with self.assertRaises(af.Unavailable): call()
            access.attest_completion(h,1,outcome,proof)
            result=store.complete(access,'close',h,1,outcome,proof)
            self.assertEqual('DONE',result['state'])
            self.assertEqual(result,store.settlement(access,'close',h,1,outcome,proof))
            self.assertEqual(result,store.complete(access,'close',h,1,outcome,proof))
            with self.assertRaises(af.Unavailable): store.settlement(access,'other-key',h,1,outcome,proof)
            with self.assertRaises(af.Unavailable): store.settlement(access,'close',h,2,outcome,proof)
            with self.assertRaises(af.Unavailable): store.status(access,h,1)
            self.row('p1')['grants']=[]; self.write_policy()
            with self.assertRaises(af.Unavailable): store.settlement(access,'close',h,1,outcome,proof)
        self.row('p1')['grants']=[{'action':'complete','match':{}}]; self.write_policy()
        with self.session(sub='another') as (store,access):
            access.attest_completion(h,1,outcome,proof)
            with self.assertRaises(af.Unavailable): store.settlement(access,'close',h,1,outcome,proof)

    def test_rejoin_preserves_old_receipts_and_requires_fresh_assignment(self):
        a=self.create(); self.join(a); old=self.assign(a); self.start_worker(old)
        pending=self.assign(a,sub='unsent')
        # A pre-0.4.2 directory has the same schema and no membership_revision in selection.
        for h in (old,pending):
            sel=json.loads(self.store.db.execute('SELECT selection FROM invocation WHERE handle=?',(h,)).fetchone()[0]); sel.pop('membership_revision')
            self.store.db.execute('UPDATE invocation SET selection=? WHERE handle=?',(encoded(sel),h))
        with self.session() as (store,access):
            self.assertEqual('ACTIVE',store.status(access,old,1)['state'])
        self.join(a,key='leave',expected=1,active=False); self.join(a,key='rejoin',expected=2)
        with self.session() as (store,access):
            for call in (lambda:store.status(access,old,1),lambda:store.context(access,old,1),
                         lambda:store.resume(access,'back',old,1),
                         lambda:store.effect(access,old,1,lambda _:self.fail('old history dispatched')),
                         lambda:self.assign(a)):
                with self.assertRaises(af.Unavailable): call()
        with self.session(sub='unsent') as (store,access):
            with self.assertRaises(af.Unavailable): store.dispatch(access,'stale',pending,1,lambda _:self.fail('stale packet'))
            self.completion(store,access,pending)
        fresh=self.assign(a,sub='new-study'); self.start_worker(fresh,sub='new-study')
        self.join(a,key='second-leave',expected=3,active=False); self.join(a,key='second-rejoin',expected=4)
        with self.session(sub='new-study') as (store,access):
            with self.assertRaises(af.Unavailable): store.status(access,fresh,1)

    def test_scoped_roster_rejoin_rename_conflict_and_replay(self):
        a=self.create()
        self.assertEqual(a,self.create())
        with self.session() as (s,x):
            self.assertEqual([],s.roster(x))
            with self.assertRaises(af.Conflict):
                s.create(x,'create','P-Test',1,'Other topic','Different','review')
        self.join(a); self.join(a,'p2')
        with self.session('p2') as (s,x):
            self.assertEqual(['p2'],s.roster(x)[0]['affiliations'])
            self.assertEqual(s.roster(x),s.roster(x,directory=True))
            s.revise(x,'edit',a,1,1,'New topic','Changed selection','review-impact')
            self.assertEqual(a,s.roster(x,search='new topic')[0]['individual'])
            self.row('p2')['grants']=[g for g in self.row('p2')['grants'] if g['action']!='field']
            self.write_policy()
            self.assertEqual([],s.roster(x,search='new topic'))
            self.assertEqual([{'individual':a,'affiliations':['p2']}],s.roster(x))
        with self.assertRaises(af.Conflict):
            self.join(a,key='repeat')
        self.join(a,key='leave',expected=1,active=False); self.join(a,'p2',key='leave',expected=1,active=False)
        with self.session() as (s,x):
            self.assertEqual([],s.roster(x)); self.assertEqual([],s.roster(x,directory=True))
        self.join(a,key='rejoin',expected=2)
        with self.assertRaises(af.Unavailable):
            self.assign('A-00001')
        self.assertEqual('A-0002',self.create('new'))

    def test_concurrent_allocations_and_consumable_dispatch(self):
        with ThreadPoolExecutor(5) as pool:
            people=list(pool.map(lambda n:self.create('create'+str(n)),range(10)))
        self.assertEqual({f'A-{i:04d}' for i in range(1,11)},set(people))
        a=people[0]; self.join(a)
        with ThreadPoolExecutor(5) as pool:
            handles=list(pool.map(lambda n:self.assign(a,sub='sub'+str(n)),range(10)))
        ordinals=[]
        for n,h in enumerate(handles):
            with self.session(sub='sub'+str(n)) as (s,x):
                ordinals.append(s.status(x,h,1)['ordinal'])
        self.assertEqual(set(ordinals),{f'{a}/{i:04d}' for i in range(1,11)})
        h=handles[0]
        sends=[]
        def race(n):
            with self.session(sub='sub0') as (s,x):
                def send(p):
                    sends.append(1)
                    return self.worker(p)
                return s.dispatch(x,'shared',h,1,send)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(race,range(4)))
        self.assertEqual(1,len(sends))
        self.assertEqual(h,self.assign(a,sub='sub0'))

    def test_local_completion_selection_and_surviving_assignments(self):
        a=self.create(); self.join(a); self.join(a,'p2')
        h=self.assign(a); sister=self.assign(a,sub='sister'); peer=self.assign(a,'p2','peer')
        for handle,p,sub in ((h,'p1','sub1'),(sister,'p1','sister'),(peer,'p2','peer')):
            received=self.start_worker(handle,p,sub)
            self.assertEqual([],received['methods']); self.assertGreater(received['bytes'],100)
        spec=self.authorize_review('p1',a,h)
        with self.session() as (s,x):
            with self.assertRaises(af.Unavailable):
                self.accept(s,x,'premature',spec)
            self.completion(s,x,h)
            self.assertEqual(2,self.accept(s,x,'accepted',spec)['edition'])
            self.assertEqual(2,self.accept(s,x,'accepted',spec)['edition'])
            with self.assertRaises(af.Conflict):
                self.accept(s,x,'stale',spec)
        with self.session(sub='sister') as (s,x):
            self.assertEqual([],s.effect(x,sister,1,lambda pkt:pkt['methods']))
        self.row('p1')['select']=[{'individual':a,'phrase':'unrelated','entry':'absent'+str(i)} for i in range(70)]
        self.row('p1')['select'].append({'individual':a,'phrase':'inspect units','entry':'method1'})
        self.write_policy()
        fresh=self.assign(a,sub='later'); result=self.start_worker(fresh,sub='later')
        self.assertEqual(['PRIVATE-METHOD marker'],[m['text'] for m in result['methods']])
        with self.session('p2','peer') as (s,x):
            self.assertEqual([],s.context(x,peer,1)['methods'])
            with self.assertRaises(af.Unavailable):
                s.context(x,fresh,1)
        with self.session(sub='later') as (s,x):
            self.row('p1')['grants']=[g for g in self.row('p1')['grants'] if g['action']!='reuse-source']
            self.write_policy()
            with self.assertRaises(af.Unavailable):
                s.effect(x,fresh,1,lambda _:self.fail('revoked history was reused'))
        withheld=self.assign(a,'p2','fresh',methods=['method1']); result=self.start_worker(withheld,'p2','fresh')
        self.assertEqual([],result['methods'])
        self.join(a,key='withdraw',expected=1,active=False)
        with self.session(sub='sister') as (s,x), self.assertRaises(af.Unavailable):
            s.effect(x,sister,1,lambda _:self.fail('membership revoked'))
        with self.session('p2','peer') as (s,x):
            self.assertGreater(s.effect(x,peer,1,lambda pkt:pkt['bytes']),0)
        self.assertEqual(1,self.global_owner.master('P-Test')['version'])

    def test_delivery_recovers_only_from_independent_exact_proof(self):
        a=self.create(); self.join(a); h=self.assign(a)
        seen=[]
        def lost(pkt):
            seen.append(self.worker(pkt)); raise TimeoutError('lost receipt')
        with self.session() as (s,x):
            with self.assertRaises(TimeoutError):
                s.dispatch(x,'once',h,1,lost)
            self.assertEqual('SUBMITTING',s.dispatch(x,'once',h,1,lost)['state']); self.assertEqual(1,len(seen))
            with self.assertRaises(af.Conflict):
                s.dispatch(x,'different',h,1,lost)
            with self.assertRaises(af.Unavailable):
                s.observe(x,'observe',h,1,seen[0]['runtime'],seen[0]['digest'])
            self.row('p1')['grants'].append({'action':'verify-delivery','match':{'assignment':h,'generation':1,
                'runtime':seen[0]['runtime'],'digest':seen[0]['digest']}}); self.write_policy()
            self.assertEqual('ACTIVE',s.observe(x,'observe',h,1,seen[0]['runtime'],seen[0]['digest'])['state'])
            self.completion(s,x,h)
            spec=self.authorize_review('p1',a,h)
            self.assertEqual(2,s.resume(x,'reopen',h,1)['generation'])
            self.assertEqual(2,s.resume(x,'reopen',h,1)['generation'])
            with self.assertRaises(af.Unavailable):
                self.accept(s,x,'superseded-generation',spec)
            with self.assertRaises(af.Conflict):
                s.assign(x,'new-task',a,'Different task')
        # The same digest alone is insufficient on an unbound caller or destination.
        with self.session(sub='intruder') as (s,x), self.assertRaises(af.Unavailable):
            s.context(x,h,2)

    def test_authority_size_source_and_required_section_checked_at_send(self):
        a=self.create(); self.join(a); h=self.assign(a)
        with self.session() as (s,x):
            preview=s.context(x,h,1)
            self.assertGreater(preview['bytes'],0)
            self.row('p1')['byte_limit']=len(preview['task']); self.write_policy()
            with self.assertRaises(af.Unavailable):
                s.dispatch(x,'send',h,1,lambda _:self.fail('over budget'))
            self.row('p1')['byte_limit']=32000
            self.row('p1')['grants']=[g for g in self.row('p1')['grants'] if g['action']!='foundation']; self.write_policy()
            with self.assertRaises(af.Unavailable):
                s.dispatch(x,'send',h,1,lambda _:self.fail('foundation refused'))
            self.row('p1')['grants'].append({'action':'foundation','match':{}}); self.write_policy()
            Path(self.rule['path']).write_text('withdrawn section')
            with self.assertRaises(af.Unavailable):
                s.dispatch(x,'send',h,1,lambda _:self.fail('stale required section'))
            self.assertEqual('PREPARED',s.status(x,h,1)['state'])
            Path(self.rule['path']).write_text('Use the measured units.\n')
            self.assertEqual('ACTIVE',s.dispatch(x,'send',h,1,self.worker)['state'])
            Path(self.rule['path']).write_text('new compulsory policy')
            with self.assertRaises(af.Unavailable):
                s.effect(x,h,1,lambda _:self.fail('old disclosure receipt is not a grant'))

    def test_competing_reviewers_and_a_withheld_defining_condition(self):
        a=self.create(); self.join(a); h=self.assign(a); self.start_worker(h)
        with self.session() as (s,x):
            self.completion(s,x,h)
        first=self.authorize_review('p1',a,h); second=self.authorize_review('p1',a,h,entry='method2',candidate='slice2')
        def commit(spec):
            with self.session() as (s,x):
                try:
                    return self.accept(s,x,'accept'+spec['entry'],spec)
                except af.Conflict:
                    return 'conflict'
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(commit,(first,second)))
        self.assertCountEqual([{'individual':a,'edition':2},'conflict'],results)
        winner=(first if results[0]!='conflict' else second)['entry']
        h2=self.assign(a,sub='fresh',methods=[winner]); self.start_worker(h2,sub='fresh')
        p=self.row('p1')['sources']['private-method']; del p['metadata']['assumptions']; self.write_policy()
        with self.session(sub='fresh') as (s,x), self.assertRaises(af.Unavailable):
            s.effect(x,h2,1,lambda _:self.fail('missing defining condition'))
        h3=self.assign(a,sub='clean',methods=[winner])
        self.assertEqual([],self.start_worker(h3,sub='clean')['methods'])

    def test_schema_copy_and_older_backup_fenced_preserving_global(self):
        a=self.create(); self.join(a)
        before=self.base/'before.sqlite'; conn=sqlite3.connect(before)
        self.store.db.backup(conn); conn.close()
        self.assertEqual('A-0002',self.create('new'))
        copy=self.base/'copy'; shutil.copytree(self.root,copy)
        with self.assertRaisesRegex(ValueError,'fence mismatch'):
            af.AffiliationStore(copy,self.ws,self.cat)
        with self.assertRaisesRegex(ValueError,'fence mismatch'):
            af.AffiliationStore(self.root,'wrong',self.cat)
        # In-place restore retains the inode. The independently committed anchor still detects rollback.
        saved=sqlite3.connect(before); active=sqlite3.connect(self.store.path); saved.backup(active); active.close(); saved.close()
        with self.assertRaisesRegex(ValueError,'fence mismatch'):
            self.create('duplicate')
        self.assertEqual(1,self.global_owner.master('P-Test')['version'])
        self.assertEqual(1,self.global_owner.invoke('P-Test','caller','ordinary guest')['id'])
        db=sqlite3.connect(self.store.path); db.execute('PRAGMA user_version=9'); db.close()
        with self.assertRaisesRegex(ValueError,'Unsupported affiliation'):
            af.AffiliationStore(self.root,self.ws,self.cat)

    def test_unauthorized_enrollment_retirement_and_visible_directory(self):
        a=self.create(); self.join(a,'p2')
        with self.session('p1') as (s,x):
            self.assertEqual([],s.roster(x,directory=True))
            self.row('p1')['grants']=[g for g in self.row('p1')['grants'] if g['action']!='enrol-member']; self.write_policy()
            with self.assertRaises(af.Unavailable):
                s.membership(x,'no2ndowner',a,True,0,'request text')
            errors=[]
            for label in (a,'A-9999'):
                with self.assertRaises(af.Unavailable) as refusal:
                    s.assign(x,'no',label,'Inspect units')
                errors.append(str(refusal.exception))
            self.assertEqual(*errors)
        self.join(a,'p2',key='leave',expected=1,active=False)
        with self.session() as (s,x):
            self.assertTrue(s.retire(x,'retire',a,1,'review')['retired'])
        with self.assertRaises(af.Unavailable): self.join(a,'p2',key='cannot-reuse',expected=2)
        self.assertEqual('A-0002',self.create('new'))

    def test_org_pin_exact_scope_and_foundation_revision(self):
        a=self.create(); self.join(a)
        src,pin=self.source('org','* Intro\nprivate elsewhere\n* Selected\nonly this\n** Child\nkept\n* Other\nexcluded\n')
        src['heading']='Selected'; pin['digest']=digest({'text':'* Selected\nonly this\n** Child\nkept\n'})
        self.row('p1')['sources']['org']=src; self.write_policy()
        h=self.assign(a,sections=[pin])
        with self.session() as (s,x):
            pkt=s.context(x,h,1); self.assertIn('only this',str(pkt)); self.assertNotIn('private elsewhere',str(pkt))
            self.global_owner.revise('P-Test',{'name':'P-Test','expected_version':1,'persona':{'purpose':'Revised review','limits':['New limitation']},
                'revised_by':'fixture owner','revision_basis':'Impact checked','evidence':['test:v2']})
            s.revise(x,'update-foundation',a,1,2,'Updated','Review references','impact-review')
            self.assertEqual('Review units',s.context(x,h,1)['foundation']['persona']['purpose'])
        new=self.assign(a,sub='updated')
        with self.session(sub='updated') as (s,x):
            self.assertEqual(['New limitation'],s.context(x,new,1)['foundation']['persona']['limits'])
        self.row('p1')['sources']['org']['path']=str(self.base/'excluded'/'missing'); self.write_policy()
        with self.session() as (s,x), self.assertRaises(af.Unavailable): s.context(x,h,1)
