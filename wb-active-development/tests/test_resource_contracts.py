"""Portable resource/workload/refusal contracts; no consumer measurements. MIT."""
import sys,os,copy,tempfile,unittest,json,hashlib,subprocess
from pathlib import Path
sys.dont_write_bytecode=True
PROJECT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(PROJECT/'wb-active-development/scripts'))
import ad_resources as r
from ad_common import Refusal,process_identity
class ResourceContract(unittest.TestCase):
 def setUp(self):
  self.w={'schema':'wb.active-development.workload.v1','workload_id':'owned-fixture','revision':'before','environment':{'python':sys.version},'configuration':{'cache':True},'start_state':'empty owned fixture','ordered_operations':['allocate','read','retain useful cache'],'repeats':2,'method':'sample phase boundaries','sampling':{'samples':1},'stabilization':'bounded idle after final op','functional_oracle':'frozen.content-hash.v1','evidence':['check-log'],'uncertainty':'sampled peaks can miss transient work'}
  self.b={'schema':'wb.active-development.baseline.v1','workload':self.w,'metric':'rss','unit':'bytes','scope':'process','source':'owned-fixture','target':'owned target','method':'phase samples','limitations':'synthetic cycle summary','cycles':[{'initial':10,'peak':100,'post':20,'stabilization_seconds':.1,'functional_pass':True,'evidence':['frozen functional hash']} for _ in range(2)]}
  self.a=copy.deepcopy(self.b);self.a['workload']['revision']='after';self.a['tradeoffs']='Measured synthetic peak decrease; useful cache/content/recovery identical'
  for c in self.a['cycles']:c['peak']=70
  self.t={'minimum_fraction':.2,'max_retained_growth':15,'justification':'synthetic fixture known excess allocation; leave useful cache'}
 def test_owned_measurement_units_and_unknown(self):
  identity=process_identity(os.getpid());v=r.collect(identity,[identity],Path(os.environ.get('TMPDIR','/tmp')),{'samples':2,'interval_seconds':.01},scope_root=Path(os.environ.get('TMPDIR','/tmp')))
  metrics={m['name']:m for m in v['points'][0]['metrics']}
  self.assertGreater(metrics['rss']['value'],0);self.assertEqual(metrics['rss']['unit'],'bytes')
  for key in ['heap','compressed','swap','cgroup_memory','temporary_growth']:self.assertIsNone(metrics[key]['value']);self.assertTrue(metrics[key]['unavailable_reason'])
  self.assertLessEqual(v['record_bytes'],131072);self.assertEqual(v['record_bytes'],len(r.encoded(v)))
 def test_unauthorized_and_stale_refusal(self):
  identity=process_identity(os.getpid())
  with self.assertRaises(Refusal):r.sample(identity,[],Path(__file__).parent)
  stale={**identity,'start_ticks':'wrong'}
  with self.assertRaises(Refusal):r.sample(stale,[stale],Path(__file__).parent)
 def test_exclusion_and_symlink_before_observation(self):
  identity=process_identity(os.getpid());root=Path(os.environ.get('TMPDIR','/tmp'))
  with self.assertRaises(Refusal):r.sample(identity,[identity],root,exclusions=[root])
  with tempfile.TemporaryDirectory(dir=root) as tmp:
   alias=Path(tmp)/'alias';alias.symlink_to(root,target_is_directory=True)
   with self.assertRaises(Refusal):r.sample(identity,[identity],alias)
 def test_numeric_refusals(self):
  for bad in [{'samples':True},{'samples':121},{'interval_seconds':0},{'max_seconds':float('nan')},{'max_record_bytes':10**9},{'max_overhead_seconds':-1},{'samples':120,'interval_seconds':5,'max_seconds':1}]:
   with self.subTest(bad=bad),self.assertRaises(Refusal):r.policy(bad)
 def test_repeated_compatible_comparison(self):
  result=r.compare(self.b,self.a,self.t);self.assertTrue(result['improved']);self.assertEqual(result['retained_growth_by_cycle'],[10,10])
 def test_functional_loss_never_win(self):
  self.a['cycles'][1]['functional_pass']=False
  with self.assertRaises(Refusal):r.compare(self.b,self.a,self.t)
 def test_material_identity_and_units_refused(self):
  for key,value in [('environment','other'),('configuration','changed'),('method','different'),('workload_id','different'),('start_state','different'),('ordered_operations',['different']),('sampling',{'samples':2}),('stabilization','different'),('functional_oracle','different'),('uncertainty','different')]:
   a=copy.deepcopy(self.a);a['workload'][key]=value
   with self.assertRaises(Refusal):r.compare(self.b,a,self.t)
  a=copy.deepcopy(self.a);a['unit']='seconds'
  with self.assertRaises(Refusal):r.compare(self.b,a,self.t)
  for key,value in [('scope','filesystem'),('method','different'),('source','different')]:
   a=copy.deepcopy(self.a);a[key]=value
   with self.assertRaises(Refusal):r.compare(self.b,a,self.t)
 def test_missing_workload_nonfinite_and_threshold(self):
  w=copy.deepcopy(self.w);del w['stabilization']
  with self.assertRaises(Refusal):r.workload(w)
  a=copy.deepcopy(self.a);a['cycles'][0]['post']=float('inf')
  with self.assertRaises(ValueError):r.compare(self.b,a,self.t)
  with self.assertRaises(Refusal):r.compare(self.b,self.a,{**self.t,'justification':''})
 def test_known_unsafe_and_unknown_dispatch_defers(self):
  cost={'memory_bytes':100,'disk_bytes':50,'observation_overhead_bytes':5,'estimated_seconds':1,'basis':'owned fixture explicit estimate'}
  def available(memory):return {'schema':r.VERSION,'end_utc':r.now(),'points':[{'metrics':[r.metric('effective_memory_available',memory,'bytes','effective-execution-limit','synthetic-frozen-fixture','owned fixture','known headroom','unknown' if memory is None else None),r.metric('disk_available',1000,'bytes','filesystem','synthetic-frozen-fixture','owned fixture','known disk')]}]}
  for memory in [None,50]:self.assertFalse(r.dispatch({},available(memory),[],cost)['allowed'])
  self.assertTrue(r.dispatch({},available(1000),[],cost)['allowed'])
  self.assertFalse(r.dispatch({'max_concurrency':1},available(1000),[process_identity(os.getpid())],cost)['allowed'])
  v=available(1000);v['end_utc']='2000-01-01T00:00:00+00:00'
  with self.assertRaises(Refusal):r.dispatch({},v,[],cost)
  v=available(1000);v['points'][0]['metrics'][1]['scope']='process'
  with self.assertRaises(Refusal):r.dispatch({},v,[],cost)
 def test_cumulative_and_available_metrics_cannot_claim_peak_wins(self):
  for metric,unit,scope in [('cpu_time','seconds','process'),('read_bytes','bytes','process'),('write_bytes','bytes','process'),('disk_available','bytes','filesystem')]:
   before=copy.deepcopy(self.b);after=copy.deepcopy(self.a)
   for value in (before,after):value.update(metric=metric,unit=unit,scope=scope)
   with self.subTest(metric=metric),self.assertRaises(Refusal):r.compare(before,after,self.t)
if __name__=='__main__':
 if '--fault' in sys.argv:
  sys.argv.remove('--fault');os.environ['RESOURCE_FAULT']='1'
  case=ResourceContract('test_functional_loss_never_win')
  original=r.baseline
  def faulty(value):
   value=copy.deepcopy(value)
   for c in value['cycles']:c['functional_pass']=True
   return original(value)
  r.baseline=faulty
  result=unittest.TextTestRunner().run(unittest.TestSuite([case]));sys.exit(not result.wasSuccessful())
 unittest.main(verbosity=2)
