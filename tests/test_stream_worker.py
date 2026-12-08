"""Unit tests for lib/stream_worker.py. Run with: python3 -m unittest discover tests"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))
import stream_worker as sw  # noqa: E402


def jsonl(*events):
    return [json.dumps(ev) + "\n" for ev in events]


class StreamWorkerTests(unittest.TestCase):
    def test_live_typing_types_committed_deltas_and_final_suffix(self):
        typed_chunks = []
        lines = jsonl(
            {"event": "partial", "committed": "  Hello", "tentative": " wor"},
            {"event": "partial", "committed": "Hello world", "tentative": ""},
            {"event": "partial", "committed": "Hello world", "tentative": " again"},
            {"event": "final", "text": "Hello world!"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: "0x111",
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["Hello", " world", "!"])
        self.assertEqual(res["outcome"], "done")
        self.assertEqual(res["typed"], "Hello world!")
        self.assertEqual(res["final_text"], "Hello world!")
        self.assertFalse(res["focus_changed"])
        self.assertFalse(res["wtype_failed"])

    def test_background_streaming_skips_live_typing_and_delivers_full_text(self):
        typed_chunks = []
        lines = jsonl(
            {"event": "partial", "committed": "Hello", "tentative": ""},
            {"event": "final", "text": "Hello world"},
        )
        res = sw.process_stream(
            lines,
            live_typing=False,
            target="0x111",
            query_window=lambda: "0x111",
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, [])
        self.assertEqual(res["outcome"], "deliver")
        self.assertEqual(res["deliver_text"], "Hello world")

    def test_processing_action_disables_live_typing_even_when_enabled(self):
        typed_chunks = []
        lines = jsonl(
            {"event": "partial", "committed": "raw words", "tentative": ""},
            {"event": "final", "text": "raw words here"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            has_action=True,
            target="0x111",
            query_window=lambda: "0x111",
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, [])
        self.assertEqual(res["outcome"], "deliver")
        self.assertEqual(res["deliver_text"], "raw words here")

    def test_focus_change_mid_stream_stops_typing_and_requests_clipboard_copy(self):
        typed_chunks = []
        windows = iter(["0x111", "0x222"])
        lines = jsonl(
            {"event": "partial", "committed": "First", "tentative": ""},
            {"event": "partial", "committed": "First second", "tentative": ""},
            {"event": "partial", "committed": "First second third", "tentative": ""},
            {"event": "final", "text": "First second third."},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: next(windows, "0x222"),
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["First"])
        self.assertTrue(res["focus_changed"])
        self.assertEqual(res["outcome"], "clipboard_focus_changed")
        self.assertEqual(res["deliver_text"], "First second third.")

    def test_focus_change_before_final_suffix_stops_and_copies_full_text(self):
        typed_chunks = []
        windows = iter(["0x111", "0x222"])
        lines = jsonl(
            {"event": "partial", "committed": "First", "tentative": ""},
            {"event": "final", "text": "First second"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: next(windows, "0x222"),
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["First"])
        self.assertTrue(res["focus_changed"])
        self.assertEqual(res["outcome"], "clipboard_focus_changed")
        self.assertEqual(res["deliver_text"], "First second")

    def test_wtype_failure_on_first_chunk_falls_back_to_delivering_full_text(self):
        calls = []
        lines = jsonl(
            {"event": "partial", "committed": "Hello", "tentative": ""},
            {"event": "partial", "committed": "Hello world", "tentative": ""},
            {"event": "final", "text": "Hello world"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: "0x111",
            type_fn=lambda d: (calls.append(d) and False),
        )
        self.assertEqual(calls, ["Hello"])
        self.assertTrue(res["wtype_failed"])
        self.assertEqual(res["outcome"], "deliver")
        self.assertEqual(res["deliver_text"], "Hello world")

    def test_wtype_failure_mid_stream_delivers_only_untyped_suffix(self):
        calls = []

        def flaky_type(delta):
            calls.append(delta)
            return len(calls) == 1

        lines = jsonl(
            {"event": "partial", "committed": "Hello", "tentative": ""},
            {"event": "partial", "committed": "Hello world", "tentative": ""},
            {"event": "final", "text": "Hello world!"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: "0x111",
            type_fn=flaky_type,
        )
        self.assertEqual(calls, ["Hello", " world"])
        self.assertTrue(res["wtype_failed"])
        self.assertEqual(res["outcome"], "deliver")
        self.assertEqual(res["deliver_text"], " world!")

    def test_diverged_final_text_never_duplicates_already_typed_words(self):
        typed_chunks = []
        lines = jsonl(
            {"event": "partial", "committed": "ostt works", "tentative": ""},
            {"event": "final", "text": "OSTT works great"},
        )
        # Case-only replace ("ostt" -> "OSTT") still appends the untyped suffix " great".
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: "0x111",
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["ostt", " works", " great"])
        self.assertEqual(res["outcome"], "done")

        # Complete rewrite does not duplicate the whole sentence.
        typed_chunks.clear()
        lines2 = jsonl(
            {"event": "partial", "committed": "foo bar", "tentative": ""},
            {"event": "final", "text": "completely different"},
        )
        res2 = sw.process_stream(
            lines2,
            live_typing=True,
            target="0x111",
            query_window=lambda: "0x111",
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["foo", " bar"])
        self.assertEqual(res2["outcome"], "done")

    def test_empty_final_or_missing_final_is_done(self):
        res = sw.process_stream(
            jsonl({"event": "final", "text": ""}),
            live_typing=True,
            type_fn=lambda _: True,
        )
        self.assertEqual(res["outcome"], "done")
        res2 = sw.process_stream([], live_typing=True, type_fn=lambda _: True)
        self.assertEqual(res2["outcome"], "done")
        self.assertFalse(res2["has_final"])

    def test_trailing_whitespace_on_partial_does_not_freeze_punctuation(self):
        typed_chunks = []
        lines = jsonl(
            {"event": "partial", "committed": "Hello ", "tentative": ""},
            {"event": "partial", "committed": "Hello, world ", "tentative": ""},
            {"event": "final", "text": "Hello, world!"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: "0x111",
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["Hello", ",", " world", "!"])
        self.assertEqual(res["outcome"], "done")

    def test_unicode_casefold_length_change_slices_suffix_accurately(self):
        # 'İ' (len 1) casefolds to 'i\u0307' (len 2) and 'ß' (len 1) to 'ss' (len 2).
        self.assertEqual(sw.remaining_suffix("İstanbul works", "i\u0307stanbul"), " works")
        self.assertEqual(sw.remaining_suffix("Straße works", "STRASSE"), " works")
        self.assertEqual(sw.remaining_suffix("STRASSE works", "Straße"), " works")

    def test_focus_change_after_wtype_failure_copies_full_final_text(self):
        calls = []
        windows = iter(["0x111", "0x111", "0x222"])

        def flaky_type(delta):
            calls.append(delta)
            return len(calls) == 1

        lines = jsonl(
            {"event": "partial", "committed": "Hello", "tentative": ""},
            {"event": "partial", "committed": "Hello world", "tentative": ""},
            {"event": "final", "text": "Hello world again"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: next(windows, "0x222"),
            type_fn=flaky_type,
        )
        self.assertEqual(calls, ["Hello", " world"])
        self.assertTrue(res["wtype_failed"])
        self.assertTrue(res["focus_changed"])
        self.assertEqual(res["outcome"], "clipboard_focus_changed")
        self.assertEqual(res["deliver_text"], "Hello world again")

    def test_focus_leave_and_return_mid_stream_pauses_then_catches_up_live(self):
        typed_chunks = []
        windows = iter(["0x111", "0x222", "0x222", "0x111", "0x111"])
        lines = jsonl(
            {"event": "partial", "committed": "First", "tentative": ""},
            {"event": "partial", "committed": "First second", "tentative": ""},
            {"event": "partial", "committed": "First second third", "tentative": ""},
            {"event": "partial", "committed": "First second third fourth", "tentative": ""},
            {"event": "final", "text": "First second third fourth."},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: next(windows, "0x111"),
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["First", " second", " third", " fourth", "."])
        self.assertEqual(res["outcome"], "done")
        self.assertEqual(res["typed"], "First second third fourth.")
        self.assertFalse(res["focus_changed"])

    def test_focus_leave_and_return_before_stop_types_remaining_suffix(self):
        typed_chunks = []
        windows = iter(["0x111", "0x222", "0x111"])
        lines = jsonl(
            {"event": "partial", "committed": "First", "tentative": ""},
            {"event": "partial", "committed": "First second", "tentative": ""},
            {"event": "final", "text": "First second third."},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: next(windows, "0x111"),
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["First", " second", " third."])
        self.assertEqual(res["outcome"], "done")
        self.assertEqual(res["typed"], "First second third.")
        self.assertFalse(res["focus_changed"])

    def test_focus_leave_before_first_chunk_and_return_mid_stream_catches_up(self):
        typed_chunks = []
        windows = iter(["0x222", "0x111", "0x111"])
        lines = jsonl(
            {"event": "partial", "committed": "First", "tentative": ""},
            {"event": "partial", "committed": "First second", "tentative": ""},
            {"event": "final", "text": "First second!"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: next(windows, "0x111"),
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["First", " second", "!"])
        self.assertEqual(res["outcome"], "done")
        self.assertEqual(res["typed"], "First second!")
        self.assertFalse(res["focus_changed"])

    def test_missing_target_never_live_types_and_defers_to_clipboard(self):
        typed_chunks = []
        lines = jsonl(
            {"event": "partial", "committed": "Secret", "tentative": ""},
            {"event": "final", "text": "Secret text"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="",
            query_window=lambda: "0x111",
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, [])
        self.assertEqual(res["outcome"], "deliver")
        self.assertEqual(res["deliver_text"], "Secret text")

    def test_failed_focus_query_at_final_copies_instead_of_typing_suffix(self):
        typed_chunks = []
        windows = iter(["0x111", ""])
        lines = jsonl(
            {"event": "partial", "committed": "First", "tentative": ""},
            {"event": "final", "text": "First second"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: next(windows, ""),
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["First"])
        self.assertEqual(res["outcome"], "clipboard_unverified_window")
        self.assertEqual(res["deliver_text"], "First second")
        self.assertFalse(res["focus_changed"])

    def test_a_window_switch_mid_delta_stops_after_the_word_in_flight(self):
        typed_chunks = []
        windows = iter(["0x111", "0x111", "0x222", "0x222"])
        lines = jsonl(
            {"event": "partial", "committed": "one two three", "tentative": ""},
            {"event": "final", "text": "one two three"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: next(windows, "0x222"),
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["one", " two"])
        self.assertEqual(res["outcome"], "clipboard_focus_changed")
        self.assertEqual(res["deliver_text"], "one two three")

    def test_a_window_switch_while_typing_the_final_suffix_copies_instead(self):
        typed_chunks = []
        # Partial typing, the final check, then the first suffix word; the
        # switch comes before the second suffix word.
        windows = iter(["0x111", "0x111", "0x111", "0x222"])
        lines = jsonl(
            {"event": "partial", "committed": "Hello", "tentative": ""},
            {"event": "final", "text": "Hello big world"},
        )
        res = sw.process_stream(
            lines,
            live_typing=True,
            target="0x111",
            query_window=lambda: next(windows, "0x222"),
            type_fn=lambda d: (typed_chunks.append(d) or True),
        )
        self.assertEqual(typed_chunks, ["Hello", " big"])
        self.assertTrue(res["focus_changed"])
        self.assertEqual(res["outcome"], "clipboard_focus_changed")
        self.assertEqual(res["deliver_text"], "Hello big world")


if __name__ == "__main__":
    unittest.main()
