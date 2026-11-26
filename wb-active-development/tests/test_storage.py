"""Storage boundaries using retained small fixtures and supplied numeric evidence."""
import copy,os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from ad_common import Refusal,digest,encoded,now
import ad_resources as resource
import ad_storage as storage

class Storage(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.project=Path(self.temp.name);self.root=self.project/'artifacts';self.root.mkdir()
        (self.root/'small').write_bytes(b'input');(self.root/'cache').write_bytes(b'useful-cache')
        self.settings={'storage':{'roots':{'all':str(self.root)},'max_files':16,'max_depth':4,'max_seconds':2}}
        self.config={'project':str(self.project),'exclusions':[],'resources':self.settings}
    def supplied(self,rows):
        entries=[{'path':str(self.root/name),'device':1,'inode':inode,'logical_bytes':size,
                  'allocated_bytes':None,'aliases':[str(self.root/name),*aliases]}
                 for name,inode,size,aliases in rows]
        return {'kind':'storage-measure','complete':True,'roots':[{'id':'all','path':str(self.root),'device':1}],
                'manifest':entries,'manifest_sha256':digest(encoded(entries)),
                'metrics':[resource.metric('storage_logical_bytes',sum(r['logical_bytes'] for r in entries),
                    'bytes','owned-artifacts','supplied-numeric-fixture',str(self.root),'numeric validator only')],
                'observed_at_utc':now(),'method':'numeric validator fixture','limitations':'Not an actual inventory'}
    def test_explicit_artifact_roots_do_not_inherit_source_skip(self):
        for name in ('.work','dist','build','node_modules','.git'):
            p=self.root/name;p.mkdir();(p/'known').write_bytes(b'123')
        result=storage.measure(self.config,['all']);total,scope=storage.validated(result)
        self.assertTrue(result['complete']);self.assertEqual(total,5+12+15)
        self.assertEqual(len(result['manifest']),7)
    def test_alias_scope_and_collision_are_refused_without_path_probes(self):
        outside=str(self.project/'unmeasured')
        values=[self.supplied([('a',1,4,[outside])]),
                self.supplied([('a',1,4,[]),('b',2,5,[str(self.root/'a')])])]
        for value in values:
            with self.subTest(value=value),patch.object(Path,'lstat',side_effect=AssertionError('Evidence validator probed path')):
                with self.assertRaises(Refusal):storage.validated(value)
    def test_replacement_removal_shrink_and_unattributed_delta(self):
        before=self.supplied([('replace',1,10,[]),('shrink',2,20,[]),('removed',3,30,[])])
        after=self.supplied([('replace',4,12,[]),('shrink',2,15,[]),('new',5,7,[])])
        result=storage.delta(before,after)
        self.assertEqual(result['logical_delta_bytes'],-26)
        self.assertEqual(result['changes']['replaced'][0]['logical_delta_bytes'],2)
        self.assertEqual(result['changes']['shrunk'][0]['logical_delta_bytes'],-5)
        self.assertEqual(result['changes']['removed'][0]['logical_delta_bytes'],-30)
        self.assertEqual(result['attribution']['status'],'unattributed')
        other=copy.deepcopy(after);other['roots'][0]['device']=2
        with self.assertRaises(Refusal):storage.delta(before,other)
    def test_changed_file_and_nested_filesystem_are_incomplete(self):
        original=os.stat;counter=0
        def changed(name,*args,**kwargs):
            nonlocal counter
            info=original(name,*args,**kwargs)
            if name=='small' and kwargs.get('dir_fd') is not None:
                counter+=1
                if counter>1:return SimpleNamespace(st_dev=info.st_dev,st_ino=info.st_ino,st_size=info.st_size+1,
                    st_mtime_ns=info.st_mtime_ns,st_ctime_ns=info.st_ctime_ns)
            return info
        with patch.object(storage.os,'stat',side_effect=changed):result=storage.measure(self.config,['all'])
        self.assertFalse(result['complete']);self.assertIsNone(result['metrics'][0]['value'])
        nested=self.root/'nested';nested.mkdir();(nested/'data').write_bytes(b'x')
        def other_device(name,*args,**kwargs):
            info=original(name,*args,**kwargs)
            if name=='nested' and kwargs.get('dir_fd') is not None:
                return SimpleNamespace(st_dev=info.st_dev+1,st_ino=info.st_ino,st_mode=info.st_mode)
            return info
        with patch.object(storage.os,'stat',side_effect=other_device):result=storage.measure(self.config,['all'])
        self.assertFalse(result['complete']);self.assertTrue(any('Nested filesystem' in x for x in result['issues']))
        with self.assertRaises(Refusal):storage.validated(result)
    def test_bounds_and_exclusion_are_visible(self):
        self.settings['storage']['max_files']=1
        with self.assertRaises(Refusal):storage.measure(self.config,['all'])
        self.settings['storage']['roots']['forbidden']=str(self.project/'external_references')
        with patch.object(Path,'lstat',side_effect=AssertionError('Forbidden target probe')):
            with self.assertRaises(Refusal):storage.measure(self.config,['forbidden'])
        with self.assertRaises(Refusal):storage.measure(self.config,[{}])
    def test_actual_filesystem_and_cost_budget_dispatch(self):
        settings=storage.configure(self.settings,self.project,[])
        target,space=storage.root_probe(settings,'all',[],self.project)
        availability={'schema':resource.VERSION,'end_utc':now(),'points':[{'metrics':[
            resource.metric('effective_memory_available',100,'bytes','effective-execution-limit','fixture','none','fixture'),
            {**resource.metric('disk_available',100,'bytes','filesystem','fixture',target['path'],'fixture'),
             'filesystem':{k:target[k] for k in ('device','inode','filesystem_id')}}]}]}
        cost={'memory_bytes':10,'disk_bytes':0,'observation_overhead_bytes':1,'estimated_seconds':1,'basis':'fixture',
              'storage':{'root_id':'all','temporary_bytes':20,'output_bytes':30,'reserve_bytes':40,'owned_growth_budget_bytes':50}}
        self.assertTrue(resource.dispatch(settings,availability,[],cost)['allowed'])
        for field,value in [('reserve_bytes',51),('owned_growth_budget_bytes',49),('root_id','missing')]:
            modified=copy.deepcopy(cost);modified['storage'][field]=value
            self.assertFalse(resource.dispatch(settings,availability,[],modified)['allowed'])
        mismatched=copy.deepcopy(availability);mismatched['points'][0]['metrics'][1]['filesystem']['device']+=1
        self.assertFalse(resource.dispatch(settings,mismatched,[],cost)['allowed'])
        settings['storage']['initial_filesystems']['all']['inode']+=1
        self.assertFalse(resource.dispatch(settings,availability,[],cost)['allowed'])
    def test_unknown_lifecycle_never_grants_cleanup(self):
        value=dict(path=str(self.root/'cache'),project='fixture',component='cache',purpose='unknown',
                   authoritative_location='unknown',retention='TEMPORARY',reproduction='unverified',
                   dependencies=['input'],consumers=['functional'],cleanup_eligibility=True,
                   authorization='supplied text does not execute',recovery='preserve')
        result=storage.classify(self.config,value)
        self.assertFalse(result['effective_cleanup_eligibility']);self.assertFalse(result['cleanup_authorized'])
        self.assertEqual((self.root/'cache').read_bytes(),b'useful-cache')

class FilesystemCapacity(unittest.TestCase):
    setUp=Storage.setUp
    def test_public_same_point_capacity_and_volume_dedup_preserve_artifacts(self):
        import json
        from ad_common import load,write
        nested=self.root/'nested';nested.mkdir();(nested/'output').write_bytes(b'x')
        self.settings['storage']['roots']['nested']=str(nested)
        self.config['resources']=storage.configure(self.settings,self.project,[])
        initial=copy.deepcopy(self.config['resources']['storage']['initial_filesystems'])
        directory=self.project/'inert-run';directory.mkdir()
        for name in ('scratch','tasks','steps'):(directory/name).mkdir()
        write(directory/'config.json',self.config)
        write(directory/'run.json',dict(schema='wb.active-development.run.v1',id='capacity-fixture',run_dir=str(directory),
              manager={'thread_id':'capacity-fixture'},active_steps={},active_checks={}))
        write(directory/'tasks/fixture.json',{'id':'fixture'})
        request=directory/'scratch/measure.json'
        write(request,{'action':'storage','operation':'measure','task_id':'fixture','root_ids':['all','nested']})
        original=os.fstatvfs;points=[]
        def same_point(fd):
            raw=original(fd);points.append((os.fstat(fd),raw));return raw
        before={n:(self.root/n).read_bytes() for n in ('small','cache')}
        with patch.dict(os.environ,CODEX_THREAD_ID='capacity-fixture'),patch.object(storage.os,'fstatvfs',side_effect=same_point):
            reply=resource.resource_command(directory,request)
        value=reply['result'];cohort=value['filesystem_capacity']
        self.assertEqual(len(cohort),1);point=cohort[0];info,raw=points[0]
        self.assertEqual(point['source'],'os.fstatvfs');self.assertEqual(point['scope'],'filesystem')
        self.assertEqual(point['unit'],'bytes');self.assertTrue(point['supported']);self.assertIsNone(point['unavailable_reason'])
        self.assertIn('shared',point['limitations'].lower());self.assertTrue(point['observed_at_utc'])
        self.assertEqual(point['filesystem'],{'device':info.st_dev,'filesystem_id':raw.f_fsid})
        self.assertEqual({r['id'] for r in point['roots']},{'all','nested'})
        expected={'total_bytes':raw.f_blocks*raw.f_frsize,'used_bytes':(raw.f_blocks-raw.f_bfree)*raw.f_frsize,
                  'free_bytes':raw.f_bfree*raw.f_frsize,'available_to_caller_bytes':raw.f_bavail*raw.f_frsize,
                  'reserved_or_unavailable_to_caller_bytes':(raw.f_bfree-raw.f_bavail)*raw.f_frsize}
        self.assertEqual(point['values'],expected)  # Same captured actual return, no second live-time comparison.
        self.assertEqual(load(reply['evidence_path'])['filesystem_capacity'],cohort)
        self.assertFalse(value['acceptance_granted']);self.assertEqual(storage.validated(value)[0],18)
        self.assertTrue(all(m['value'] is None for m in value['metrics'] if m['name'] in ('storage_physical_bytes','storage_reclaimable_bytes')))
        for root in value['roots']:self.assertEqual(set(root),{'id','path','device','inode','filesystem_id'})
        self.assertEqual(self.config['resources']['storage']['initial_filesystems'],initial)
        for ident in initial:self.assertEqual(storage.root_probe(self.config['resources'],ident,[],self.project)[0],initial[ident])
        self.assertEqual({n:(self.root/n).read_bytes() for n in before},before)
    def test_coherent_capacity_arithmetic_and_distinct_filesystem_records(self):
        raw=SimpleNamespace(f_frsize=4096,f_blocks=100,f_bfree=40,f_bavail=30)
        value=storage.capacity_point({'device':1,'inode':10,'filesystem_id':2},raw)
        self.assertEqual(value['values'],{'total_bytes':409600,'used_bytes':245760,'free_bytes':163840,
            'available_to_caller_bytes':122880,'reserved_or_unavailable_to_caller_bytes':40960})
        self.assertEqual(value['raw'],{'f_frsize':4096,'f_blocks':100,'f_bfree':40,'f_bavail':30})
        self.assertTrue(value['supported'])
        # Distinct volumes retain separate records; there is no aggregate summation.
        other=storage.capacity_point({'device':3,'inode':20,'filesystem_id':4},raw)
        self.assertNotEqual(value['filesystem'],other['filesystem'])
        # Synthetic distinct-provider identity calibration over two owned roots;
        # actual OS capacity arithmetic is checked separately at its captured point.
        nested=self.root/'nested';nested.mkdir();self.settings['storage']['roots']['nested']=str(nested)
        nested_inode=nested.stat().st_ino;original=storage.measured_filesystem
        def distinct(fd):
            identity,provider,reason=original(fd)
            identity['filesystem_id']=2 if identity['inode']==nested_inode else 1
            return identity,provider,reason
        with patch.object(storage,'measured_filesystem',side_effect=distinct):
            points=storage.measure(self.config,['all','nested'])['filesystem_capacity']
        self.assertEqual(len(points),2)
        self.assertEqual({point['filesystem']['filesystem_id'] for point in points},{1,2})
    def test_malformed_capacity_is_unknown_not_zero(self):
        original=dict(f_frsize=4096,f_blocks=100,f_bfree=40,f_bavail=30)
        for change in ({'f_frsize':0},{'f_blocks':-1},{'f_blocks':True},{'f_blocks':float('nan')},
                       {'f_bfree':101},{'f_bavail':41},{'f_bavail':-1},{'f_bfree':None}):
            with self.subTest(change=change):
                value=storage.capacity_point({'device':1,'inode':10,'filesystem_id':2},SimpleNamespace(**(original|change)))
                self.assertFalse(value['supported']);self.assertTrue(value['unavailable_reason'])
                self.assertTrue(all(v is None for v in value['values'].values()))
                encoded(value)  # Invalid provider NaN is not emitted as unsupported JSON.
    def test_unsupported_capacity_and_missing_root_keep_unknown_explicit(self):
        with patch.object(storage.os,'fstatvfs',side_effect=OSError('Synthetic unsupported provider')):
            result=storage.measure(self.config,['all'])
        self.assertTrue(result['complete']);self.assertEqual(storage.validated(result)[0],17)
        point=result['filesystem_capacity'][0]
        self.assertFalse(point['supported']);self.assertTrue(point['unavailable_reason'])
        self.assertTrue(all(v is None for v in point['values'].values()))
        self.settings['storage']['roots']['missing']=str(self.project/'not-mounted')
        result=storage.measure(self.config,['missing'])
        self.assertFalse(result['complete']);self.assertFalse((self.project/'not-mounted').exists())
        self.assertTrue(all(v is None for v in result['filesystem_capacity'][0]['values'].values()))
