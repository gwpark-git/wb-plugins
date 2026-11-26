"""Portable admission persistence/refusal regressions; no native launch."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from ad_common import Refusal,load,write
from ad_run import persist_role_result

class ResourceAdmission(unittest.TestCase):
    def fixture(self,root,role,status):
        directory=Path(root);(directory/'tasks').mkdir();folder=directory/'steps'/'step-one';(folder/'scratch').mkdir(parents=True);(folder/'checks'/'check-one').mkdir(parents=True)
        actor={'thread_id':'specialist'};task={'id':'task-one','stage':'initial','steps':[],'allowed_write_paths':['product']}
        step={'id':'step-one','task_id':'task-one','role':role,'actor':actor,'source_before':{}}
        state={'schema':'wb.active-development.run.v1','id':'run-one','run_dir':str(directory),'manager':{'thread_id':'manager'},'expected_sources':{},'active_steps':{'step-one':step}}
        link=folder/'scratch'/'resource-one.json'
        write(link,{'schema':'wb.active-development.resources.v1','run_id':'run-one','task_id':'task-one','step_id':'step-one','created_by_thread':'specialist','acceptance_granted':False})
        write(directory/'tasks'/'task-one.json',{**task,'resource_evidence':[str(link)]});write(directory/'run.json',state)
        after={'product':'edition'} if role=='development' and status=='implemented' else {}
        checks=['check-one'] if status in ('passed','finding') else []
        write(folder/'checks'/'check-one'/'receipt.json',{'step_id':'step-one','native_thread_id':'specialist','sources_before':{},'sources_after':after,'matched_expected_exit':True,'exit_code':0})
        result={'status':status,'summary':'Portable fixture','checks':checks,'findings':['Fixture discrepancy'] if status=='finding' else [],'evidence':[],'next_action':'None'}
        return directory,{'protected_paths':[],'exclusions':[]},state,task,step,result,after,link

    def test_all_role_outcomes_preserve_links(self):
        for role,status in [('qa','no-finding'),('qa','finding'),('qa','blocked'),('development','implemented'),('development','partial'),('ci','passed'),('ci','failed'),('verify','passed'),('verify','failed')]:
            with self.subTest(role=role,status=status),tempfile.TemporaryDirectory() as root:
                directory,config,state,task,step,result,after,link=self.fixture(root,role,status)
                admitted,outcome=persist_role_result(directory,config,state,task,step,result,after)
                self.assertEqual(admitted['resource_evidence'],[str(link)])
                self.assertEqual(load(directory/'tasks'/'task-one.json')['resource_evidence'],[str(link)])
                self.assertEqual(load(directory/'run.json')['expected_sources'],after)
                self.assertTrue((directory/'steps'/'step-one'/'outcome.json').is_file())

    def test_workload_and_manager_links_are_preserved(self):
        from ad_resources import WORKLOAD_FIELDS
        for schema in ('wb.active-development.workload.v1','wb.active-development.resources.v1'):
            with self.subTest(schema=schema),tempfile.TemporaryDirectory() as root:
                directory,config,state,task,step,result,after,link=self.fixture(root,'qa','no-finding')
                evidence=load(link)
                if schema.endswith('workload.v1'):
                    evidence.update({key:'fixture' for key in WORKLOAD_FIELDS})
                    evidence.update(schema=schema,repeats=1,ordered_operations=['observe'],sampling={'samples':1})
                    write(link,evidence)
                else:
                    (directory/'scratch').mkdir();manager_link=directory/'scratch'/'resource-manager.json'
                    evidence.update(step_id=None,created_by_thread='manager');write(manager_link,evidence)
                    fresh=load(directory/'tasks'/'task-one.json');fresh['resource_evidence'].append(str(manager_link));write(directory/'tasks'/'task-one.json',fresh)
                admitted,_=persist_role_result(directory,config,state,task,step,result,after)
                self.assertIn(str(link),admitted['resource_evidence'])

    def test_changed_task_or_evidence_ownership_is_refused_without_write(self):
        for field in ('stage','source_versions','objective','run_id','task_id','step_id','created_by_thread','acceptance_granted','schema','outside','malformed','replacement','active_actor','run_sources'):
            with self.subTest(field=field),tempfile.TemporaryDirectory() as root:
                directory,config,state,task,step,result,after,link=self.fixture(root,'qa','no-finding')
                path=directory/'tasks'/'task-one.json'
                if field in ('stage','source_versions','objective'):
                    fresh=load(path);fresh[field]='changed';write(path,fresh)
                elif field=='outside':
                    fresh=load(path);fresh['resource_evidence']=[str(directory/'resource-other.json')];write(path,fresh);write(directory/'resource-other.json',load(link))
                elif field=='malformed':write(link,'not JSON')
                elif field=='replacement':task['resource_evidence']=['prior-link']
                elif field in ('active_actor','run_sources'):
                    fresh=load(directory/'run.json')
                    if field=='active_actor':fresh['active_steps']['step-one']['actor']={'thread_id':'other'}
                    else:fresh['expected_sources']={'changed':'edition'}
                    write(directory/'run.json',fresh)
                else:
                    evidence=load(link);evidence[field]='wrong';write(link,evidence)
                before=path.read_bytes()
                with self.assertRaises(Refusal):persist_role_result(directory,config,state,task,step,result,after)
                self.assertEqual(path.read_bytes(),before)
                self.assertFalse((directory/'steps'/'step-one'/'outcome.json').exists())

if __name__=='__main__':unittest.main()
