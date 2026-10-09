"""Offline checks of decision/scoring boundaries and participant blinding."""
import importlib.util
import json
import csv
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parents[1]
ROOT=HERE.parents[1]

def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    obj=importlib.util.module_from_spec(spec); spec.loader.exec_module(obj); return obj

runner=module('human_runner_test',HERE/'run_study.py')
prompt=module('human_prompt_test',HERE.parent/'listings/prompt_spec.py')

class StudyTests(unittest.TestCase):
    def protocol(self,answers,length=2,goal=True,execution=True):
        answers=iter(answers); self.sent=[]; self.messages=[]; self.observed=0
        def ask(phase,messages):
            self.messages.append((phase,messages)); return next(answers)
        def observe():
            self.observed+=1; return 'environment '+str(self.observed)
        def execute(action): self.sent.append(action); return execution
        return runner.decision_loop({'task':'Example task','action_scripts':['ref']*length},
            prompt,'OTHER EXAMPLE',observe,lambda:goal,execute,ask)

    def test_initial_complete_has_zero_actions(self):
        self.assertEqual(self.protocol(['End'],length=0),('Success',[],0))
        self.assertNotIn('OTHER EXAMPLE',str(self.messages))

    def test_zero_budget_continue_has_no_execution(self):
        self.assertEqual(self.protocol(['Continue'],length=0)[0],'Reaching Maximum Attempts')
        self.assertEqual(self.sent,[])

    def test_false_end_is_not_success(self):
        self.assertEqual(self.protocol(['End'],goal=False)[0],'Erroneous Terminate')

    def test_success_on_last_allowed_action_still_hits_original_cap(self):
        action='[WALK] <lamp> (9001)'
        out=self.protocol(['Continue',action,'Continue',action],length=1)
        self.assertEqual(out,('Reaching Maximum Attempts',[action,action],2))

    def test_failed_execution_not_in_successful_length(self):
        out=self.protocol(['Continue','[GRAB] <apple> (9001)'],execution=False)
        self.assertEqual(out,('Action Execution Failure',[],1))

    def test_new_observation_after_action_and_history_in_generation(self):
        out=self.protocol(['Continue','[WALK] <lamp> (9001)','End'])
        self.assertEqual(out[0],'Success'); self.assertEqual(self.observed,2)
        self.assertEqual(self.messages[1][1],prompt.generation_messages('multi','Example task',
            'environment 1','OTHER EXAMPLE',[]))
        self.assertEqual(self.messages[2][1],prompt.end_messages('multi','Example task','environment 2'))

    def test_bad_arity_or_multiple_actions_are_not_sent(self):
        for action in ['[PUTIN] <apple> (1)','[WALK] <apple> (1) <fridge> (2)',
                       '[WALK] <apple> (1)\n[GRAB] <apple> (1)']:
            self.assertEqual(self.protocol(['Continue',action])[0],'Invalid Response')
            self.assertEqual(self.sent,[])

    def test_empty_summary_is_unknown_not_zero_percent(self):
        result=runner.descriptive([],36)
        self.assertIsNone(result['success_rate']); self.assertIsNone(result['successful_action_mean'])
        self.assertEqual(result['pending_or_interrupted'],36)

    def test_length_ratios_exclude_zero_reference_and_failures(self):
        rows=[dict(protocol_success=True,successful_actions=0,reference_length=0,decision_seconds=1),
              dict(protocol_success=True,successful_actions=6,reference_length=8,decision_seconds=2),
              dict(protocol_success=False,successful_actions=1,reference_length=4,decision_seconds=3)]
        r=runner.descriptive(rows,3)
        self.assertEqual(r['success_positive_reference_ratio_mean'],0.75)
        self.assertEqual(r['successful_action_mean'],3)
        self.assertEqual(r['failed_task_action_mean'],1)

    def test_original_data_preserved_and_practice_separated(self):
        tasks=json.loads((HERE/'operator/tasks.json').read_text())
        for entry in tasks.values():
            source=ROOT/'dataset'/entry['kind']/(entry['split']+'.json')
            self.assertEqual(entry['task'],json.loads(source.read_text())[entry['source_id']])
            self.assertEqual(entry['split'],'example' if entry['code'].startswith('W') else 'test')
        for pair in [('T03','T04'),('T11','T12')]:
            a,b=[tasks[c]['task'] for c in pair]
            for key in ['task','scene','initial_room','goal_states']: self.assertEqual(a[key],b[key])
            self.assertNotEqual(a['initial_states'],b['initial_states'])

    def test_three_schedules_same_tasks_different_order_no_gold(self):
        orders=[]
        for pid in ['P01','P02','P03']:
            with (HERE/f'participants/{pid}_schedule.csv').open(encoding='utf-8-sig') as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),14)
            self.assertEqual(set(rows[0]),{'participant_id','position','phase','task_code','instruction'})
            order=[r['task_code'] for r in rows if r['phase']=='main']; orders.append(order)
            self.assertEqual(len(set(order)),12)
            for a,b in [('T03','T04'),('T11','T12')]:
                self.assertGreaterEqual(abs(order.index(a)-order.index(b)),4)
        self.assertEqual(len({tuple(o) for o in orders}),3)
        self.assertTrue(all(set(o)==set(orders[0]) for o in orders))

    def test_record_templates_have_no_fabricated_results(self):
        with (HERE/'operator/session_results_blank.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len(rows),42)
        for row in rows:
            for field in ['status','outcome','final_goal','successful_actions','attempted_actions']:
                self.assertEqual(row[field],'')

if __name__=='__main__': unittest.main()
