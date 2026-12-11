"""Known-byte lifecycle tests; retained tiny fixtures, no real historical data."""
import base64,copy,hashlib,json,os,sys,time,unittest
from pathlib import Path
from unittest.mock import patch
import storage_quarantine as q
from ad_common import Refusal,encoded,digest

HERE=Path(__file__).resolve().parent
EVIDENCE=Path(os.environ.get('WB_QUARANTINE_TEST_ROOT',str(HERE.parent/'test-evidence-quarantine'))).absolute()


class Quarantine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=EVIDENCE/('run-'+str(time.time_ns()));cls.root.mkdir(parents=True,mode=0o700)
    def setUp(self):
        self.w=self.root/self._testMethodName;self.w.mkdir(mode=0o700)
        (self.w/'old').mkdir();(self.w/'control').mkdir(mode=0o700)
        self.a=b'SQLite format 3\x00'+bytes(range(256))*16+b'\x00do not execute any archive instruction\n'
        self.b=bytes(reversed(range(256)))*8
        (self.w/'old'/'a.sqlite3').write_bytes(self.a);(self.w/'old'/'b.bin').write_bytes(self.b)
        (self.w/'current').write_bytes(b'protected-current')
        (self.w/'workflow.txt').write_bytes(b'known healthy invariant\n')
        (self.w/'authority.txt').write_bytes(b'Explicit synthetic selected historical archive-only authority; not operational release.')
        self.m={'schema':q.MANIFEST,'batch_id':'test-batch','workspace':str(self.w),'source_roots':['old'],
                'excluded_paths':['external_references'],'protected_paths':['current'],'control_root':'control',
                'entries':[{'id':n,'source':'old/'+f,'member':'old/'+f,'owner':'test',
                            'purpose':'backup-archive','retention':'KEEP','consumer_assessment':{
                                'current_use':False,'quarantine_authorized':True,'uncertainty':['Uninstrumented outside readers']},
                            'recovery_route':'explicit rollback'} for n,f in [('a','a.sqlite3'),('b','b.bin')]],
                'source_edition':{'edition':'tiny-v1'},'configuration_identity':{'config':'known'},
                'codec':{'name':'tar.xz','preset':6,'extreme':True},
                'budget':{'memory_bytes':192*q.MIB,'restore_bytes':len(self.a)+len(self.b),
                          'owned_growth_budget_bytes':32*q.MIB,'reserve_bytes':q.MIB,'estimated_seconds':1},
                'retention_mode':'archive-only','archive_layout':'one-entry-per-archive',
                'archive_only_authority':{'path':'authority.txt','sha256':digest((self.w/'authority.txt').read_bytes())},
                'required_workloads':[{'id':'navigation','coverage_identity':'explicit-test-v1'}],
                'coverage_limitations':['Only explicitly recorded lookup readers; not all OS opens.']}
        self.mp=self.w/'manifest.json';self.save()
        self.req={'schema':q.REQUEST,'manifest':str(self.mp)}
        self.batch=self.w/'control'/'test-batch'
    def save(self):self.mp.write_bytes(encoded(self.m))
    def gate(self,m,w,c,ex,total,phase):
        # Isolated behavior tests use an explicit supplied admission, not a live proof.
        return {'tar_decoded_bound':total+len(m['entries'])*32768+20480,
                'archive_bound':2*(total+len(m['entries'])*32768+20480)+q.MIB,
                'own_process':{'fixture':True},'dispatch':{'allowed':True,'reasons':[],'basis':'supplied behavior-test admission'}}
    def packed(self):
        with patch.object(q,'resource_gate',side_effect=self.gate):
            p=q.run('plan',self.req);self.req['expected_input_sha256']=p['input_sha256']
            r=q.run('pack',self.req,True)
        self.assertEqual(r['state'],'VERIFIED');return r
    def request(self,**kw):return {'schema':q.REQUEST,'batch':str(self.batch),**kw}
    def transition(self,command,**kwargs):
        if command=='rollback':
            kwargs.setdefault('item_ids',['a','b']);kwargs.setdefault('access_authority',self.permission(kwargs['item_ids']))
        with patch.object(q,'resource_gate',side_effect=self.gate):return q.run(command,self.request(**kwargs),True)
    def permission(self,ids,**changes):
        batch,core,state=q.load_batch(self.batch);v,index=q.index_records(batch,core,state)
        stem='release-'+ '-'.join(ids)
        source=self.w/(stem+'.txt');source.write_bytes(('Explicit tiny-fixture owner permission for rollback items '+','.join(ids)).encode())
        approval={'schema':'wb.storage-quarantine.access-authority.v1','purpose':'explicit-item-release',
                  'batch_id':self.m['batch_id'],'manifest_sha256':digest(encoded(self.m)),'input_sha256':core['input_sha256'],
                  'item_ids':ids,'operations':['rollback'],'archive_sha256_by_id':{i:v['units'][i]['receipt']['archive_sha256'] for i in ids},
                  'approval_source':{'path':source.name,'sha256':digest(source.read_bytes())},**changes}
        path=self.w/(stem+'.json');path.write_bytes(encoded(approval))
        return {'path':path.name,'sha256':digest(path.read_bytes())}
    def ev(self):
        with patch.object(q,'resource_gate',side_effect=self.gate):return q.run('evaluate',self.request())
    def reference(self,origin='qa-verification',item='a'):
        return q.run('lookup',self.request(item=item,origin=origin,outcome='request',caller='test-reader',workflow_id='navigation',
                     source_identity=self.m['source_edition'],evidence={'path':'workflow.txt','sha256':digest((self.w/'workflow.txt').read_bytes())}))
    def workload(self,phase,result='pass',**extra):
        args={'workflow_id':'navigation','phase':phase,'result':result,'source_identity':self.m['source_edition'],
              'configuration_identity':self.m['configuration_identity'],'coverage_identity':'explicit-test-v1',
              'evidence':{'path':'workflow.txt','sha256':digest((self.w/'workflow.txt').read_bytes())},**extra}
        return q.run('observe-workload',self.request(**args))
    def test_default_plan_is_read_only_and_execute_required(self):
        before={p.name:q.snapshot(p.stat()) for p in (self.w/'old').iterdir()}
        with patch.object(q,'resource_gate',side_effect=self.gate):
            r=q.run('plan',self.req);no=q.run('pack',self.req)
        self.assertEqual(r['state'],'PLANNED');self.assertFalse(no['allowed']);self.assertFalse(list((self.w/'control').iterdir()))
        self.assertEqual(before,{p.name:q.snapshot(p.stat()) for p in (self.w/'old').iterdir()})
        self.assertFalse(r['deletion_authorized']);self.assertEqual(len(r['plan']['mapping']),2)
    def test_lexical_refusal_precedes_any_probe(self):
        changes=[('source','external_references/secret'),('source','outside/a'),('source','old/../current'),('member','../escape')]
        for field,value in changes:
            m=copy.deepcopy(self.m);m['entries'][0][field]=value
            with patch.object(Path,'lstat',side_effect=AssertionError('forbidden probe')):
                with self.assertRaises(Refusal):q.planned(m)
        m=copy.deepcopy(self.m);m['entries'].append(m['entries'][0])
        with self.assertRaises(Refusal):q.normalize(m)
    def test_symlink_hardlink_and_special_are_refused(self):
        # Only this synthetic fixture creates links; the helper never follows them.
        source=self.w/'old'/'a.sqlite3';source.rename(self.w/'held-test-original')
        source.symlink_to(self.w/'held-test-original')
        with self.assertRaises((Refusal,OSError)):q.planned(self.m)
        source.unlink();os.link(self.w/'held-test-original',source)
        with self.assertRaises(Refusal):q.planned(self.m)
        source.unlink();os.mkfifo(source)
        with self.assertRaises(Refusal):q.planned(self.m)
    def plain(self,p):
        with q.file_fd(p) as (fd,info,_):return os.read(fd,info['size']+1)
    def test_opt_in_xattr_roundtrip_and_collision(self):
        source=self.w/'old'/'a.sqlite3'
        attrs={'user.wb-provenance':b'\x00\xfforiginal','user.wb-empty':b''}
        for name,value in attrs.items():os.setxattr(source,name,value)
        original_attrs={name:os.getxattr(source,name) for name in os.listxattr(source)}
        before=q.raw_hash(source,capture_supplementary=True)
        self.m['supplementary_metadata']=q.SUPPLEMENTARY_METADATA
        self.save()

        self.packed()
        self.assertEqual(self.transition('isolate')['state'],'ISOLATED')
        self.assertFalse(source.exists())
        lookup=self.reference(item=before['sha256'])
        recorded=lookup['mapping']['matches'][0]['metadata']
        expected={name:base64.b64encode(value).decode('ascii') for name,value in original_attrs.items()}
        self.assertEqual({name:original_attrs[name] for name in attrs},attrs)
        self.assertEqual(recorded['xattrs'],expected)
        self.assertEqual(q.metadata(before['metadata']),recorded)

        source.write_bytes(b'new current file')
        os.setxattr(source,'user.wb-provenance',b'new current value')
        with self.assertRaises(Refusal):self.transition('rollback',item_ids=['a'])
        self.assertEqual(source.read_bytes(),b'new current file')
        self.assertEqual(os.getxattr(source,'user.wb-provenance'),b'new current value')
        source.rename(self.w/'current-newly-written')

        self.assertEqual(self.transition('rollback')['state'],'RESTORED')
        self.assertEqual(source.read_bytes(),self.a)
        self.assertEqual(q.metadata(q.raw_hash(source,capture_supplementary=True)['metadata']),recorded)
        self.assertEqual({name:os.getxattr(source,name) for name in os.listxattr(source)},original_attrs)

    def test_opt_in_rejects_changed_or_unsupported_xattrs(self):
        source=self.w/'old'/'a.sqlite3'
        self.m['supplementary_metadata']=q.SUPPLEMENTARY_METADATA
        self.save()
        with patch.object(q.os,'listxattr',return_value=['security.capability']):
            with self.assertRaisesRegex(Refusal,'Unsupported extended attribute'):q.planned(self.m)
        self.assertFalse(self.batch.exists())

        os.setxattr(source,'user.wb-provenance',b'original')
        self.packed()
        os.setxattr(source,'user.wb-provenance',b'changed after verification')
        with self.assertRaises(Refusal):self.transition('isolate')
        self.assertEqual(source.read_bytes(),self.a)
        self.assertEqual(os.getxattr(source,'user.wb-provenance'),b'changed after verification')
        self.assertTrue((self.batch/'archives'/'a.tar.xz').is_file())

    def test_contained_control_must_be_explicitly_protected(self):
        self.m['control_root']='old/private-control'
        (self.w/self.m['control_root']).mkdir(mode=0o700)
        with self.assertRaisesRegex(Refusal,'contained control'):q.normalize(self.m)
        self.m['protected_paths'].append(self.m['control_root'])
        with patch.object(q,'resource_gate',side_effect=self.gate):
            core,_,_=q.planned(self.m)
        self.assertEqual(set(core['source_metadata']),{'a','b'})
        forbidden=self.m['control_root']+'/private-file'
        self.m['entries'][0].update(source=forbidden,member=forbidden)
        with self.assertRaisesRegex(Refusal,'Protected source'):q.normalize(self.m)

    def test_full_archive_and_plain_roundtrip_metadata(self):
        original={e['id']:q.raw_hash(self.w/e['source']) for e in self.m['entries']}
        self.packed();v=q.read_json(self.batch/'verification.json')
        self.assertEqual(set(v['units']),{'a','b'});self.assertEqual(len(list((self.batch/'archives').iterdir())),2)
        for e in self.m['entries']:
            u=v['units'][e['id']];self.assertTrue(u['proof']['full_plain_byte_roundtrip'])
            self.assertEqual(u['full_materialized_bytes'],original[e['id']]['bytes'])
            self.assertEqual(q.stable(q.raw_hash(self.w/e['source'])['metadata']),q.stable(original[e['id']]['metadata']))
            self.assertEqual(q.raw_hash(self.w/e['source'])['sha256'],original[e['id']]['sha256'])
            self.assertFalse((self.batch/'restore'/('verify-'+e['id'])/e['id']).exists())
            self.assertEqual((self.batch/u['receipt']['archive_path']).stat().st_mode&0o777,0o600)
        for p in (self.batch,self.batch/'restore',self.batch/'archives'):self.assertEqual(p.stat().st_mode&0o777,0o700)
        self.assertFalse((self.batch/'hold').exists())
    def test_source_or_archive_tamper_prevents_isolation(self):
        self.packed();(self.w/'old'/'a.sqlite3').write_bytes(b'changed')
        with self.assertRaises(Refusal):self.transition('isolate')
        self.assertTrue((self.w/'old'/'b.bin').exists())
        self.assertEqual(q.read_json(self.batch/'state.json')['state'],'HOLD')
    def test_archive_corruption_refused_before_movement(self):
        self.packed();p=self.batch/'archives'/'a.tar.xz'
        with p.open('r+b') as f:f.seek(30);f.write(b'corrupt')
        with self.assertRaises(Refusal):self.transition('isolate')
        self.assertEqual(self.plain(self.w/'old'/'a.sqlite3'),self.a)
    def test_interrupt_after_first_retirement_then_resume(self):
        self.packed();real=q.append
        def fail(batch,name,event):
            out=real(batch,name,event)
            if event.get('event')=='complete' and event.get('operation')=='isolate' and event.get('id')=='a':raise RuntimeError('synthetic interruption after first completion')
            return out
        with patch.object(q,'append',side_effect=fail):
            with self.assertRaises(RuntimeError):self.transition('isolate')
        self.assertFalse((self.w/'old'/'a.sqlite3').exists());self.assertTrue((self.batch/'archives'/'a.tar.xz').exists())
        self.assertEqual(self.plain(self.w/'old'/'b.bin'),self.b)
        self.assertEqual(self.transition('isolate')['state'],'ISOLATED')
        self.assertFalse((self.w/'old'/'b.bin').exists())
    def test_interrupt_after_detachment_recovers_private_verified_bytes(self):
        self.packed();real=q.append
        def fail(batch,name,event):
            out=real(batch,name,event)
            if event.get('event')=='detached' and event.get('operation')=='isolate':raise RuntimeError('synthetic detached interruption')
            return out
        with patch.object(q,'append',side_effect=fail):
            with self.assertRaises(RuntimeError):self.transition('isolate')
        self.assertEqual(self.transition('isolate')['state'],'ISOLATED')
        self.assertFalse((self.w/'old'/'a.sqlite3').exists())
    def test_replacement_race_is_detached_preserved_never_deleted(self):
        self.packed();original=q.os.rename;replaced=False
        def race(src,dst,*args,**kw):
            nonlocal replaced
            if src=='a.sqlite3' and not replaced:
                replaced=True
                # Replace the external final name in the exact vulnerable window.
                p=self.w/'old'/'a.sqlite3';p.rename(self.w/'original-race-oracle')
                p.write_bytes(b'NEW CURRENT BYTES')
            return original(src,dst,*args,**kw)
        with patch.object(q.os,'rename',side_effect=race):
            with self.assertRaises(Refusal):self.transition('isolate')
        slots=list((self.batch/'detached').glob('*/raw'))
        self.assertEqual(len(slots),1);self.assertEqual(self.plain(slots[0]),b'NEW CURRENT BYTES')
        self.assertEqual(self.plain(self.w/'original-race-oracle'),self.a)
        self.assertEqual(self.plain(self.w/'old'/'b.bin'),self.b)
        self.assertEqual(q.read_json(self.batch/'state.json')['state'],'HOLD')
    def test_rollback_never_overwrites_new_current_bytes(self):
        self.packed();self.transition('isolate')
        current=self.w/'old'/'a.sqlite3';current.write_bytes(b'NEW CURRENT DATA')
        with self.assertRaises(Refusal):self.transition('rollback',item_ids=['a'])
        self.assertEqual(self.plain(current),b'NEW CURRENT DATA');self.assertTrue((self.batch/'archives'/'a.tar.xz').exists())
    def test_subset_restore_never_opens_unrelated_archive(self):
        self.packed();self.transition('isolate');real=q.file_fd
        @q.contextlib.contextmanager
        def guarded(path,*args,**kwargs):
            if Path(path)==self.batch/'archives'/'b.tar.xz':raise AssertionError('Unrelated B archive payload opened')
            with real(path,*args,**kwargs) as value:yield value
        with patch.object(q,'file_fd',side_effect=guarded):
            r=self.transition('rollback',item_ids=['a'])
        self.assertEqual(r['restored_item_ids'],['a']);self.assertEqual(self.plain(self.w/'old'/'a.sqlite3'),self.a)
        self.assertFalse((self.w/'old'/'b.bin').exists());self.assertEqual(r['remaining_isolated_item_ids'],['b'])
    def test_full_hash_lookup_never_opens_any_archive_and_unknown_explicit(self):
        self.packed();real=q.file_fd
        @q.contextlib.contextmanager
        def guarded(path,*args,**kwargs):
            if 'archives' in Path(path).parts:raise AssertionError('Lookup opened compressed payload')
            with real(path,*args,**kwargs) as value:yield value
        with patch.object(q,'file_fd',side_effect=guarded):
            a=self.reference(item=digest(self.a));unknown=self.reference(item='0'*64)
        self.assertTrue(a['mapping']['found']);self.assertEqual(a['mapping']['matches'][0]['archive'],'archives/a.tar.xz')
        self.assertFalse(unknown['mapping']['found']);self.assertEqual(unknown['mapping']['matches'],[])
    def test_missing_or_changed_authority_prevents_retirement(self):
        self.packed();(self.w/'authority.txt').write_bytes(b'different authority')
        with self.assertRaises(Refusal):self.transition('isolate')
        self.assertTrue((self.w/'old'/'a.sqlite3').exists());self.assertTrue((self.w/'old'/'b.bin').exists())
    def test_required_workflows_reference_origins_and_candidate(self):
        self.packed();self.assertEqual(self.ev()['decision'],'HOLD')
        self.workload('baseline');self.transition('isolate');self.assertEqual(self.ev()['decision'],'HOLD')
        self.workload('after');self.reference();self.assertEqual(self.ev()['decision'],'PROVISIONAL_DISPOSAL_CANDIDATE')
        for origin in ('bookkeeping','historical-static'):self.reference(origin)
        self.assertEqual(self.ev()['decision'],'PROVISIONAL_DISPOSAL_CANDIDATE')
        self.reference('operational');r=self.ev();self.assertEqual(r['decision'],'HOLD');self.assertFalse(r['deletion_authorized'])
    def test_unknown_origin_and_incomparable_or_failed_workflow_hold(self):
        self.packed();self.workload('baseline');self.transition('isolate');self.workload('after',coverage_identity='wrong')
        self.assertEqual(self.ev()['decision'],'HOLD')
        self.workload('after');self.reference('unknown');self.assertEqual(self.ev()['decision'],'HOLD')
    def test_release_permission_checked_before_any_payload_open(self):
        self.packed();self.transition('isolate');real=q.file_fd
        @q.contextlib.contextmanager
        def guarded(path,*args,**kwargs):
            if 'archives' in Path(path).parts or Path(path) in (self.w/'old'/'a.sqlite3',self.w/'old'/'b.bin'):raise AssertionError('Unapproved payload open')
            with real(path,*args,**kwargs) as value:yield value
        variants=[None,self.m['archive_only_authority']]
        for fields in ({'operations':['use']},{'manifest_sha256':'0'*64},{'item_ids':['*']},{'archive_sha256_by_id':{'a':'0'*64}},{'input_sha256':'0'*64}):
            variants.append(self.permission(['a'],**fields))
            # Preserve this exact variant in a separate bounded proof path.
            raw=(self.w/variants[-1]['path']).read_bytes();name='bad-'+str(len(variants))+'.json';(self.w/name).write_bytes(raw)
            variants[-1]={'path':name,'sha256':digest(raw)}
        variants.append({'path':'control/test-batch/archives/a.tar.xz','sha256':'0'*64})
        for permission in variants:
            with patch.object(q,'file_fd',side_effect=guarded),patch.object(q,'resource_gate',side_effect=self.gate):
                with self.assertRaises(Refusal):q.run('rollback',self.request(item_ids=['a'],access_authority=permission,criticality='critical'),True)
        self.assertFalse((self.w/'old'/'a.sqlite3').exists())
    def test_lookup_joins_declared_active_alternative_without_payload_reads(self):
        self.m['entries'][0]['active_alternatives']=[{'id':'current-C','path':'current','original_sha256':None,
            'source_edition':'active-v1','relationship':'newer related capture','equivalence':'unknown',
            'provenance':{'source':'explicit toy owner declaration','evidence':'workflow.txt'}}]
        self.save();self.packed();self.transition('isolate');real=q.file_fd
        @q.contextlib.contextmanager
        def guarded(path,*args,**kwargs):
            if 'archives' in Path(path).parts or Path(path)==self.w/'current':raise AssertionError('Lookup payload open')
            with real(path,*args,**kwargs) as value:yield value
        with patch.object(q,'file_fd',side_effect=guarded):out=self.reference(item=digest(self.a))
        match=out['mapping']['matches'][0]
        self.assertEqual(match['recorded_quarantine_stage'],'FIRST_STAGE_QUARANTINE')
        self.assertEqual(match['active_alternatives'][0]['equivalence'],'unknown');self.assertIsNone(match['active_alternatives'][0]['original_sha256'])
        self.assertFalse(match['payload_access_authorized'])
    def test_interrupted_published_rollback_recovers_without_overwrite(self):
        self.packed();self.transition('isolate');real=q.append
        def fail(batch,name,event):
            out=real(batch,name,event)
            if event.get('event')=='published' and event.get('operation')=='rollback':raise RuntimeError('synthetic publication interruption')
            return out
        with patch.object(q,'append',side_effect=fail):
            with self.assertRaises(RuntimeError):self.transition('rollback',item_ids=['a'])
        self.assertEqual(self.plain_linked(self.w/'old'/'a.sqlite3'),self.a)
        self.transition('rollback',item_ids=['a'])
        self.assertEqual(self.plain(self.w/'old'/'a.sqlite3'),self.a);self.assertEqual((self.w/'old'/'a.sqlite3').stat().st_nlink,1)
    def plain_linked(self,p):
        with q.file_fd(p,links=(1,2)) as (fd,info,_):return os.read(fd,info['size']+1)
    def test_strict_tar_decoder_rejects_unexpected_bytes_links_and_bounds(self):
        self.packed();batch,core,state=q.load_batch(self.batch);v,index=q.index_records(batch,core,state)
        receipt=v['units']['a']['receipt'];saved=core['source_metadata']['a']
        import io,tarfile,lzma
        for fault in ('wrong-bytes','extra-member','unsafe-path','link','decoded-bound'):
            ap=self.batch/'archives'/('bad-'+fault+'.tar.xz')
            with tarfile.open(ap,'w:xz',format=tarfile.PAX_FORMAT,preset=6|lzma.PRESET_EXTREME) as archive:
                t=tarfile.TarInfo('../escape' if fault=='unsafe-path' else 'old/a.sqlite3');t.size=len(self.a)
                t.mode=saved['mode']&0o7777;t.uid=saved['uid'];t.gid=saved['gid'];t.mtime=saved['mtime_ns']//10**9
                t.pax_headers={'mtime':q.decimal_ns(saved['mtime_ns']),'wb.metadata':json.dumps(q.metadata(saved),sort_keys=True,separators=(',',':'))}
                data=(b'X'+self.a[1:]) if fault=='wrong-bytes' else self.a
                if fault=='link':t.type=tarfile.SYMTYPE;t.linkname='../../current';t.size=0
                archive.addfile(t,io.BytesIO(data))
                if fault=='extra-member':
                    extra=tarfile.TarInfo('extra');extra.size=1;archive.addfile(extra,io.BytesIO(b'x'))
            os.chmod(ap,0o600);r=copy.deepcopy(receipt);r['archive_path']=str(ap.relative_to(self.batch));p=q.raw_hash(ap)
            r['archive_sha256']=p['sha256'];r['archive_bytes']=p['bytes']
            if fault=='decoded-bound':r['tar_decoded_bound']=1024
            target=self.batch/'restore'/('bad-'+fault);target.mkdir(mode=0o700)
            with self.assertRaises(Refusal):q.verify_archive(self.batch,core,r,target)
    def test_hot_proof_tamper_and_unknown_resource_defer(self):
        self.packed();p=self.batch/'index.json';index=q.read_json(p);index['items'][0]['original_sha256']='0'*64;p.write_bytes(encoded(index))
        with self.assertRaises(Refusal):self.transition('isolate')
        self.assertTrue((self.w/'old'/'a.sqlite3').exists());self.assertTrue((self.w/'old'/'b.bin').exists())
        original=q.ad_resources.collect
        def unknown(*args,**kwargs):
            r=original(*args,**kwargs)
            for metric in r['points'][-1]['metrics']:
                if metric['name']=='effective_memory_available':metric['value']=None
            return r
        with patch.object(q.ad_resources,'collect',side_effect=unknown):
            core,preflight,_=q.planned(self.m);self.assertFalse(preflight['dispatch']['allowed'])
    def test_original_hash_can_map_to_multiple_history_items(self):
        (self.w/'old'/'b.bin').write_bytes(self.a);self.m['budget']['restore_bytes']=len(self.a);self.save();self.packed()
        out=self.reference(item=digest(self.a))
        self.assertEqual({x['id'] for x in out['mapping']['matches']},{'a','b'})
    def test_real_fresh_common_preflight_and_insufficient_restore(self):
        core,preflight,_=q.planned(self.m)
        self.assertTrue(preflight['dispatch']['allowed']);self.assertEqual(preflight['own_process']['pid'],os.getpid())
        self.assertIsNotNone(preflight['dispatch']['storage_plan']['actual_available_bytes'])
        self.assertEqual(preflight['codec_estimates']['encoder_bytes'],192*q.MIB)
        (self.w/'ACTUAL_COMMON_PREFLIGHT.json').write_bytes(encoded(preflight))
        m=copy.deepcopy(self.m);m['budget']['restore_bytes']=0
        with self.assertRaises(Refusal):q.planned(m)
        m=copy.deepcopy(self.m);m['budget']['owned_growth_budget_bytes']=0
        core,deferred,_=q.planned(m);self.assertFalse(deferred['dispatch']['allowed'])
        self.assertEqual(len(core['source_metadata']),2)
        self.assertFalse(list((self.w/'control').iterdir()))
        m=copy.deepcopy(self.m);m['budget']['memory_bytes']=1
        with self.assertRaises(Refusal):q.planned(m)

if __name__=='__main__':unittest.main()
