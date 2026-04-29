import unittest

from cpp_grader.similarity import fingerprint_code, fingerprint_similarity, tokenize_cpp


class SimilarityTests(unittest.TestCase):
    def test_tokenizer_normalizes_identifiers(self):
        self.assertEqual(
            tokenize_cpp("int answer = a + b;"),
            ["int", "ID", "=", "ID", "+", "ID", ";"],
        )

    def test_similarity_detects_renamed_code(self):
        left = fingerprint_code("int main(){int a,b; cin>>a>>b; cout<<a+b;}", k_gram=4)
        right = fingerprint_code("int main(){int x,y; cin>>x>>y; cout<<x+y;}", k_gram=4)
        self.assertGreater(fingerprint_similarity(left, right), 0.8)


if __name__ == "__main__":
    unittest.main()
