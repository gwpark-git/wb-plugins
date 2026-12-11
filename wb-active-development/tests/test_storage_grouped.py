"""Retained synthetic grouped-unit behavior oracles, including member-count scale."""
import copy,hashlib,json,os,tarfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import storage_grouped as g
import storage_quarantine as q
from ad_common import encoded,digest,Refusal

OUT=Path(os.environ.get('WB_GROUPED_TEST_ROOT',str(Path(__file__).resolve().parent.parent/'test-evidence-grouped'))).absolute()
class Grouped(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.base=OUT/('run-'+str(time.time_ns()));cls.base.mkdir(parents=True,mode=0o700)
    def setUp(self):
        self.w=self.base/self._testMethodName;self.w.mkdir(mode=0o700)
        for name in ('historical','control','released'):(self.w/name).mkdir(mode=0o700)
        self.known={};self.dirs=[]
        for root in ('a1','a2','b1','b2'):
            p=self.w/'historical'/root;(p/'nested'/'empty').mkdir(parents=True);self.dirs += ['historical/'+root,'historical/'+root+'/nested','historical/'+root+'/nested/empty']
            for tail,data in [('.hidden',b'\x00hidden\xff'),('nested/data',b'known-'+root.encode()*100),('zero',b'')]:
                rel='historical/'+root+'/'+tail;(self.w/rel).write_bytes(data);self.known[rel]=data
        (self.w/'authority.txt').write_text('Synthetic only: archive-only historical fixture roots a1/a2/b1/b2 under this authorized developer test.')
        (self.w/'sentinel').write_bytes(b'current/source/cache/protected')
        self.m={'schema':g.MANIFEST,'group_id':'group','workspace':str(self.w),'control_root':'control','allowed_source_roots':['historical'],
            'excluded_paths':['external_references'],'protected_paths':['sentinel'],'source_edition':'toy-v1','configuration_identity':'toy-inert',
            'archive_only_authority':{'path':'authority.txt','sha256':self.sha(self.w/'authority.txt')},
            'budget':{'memory_bytes':192*q.MIB,'restore_bytes':128*q.MIB,'owned_growth_budget_bytes':2*1024*q.MIB,'reserve_bytes':q.MIB,'max_codecs':1,'estimated_seconds':60},
            'bounds':{'max_members':10000,'max_depth':16,'max_logical_bytes':100*q.MIB,'max_metadata_bytes':16*q.MIB,'max_xattr_bytes':16384},
            'coverage_limitations':['Only explicit toy readers; no claim of whole-system non-use'],
            'units':[{'id':uid,'roots':['historical/'+p for p in roots],'purpose':'historical-fixture','owner':'explicit-test-owner','provenance':'retained toy failure/fix pairs',
                'consumer_assessment':{'current_use':False,'quarantine_authorized':True},'recovery_route':'separate scoped selected-member restore'} for uid,roots in [('A',['a1','a2']),('B',['b1','b2'])]]}
        self.mp=self.w/'manifest.json';self.mp.write_bytes(encoded(self.m));self.req={'schema':g.REQUEST,'manifest':str(self.mp)};self.group=self.w/'control/group'
    def sha(self,p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def fake_gate(self,m,plans,phase,restore_bytes=0):
        total=sum(p['logical_bytes'] for p in plans.values());meta=sum(p['metadata_bytes'] for p in plans.values());members=sum(p['members'] for p in plans.values())
        return {'dispatch':{'allowed':True,'reasons':[]},'archive_bound':2*(total+2*meta+members*2048)+q.MIB*len(plans),'decoded_bound':total+2*meta+members*2048}
    def packed(self):
        self.mp.write_bytes(encoded(self.m))
        with patch.object(g,'gate',side_effect=self.fake_gate):
            p=g.run('plan',self.req);self.assertTrue(p['allowed'],p)
            r=g.run('pack',{**self.req,'expected_input_sha256':p['input_sha256']},True)
        self.assertEqual(r['state'],'VERIFIED',r);return r
    def isolate(self):
        with patch.object(g,'gate',side_effect=self.fake_gate):return g.run('isolate',{'schema':g.REQUEST,'group':str(self.group)},True)
    def plain(self,p,links=(1,)):
        with q.file_fd(p,links=links) as (fd,s,_):return os.read(fd,s['size']+1)
    def permission(self,selection,changes=None):
        c,s=g.load(self.group);selected_units={ident.split(':',1)[0] for ident in selection};hashes={}
        for u in c['manifest']['units']:
            if u['id'] in selected_units:hashes[u['id']]=g.unit_record(self.group,c,s,u)[1]['receipt']['archive_sha256']
        p=self.w/'release-source.txt';p.write_text('Explicit toy member/use/destination permission for '+str(selection))
        approval={'schema':'wb.storage-grouped.access-authority.v2','purpose':'explicit-member-release','group_id':'group','manifest_sha256':digest(encoded(self.m)),
            'input_sha256':c['input_sha256'],'operations':['restore'],'destinations':selection,'archive_sha256_by_unit':hashes,
            'approval_source':{'path':p.name,'sha256':self.sha(p)},**(changes or {})}
        ap=self.w/'release.json';ap.write_bytes(encoded(approval));return {'path':ap.name,'sha256':self.sha(ap)}
    def restore(self,selection,permission=None):
        permission=permission or self.permission(selection)
        with patch.object(g,'gate',side_effect=self.fake_gate):return g.run('restore',{'schema':g.REQUEST,'group':str(self.group),'destinations':selection,'access_authority':permission},True)
    def assert_archive(self,unit='A'):
        roots={'A':['a1','a2'],'B':['b1','b2']}[unit]
        expected={p:b for p,b in self.known.items() if p.split('/')[1] in roots};dirs={p for p in self.dirs if p.split('/')[1] in roots};seen=set();founddirs=set()
        with tarfile.open(self.group/unit/'payload.tar.xz','r:xz') as archive:
            for member in archive:
                if member.isdir():founddirs.add(member.name);continue
                self.assertIn(member.name,expected);self.assertEqual(archive.extractfile(member).read(),expected[member.name]);seen.add(member.name)
        self.assertEqual(seen,set(expected));self.assertEqual(founddirs,dirs)
    def test_complete_information_and_scoped_subset_metadata_only(self):
        p=self.w/'historical/a1/.hidden';os.setxattr(p,'user.grouped',b'exact\x00supplement')
        self.packed();self.assert_archive();self.assert_archive('B');self.assertEqual(self.isolate()['state'],'ISOLATED')
        real=q.file_fd
        @q.contextlib.contextmanager
        def guard(p,*a,**kw):
            if str(p).endswith('payload.tar.xz'):raise AssertionError('Discovery opened payload')
            with real(p,*a,**kw) as v:yield v
        with patch.object(q,'file_fd',side_effect=guard):
            out=g.run('lookup',{'schema':g.REQUEST,'group':str(self.group),'original_sha256':hashlib.sha256(b'\x00hidden\xff').hexdigest()})
        self.assertEqual(len(out['matches']),4);self.assertTrue(out['metadata_only'])
        selection={'A:historical/a1/.hidden':'released/one'}
        @q.contextlib.contextmanager
        def no_b(p,*a,**kw):
            if Path(p)==self.group/'B/payload.tar.xz':raise AssertionError('Unrelated unit opened')
            with real(p,*a,**kw) as v:yield v
        with patch.object(q,'file_fd',side_effect=no_b):self.restore(selection)
        self.assertEqual(self.plain(self.w/'released/one'),b'\x00hidden\xff');self.assertEqual(os.getxattr(self.w/'released/one','user.grouped'),b'exact\x00supplement')
        self.assertEqual([p.name for p in (self.w/'released').iterdir()],['one'])
    def test_boundaries_hold_only_affected_unit_without_topology_changes(self):
        (self.w/'historical/a1/.git').write_bytes(b'git marker')
        with patch.object(g,'gate',side_effect=self.fake_gate):c,pre=g.plan(self.m)
        self.assertIn('A',c['holds']);self.assertIn('B',c['plans']);self.assertFalse(list((self.w/'control').iterdir()))
        self.assertEqual((self.w/'historical/a1/.git').read_bytes(),b'git marker')
        bad=copy.deepcopy(self.m);bad['units'][0]['roots'][0]='external_references/never'
        with self.assertRaises(Refusal):g.normalize(bad)
    def test_source_changed_after_plan_refuses_before_any_detachment(self):
        self.packed();(self.w/'historical/a1/nested/data').write_bytes(b'changed')
        out=self.isolate();self.assertEqual(out['units']['A']['state'],'HOLD')
        self.assertTrue((self.w/'historical/a1').exists());self.assertTrue((self.w/'historical/a2').exists());self.assert_archive()
    def test_interrupt_between_roots_is_partial_not_isolated_then_recovers(self):
        self.packed();real=g.Journal.add
        def fault(j,event,**kw):
            real(j,event,**kw)
            if event=='root-detached' and kw.get('unit')=='A':raise RuntimeError('injected between roots')
        with patch.object(g.Journal,'add',new=fault):out=self.isolate()
        self.assertEqual(out['units']['A']['state'],'HOLD');self.assertFalse((self.w/'historical/a1').exists());self.assertTrue((self.w/'historical/a2').exists())
        self.assertEqual(self.isolate()['state'],'ISOLATED');self.assert_archive()
    def test_unexpected_after_detachment_and_partial_retirement_are_preserved(self):
        self.packed();real=g.Journal.add
        def fault(j,event,**kw):
            real(j,event,**kw)
            if event=='root-detached' and kw.get('unit')=='A':
                private=self.group/'A/private/root-0/tree';(private/'unexpected').write_bytes(b'new');raise RuntimeError('injected new private data')
        with patch.object(g.Journal,'add',new=fault):out=self.isolate()
        self.assertEqual(out['units']['A']['state'],'HOLD');self.assertEqual((self.group/'A/private/root-0/tree/unexpected').read_bytes(),b'new')
        self.assertEqual(self.isolate()['units']['A']['state'],'HOLD')
    def test_interrupted_private_retirement_and_original_replacement(self):
        self.packed();real=os.unlink;done=False
        def fault(name,*a,**kw):
            nonlocal done
            result=real(name,*a,**kw)
            if kw.get('dir_fd') is not None and not done:done=True;raise RuntimeError('injected after first private file retirement')
            return result
        with patch.object(g.os,'unlink',side_effect=fault):out=self.isolate()
        self.assertEqual(out['units']['A']['state'],'HOLD');(self.w/'historical/a1').mkdir();(self.w/'historical/a1/current').write_bytes(b'NEW CURRENT')
        out=self.isolate();self.assertEqual(out['state'],'ISOLATED');self.assertEqual((self.w/'historical/a1/current').read_bytes(),b'NEW CURRENT');self.assert_archive()
    def test_denied_permission_or_destination_collision_precedes_payload_open(self):
        self.packed();selection={'A:historical/a1/.hidden':'released/one'};a=self.permission(selection)
        real=q.file_fd
        @q.contextlib.contextmanager
        def guard(p,*args,**kw):
            if str(p).endswith('payload.tar.xz'):raise AssertionError('Unapproved archive open')
            with real(p,*args,**kw) as v:yield v
        for permission in (None,self.m['archive_only_authority'],self.permission(selection,{'operations':['use']})):
            with patch.object(q,'file_fd',side_effect=guard):
                with self.assertRaises((Refusal,KeyError)):g.run('restore',{'schema':g.REQUEST,'group':str(self.group),'destinations':selection,'access_authority':permission},True)
        (self.w/'released/one').write_bytes(b'NEW')
        with patch.object(q,'file_fd',side_effect=guard):
            with self.assertRaises(Refusal):self.restore(selection,self.permission(selection))
        self.assertEqual((self.w/'released/one').read_bytes(),b'NEW')
    def test_fixed4_and_actual_fresh_aggregate_gate(self):
        c,admission=g.plan(self.m);self.assertTrue(admission['dispatch']['allowed']);self.assertEqual(admission['actual_active_codecs'],1)
        (self.w/'PREFLIGHT.json').write_bytes(encoded(admission))
        bad=copy.deepcopy(self.m);bad['budget']['max_codecs']=5
        with self.assertRaises(Refusal):g.normalize(bad)
        bad=copy.deepcopy(self.m);bad['units']=bad['units']*3
        with self.assertRaises(Refusal):g.normalize(bad)
        bad=copy.deepcopy(self.m);bad['budget']['owned_growth_budget_bytes']=0
        c,deferred=g.plan(bad);self.assertFalse(deferred['dispatch']['allowed']);self.assertFalse(list((self.w/'control').iterdir()))
    def test_publication_interruption_recovers_only_own_exact_destination(self):
        self.packed();selection={'A:historical/a1/.hidden':'released/one'};permission=self.permission(selection);real=g.Journal.add
        def fault(j,event,**kw):
            real(j,event,**kw)
            if event=='member-published':raise RuntimeError('injected after publication before staging retirement')
        with patch.object(g.Journal,'add',new=fault):
            with self.assertRaises(RuntimeError):self.restore(selection,permission)
        self.assertEqual(self.plain(self.w/'released/one',(1,2)),b'\x00hidden\xff')
        out=self.restore(selection,permission);self.assertEqual(out['published_members'],list(selection));self.assertEqual((self.w/'released/one').stat().st_nlink,1)
    def test_actual_link_refusals_and_four_distinct_units(self):
        extra=self.w/'historical/a1/link';extra.symlink_to(self.w/'sentinel')
        with patch.object(g,'gate',side_effect=self.fake_gate):c,a=g.plan(self.m)
        self.assertIn('A',c['holds']);self.assertTrue(extra.is_symlink());extra.unlink()
        os.link(self.w/'historical/a1/.hidden',extra)
        with patch.object(g,'gate',side_effect=self.fake_gate):c,a=g.plan(self.m)
        self.assertIn('A',c['holds']);self.assertEqual(extra.stat().st_nlink,2);extra.unlink()
        four=copy.deepcopy(self.m);template=four['units'][0]
        four['units']=[{**template,'id':str(i),'roots':['historical/'+r]} for i,r in enumerate(('a1','a2','b1','b2'))]
        with patch.object(g,'gate',side_effect=self.fake_gate):c,a=g.plan(four)
        self.assertEqual(len(c['plans']),4);self.assertFalse(c['holds'])
    def test_metadata_traversal_rejected_before_any_outside_open(self):
        directory=self.w/'control';outside=self.w/'outside-metadata.jsonl'
        raw=b'{"source":"safe","id":"x"}\n';outside.write_bytes(raw)
        hostile={'chunks':[{'path':'../outside-metadata.jsonl','sha256':digest(raw),'bytes':len(raw),'records':1}],'records':1}
        real=q.file_fd
        @q.contextlib.contextmanager
        def guarded(path,*args,**kwargs):
            if Path(path).name=='outside-metadata.jsonl':raise AssertionError('Escaped metadata open')
            with real(path,*args,**kwargs) as value:yield value
        with patch.object(q,'file_fd',side_effect=guarded):
            with self.assertRaises(Refusal):list(g.records(directory,hostile))
    def test_single_file_reader_rejects_grouped_format(self):
        with self.assertRaises(Refusal):q.normalize(self.m)

    def test_frozen_single_file_reader_unchanged(self):
        reader = os.environ.get('WB_LEGACY_READER_DIR')
        if not reader:
            self.skipTest('Set WB_LEGACY_READER_DIR to the reviewed historical reader directory')
        frozen = Path(reader) / 'storage_quarantine.py'
        self.assertEqual(self.sha(frozen),'61aca8c7f03cf75e8b6f92b4ac72d530959aa70f86c7f66fc3d13a1b4662d454')

if __name__=='__main__':unittest.main()
