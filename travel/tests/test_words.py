"""Every word has its Marathi, every refusal and every event its sentence."""

import ast
import glob
import os
from importlib import import_module
from string import Formatter
from types import SimpleNamespace

from django.conf import settings
from django.test import SimpleTestCase

from appraisal.constants import ENGLISH, MARATHI
from travel import constants as c
from travel import words, words_events
from travel.services.history import MAILED

CODE = [path for path in glob.glob(os.path.join(settings.BASE_DIR, "travel", "**", "*.py"), recursive=True) if os.sep + "tests" + os.sep not in path]


def holes(text):
    return {name for _, name, _, _ in Formatter().parse(text) if name}


def calls(name):
    """Every call of this function in travel: (file, node)."""
    for path in CODE:
        with open(path, encoding="utf-8") as handle:
            for node in ast.walk(ast.parse(handle.read())):
                if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == name:
                    yield os.path.relpath(path, settings.BASE_DIR), node


def texts_of(node):
    """What a code written as "a", "a" if x else "b", or "a_" + ("b" if x else "c") can be. "handed_" + row.state: see ENDS."""
    if isinstance(node, ast.IfExp):
        return texts_of(node.body) + texts_of(node.orelse)
    if isinstance(node, ast.BinOp):
        return [one + two for one in texts_of(node.left) for two in texts_of(node.right)]
    if isinstance(node, ast.Attribute) and node.attr == "state":
        return [c.YES, c.NO, c.DROPPED]
    found = getattr(node, "value", None) if type(node).__name__ == "Constant" else getattr(node, "s", None)
    return [found] if isinstance(found, str) else []


class WordsTests(SimpleTestCase):
    def test_every_text_stands_in_both_languages_with_the_same_values(self):
        for part in words.PARTS:
            for name, pair in import_module("travel." + part).TEXTS.items():
                with self.subTest(part=part, name=name):
                    self.assertEqual(len(pair), 2)
                    self.assertTrue(pair[0].strip() and pair[1].strip(), "no Marathi")
                    self.assertEqual(holes(pair[0]), holes(pair[1]))
                    self.assertNotRegex(pair[0].lower(), r"\b(he|she|his|her|him|hers)\b")
        for language in (ENGLISH, MARATHI):
            self.assertTrue(words.words(language), "no name stands in two files")

    def test_one_word_for_one_thing_in_marathi(self):
        for name, text in words.words(MARATHI).items():
            with self.subTest(name=name):
                self.assertNotRegex(text, "Shelter(?! Associates)", "शेल्टर")
                self.assertNotRegex(text, "(पेमेंट|प्रवास) क्रमांक", "नंबर")
        texts = words.words(MARATHI)
        self.assertEqual([texts[name] for name in ("of_accept", "of_refuse", "check_accepted", "check_rejected")], ["स्वीकारा", "नाकारा", "स्वीकारले", "नाकारले"])

    def test_every_refusal_has_its_words_and_gets_the_values_they_need(self):
        texts, seen = words.words(ENGLISH), set()
        for path, node in calls("Refused"):
            for code in texts_of(node.args[0]) if node.args else ():
                with self.subTest(path=path, code=code):
                    self.assertTrue("no_" + code in texts, "no words for it")
                    self.assertLessEqual(holes(texts["no_" + code]), {one.arg for one in node.keywords})
                seen.add(code)
        for path, node in calls("append"):
            pair = node.args[0] if node.args else None
            if path.endswith("settling.py") and isinstance(pair, ast.Tuple) and isinstance(pair.elts[1], ast.Dict):
                code, = texts_of(pair.elts[0])
                with self.subTest(path=path, code=code):
                    self.assertLessEqual(holes(texts["no_" + code]), {key for one in pair.elts[1].keys for key in texts_of(one)})
                seen.add(code)
        self.assertGreater(len(seen), 30)

    def test_every_reason_state_and_role_has_words(self):
        texts = words.words(MARATHI)
        for start, codes in (("why_", c.ALL_REASONS), ("state_", dict(c.STATES)), ("role_", dict(c.ROLES)), ("ev_by_", dict(c.ROLES)),
                             ("ev_next_", dict(c.STATES)), ("ev_kind_", dict(c.MONEY_KINDS)), ("head_", dict(c.HEADS))):
            for code in codes:
                self.assertTrue(start + code in texts, start + code)

    def test_every_event_that_is_written_has_its_sentence_and_no_sentence_is_left_over(self):
        found = {code for _, node in calls("note") if len(node.args) > 2 for code in texts_of(node.args[2])}
        on_trips = {code for code in found if not code.startswith("set_")}
        self.assertEqual(on_trips, set(words_events.SENTENCES))
        self.assertLessEqual(set(MAILED), on_trips)


class LineTests(SimpleTestCase):
    def line(self, what, role=c.MANAGER, language=ENGLISH, **data):
        return words_events.line(SimpleNamespace(what=what, role=role, data=data), language)

    def test_the_sentences_of_the_plan(self):
        self.assertEqual(self.line("approved", amount="16000.00"), "Manager approved ₹16,000. Accounts will pay next.")
        self.assertEqual(self.line("approved", c.MANAGEMENT, MARATHI, amount="16000.00"), "व्यवस्थापनाने ₹16,000 मंजूर केले. पुढे अकाउंट्स पैसे देईल.")
        self.assertEqual(self.line("approved", amount="0.00"), "Manager approved the trip. No advance was asked for.")
        self.assertEqual(self.line("asked", c.TEAM, amount="16000.00", start="2027-01-11", end="2027-01-15"), "Team asks for ₹16,000, for 11 to 15 Jan.")

    def test_a_reason_and_own_words(self):
        self.assertEqual(self.line("rejected", reason="dates", text="Start on 12 Jan."), "Manager did not approve: Dates are wrong. Start on 12 Jan.")
        self.assertEqual(self.line("rejected", reason="other", text="Is this needed?"), "Manager did not approve: Is this needed?")
        self.assertEqual(self.line("change_asked", reason="too_high", text=""), "Manager asks for a change: Amount is too high.")
        self.assertEqual(self.line("change_asked", reason="gone", text=""), "Manager asks for a change.")

    def test_paying_says_what_is_left_and_never_the_number(self):
        said = self.line("paid", c.ACCOUNTS, amount="5000.00", brought="760.00", day="2027-01-08", way="bank", number="N-SECRET", left="1000.00", reason="part_now", text="")
        self.assertEqual(said, "Accounts paid ₹5,000 on 8 Jan. ₹760 kept from an earlier trip is used. ₹1,000 is not paid yet: The rest comes later.")
        said = self.line("settled", c.ACCOUNTS, kind=c.TO_STAFF, amount="200.00", day="2027-01-20", number="N-SECRET", name="Rohit Example")
        self.assertEqual(said, "Accounts paid ₹200 to Rohit Example on 20 Jan.")

    def test_checking(self):
        self.assertEqual(self.line("checked", c.ACCOUNTS, amount="15240.00", balance="760.00", accepted=9, refused=["B10"]),
                         "Accounts checked the expenses. Accepted: ₹15,240. Rejected: B10. ₹760 has to come back, or is kept for the next trip.")
        self.assertIn("Accounts still has to pay ₹40.", self.line("checked", c.ACCOUNTS, amount="1040.00", balance="-40.00", accepted=1, refused=[]))

    def test_an_expense_says_what_it_was_before_only_where_that_differs(self):
        now = {"n": 3, "amount": "120.00", "day": "2027-01-12", "head": c.LOCAL}
        self.assertEqual(self.line("expense_added", c.TEAM, **now), "Team added B3: Auto, taxi, ₹120, 12 Jan.")
        self.assertEqual(self.line("expense_changed", c.TEAM, was=dict(now), **now), "Team changed B3: Auto, taxi, ₹120, 12 Jan.")
        self.assertIn("Before: Auto, taxi, ₹100, 12 Jan.", self.line("expense_changed", c.TEAM, was=dict(now, amount="100.00"), **now))

    def test_what_is_not_known_opens_all_the_same(self):
        self.assertEqual(self.line("something_old"), "Something was changed on this trip.")
        self.assertEqual(self.line("settled", kind="other"), "Something was changed on this trip.")

    def test_no_sentence_fails_with_what_the_services_write(self):
        data = {"amount": "5.00", "start": "2027-01-11", "end": "2027-01-12", "day": "2027-01-11", "name": "Asha Example", "giver": "Asha", "receiver": "Kavya",
                "number": "TR-2027-0001", "numbers": ["B1"], "n": 2, "days": 5, "head": c.FARE, "login": "asha", "kind": c.BACK, "about": c.DAYS, "text": "Words",
                "reason": "other"}
        for what in words_events.SENTENCES:
            for language in (ENGLISH, MARATHI):
                self.assertNotEqual(self.line(what, language=language, **data), words.words(language)["ev_else"], what)
