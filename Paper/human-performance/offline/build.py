"""Create a portable paper/CLI study from saved scene files; never imports VH."""
import csv
import gzip
import hashlib
import json
from pathlib import Path
from model import score

HERE=Path(__file__).resolve().parent
PAPER=HERE.parents[1]
ROOT=PAPER.parent
BASES={1:PAPER/'vh/fixed_initial/runs/placement_task_test_task1_reference_reference/graph_0001.json.gz',
       4:PAPER/'vh/fixed_initial/runs/placement_task_test_task65_reference_reference/graph_0001.json.gz'}
PROPERTIES={'GRABBABLE','SURFACES','CONTAINERS','CAN_OPEN','HAS_SWITCH'}


def read(path): return json.loads(path.read_text(encoding='utf-8'))
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def dump(path,value): path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def csvsave(path,rows,fields=None):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields or list(rows[0]));w.writeheader();w.writerows(rows)


def project(graph,entry):
    nodes={n['id']:n for n in graph['nodes']}
    rooms={n['id']:n['class_name'] for n in graph['nodes'] if n['class_name'] in ['kitchen','bedroom','bathroom','livingroom']}
    selected={n['id'] for n in graph['nodes'] if n['class_name'] in entry['nouns']}
    # Include support/container context, preserving every ON/INSIDE edge among selected objects.
    while True:
        extra={e['to_id'] for e in graph['edges'] if e['from_id'] in selected
               and e['relation_type'] in ('ON','INSIDE') and e['to_id'] not in rooms
               and nodes[e['to_id']]['class_name'] not in ('floor','wall','ceiling')}
        if extra<=selected: break
        selected |= extra
    overrides={x['id']:x['states'] for x in entry['task']['initial_states']}
    objects={}
    for key in sorted(selected):
        n=nodes[key];edges=[e for e in graph['edges'] if e['from_id']==key]
        own_rooms={rooms[e['to_id']] for e in edges if e['relation_type']=='INSIDE' and e['to_id'] in rooms}
        if len(own_rooms)!=1: raise ValueError(f'No unique room for {key}: {own_rooms}')
        objects[str(key)]=dict(name=n['class_name'],states=overrides.get(key,n['states']),
            properties=sorted(PROPERTIES.intersection(n['properties'])),room=own_rooms.pop(),
            on=sorted({str(e['to_id']) for e in edges if e['relation_type']=='ON' and e['to_id'] in selected},key=int),
            inside=sorted({str(e['to_id']) for e in edges if e['relation_type']=='INSIDE' and e['to_id'] in selected},key=int))
    return dict(objects=objects,agent_room=entry['task']['initial_room'],close_to=None,held=[])


def card(code,entry,state):
    lines=[f'# 課題 {code}', '', f'指示：**{entry["task"]["task"]}**','',
           f'初期の部屋：{state["agent_room"]}。手は両方空いています。近接している物体はありません。','',
           '全対象は以下に記載されています。表の状態・関係と、共通の行動規則を使ってください。', '',
           '| 物体名・ID | 状態 | 部屋 | ON（上にある相手ID） | INSIDE（容器ID） | 属性 |',
           '| --- | --- | --- | --- | --- | --- |']
    for key,obj in state['objects'].items():
        lines.append(f'| {obj["name"]} ({key}) | {", ".join(obj["states"]) or "—"} | {obj["room"]} | {", ".join(obj["on"]) or "—"} | {", ".join(obj["inside"]) or "—"} | {", ".join(obj["properties"]) or "—"} |')
    lines+=['','「—」は表に該当する状態・関係・属性がないことです。ONやINSIDEに複数IDがある場合はすべての関係が成り立ちます。',
            '', '参考例（別課題。現在の正解ではありません）：','```text',entry['example_text'].rstrip(),'```','',
            '回答は1行1行動、最後の行にEnd。必要な行動がないと思う場合はEndだけを記入してください。','']
    return '\n'.join(lines)


def main():
    if (HERE/'responses').exists(): raise SystemExit('Responses exist; refuse to rebuild frozen materials')
    original=read(HERE.parent/'operator/tasks.json'); schedule=read(HERE.parent/'operator/schedule.json')
    public={};private={};checks=[]
    source={str(p.relative_to(ROOT)):sha(p) for p in
            [HERE.parent/'operator/tasks.json',HERE.parent/'operator/schedule.json']}
    for code,entry in original.items():
        source_path=ROOT/'dataset'/entry['kind']/(entry['split']+'.json')
        assert entry['task']==read(source_path)[entry['source_id']]
        path=BASES[entry['task']['scene']]
        with gzip.open(path,'rt') as f:graph=json.load(f)
        state=project(graph,entry)
        goals=entry['task']['goal_states']
        for g in goals:
            ids=[g['id']] if 'id' in g else [g['from_id'],g['to_id']]
            assert all(str(i) in state['objects'] for i in ids)
        public[code]=dict(code=code,instruction=entry['task']['task'],initial=state,example_text=entry['example_text'])
        private[code]=dict(**public[code],goals=goals,source_id=entry['source_id'],kind=entry['kind'],
                           split=entry['split'],original_task=entry['task'],reference_actions=entry['task']['action_scripts'])
        lines=entry['task']['action_scripts']+['End']
        result=score(state,goals,lines)
        checks.append(dict(task_code=code,reference_length=len(lines)-1,
            symbolic_reference_success=result['symbolic_success'],first_error=result['first_error'],
            original_scene=entry['task']['scene'],source_graph=str(path.relative_to(ROOT))))
        # Symbolic rule/data inconsistency must not be hidden by regenerating references.
        if not result['symbolic_success']: raise ValueError((code,result))
        (HERE/f'participants/{code}.md').write_text(card(code,entry,state),encoding='utf-8')
        source[str(path.relative_to(ROOT))]=sha(path);source[str(source_path.relative_to(ROOT))]=sha(source_path)
    dump(HERE/'participants/tasks.json',public);dump(HERE/'operator/answer_key.json',private)
    dump(HERE/'operator/schedule.json',schedule)
    dump(HERE/'operator/source_manifest.json',source)
    csvsave(HERE/'operator/reference_checks.csv',checks)
    blank=[]
    for pid in ['P01','P02','P03']:
        order=[r for r in schedule if r['participant_id']==pid]
        csvsave(HERE/f'participants/{pid}_schedule.csv',order)
        sheets=['# 回答票 '+pid,'','氏名は書かず、IDで回答してください。指示された順序で1課題ずつ回答してください。','']
        for row in order:
            code=row['task_code']
            sheets += [f'## {row["position"]}. {code} ({row["phase"]})','',
                       '開始時刻：________　提出時刻：________　中止した場合のみチェック：□ 中止','',
                       '行動列（1行1行動、最後にEnd。足りなければ裏面へ）：','',
                       '\n'.join(f'{i:02d}. ______________________________________________' for i in range(1,17)),'']
            blank.append(dict(**row,status='',symbolic_success='',submitted_actions='',valid_prefix_actions='',
                error_step='',error_type='',elapsed_seconds='',source_response='',note=''))
        (HERE/f'participants/{pid}_answer_sheet.md').write_text('\n'.join(sheets),encoding='utf-8')
    csvsave(HERE/'operator/results_blank.csv',blank)
    dump(HERE/'operator/design.json',dict(version='offline-symbolic-plan-v1',status='prepared_not_run',
        participants=3,main_per_person=12,practice_per_person=2,simulator_required=False,
        input='explicit_object_table',response='complete_plan_then_End',
        max_actions=40,feedback='practice_only',initial_close_to=None,initial_hands='empty',
        source='saved_pre_initialization_scene_graphs_plus_dataset_initial_states',
        changes_from_vh=['No geometry or physics','Symbolic rules and explicit properties supplied',
                        'Batch plan, no intermediate observations','Common 40-action cap, not 2L']))
    files=[p for p in HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts
           and p.name!='manifest.json' and not any(x in p.parts for x in ['responses','scored','summary'])]
    dump(HERE/'manifest.json',{str(p.relative_to(HERE)):sha(p) for p in sorted(files)})
    print('Built 14 task cards, 3 orders/answer sheets, 42 blank records; 14 symbolic reference checks passed.')


if __name__=='__main__':main()
