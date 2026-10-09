import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import analyze_fences as analysis
import llm_study as llm


class FenceTests(unittest.TestCase):
    def test_removes_only_delimiter_lines_preserving_interior_and_blank_lines(self):
        text = '\r\n```text\r\n [WALK] <x> (1)  \r\nEnd\r\n```\r\n\r\n'
        self.assertEqual(analysis.remove_outer_fence(text),
                         ('\r\n [WALK] <x> (1)  \r\nEnd\r\n\r\n', True))

    def test_plain_and_empty_answers_are_unchanged(self):
        for text in ['', 'End', '[WALK] <x> (1)\nEnd\n']:
            self.assertEqual(analysis.remove_outer_fence(text), (text, False))

    def test_ambiguous_or_malformed_wrappers_not_repaired(self):
        for text in ['Answer:\n```text\nEnd\n```', '```text\nEnd\n```\nExplanation',
                     '```text\nEnd', '```\nEnd\n```\n```\nEnd\n```', '```python\nEnd\n```',
                     '```End```', '~~~\nEnd\n~~~']:
            self.assertEqual(analysis.remove_outer_fence(text), (text, False))

    def test_only_presentation_is_fixed_not_end_or_action_content(self):
        tasks, _ = llm.study.check()
        for raw, expected in [('```text\nEnd\n```', True), ('```\n```', False),
                              ('```text\n[SWITCHON] <lightswitch> (999999)\nEnd\n```', False),
                              ('```text\nEnd\nEnd\n```', False), ('```text\n1. End\n```', False)]:
            normalized, changed = analysis.remove_outer_fence(raw)
            self.assertTrue(changed)
            self.assertEqual(llm.score(tasks['T01']['initial'], tasks['T01']['goals'],
                                       normalized.splitlines())['symbolic_success'], expected)


if __name__ == '__main__':
    unittest.main()
