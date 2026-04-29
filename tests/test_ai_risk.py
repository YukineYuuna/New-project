import unittest

from cpp_grader.ai_risk import assess_ai_risk


class AiRiskTests(unittest.TestCase):
    def test_ai_risk_mentions_similarity_flag(self):
        report = assess_ai_risk("int main(){return 0;}", max_similarity=0.95)
        self.assertGreaterEqual(report.score, 35)
        self.assertIn(report.level, {"medium", "high"})


if __name__ == "__main__":
    unittest.main()
