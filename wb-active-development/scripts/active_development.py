#!/usr/bin/env python3
"""Explicit active-development controls using existing native agents and Profiles.

Distributed under the accompanying MIT license.
"""
from __future__ import annotations
import argparse,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
from ad_common import Refusal,inventory,load,write
from ad_recovery import recover_handoff,readmit_verification
from ad_ci_retry import prepare_ci_retry,retry_ci
from ad_run import config_input,initialize,start,status,control,reconcile,root_record,get_config,task_create,role_delegate,checkpoint,check_command,manager_worker

# Route explicit lifecycle, resource, and storage commands through their scoped owners.
def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('assess', help='Read one optional improvement assessment from JSON on stdin')
    sub.add_parser('compare', help='Compare two observed routes against case controls from JSON on stdin')
    for name in ['init','start']:
        p=sub.add_parser(name);p.add_argument('--config',type=Path,required=True)
    for name in ['status','inspect','pause','resume','stop','_worker']:
        p=sub.add_parser(name);p.add_argument('--run',type=Path,required=True)
    p=sub.add_parser('task');p.add_argument('--run',type=Path,required=True);p.add_argument('--spec',type=Path,required=True)
    p=sub.add_parser('delegate');p.add_argument('--run',type=Path,required=True);p.add_argument('--task',required=True);p.add_argument('--role',choices=['qa','development','ci','verify'],required=True);p.add_argument('--instruction-file',type=Path,required=True)
    p=sub.add_parser('checkpoint');p.add_argument('--run',type=Path,required=True);p.add_argument('--text',required=True)
    p=sub.add_parser('check');p.add_argument('--run',type=Path,required=True);p.add_argument('--step',required=True);p.add_argument('--argv-file',type=Path,required=True);p.add_argument('--expected-exit',type=int,default=0)
    for command in ('check-unit', 'unit-result'):
        p=sub.add_parser(command)
        p.add_argument('--run',type=Path,required=True)
        p.add_argument('--step',required=True)
        p.add_argument('--operation',required=True)
        if command=='check-unit':
            p.add_argument('--plan',type=Path,required=True)
    p=sub.add_parser('reconcile');p.add_argument('--run',type=Path,required=True);p.add_argument('--report',type=Path,required=True)
    p=sub.add_parser('recover-handoff');p.add_argument('--run',type=Path,required=True);p.add_argument('--step',required=True);p.add_argument('--report',type=Path,required=True)
    p=sub.add_parser('readmit-verification');p.add_argument('--run',type=Path,required=True);p.add_argument('--task',required=True);p.add_argument('--report',type=Path,required=True)
    p=sub.add_parser('prepare-ci-retry');p.add_argument('--run',type=Path,required=True);p.add_argument('--task',required=True);p.add_argument('--request-record',required=True);p.add_argument('--reason',required=True);p.add_argument('--next-action',required=True)
    p=sub.add_parser('retry-ci');p.add_argument('--run',type=Path,required=True);p.add_argument('--task',required=True);p.add_argument('--report',type=Path,required=True)
    p=sub.add_parser('resource');p.add_argument('--run',type=Path,required=True);p.add_argument('--request',type=Path,required=True)
    args=parser.parse_args()
    try:
        if args.command=='compare':
            from ad_compare import compare
            result=compare(sys.stdin.buffer)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return 0 if result['status']=='matched' else 3
        if args.command=='assess':
            from ad_assessment import assess
            result=assess(sys.stdin.buffer)
        elif args.command=='init':result={'profiles':initialize(config_input(args.config)),'native_run_started':False}
        elif args.command=='start':result=start(config_input(args.config))
        elif args.command=='status':result=status(args.run)
        elif args.command=='inspect':
            directory,state=root_record(args.run);result={'status':status(directory),'sources':inventory(get_config(directory)),'tasks':[load(directory/'tasks'/(ident+'.json')) for ident in state['tasks']]}
        elif args.command in ['pause','resume','stop']:result=control(args.run,args.command)
        elif args.command=='task':result=task_create(args.run,args.spec)
        elif args.command=='delegate':result=role_delegate(args.run,args.task,args.role,args.instruction_file)
        elif args.command=='checkpoint':result=checkpoint(args.run,args.text)
        elif args.command=='check':result=check_command(args.run,args.step,args.argv_file,args.expected_exit)
        elif args.command in ('check-unit', 'unit-result'):
            from ad_check_unit import check_unit
            result=check_unit(args.run,args.step,args.operation,getattr(args,'plan',None))
        elif args.command=='resource':
            from ad_resources import resource_command
            result=resource_command(args.run,args.request)
        elif args.command=='reconcile':result=reconcile(args.run,args.report)
        elif args.command=='recover-handoff':result=recover_handoff(args.run,args.step,args.report)
        elif args.command=='readmit-verification':result=readmit_verification(args.run,args.task,args.report)
        elif args.command=='prepare-ci-retry':result=prepare_ci_retry(args.run,args.task,args.request_record,args.reason,args.next_action)
        elif args.command=='retry-ci':result=retry_ci(args.run,args.task,args.report)
        else:result=manager_worker(args.run)
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    except (Refusal,ValueError,OSError,KeyError,TimeoutError) as exc:
        print(json.dumps({'status':'refused-or-incomplete','error':type(exc).__name__+': '+str(exc),'meaning':'Preserve records and actual source/process state; no completion or approval inferred.'}),file=sys.stderr);return 2
if __name__=='__main__':sys.exit(main())
