"""Offline integration tests. Synthetic responses are never research observations."""
import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import llm_study as llm


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run = self.root / 'run'
        self.tasks, self.schedule = llm.study.check()
        self.model = llm.SUPPORTED_MODELS[0]
        self.network = patch('socket.socket', side_effect=AssertionError('Network forbidden in tests'))
        self.network.start()
        self.addCleanup(self.network.stop)
        llm.prepare(self.run, [self.model])

    def raw(self, text, finish='stop', model=None, refusal=None):
        return dict(id='synthetic-test-response', model=model or self.model,
                    choices=[dict(index=0, message=dict(role='assistant', content=text, refusal=refusal),
                                  finish_reason=finish)], usage=dict(prompt_tokens=10, completion_tokens=10))

    def transport(self, body, key, timeout):
        code = body['messages'][-1]['content'].splitlines()[0].split()[-1]
        text = '\n'.join(self.tasks[code]['reference_actions'] + ['End'])
        return self.raw(text, model=body['model']), 'synthetic-request-id'

    def execute(self, count=42, **kwargs):
        with patch.object(llm, 'load_key', return_value='synthetic-not-a-secret'), contextlib.redirect_stdout(io.StringIO()):
            return llm.run_trials(self.run, count, transport=kwargs.pop('transport', self.transport), **kwargs)

    def summarize(self):
        return llm.summarize(self.run, self.root / 'humans')

    def total(self, summary, cohort):
        return next(g for g in summary['groups'] if g['cohort'] == cohort and g['group'] == 'all_main')

    def test_frozen_materials_match_human_packet_and_exclude_main_keys(self):
        run, materials = llm.check_run(self.run)
        for code in self.tasks:
            self.assertEqual(materials['cards'][code], (llm.PACKET / f'participants/{code}.md').read_text())
        for field, name in [('rules', 'Rules.md'), ('instructions', 'Instructions.md')]:
            self.assertEqual(materials[field], (llm.PACKET / 'participants' / name).read_text())
        self.assertEqual(set(materials['practice_references']), {'W01', 'W02'})
        self.assertNotIn('goals', materials)
        self.assertEqual(run['planned_calls'], 42)
        with self.assertRaises(FileExistsError):
            llm.prepare(self.run)

    def test_all_models_and_sessions_end_to_end_and_resume_without_new_calls(self):
        other = self.root / 'two-models'
        llm.prepare(other)
        with patch.object(llm, 'load_key', return_value='synthetic-not-a-secret'), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(llm.run_trials(other, 84, transport=self.transport), 84)
        with patch.object(llm, 'load_key', side_effect=AssertionError('No key needed on complete resume')):
            self.assertEqual(llm.run_trials(other, 84), 0)
        summary = llm.summarize(other, self.root / 'humans')
        for model in llm.SUPPORTED_MODELS:
            total = self.total(summary, model)
            self.assertEqual((total['submitted'], total['successes']), (36, 36))
        self.assertEqual(summary['status'], 'incomplete')  # no humans

    def test_only_practice_history_is_transmitted_and_each_task_once(self):
        captured = []
        def spy(body, key, timeout):
            captured.append(copy.deepcopy(body))
            return self.transport(body, key, timeout)
        self.execute(14, session_filter='P01', transport=spy)
        _, materials = llm.check_run(self.run)
        self.assertEqual([len(p['messages']) for p in captured], [3, 6] + [9] * 12)
        expected_order = [r['task_code'] for r in self.schedule if r['participant_id'] == 'P01']
        self.assertEqual([p['messages'][-1]['content'] for p in captured],
                         [materials['cards'][code] for code in expected_order])
        for body in captured[2:]:
            history = body['messages'][2:-1]
            self.assertEqual(history[0]['content'], materials['cards']['W01'])
            self.assertEqual(history[3]['content'], materials['cards']['W02'])
            self.assertNotIn('tools', body)
            self.assertFalse(body['store'])
            self.assertNotIn('stop', body)

    def test_call_cap_preserves_raw_and_resumes_next_task(self):
        self.assertEqual(self.execute(1), 1)
        path = next((self.run / 'trials').rglob('result.json'))
        before = path.read_bytes()
        self.assertEqual(self.execute(1), 1)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(list((self.run / 'trials').rglob('result.json'))), 2)
        self.assertEqual(self.total(self.summarize(), self.model)['submitted'], 0)

    def test_http_error_is_missing_no_automatic_retry_or_secret_logging(self):
        def fail(*args):
            raise RuntimeError('SECRET_VALUE_MUST_NOT_APPEAR')
        with self.assertRaisesRegex(ValueError, 'no automatic retry'):
            self.execute(1, transport=fail)
        text = next((self.run / 'trials').rglob('result.json')).read_text()
        self.assertNotIn('SECRET_VALUE_MUST_NOT_APPEAR', text)
        with self.assertRaisesRegex(ValueError, 'Unresolved'):
            self.execute(1)
        self.assertIsNone(self.total(self.summarize(), self.model)['symbolic_success_rate'])
        self.assertEqual(self.execute(1, retry_reason='Test transport recovered'), 1)
        self.assertEqual(len(list((self.run / 'trials').rglob('result.json'))), 2)

    def test_pending_request_after_interruption_requires_explicit_retry(self):
        def interrupt(*args):
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.execute(1, transport=interrupt)
        with self.assertRaisesRegex(ValueError, 'Unresolved'):
            self.execute(1)
        self.assertEqual(self.execute(1, retry_reason='Inspect pending request and retry'), 1)

    def test_refusal_truncation_and_wrong_answers_are_submitted_failures(self):
        for raw in [self.raw(None, refusal='Cannot answer'), self.raw('End', finish='length'),
                    self.raw('End', finish='content_filter'), self.raw('```text\nEnd\n```')]:
            result = llm.evaluate_completion(raw, self.model, self.tasks['T01'])
            self.assertFalse(result['symbolic_success'])
        valid = llm.evaluate_completion(self.raw('End'), self.model, self.tasks['T01'])
        self.assertTrue(valid['symbolic_success'])
        self.assertEqual(valid['submitted_actions'], 0)
        self.assertFalse(llm.evaluate_completion(self.raw(''), self.model, self.tasks['T01'])['symbolic_success'])

    def test_action_cap_and_alternate_plans_use_exact_human_scorer(self):
        for count in [40, 41]:
            lines = ['[WALK] <lightswitch> (71)'] * count + ['End']
            raw = self.raw('\n'.join(lines))
            self.assertEqual(llm.evaluate_completion(raw, self.model, self.tasks['T01'])['symbolic_success'], count == 40)
        lines = ['[WALK] <cupcake> (195)', '[GRAB] <cupcake> (195)',
                 '[WALK] <cupcake> (196)', '[GRAB] <cupcake> (196)',
                 '[WALK] <kitchencounter> (238)',
                 '[PUT] <cupcake> (195) <kitchencounter> (238)',
                 '[PUT] <cupcake> (196) <kitchencounter> (238)', 'End']
        result = llm.evaluate_completion(self.raw('\n'.join(lines)), self.model, self.tasks['T07'])
        self.assertTrue(result['symbolic_success'])
        self.assertEqual(result['submitted_actions'], 7)

    def test_completed_failure_not_resampled_even_with_retry_flag(self):
        def wrong(body, key, timeout):
            return self.raw('End'), 'test'
        self.execute(3, transport=wrong)
        first = sorted((self.run / 'trials').rglob('result.json'))
        original = {p: p.read_bytes() for p in first}
        self.execute(1, transport=wrong, retry_reason='Does not permit resampling')
        self.assertTrue(all(p.read_bytes() == content for p, content in original.items()))
        self.assertEqual(len(list((self.run / 'trials').rglob('result.json'))), 4)

    def test_source_config_and_prompt_tampering_fail_closed(self):
        materials = self.run / 'materials.json'
        original = materials.read_text()
        materials.write_text(original + ' ')
        with self.assertRaisesRegex(ValueError, 'materials changed'):
            llm.check_run(self.run)
        materials.write_text(original)
        self.execute(1)
        request = next((self.run / 'trials').rglob('request.json'))
        saved = llm.read(request)
        saved['payload']['temperature'] = 1
        request.write_text(json.dumps(saved))
        with self.assertRaisesRegex(ValueError, 'differs'):
            self.execute(1)

    def test_full_comparison_excludes_practice_and_preserves_human_raw(self):
        self.execute()
        human = self.root / 'humans'
        for row in self.schedule:
            if row['phase'] != 'main':
                continue
            code = row['task_code']
            llm.create_json(human / row['participant_id'] / (code + '.json'), dict(
                participant_id=row['participant_id'], task_code=code, status='submitted',
                raw_lines=self.tasks[code]['reference_actions'] + ['End'], elapsed_seconds=10,
                packet_sha256=llm.digest(llm.PACKET / 'manifest.json')))
        before = {p: llm.digest(p) for p in human.rglob('*.json')}
        summary = self.summarize()
        self.assertEqual(summary['status'], 'complete')
        self.assertEqual(self.total(summary, 'human')['submitted'], 36)
        self.assertEqual(self.total(summary, self.model)['submitted'], 36)
        self.assertEqual(before, {p: llm.digest(p) for p in human.rglob('*.json')})
        zero = next(g for g in summary['groups'] if g['cohort'] == self.model and g['group'] == 'zero_reference')
        self.assertEqual(zero['success_length_mean'], 0)
        self.assertIsNone(zero['success_positive_reference_ratio_mean'])

    def test_wrong_model_is_technical_error_not_silent_substitution(self):
        def wrong_model(*args):
            return self.raw('End', model='different-model'), 'test'
        with self.assertRaisesRegex(ValueError, 'API request failed'):
            self.execute(1, transport=wrong_model)
        self.assertEqual(self.total(self.summarize(), self.model)['submitted'], 0)

    def test_empty_summary_has_null_rates_and_no_key_access(self):
        with patch.object(llm, 'load_key', side_effect=AssertionError('Key not needed')):
            llm.check_run(self.run)
            summary = self.summarize()
        for cohort in ['human', self.model]:
            self.assertEqual(self.total(summary, cohort)['missing'], 36)
            self.assertIsNone(self.total(summary, cohort)['symbolic_success_rate'])

    def test_key_file_is_parsed_without_shell_execution(self):
        path = self.root / 'key.env'
        path.write_text("export OPENAI_API_KEY='synthetic-key' # comment\n")
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(llm.load_key(path), 'synthetic-key')
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'environment-wins'}, clear=True):
            self.assertEqual(llm.load_key(path), 'environment-wins')


if __name__ == '__main__':
    unittest.main()
