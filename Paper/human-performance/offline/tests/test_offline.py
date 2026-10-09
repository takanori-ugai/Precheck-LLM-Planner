import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE))
import model
import study

class OfflineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.tasks=json.loads((HERE/'operator/answer_key.json').read_text())
    def plan(self,code,lines):
        t=self.tasks[code];return model.score(t['initial'],t['goals'],lines)
    def test_all_original_references_are_valid_but_not_human_results(self):
        for code,t in self.tasks.items():
            with self.subTest(code=code):self.assertTrue(self.plan(code,t['reference_actions']+['End'])['symbolic_success'])
    def test_zero_action_end_and_blank_are_distinct(self):
        for c in ['T01','T08']:
            self.assertTrue(self.plan(c,['End'])['symbolic_success'])
            self.assertFalse(self.plan(c,[])['symbolic_success'])
    def test_wrong_ids_same_instruction_fail(self):
        self.assertFalse(self.plan('T03',self.tasks['T04']['reference_actions']+['End'])['symbolic_success'])
    def test_open_and_closed_container_differ(self):
        lines=self.tasks['T11']['reference_actions']+['End']
        self.assertTrue(self.plan('T11',lines)['symbolic_success'])
        self.assertEqual(self.plan('T12',lines)['first_error'],'destination_not_open')
    def test_alternative_shorter_two_hand_plan_is_accepted(self):
        lines=['[WALK] <cupcake> (195)','[GRAB] <cupcake> (195)',
               '[WALK] <cupcake> (196)','[GRAB] <cupcake> (196)',
               '[WALK] <kitchencounter> (238)',
               '[PUT] <cupcake> (195) <kitchencounter> (238)',
               '[PUT] <cupcake> (196) <kitchencounter> (238)','End']
        result=self.plan('T07',lines)
        self.assertTrue(result['symbolic_success']);self.assertEqual(result['submitted_actions'],7)
    def test_failed_action_does_not_mutate_state(self):
        s=copy.deepcopy(self.tasks['T12']['initial']);old=copy.deepcopy(s)
        after,error=model.transition(s,'[PUTIN] <crackers> (63) <fridge> (103)')
        self.assertIsNone(after);self.assertEqual(error,'not_held');self.assertEqual(s,old)
    def test_two_hands_limit(self):
        s=copy.deepcopy(self.tasks['T09']['initial'])
        for ident in [51,52]:
            for op in ['WALK','GRAB']:s,error=model.transition(s,f'[{op}] <peach> ({ident})');self.assertIsNone(error)
        s,error=model.transition(s,'[WALK] <peach> (65)');self.assertIsNone(error)
        self.assertEqual(model.transition(s,'[GRAB] <peach> (65)')[1],'hands_full')
    def test_redundant_switch_on_not_accepted(self):
        result=self.plan('T01',['[WALK] <lightswitch> (71)','[SWITCHON] <lightswitch> (71)','End'])
        self.assertEqual(result['first_error'],'wrong_initial_state')
    def test_exact_forty_allowed_forty_one_rejected(self):
        action='[WALK] <lightswitch> (71)'
        self.assertTrue(self.plan('T01',[action]*40+['End'])['symbolic_success'])
        self.assertEqual(self.plan('T01',[action]*41+['End'])['first_error'],'over_40_actions')
    def test_end_must_be_final_once(self):
        for lines in [['End','End'],['End','[WALK] <lightswitch> (71)']]:
            self.assertEqual(self.plan('T01',lines)['first_error'],'exactly_one_final_End_required')
    def test_public_data_has_no_answer_keys(self):
        public=json.loads((HERE/'participants/tasks.json').read_text())
        for code,t in public.items():
            self.assertEqual(set(t),{'code','instruction','initial','example_text'})
            self.assertNotIn('goal_states',json.dumps(t))
    def test_all_goal_ids_are_in_visible_table(self):
        for t in self.tasks.values():
            for g in t['goals']:
                for i in ([g['id']] if 'id'in g else [g['from_id'],g['to_id']]):self.assertIn(str(i),t['initial']['objects'])
    def test_empty_summary_not_zero_percent(self):
        self.assertIsNone(study.stats([],36)['symbolic_success_rate'])
        self.assertIsNone(study.stats([],36)['success_length_mean'])
    def test_check_works_with_network_forbidden(self):
        with patch('socket.socket',side_effect=AssertionError('Network forbidden')):
            study.check()
    def test_response_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'manifest.json').write_text('{}')
            with patch.object(study,'HERE',root):
                study.store_response('P01','T01',['End'],'submitted',1)
                with self.assertRaises(FileExistsError):study.store_response('P01','T01',['wrong'],'submitted',1)
                self.assertEqual(study.read(root/'responses/P01/T01.json')['raw_lines'],['End'])

if __name__=='__main__':unittest.main()
