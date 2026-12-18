import unittest

from jdg.subs import Cue, format_timestamp, needs_translation, to_webvtt, translate_cues


class SubsTests(unittest.TestCase):
    def test_timestamp_format(self):
        self.assertEqual(format_timestamp(0), "00:00:00.000")
        self.assertEqual(format_timestamp(1.5), "00:00:01.500")
        self.assertEqual(format_timestamp(3725.25), "01:02:05.250")

    def test_timestamp_rounds_and_clamps_negative(self):
        self.assertEqual(format_timestamp(-2), "00:00:00.000")
        self.assertEqual(format_timestamp(0.0006), "00:00:00.001")

    def test_vtt_document(self):
        vtt = to_webvtt([Cue(1.0, 2.5, "Hej"), Cue(3.0, 4.0, "Verden")])
        self.assertEqual(vtt, "WEBVTT\n\n00:00:01.000 --> 00:00:02.500\nHej\n\n"
                              "00:00:03.000 --> 00:00:04.000\nVerden\n")

    def test_vtt_sorts_and_drops_empty_or_invalid_cues(self):
        vtt = to_webvtt([Cue(5, 6, "later"), Cue(1, 2, "   "), Cue(3, 3, "zero length"),
                         Cue(0, 1, "first")])
        self.assertIn("first", vtt)
        self.assertIn("later", vtt)
        self.assertNotIn("zero length", vtt)
        self.assertLess(vtt.index("first"), vtt.index("later"))
        self.assertNotIn("   ", vtt)

    def test_arrow_in_text_cannot_break_timing(self):
        vtt = to_webvtt([Cue(0, 1, "a --> b")])
        self.assertIn("a -> b", vtt)
        self.assertEqual(vtt.count("-->"), 1)

    def test_no_translation_when_source_is_target(self):
        self.assertFalse(needs_translation("da", "da"))
        self.assertFalse(needs_translation("DA", "da"))
        self.assertTrue(needs_translation("en", "da"))

    def test_translate_keeps_timings_and_uses_translator(self):
        cues = [Cue(0, 1, "Hello"), Cue(2, 3, "Bye")]
        seen = {}

        def fake(texts, src, tgt):
            seen["args"] = (texts, src, tgt)
            return [t.upper() for t in texts]

        out = translate_cues(cues, "en", "da", fake)
        self.assertEqual(out, [Cue(0, 1, "HELLO"), Cue(2, 3, "BYE")])
        self.assertEqual(seen["args"], (["Hello", "Bye"], "en", "da"))

    def test_translation_skipped_for_same_language(self):
        cues = [Cue(0, 1, "Hej")]
        called = []
        out = translate_cues(cues, "da", "da", lambda *a: called.append(a) or [])
        self.assertEqual(out, cues)
        self.assertEqual(called, [])

    def test_translator_length_mismatch_is_an_error(self):
        with self.assertRaises(ValueError):
            translate_cues([Cue(0, 1, "a"), Cue(1, 2, "b")], "en", "da", lambda t, s, g: ["x"])


if __name__ == "__main__":
    unittest.main()
