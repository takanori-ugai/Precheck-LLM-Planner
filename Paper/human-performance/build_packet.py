"""Build frozen task packets from repository data. No network, simulator, or API."""
import csv
import hashlib
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PAPER = HERE.parent
SELECTION = [
    ('T01', 'state_change_task', 'test', 'test_task1', '初期充足・無行動終了'),
    ('T02', 'state_change_task', 'test', 'test_task3', '未達1個'),
    ('T03', 'state_change_task', 'test', 'test_task4', '未達2個・T04との対象ID対照'),
    ('T04', 'state_change_task', 'test', 'test_task6', '未達2個・既存ケース'),
    ('T05', 'state_change_task', 'test', 'test_task16', '未達4個'),
    ('T06', 'state_change_task', 'test', 'test_task24', '消灯指示・未達2個'),
    ('T07', 'placement_task', 'test', 'test_task1', '支持関係・既存ケース（参照再生失敗記録あり）'),
    ('T08', 'placement_task', 'test', 'test_task4', '配置の初期充足・参照長0'),
    ('T09', 'placement_task', 'test', 'test_task57', '支持関係・別物体とシーン'),
    ('T10', 'placement_task', 'test', 'test_task65', '閉容器・複数物体・既存ケース'),
    ('T11', 'placement_task', 'test', 'test_task69', '開容器・T12との初期状態対照'),
    ('T12', 'placement_task', 'test', 'test_task70', '閉容器・T11との初期状態対照'),
    ('W01', 'state_change_task', 'example', 'example_task2', '練習・蛇口の操作'),
    ('W02', 'placement_task', 'example', 'example_task12', '練習・容器への配置'),
]
BASE_ORDER = ['T01','T07','T02','T11','T03','T08','T06','T10','T04','T09','T05','T12']
NOUNS = {
    'Turn on all lightswitches': ['lightswitches','lightswitch'],
    'Turn off all lightswitches': ['lightswitches','lightswitch'],
    'Put all cupcakes on the kitchencounter': ['cupcakes','kitchencounter','cupcake'],
    'Put all bellpeppers on the kitchencounter': ['bellpeppers','kitchencounter','bellpepper'],
    'Put all peaches on the kitchentable': ['peaches','kitchentable','peach'],
    'Put all plums in the fridge': ['plums','fridge','plum'],
    'Put all crackers in the fridge': ['crackers','fridge','cracker'],
    'Turn on all faucets': ['faucets','faucet'],
    'Put all apples in the fridge': ['apples','fridge','apple'],
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def table(path, rows, fields=None):
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=fields or list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    if (HERE / 'sessions').exists() or (HERE / 'calibration').exists():
        raise SystemExit('Runtime data exist; do not rebuild a frozen study packet.')
    spec = importlib.util.spec_from_file_location('prompts', PAPER / 'listings/prompt_spec.py')
    prompt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prompt)
    with (PAPER / 'analysis/retrieval_by_instance.csv').open() as f:
        retrieval = {(r['task_type'], r['task_id']): r for r in csv.DictReader(f)}
    tasks, selection_rows = {}, []
    sources = {PAPER / 'analysis/retrieval_by_instance.csv', PAPER / 'listings/prompt_spec.py',
               PAPER / 'listings/knowledge_extraction.py', ROOT / 'precondition.json',
               ROOT / 'scripts/vh_experiment.py', ROOT / 'scripts/vh_fixed_initial.py',
               PAPER / 'vh/fixed_initial/config.json',
               ROOT / 'scripts/nonvh_analysis.py', ROOT / 'scripts/run_nonvh_api.py'}
    for code, kind, split, task_id, reason in SELECTION:
        path = ROOT / 'dataset' / kind / (split + '.json')
        sources.add(path)
        task = json.loads(path.read_text())[task_id]
        if split == 'test':
            eid = retrieval[(kind, task_id)]['selected_example_id']
        else:
            # Training gets a separate worked example, never its own answer.
            eid = 'example_task4' if kind == 'state_change_task' else 'example_task11'
        example_path = ROOT / 'dataset' / kind / 'example.json'
        sources.add(example_path)
        ex = json.loads(example_path.read_text())[eid]
        tasks[code] = dict(code=code, kind=kind, split=split, source_id=task_id,
                           task=task, nouns=NOUNS[task['task']],
                           example_id=eid, example_text=prompt.example_text(ex['task'], ex['action_scripts']))
        selection_rows.append(dict(code=code, kind=kind, split=split, source_id=task_id,
            task=task['task'], scene=task['scene'], initial_room=task['initial_room'],
            reference_length=len(task['action_scripts']), action_cap=2*len(task['action_scripts']),
            goal_count=len(task['goal_states']), selection_reason=reason,
            simulator_preflight='pending', source_sha256=sha(path)))
    dump(HERE / 'operator/tasks.json', tasks)
    table(HERE / 'operator/selection.csv', selection_rows)
    schedule, blank = [], []
    for number, offset in enumerate([0,4,8], 1):
        pid = f'P{number:02d}'
        order = ['W01','W02'] + BASE_ORDER[offset:] + BASE_ORDER[:offset]
        public = []
        for position, code in enumerate(order, 1):
            phase = 'practice' if code.startswith('W') else 'main'
            row = dict(participant_id=pid, position=position, phase=phase, task_code=code)
            schedule.append(row)
            public.append(dict(**row, instruction=tasks[code]['task']['task']))
            blank.append(dict(**row, status='', outcome='', final_goal='', successful_actions='',
                attempted_actions='', simulator_attempts='', failed_actions='', decision_seconds='', elapsed_seconds='',
                input_format_errors='', log_directory='', deviation_note=''))
        table(HERE / f'participants/{pid}_schedule.csv', public)
    dump(HERE / 'operator/schedule.json', schedule)
    table(HERE / 'operator/session_results_blank.csv', blank)
    table(HERE / 'operator/reference_replay_blank.csv', [dict(task_code=c, preparation_status='',
          reference_execution_success='', reference_goal_satisfied='', initial_alignment='',
          simulator_version='', log_directory='', note='') for c in tasks])
    table(HERE / 'operator/participant_registry_blank.csv', [dict(participant_id=f'P{i:02d}',
          consent_recorded='', institutional_requirement_checked='', eligibility_confirmed='',
          author_or_collaborator='', prior_dataset_exposure='', robotics_experience='',
          english_reading_self_report='', practice_completed='', withdrawal='', session_date='', note='')
          for i in range(1,4)])
    lookup = {(v['kind'],v['source_id']): k for k,v in tasks.items() if v['split']=='test'}
    with (PAPER / 'analysis/results_per_task.csv').open() as f:
        historical = [dict(task_code=lookup[(r['task_type'],r['task_id'])],
                           comparison_status='historical_context_only_initial_pose_unverified', **r)
                      for r in csv.DictReader(f) if (r['task_type'],r['task_id']) in lookup]
    table(HERE / 'operator/historical_llm_context.csv', historical)
    sources.add(PAPER / 'analysis/results_per_task.csv')
    client = ROOT / '.vh-deps/virtualhome/virtualhome/simulation/unity_simulator'
    sources.update(client / n for n in ['__init__.py','comm_unity.py','communication.py','utils_viz.py'])
    dump(HERE / 'operator/source_manifest.json', {str(p.relative_to(ROOT)): sha(p) for p in sorted(sources)})
    dump(HERE / 'operator/design.json', dict(version='human-performance-v1', status='prepared_not_run',
        participants=3, main_per_person=12, practice_per_person=2,
        protocol='H0_no_precheck_stepwise', schedule='alternating_types_rotated_by_four',
        primary_outcome='protocol_success', target_population_inference=False,
        nouns_provenance='published extract_nouns rule; spaCy en_core_web_sm 3.7.1; checked offline',
        position_tolerance=0.001, quaternion_tolerance=0.0001))
    # Refresh package integrity only before anyone participates.
    generated = list((HERE / 'operator').glob('*')) + list((HERE / 'participants').glob('*'))
    code = list(HERE.glob('*.py')) + list(HERE.glob('*.md')) + list((HERE/'tests').glob('*.py'))
    dump(HERE / 'manifest.json', {str(p.relative_to(HERE)): sha(p) for p in sorted(generated+code) if p.is_file()})
    print('Prepared 12 main + 2 practice tasks; 3 orders; 36 main + 6 practice blank records.')


if __name__ == '__main__':
    main()
