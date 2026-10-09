"""Human sequential-planning study. No LLM API or credential access.

check/summarize are offline. prepare/run contact ONLY the explicitly supplied VH host.
Participant answers are appended verbatim; no automatic retries or answer correction.
"""
import argparse
import copy
import csv
import hashlib
import importlib.util
import json
import re
import statistics
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUTCOMES = {'Success','Erroneous Terminate','Reaching Maximum Attempts',
            'Action Execution Failure','Invalid Response'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def log(path, value):
    with path.open('a', encoding='utf-8') as f:
        f.write(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(), **value), ensure_ascii=False)+'\n')
        f.flush()


def csvsave(path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f, fieldnames=fields or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def check():
    for name, expected in read(HERE/'manifest.json').items():
        if digest(HERE/name) != expected:
            raise ValueError(f'Packet file changed: {name}')
    for name, expected in read(HERE/'operator/source_manifest.json').items():
        if digest(ROOT/name) != expected:
            raise ValueError(f'Source file changed: {name}')
    tasks, schedule = read(HERE/'operator/tasks.json'), read(HERE/'operator/schedule.json')
    assert len(tasks)==14
    for pid in ['P01','P02','P03']:
        rows=[r for r in schedule if r['participant_id']==pid]
        assert len(rows)==14 and len({r['task_code'] for r in rows})==14
        assert sum(r['phase']=='main' for r in rows)==12
    return tasks, schedule


def backend():
    sys.path.insert(0, str(ROOT/'scripts'))
    import vh_experiment as vh
    from vh_fixed_initial import alignment
    return vh, alignment


def episode(vh, entry, host, port, folder):
    # Bypass the constructor's test-only lookup so training retains its source split.
    ep = vh.Episode.__new__(vh.Episode)
    ep.task=copy.deepcopy(entry['task'])
    ep.kind, ep.task_id = entry['kind'], entry['source_id']
    ep.config={}; ep.arm='human'; ep.model=None; ep.api=None
    ep.run_id=folder.name; ep.folder=folder
    ep.actions=[]; ep.step=1; ep.execution_attempts=0
    ep.knowledge=load_module('human_knowledge', ROOT/'Paper/listings/knowledge_extraction.py')
    ep.comm=vh.connect(host,port,folder)
    ep.knowledge.comm=ep.comm
    return ep


def initialize(ep, position=None):
    original=ep.comm.add_character
    if position is not None:
        ep.comm.add_character=lambda resource, initial_room: original(resource,position=position)
    try:
        ep.initialize(ep.task['scene'],ep.task['initial_room'],ep.task['initial_states'])
    finally:
        ep.comm.add_character=original
    # Check room explicitly; a requested position is not sufficient evidence.
    nodes={n['id']:n for n in ep.initial_graph['nodes']}
    rooms=[nodes[e['to_id']]['class_name'] for e in ep.initial_graph['edges']
           if e['from_id']==1 and e['relation_type']=='INSIDE'
           and nodes[e['to_id']]['class_name'] in ep.knowledge.room_list]
    if ep.task['initial_room'] not in rooms:
        raise RuntimeError('Initialized avatar room does not match dataset')
    return ep.initial_graph


def observe(ep, entry):
    objects, agent=ep.extract(entry['nouns'])
    return ep.knowledge.return_nlp(objects,agent)


def execute(ep, action):
    ep.execution_attempts+=1
    before=ep.comm.environment_graph()[1]
    before_path=ep.comm.last_path
    result=ep.comm.render_script(['<char0> '+action], find_solution=False, recording=True,
        randomize_execution=False, skip_animation=False, time_scale=1.0,
        camera_mode=['PERSON_FROM_BACK'],
        file_name_prefix='hs_'+hashlib.sha256(str(ep.folder).encode()).hexdigest()[:12]+f'_{ep.execution_attempts:03d}')
    ep.comm.environment_graph()
    ep.log('human_execution', action=action, simulator_result=result,
           before_graph=before_path,after_graph=ep.comm.last_path)
    if result[0] is True:
        ep.actions.append(action); ep.step+=1
    return result[0] is True


def prepare(args):
    tasks,_=check(); vh,alignment=backend()
    chosen=[args.task] if args.task else list(tasks)
    for code in chosen:
        if code not in tasks: raise ValueError('Unknown task code')
        folder=HERE/'calibration'/code
        folder.mkdir(parents=True,exist_ok=False)
        entry=tasks[code]
        try:
            ep=episode(vh,entry,args.host,args.port,folder)
            previous=read(ROOT/'Paper/vh/fixed_initial/config.json')['fixed_positions']
            position=previous.get(f"{entry['kind']}/{entry['source_id']}") if entry['split']=='test' else None
            if position is None:
                graph=initialize(ep)
                position=next(n for n in graph['nodes'] if n['id']==1)['obj_transform']['position']
            expected=copy.deepcopy(initialize(ep,position))
            save(folder/'initial.json',expected)
            env=observe(ep,entry)
            (folder/'initial_observation.txt').write_text(env,encoding='utf-8')
            actual=initialize(ep,position)
            aligned=alignment(expected,actual)
            if not aligned['passed']: raise RuntimeError('Fixed-position reinitialization did not match')
            if observe(ep,entry)!=env: raise RuntimeError('Initial text does not match after reset')
            reference_executed=True
            for action in ep.task['action_scripts']:
                if not execute(ep,action):
                    reference_executed=False
                    break
            final=ep.comm.environment_graph()[1]
            reference_goal=vh.goal(final,ep.task)['all_satisfied']
            if not ep.task['action_scripts'] and not reference_goal:
                raise RuntimeError('Zero-reference task is not initially complete; investigate before study')
            result=dict(code=code,preparation_status='ready',position=position,alignment=aligned,
                initial_sha256=digest(folder/'initial.json'),initial_observation_sha256=digest(folder/'initial_observation.txt'),
                reference_execution_success=reference_executed,reference_goal_satisfied=reference_goal,
                reference_success=reference_executed and reference_goal,
                host=args.host,port=args.port,simulator_version=args.simulator_version,
                client_sha256=digest(vh.CLIENT/'unity_simulator/comm_unity.py'),
                packet_sha256=digest(HERE/'manifest.json'),
                note='Reference failure is retained, not an exclusion; physical determinism is not guaranteed.')
            save(folder/'ready.json',result)
            print(code,'prepared; reference_success=',result['reference_success'])
        except Exception as exc:
            save(folder/'preparation_error.json',dict(error_type=type(exc).__name__,message=str(exc)))
            raise


class Withdraw(Exception):
    pass


def decision_loop(task, prompt, example, get_observation, current_goal, do_action, ask):
    """Pure protocol core: cap checked after successful execution, as in C0."""
    history=[]; attempts=0; limit=2*len(task['action_scripts'])
    while True:
        env=get_observation()
        answer=ask('termination',prompt.end_messages('multi',task['task'],env))
        if answer=='End':
            return ('Success' if current_goal() else 'Erroneous Terminate'),history,attempts
        if answer!='Continue': return 'Invalid Response',history,attempts
        if limit==0: return 'Reaching Maximum Attempts',history,attempts
        action=ask('generation',prompt.generation_messages('multi',task['task'],env,example,history))
        attempts+=1
        # Format errors are recorded as failures; never silently repaired or retried.
        match=re.fullmatch(r'\[(WALK|GRAB|SWITCHON|SWITCHOFF|OPEN|CLOSE|PUT|PUTIN)\] <[^<>\n]+> \(\d+\)(?: <[^<>\n]+> \(\d+\))?',action)
        if not match or ((match[1] in ['PUT','PUTIN']) != (action.count('<')==2)):
            return 'Invalid Response',history,attempts
        if not do_action(action): return 'Action Execution Failure',history,attempts
        history.append(action)
        if len(history)>=limit: return 'Reaching Maximum Attempts',history,attempts


def run(args):
    tasks,schedule=check(); vh,alignment=backend()
    rows=[r for r in schedule if r['participant_id']==args.participant]
    # Require every task to have passed infrastructure preflight, including training.
    for code in tasks:
        if not (HERE/'calibration'/code/'ready.json').is_file():
            raise ValueError(f'Preflight incomplete: {code}')
    for row in rows:
        code=row['task_code']; entry=tasks[code]
        folder=HERE/'sessions'/args.participant/code
        if (folder/'result.json').is_file(): continue
        # An incomplete or withdrawn attempt is never retried automatically.
        folder.mkdir(parents=True,exist_ok=False)
        ready=read(HERE/'calibration'/code/'ready.json')
        initial_path=HERE/'calibration'/code/'initial.json'
        obs_path=HERE/'calibration'/code/'initial_observation.txt'
        if ready['packet_sha256']!=digest(HERE/'manifest.json'): raise ValueError('Packet changed since preflight')
        if ready['simulator_version']!=args.simulator_version: raise ValueError('Simulator version differs from preflight')
        if digest(initial_path)!=ready['initial_sha256'] or digest(obs_path)!=ready['initial_observation_sha256']:
            raise ValueError('Calibration artifacts changed')
        print(f'\n{args.participant} / {code} / {row["phase"]} （{row["position"]}/14）')
        print('終了時は End、継続時は Continue。中止は :withdraw。')
        start=time.monotonic(); decision_times=[]
        try:
            ep=episode(vh,entry,args.host,args.port,folder)
            actual=initialize(ep,ready['position'])
            aligned=alignment(read(initial_path),actual)
            save(folder/'alignment.json',aligned)
            if not aligned['passed']: raise RuntimeError('Initial alignment failed before showing task')
            if observe(ep,entry)!=obs_path.read_text(encoding='utf-8'):
                raise RuntimeError('Initial observation text differs from calibration')
            def ask(phase,messages):
                screen='\n\n'.join(content for role,content in messages)
                print('\n'+screen)
                (folder/'shown.txt').write_text(screen,encoding='utf-8')
                clock=time.monotonic()
                raw=input('回答 > ')
                duration=time.monotonic()-clock
                decision_times.append(duration)
                log(folder/'responses.jsonl',dict(phase=phase,messages=messages,raw_response=raw,
                    normalized_response=raw.strip(),decision_seconds=duration))
                if raw.strip()==':withdraw': raise Withdraw()
                return raw.strip()
            outcome,actions,attempts=decision_loop(entry['task'],vh.PROMPT,entry['example_text'],
                lambda:observe(ep,entry),lambda:vh.goal(ep.comm.last_graph,entry['task'])['all_satisfied'],
                lambda a:execute(ep,a),ask)
            final=ep.comm.environment_graph()[1]
            result=dict(**row,status='completed',outcome=outcome,
                protocol_success=outcome=='Success',final_goal=vh.goal(final,entry['task'])['all_satisfied'],
                successful_actions=len(actions),attempted_actions=attempts,
                simulator_attempts=ep.execution_attempts,failed_actions=ep.execution_attempts-len(actions),
                input_format_errors=int(outcome=='Invalid Response'),actions=actions,
                reference_length=len(entry['task']['action_scripts']),
                decision_seconds=sum(decision_times),elapsed_seconds=time.monotonic()-start,
                initial_alignment=aligned,packet_sha256=digest(HERE/'manifest.json'),
                calibration_sha256=digest(HERE/'calibration'/code/'ready.json'),
                simulator_version=args.simulator_version,host=args.host,port=args.port)
            save(folder/'result.json',result)
            print('この課題の回答を記録しました。')
            if row['phase']=='practice':
                print('練習結果:',outcome)
                print('参照手順（最短解とは限りません）:',entry['task']['action_scripts'])
            input('休憩はここで取れます。次へ進む場合はEnter（中断保存はCtrl-C） > ')
        except Withdraw:
            save(folder/'withdrawn.json',dict(**row,status='withdrawn',decision_seconds=sum(decision_times)))
            print('中止を記録しました。'); return
        except (Exception,KeyboardInterrupt) as exc:
            # Completed results remain valid if interruption occurs at the between-task prompt.
            if not (folder/'result.json').exists():
                save(folder/'infrastructure_error.json',dict(**row,status='interrupted',error_type=type(exc).__name__,message=str(exc)))
            raise


def descriptive(rows, planned):
    good=[r for r in rows if r['protocol_success']]
    def mean(xs): return statistics.mean(xs) if xs else None
    return dict(planned=planned,completed=len(rows),pending_or_interrupted=planned-len(rows),
        successes=len(good),success_rate=len(good)/len(rows) if rows else None,
        successful_action_mean=mean([r['successful_actions'] for r in good]),
        successful_action_median=statistics.median([r['successful_actions'] for r in good]) if good else None,
        all_action_mean=mean([r['successful_actions'] for r in rows]),
        failed_task_action_mean=mean([r['successful_actions'] for r in rows if not r['protocol_success']]),
        success_length_difference_mean=mean([r['successful_actions']-r['reference_length'] for r in good]),
        success_positive_reference_ratio_mean=mean([r['successful_actions']/r['reference_length'] for r in good if r['reference_length']>0]),
        decision_seconds_mean=mean([r['decision_seconds'] for r in rows]))


def summarize():
    tasks,schedule=check()
    rows=[]; coverage=[]
    for row in schedule:
        folder=HERE/'sessions'/row['participant_id']/row['task_code']
        path=folder/'result.json'
        status='not_started'
        if path.exists():
            r=read(path)
            for k in ['participant_id','phase','task_code','position']: assert r[k]==row[k]
            assert r['outcome'] in OUTCOMES and r['protocol_success']==(r['outcome']=='Success')
            assert r['packet_sha256']==digest(HERE/'manifest.json')
            assert r['initial_alignment']['passed']
            assert r['successful_actions']==len(r['actions'])
            assert r['reference_length']==len(tasks[row['task_code']]['task']['action_scripts'])
            assert r['calibration_sha256']==digest(HERE/'calibration'/row['task_code']/'ready.json')
            rows.append(r); status='completed'
        elif (folder/'withdrawn.json').exists(): status='withdrawn'
        elif folder.exists(): status='interrupted'
        coverage.append(dict(**row,status=status))
    main=[r for r in rows if r['phase']=='main']
    groups={'all_main':descriptive(main,36)}
    for pid in ['P01','P02','P03']:
        groups[pid]=descriptive([r for r in main if r['participant_id']==pid],12)
        for kind in ['state_change_task','placement_task']:
            groups[pid+'/'+kind]=descriptive([r for r in main if r['participant_id']==pid
                and tasks[r['task_code']]['kind']==kind],6)
    for kind in ['state_change_task','placement_task']:
        groups[kind]=descriptive([r for r in main if tasks[r['task_code']]['kind']==kind],18)
    for code,entry in tasks.items():
        if entry['split']=='test': groups[code]=descriptive([r for r in main if r['task_code']==code],3)
    groups['zero_reference']=descriptive([r for r in main if r['reference_length']==0],6)
    groups['positive_reference']=descriptive([r for r in main if r['reference_length']>0],30)
    ref_ok=[c for c in tasks if (HERE/'calibration'/c/'ready.json').exists()
            and read(HERE/'calibration'/c/'ready.json')['reference_success']]
    n_ref=sum(tasks[c]['split']=='test' for c in ref_ok)
    groups['reference_replay_success_subset']=descriptive([r for r in main if r['task_code'] in ref_ok],3*n_ref)
    save(HERE/'summary/summary.json',dict(status='complete' if len(main)==36 else 'incomplete',
        note='Descriptive case study: 3 participants x 12 repeated tasks; no independence-based inference.',
        outcome_counts=dict(Counter(r['outcome'] for r in main)), groups=groups))
    save(HERE/'summary/coverage.json',coverage)
    save(HERE/'summary/completed_records.json',rows)
    csvsave(HERE/'summary/metrics.csv',[dict(group=k,**v) for k,v in groups.items()])
    csvsave(HERE/'summary/coverage.csv',coverage)
    fields=['participant_id','position','phase','task_code','status','outcome','protocol_success',
            'final_goal','successful_actions','attempted_actions','simulator_attempts','failed_actions',
            'input_format_errors','reference_length','decision_seconds','elapsed_seconds']
    csvsave(HERE/'summary/completed_records.csv',[{k:r[k] for k in fields} for r in rows],fields)
    print(f'Main study: {len(main)}/36 completed. Missing entries are not failures or zero-length solutions.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('check'); sub.add_parser('summarize')
    for command in ['prepare','run']:
        p=sub.add_parser(command)
        p.add_argument('--host',required=True); p.add_argument('--port',default='8080')
        p.add_argument('--simulator-version',required=True,help='Recorded build/version or locally identified binary SHA-256')
        if command=='prepare': p.add_argument('--task',help='Prepare exactly one task; existing artifacts are never overwritten')
        else: p.add_argument('--participant',choices=['P01','P02','P03'],required=True)
    args=parser.parse_args()
    if args.command=='check': check(); print('Packet and source hashes valid; simulator readiness is NOT checked.')
    elif args.command=='prepare': prepare(args)
    elif args.command=='run': run(args)
    else: summarize()


if __name__=='__main__':
    main()
