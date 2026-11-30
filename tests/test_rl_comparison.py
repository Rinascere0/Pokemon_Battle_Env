"""Explicit data-size comparisons must not inherit pilot-only recommendations."""
import subprocess
import sys
import unittest

from ai.neural.compare_runs import compare_selected


class NamedComparisonTests(unittest.TestCase):
    def case(self, reference_score, candidate_score, candidate_failure=0.0):
        foes = ('RandomPlayer', 'AlphaPlayer')
        report = {'models': {
            'teacher3000': dict((foe, {'failure_rate': candidate_failure}) for foe in foes),
            'teacher1000': dict((foe, {'failure_rate': 0.0}) for foe in foes)}, 'comparisons': {}}
        paired = {'teacher3000': dict((foe, [candidate_score] * 10) for foe in foes),
                  'teacher1000': dict((foe, [reference_score] * 10) for foe in foes)}
        return report, paired

    def test_new_model_names_and_reversed_order_use_the_selected_reference(self):
        report, paired = self.case(0.5, 0.75)
        message = compare_selected(report, paired, 'teacher1000', 'teacher3000')
        self.assertIn('teacher3000 improves on teacher1000', message)
        self.assertEqual(report['comparisons']['teacher3000 minus teacher1000']['AlphaPlayer']['delta'], 0.25)

    def test_a_regression_does_not_recommend_search_or_improvement(self):
        report, paired = self.case(0.75, 0.5)
        message = compare_selected(report, paired, 'teacher1000', 'teacher3000')
        self.assertIn('retain the reference', message)

    def test_high_failure_rate_blocks_a_positive_recommendation(self):
        report, paired = self.case(0.5, 0.75, candidate_failure=0.02)
        self.assertIn('Fix evaluation failures', compare_selected(report, paired, 'teacher1000', 'teacher3000'))

    def test_the_cli_rejects_a_missing_comparison_partner(self):
        result = subprocess.run([sys.executable, '-m', 'ai.neural.compare_runs', '--models', 'base=unused.pt',
                                 '--out', 'unused', '--reference', 'base'], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=30)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b'must be supplied together', result.stdout)


if __name__ == '__main__':
    unittest.main()
