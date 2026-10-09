"""Offline paper-plan collection and scoring. Python standard library; no network or VH."""
import argparse
import csv
import hashlib
import json
import statistics
import time
from datetime import datetime,timezone
from pathlib import Path
from model import score

HERE=Path(__file__).resolve().parent


def read(path):return json.loads(path.read_text(encoding='utf-8'))
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def now():return datetime.now(timezone.utc).isoformat()
def table(path,rows,fields=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=fields or list(rows[0]));w.writeheader();w.writerows(rows)


def check():
    for name,sha in read(HERE/'manifest.json').items():
        if digest(HERE/name)!=sha:raise ValueError('Frozen packet changed: '+name)
    return read(HERE/'operator/answer_key.json'),read(HERE/'operator/schedule.json')


def store_response(pid,code,lines,status,elapsed,**metadata):
    folder=HERE/'responses'/pid
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/(code+'.json')
    record=dict(participant_id=pid,task_code=code,status=status,raw_lines=lines,
                elapsed_seconds=elapsed,packet_sha256=digest(HERE/'manifest.json'),recorded_utc=now(),**metadata)
    with path.open('x',encoding='utf-8') as f:json.dump(record,f,ensure_ascii=False,indent=2)
    return record


def evaluate(record,entry):
    if record['packet_sha256']!=digest(HERE/'manifest.json'):raise ValueError('Response packet mismatch')
    if record['status']!='submitted':return None
    return score(entry['initial'],entry['goals'],record['raw_lines'])


def collect(pid):
    tasks,schedule=check()
    for row in [r for r in schedule if r['participant_id']==pid]:
        code=row['task_code'];path=HERE/'responses'/pid/(code+'.json')
        if path.exists():
            old=read(path)
            if old['status']=='submitted':continue
            raise ValueError('An interrupted/withdrawn task exists; preserve it and resolve administratively')
        print(f'\n{pid} / {row["position"]}/14 / {code} / {row["phase"]}')
        input('課題間の休憩を終えて開始するときはEnter > ')
        print((HERE/f'participants/{code}.md').read_text(encoding='utf-8'))
        print('1行ずつ入力。Endの後に :submit。提出前のみ :undo / :clear。中止 :withdraw。')
        start=time.monotonic();lines=[];edits=[]
        try:
            while True:
                line=input(f'{len(lines)+1:02d} > ')
                edits.append(dict(seconds=time.monotonic()-start,input=line))
                if line==':withdraw':
                    store_response(pid,code,lines,'withdrawn',time.monotonic()-start,edit_log=edits)
                    print('中止を記録しました。');return
                if line==':undo':
                    if lines:lines.pop()
                elif line==':clear':lines=[]
                elif line==':submit':break
                else:lines.append(line)
        except (KeyboardInterrupt,EOFError):
            store_response(pid,code,lines,'interrupted',time.monotonic()-start,edit_log=edits)
            print('\n途中中断を記録しました。');return
        record=store_response(pid,code,lines,'submitted',time.monotonic()-start,edit_log=edits)
        print('提出を記録しました。')
        if row['phase']=='practice':
            result=evaluate(record,tasks[code])
            print('練習の記号的採点:',result['status'],result['first_error'])
            print('参照手順（最短解・唯一の正解ではありません）:')
            print('\n'.join(tasks[code]['reference_actions']+['End']))


def import_paper(args):
    _,schedule=check()
    assert any(r['participant_id']==args.participant and r['task_code']==args.task for r in schedule)
    if args.seconds is not None and args.seconds<0:raise ValueError('Negative duration')
    raw=args.file.read_text(encoding='utf-8-sig')
    store_response(args.participant,args.task,raw.splitlines(),args.status,args.seconds,
                   mode='paper_transcription',source_name=args.file.name,source_sha256=digest(args.file))
    print('Paper transcript preserved without correction; existing responses are never overwritten.')


def stats(rows,planned):
    successful=[r for r in rows if r['symbolic_success']]
    def mean(values):return statistics.mean(values) if values else None
    lens=[r['submitted_actions'] for r in successful]
    return dict(planned=planned,submitted=len(rows),missing=planned-len(rows),
        successes=len(successful),symbolic_success_rate=len(successful)/len(rows) if rows else None,
        success_length_mean=mean(lens),success_length_median=statistics.median(lens) if lens else None,
        failure_length_mean=mean([r['submitted_actions'] for r in rows if not r['symbolic_success']]),
        success_minus_reference_mean=mean([r['submitted_actions']-r['reference_length'] for r in successful]),
        success_positive_reference_ratio_mean=mean([r['submitted_actions']/r['reference_length'] for r in successful if r['reference_length']>0]),
        elapsed_seconds_mean=mean([r['elapsed_seconds'] for r in rows if r['elapsed_seconds'] is not None]))


def summarize():
    tasks,schedule=check();rows=[];coverage=[]
    for row in schedule:
        pid,code=row['participant_id'],row['task_code'];path=HERE/'responses'/pid/(code+'.json')
        if not path.exists():coverage.append(dict(**row,status='not_started'));continue
        rec=read(path)
        if rec['participant_id']!=pid or rec['task_code']!=code:raise ValueError('Response identity mismatch')
        if rec['status'] not in ['submitted','withdrawn','interrupted']:raise ValueError('Invalid response status')
        coverage.append(dict(**row,status=rec['status']))
        result=evaluate(rec,tasks[code])
        if result is None:continue
        save(HERE/'scored'/pid/(code+'.json'),dict(response_sha256=digest(path),**result))
        rows.append(dict(**row,symbolic_success=result['symbolic_success'],status=result['status'],
            submitted_actions=result['submitted_actions'],valid_prefix_actions=result['valid_prefix_actions'],
            first_error=result['first_error'],error_step=result.get('error_step'),
            reference_length=len(tasks[code]['reference_actions']),elapsed_seconds=rec['elapsed_seconds']))
    main=[r for r in rows if r['phase']=='main']
    groups={'all_main':stats(main,36)}
    for pid in ['P01','P02','P03']:
        groups[pid]=stats([r for r in main if r['participant_id']==pid],12)
        for kind in ['state_change_task','placement_task']:
            groups[pid+'/'+kind]=stats([r for r in main if r['participant_id']==pid and tasks[r['task_code']]['kind']==kind],6)
    for kind in ['state_change_task','placement_task']:
        groups[kind]=stats([r for r in main if tasks[r['task_code']]['kind']==kind],18)
    for code in [c for c in tasks if c.startswith('T')]:groups[code]=stats([r for r in main if r['task_code']==code],3)
    groups['zero_reference']=stats([r for r in main if r['reference_length']==0],6)
    groups['positive_reference']=stats([r for r in main if r['reference_length']>0],30)
    save(HERE/'summary/summary.json',dict(status='complete' if len(main)==36 else 'incomplete',groups=groups,
        measure='symbolic_plan_success_not_VH_execution_success'))
    table(HERE/'summary/metrics.csv',[dict(group=k,**v) for k,v in groups.items()])
    table(HERE/'summary/coverage.csv',coverage)
    fields=['participant_id','position','phase','task_code','symbolic_success','status','submitted_actions',
            'valid_prefix_actions','first_error','error_step','reference_length','elapsed_seconds']
    table(HERE/'summary/per_trial.csv',rows,fields)
    print(f'Main study {len(main)}/36 submitted. No simulator execution is evaluated.')


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('check');sub.add_parser('summarize')
    q=sub.add_parser('collect');q.add_argument('--participant',choices=['P01','P02','P03'],required=True)
    q=sub.add_parser('import-paper');q.add_argument('--participant',choices=['P01','P02','P03'],required=True)
    q.add_argument('--task',required=True);q.add_argument('--file',type=Path,required=True)
    q.add_argument('--seconds',type=float);q.add_argument('--status',choices=['submitted','withdrawn','interrupted'],default='submitted')
    args=p.parse_args()
    if args.command=='check':check();print('Offline packet hashes valid; no network, simulator, or credentials used.')
    elif args.command=='collect':collect(args.participant)
    elif args.command=='import-paper':import_paper(args)
    else:summarize()

if __name__=='__main__':main()
