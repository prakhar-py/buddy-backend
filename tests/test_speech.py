import json
from pathlib import Path
from unittest import TestCase

from backend import speech


class SpeechTests(TestCase):
    def test_noise_and_speech(self):
        cases = json.loads(Path(__file__).with_name("speech_cases.json").read_text())
        for kind, phrases in cases.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    self.assertEqual(speech.is_noise(phrase), kind == "ignore")
                    self.assertEqual(speech.skip_playback(phrase), kind == "ignore")

    def test_no_imitation_in_output(self):
        for phrase in ("Mmmmmmm, that sounds good.", "Here's the answer. [noise]"):
            self.assertTrue(speech.skip_playback(phrase))
