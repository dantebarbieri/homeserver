import unittest

import numpy as np

import clean_worker as cw


class CleanWorkerTest(unittest.TestCase):
    patterns = [cw.normalize(p) for p in ("fuck*", "shit*", "ass", "Bitch*")]

    def test_matches_prefixes_exact_words_and_whisper_censoring(self):
        for word in (" fucks", "Fuckin'", "shit,", "ASS", "bitches", " f**k"):
            self.assertTrue(cw.is_muted(word, self.patterns), word)
        for word in (" assume", " shiitake", " bass", " ***", " love"):
            self.assertFalse(cw.is_muted(word, self.patterns), word)

    def test_spans_pad_and_merge_adjacent_words(self):
        words = [{"word": " fuck", "start": 1.0, "end": 1.2},
                 {"word": " shit", "start": 1.3, "end": 1.5},
                 {"word": " love", "start": 2.0, "end": 2.4},
                 {"word": " fuck", "start": 9.9, "end": 10.2}]
        found, merged = cw.spans(words, self.patterns, 10.1)
        self.assertEqual(len(found), 3)
        self.assertEqual([[round(a, 2), round(b, 2)] for a, b in merged], [[0.88, 1.62], [9.78, 10.1]])

    def test_mask_fades_and_mix_swaps_only_masked_audio(self):
        rate = 1000
        m = cw.mask([[0.5, 0.6]], rate, 1000)
        self.assertEqual(m[400], 0)
        self.assertEqual(m[550], 1)
        self.assertTrue(0 < m[480] < 1 and 0 < m[620] < 1)
        self.assertEqual(m[700], 0)
        original, instrumental = np.full((1000, 2), 0.5, np.float32), np.zeros((1000, 2), np.float32)
        out = cw.mix(original, instrumental, m)
        self.assertEqual(out[550, 0], 0)
        self.assertEqual(out[100, 1], 0.5)


if __name__ == "__main__":
    unittest.main()
