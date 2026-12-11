"""All four real helper specialty mappings; isolated records, no native job. MIT."""
import sys,json,hashlib,os,subprocess,tempfile,unittest
from pathlib import Path
sys.dont_write_bytecode=True
project=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(project/'wb-active-development/scripts'))
import ad_run
from ad_common import Refusal
class ResourceRoles(unittest.TestCase):
 def test_specialty_mapping_preserves_old_masters_snapshots_and_caller_lock(self):
  with tempfile.TemporaryDirectory() as tmp:
   w=Path(tmp);original=ad_run.PACKAGE
   try:
    fixture=w/'role-fixture';assets=fixture/'assets/profiles';assets.mkdir(parents=True)
    actual=ad_run.PACKAGE;templates={}
    for role in ad_run.ROLES:
     templates[role]=json.loads((actual/'assets/profiles'/(role+'.json')).read_text())
     old=dict(templates[role]);old.pop('resource_contract');old['template_version']=1;old['responsibilities']=old['responsibilities'][:-1]
     (assets/(role+'.json')).write_text(json.dumps(old))
    ad_run.PACKAGE=fixture
    config={'roles':ad_run.ROLES,'workspace':str(w),'agent_store':str(fixture/'store'),'agent_helper':str(Path(os.environ.get('WB_AGENT_PROFILES_HELPER', project/'wb-agent-profiles/scripts/agent_profiles.py'))),'exclusions':[]}
    subprocess.run([sys.executable,'-B',config['agent_helper'],'--root',config['agent_store'],'init'],check=True,capture_output=True)
    old_init=ad_run.initialize(config);old_hashes={role:hashlib.sha256(Path(row['master_path']).read_bytes()).hexdigest() for role,row in old_init.items()}
    a=ad_run.allocate(config,'manager','private-development-contract','Old immutable snapshot');snapshot=Path(a['snapshot_path']).read_bytes()
    for role,v in templates.items():(assets/(role+'.json')).write_text(json.dumps(v))
    try:ad_run.initialize({**config,'resources':{'enabled':True}})
    except Refusal as exc:assert 'Resource role mismatch' in str(exc)
    else:raise AssertionError('Resource enabled old masters must refuse')
    new_config={**config,'roles':{role:name+'-resource' for role,name in ad_run.ROLES.items()},'resources':{'enabled':True}}
    rows=ad_run.initialize(new_config);actors=[a]
    for role in ad_run.ROLES:
     actor=ad_run.allocate(new_config,role,'private-development-contract','Explicit resource role application');actors.append(actor)
     doc=json.loads(Path(actor['snapshot_path']).read_bytes());assert doc['persona']['resource_contract']=='wb.active-development.resource-roles.v1';assert doc['persona']==templates[role]
    assert Path(a['snapshot_path']).read_bytes()==snapshot
    assert ad_run.agent(config,'status',a['name'])['master_status']=='LOCKED'
    try:ad_run.agent(config,'state',a['name'],'--id',str(a['id']),'--caller','wrong-caller','--state','ACTIVE')
    except Refusal:pass
    else:raise AssertionError('Wrong caller accepted')
    for role,row in old_init.items():assert hashlib.sha256(Path(row['master_path']).read_bytes()).hexdigest()==old_hashes[role]
    for actor in actors:ad_run.memory(config,actor,'Bounded source role application fixture complete; no native process launched.',w/'role-application-result.json','DONE')
    (w/'role-application-result.json').write_text(json.dumps({'all_four_actual_snapshots_applied':True,'old_masters_snapshots_unchanged':True,'old_mapping_refused_in_resource_mode':True,'native_workflow_verified':False,'fixture_only':True},indent=2))
   finally:ad_run.PACKAGE=original
if __name__=='__main__':unittest.main(verbosity=2)
