"""Portable externally specified headroom vectors; no model/native launch. MIT."""
import copy,errno,hashlib,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import ad_memory as m
from ad_common import Refusal,now,process_identity,write
from ad_resources import native_preflight

class EffectiveMemory(unittest.TestCase):
    def setUp(self):
        self.identity={'pid':99,'start_ticks':'1','boot_id':'boot','argv_sha256':'command'}
        self.files={'/proc/99/cgroup':'0::/parent/leaf\n','/proc/99/mountinfo':'1 0 0:1 / /virtual-cgroup rw - cgroup2 cgroup rw\n','/proc/meminfo':'MemAvailable: 800 kB\n'}
        self.files['/proc/'+str(os.getpid())+'/mountinfo']=self.files['/proc/99/mountinfo']
        for suffix in ('','/parent','/parent/leaf'):
            base='/virtual-cgroup'+suffix
            self.files[base+'/cgroup.controllers']='memory'
            self.files[base+'/cgroup.subtree_control']='memory'
            if suffix:
                self.files[base+'/cgroup.type']='domain'
                self.files[base+'/memory.max']='max'
                self.files[base+'/memory.current']='100'
    def source(self,path,exclusions,limit=4096):
        path=str(path);value=self.files.get(path)
        row={'path':path,'observed_at_utc':now(),'unit':'bytes'}
        if value is None:return {**row,'errno':errno.ENOENT,'unavailable_reason':'FileNotFoundError'}
        if isinstance(value,int):return {**row,'errno':value,'unavailable_reason':'PermissionError'}
        return {**row,'text':value,'sha256':hashlib.sha256(value.encode()).hexdigest(),'bytes_read':len(value)}
    def resolve(self):
        with patch.object(m,'_source',side_effect=self.source),patch.object(m,'process_identity',return_value=self.identity):
            return m.effective_memory(self.identity,[self.identity])
    def test_finite_minimum_not_overlapping_sum(self):
        self.files['/virtual-cgroup/parent/memory.max']='1000'
        self.files['/virtual-cgroup/parent/memory.current']='400'
        self.files['/virtual-cgroup/parent/leaf/memory.max']='900'
        self.files['/virtual-cgroup/parent/leaf/memory.current']='200'
        result=self.resolve();self.assertTrue(result['complete']);self.assertEqual(result['value'],600)
        self.files['/virtual-cgroup/parent/memory.current']='1001';self.assertEqual(self.resolve()['value'],0)
    def test_uncapped_only_after_complete_root(self):
        self.assertEqual(self.resolve()['value'],819200)
        self.files['/virtual-cgroup/memory.max']='max'
        result=self.resolve();self.assertIsNone(result['value']);self.assertFalse(result['complete'])
    def test_disabled_leaf_requires_positive_inheritance(self):
        leaf='/virtual-cgroup/parent/leaf'
        for name in ('memory.max','memory.current'):del self.files[leaf+'/'+name]
        self.files[leaf+'/cgroup.controllers']=''
        self.files['/virtual-cgroup/parent/cgroup.subtree_control']=''
        result=self.resolve();self.assertEqual(result['value'],819200)
        self.assertEqual(result['ancestors'][0]['classification'],'controller-disabled-inherited')
        del self.files['/virtual-cgroup/parent/cgroup.subtree_control'];self.assertIsNone(self.resolve()['value'])
    def test_hidden_ambiguous_malformed_unreadable_and_traversal_refuse(self):
        cases=[('/proc/99/mountinfo','1 0 0:1 /hidden /virtual-cgroup rw - cgroup2 cgroup rw\n'),('/proc/99/cgroup','0::/parent/../leaf\n'),('/proc/99/cgroup','0::/a\n0::/b\n'),('/virtual-cgroup/parent/memory.max','NaN'),('/virtual-cgroup/parent/memory.current','-1'),('/virtual-cgroup/parent/memory.max',errno.EACCES),('/proc/meminfo','MemAvailable: 800 bytes\n')]
        for path,value in cases:
            with self.subTest(path=path,value=value):
                old=self.files.get(path);self.files[path]=value
                result=self.resolve();self.assertIsNone(result['value']);self.assertTrue(result['unavailable_reason']);self.files[path]=old
    def test_stale_or_unpermitted_target_and_changed_membership(self):
        with patch.object(m,'process_identity',return_value=None):self.assertIsNone(m.effective_memory(self.identity,[self.identity])['value'])
        with patch.object(m,'process_identity',return_value=self.identity):self.assertIsNone(m.effective_memory(self.identity,[])['value'])
        original=self.source;calls=0
        def changing(path,*args):
            nonlocal calls
            row=original(path,*args)
            if str(path)=='/proc/99/cgroup':
                calls+=1
                if calls>1:row['sha256']='changed'
            return row
        with patch.object(m,'_source',side_effect=changing),patch.object(m,'process_identity',return_value=self.identity):
            self.assertIsNone(m.effective_memory(self.identity,[self.identity])['value'])
        with patch.object(m,'_source',side_effect=self.source),patch.object(m,'process_identity',side_effect=[self.identity,None]):
            self.assertIsNone(m.effective_memory(self.identity,[self.identity])['value'])
    def test_symlink_exclusion_and_source_size_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/'target';target.write_text('test');alias=root/'alias';alias.symlink_to(target)
            with self.assertRaises(Refusal):m._source(alias,[])
            with self.assertRaises(Refusal):m._source(target,[root])
            with self.assertRaises(Refusal):m._source(target,[],2)
    def test_current_owned_preflight_reaches_inert_launch_boundary(self):
        identity=process_identity(os.getpid());proof=m.effective_memory(identity,[identity])
        if not proof['complete']:self.skipTest('Current platform lacks supported complete hierarchy: '+proof['unavailable_reason'])
        if proof['value']<16384:self.skipTest('Current headroom cannot support inert fixture')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);actor={'name':'fixture-qa','thread_id':'fixture-child'}
            write(root/'run.json',{'worker':identity,'manager_process':None,'active_steps':{},'active_checks':{}})
            cost={'memory_bytes':8192,'observation_overhead_bytes':8192,'disk_bytes':1,'estimated_seconds':1,'basis':'Inert boundary payload 8KiB plus observation 8KiB; no model estimate'}
            config={'resource_run_dir':tmp,'resources':{'enabled':True,'costs':{'qa':cost}},'roles':{'qa':'fixture-qa'},'project':tmp,'workspace':tmp,'exclusions':[],'codex':'never-executed','profile_selection':{'parent_thread':'parent'},'native_turn_seconds':1}
            self.assertTrue(native_preflight(config,actor)['allowed'])
            from ad_native import Native
            # A sentinel is reached only after actual preflight allows; no process is created.
            with patch('ad_native.subprocess.Popen',side_effect=RuntimeError('inert launch boundary')) as launch:
                with self.assertRaisesRegex(RuntimeError,'inert launch boundary'):Native(config,actor,root/'native').phase('qa','Inert boundary only')
                self.assertEqual(launch.call_count,1)
            # An unavailable resolver proof must never reach that same boundary.
            unknown={**proof,'complete':False,'value':None,'unavailable_reason':'unreadable hierarchy'}
            with patch('ad_memory.effective_memory',return_value=unknown),patch('ad_native.subprocess.Popen',side_effect=AssertionError('unexpected launch')) as launch:
                with self.assertRaises(Refusal):Native(config,actor,root/'deferred').phase('qa','Inert unknown boundary')
                self.assertEqual(launch.call_count,0)

if __name__=='__main__':unittest.main(verbosity=2)
