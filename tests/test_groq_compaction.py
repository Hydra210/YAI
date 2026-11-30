import unittest

from groq_compaction import compact_messages, estimate_tokens


class GroqCompactionTests(unittest.TestCase):
    def test_removes_old_history_before_touching_latest_user_request(self):
        messages = [
            {"role": "system", "content": "system instructions " * 100},
            {"role": "user", "content": "old context " * 3000},
            {"role": "assistant", "content": "old answer " * 3000},
            {"role": "user", "content": "latest request: create the report and attach it"},
        ]
        compacted, estimate = compact_messages(messages, budget=1800)
        self.assertLessEqual(estimate, 1800)
        self.assertEqual(compacted[-1]["content"], messages[-1]["content"])
        self.assertEqual(compacted[0]["role"], "system")

    def test_compacts_tool_output_but_preserves_tool_call_metadata(self):
        messages = [
            {"role": "system", "content": "system"},
            {"role": "assistant", "tool_calls": [{"id": "call_1"}], "content": None},
            {"role": "tool", "tool_call_id": "call_1", "name": "search", "content": "result " * 5000},
            {"role": "user", "content": "summarize those results"},
        ]
        compacted, _ = compact_messages(messages, budget=1500)
        self.assertEqual(compacted[1]["tool_calls"], messages[1]["tool_calls"])
        self.assertEqual(compacted[2]["tool_call_id"], "call_1")
        self.assertIn("tool output compacted", compacted[2]["content"])

    def test_tool_schema_is_never_silently_removed(self):
        messages = [{"role": "system", "content": "x"}, {"role": "user", "content": "do it"}]
        tools = [{"type": "function", "function": {"name": "huge", "description": "schema " * 5000}}]
        compacted, estimate = compact_messages(messages, tools=tools, budget=100)
        self.assertEqual(compacted[-1]["content"], "do it")
        self.assertGreater(estimate, 100)

    def test_latest_user_request_remains_unchanged_even_when_it_cannot_fit(self):
        latest = "do this exact thing " * 2000
        messages = [{"role": "system", "content": "system"}, {"role": "user", "content": latest}]
        compacted, estimate = compact_messages(messages, budget=100)
        self.assertEqual(compacted[-1]["content"], latest)
        self.assertGreater(estimate, 100)


if __name__ == "__main__":
    unittest.main()
