import unittest
from types import SimpleNamespace

import tool_runtime
import llm_recovery


def skill(name, description="does a thing", params=None, required=None):
    return SimpleNamespace(
        name=name,
        description=description,
        params=params or {},
        required=required or [],
    )


class NativeToolRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.skills = [
            skill("web_search", "Search the web", {
                "query": {"type": "string", "description": "Search terms"},
                "news": {"type": "boolean", "description": "Recent news"},
            }, ["query"]),
            skill("get_server_info", "Get server details"),
        ]
        self.schema = tool_runtime.schema(self.skills)
        self.allowed = tool_runtime.available_names(self.schema)

    def test_exposes_one_compact_tool(self):
        self.assertEqual(self.schema["function"]["name"], "yuki_tool")
        self.assertEqual(self.allowed, {"web_search", "get_server_info"})
        self.assertIn("query:string required", self.schema["function"]["description"])
        # Keep provider-facing nested schemas portable; runtime still enforces the allow-list.
        self.assertNotIn("enum", self.schema["function"]["parameters"]["properties"]["steps"]["items"]["properties"]["tool"])

    def test_parses_ordered_batch(self):
        steps, error = tool_runtime.parse_request(
            '{"steps":[{"tool":"web_search","arguments":{"query":"Yuki","news":true}},'
            '{"tool":"get_server_info","arguments":{}}]}',
            self.allowed,
        )
        self.assertIsNone(error)
        self.assertEqual([step["tool"] for step in steps], ["web_search", "get_server_info"])
        self.assertEqual(steps[0]["arguments"]["news"], True)

    def test_accepts_legacy_single_tool_envelope(self):
        steps, error = tool_runtime.parse_request(
            {"tool": "get_server_info", "arguments": {}}, self.allowed
        )
        self.assertIsNone(error)
        self.assertEqual(steps, [{"tool": "get_server_info", "arguments": {}}])

    def test_rejects_unavailable_tool(self):
        steps, error = tool_runtime.parse_request(
            {"steps": [{"tool": "delete_database", "arguments": {}}]}, self.allowed
        )
        self.assertIsNone(steps)
        self.assertIn("not available", error)

    def test_rejects_too_many_steps(self):
        steps, error = tool_runtime.parse_request(
            {"steps": [{"tool": "get_server_info", "arguments": {}}] * 5}, self.allowed
        )
        self.assertIsNone(steps)
        self.assertIn("at most", error)

    def test_rejects_non_object_arguments(self):
        steps, error = tool_runtime.parse_request(
            {"steps": [{"tool": "get_server_info", "arguments": []}]}, self.allowed
        )
        self.assertIsNone(steps)
        self.assertIn("expected an object", error)

    def test_step_key_is_stable(self):
        left = {"tool": "web_search", "arguments": {"query": "cats", "news": False}}
        right = {"tool": "web_search", "arguments": {"news": False, "query": "cats"}}
        self.assertEqual(tool_runtime.step_key(left), tool_runtime.step_key(right))


    def test_normalizes_direct_skill_call(self):
        steps, error = tool_runtime.normalize_tool_call(
            "process_audio", '{"pitch":1.1,"speed":1.2}', {"process_audio"}
        )
        self.assertIsNone(error)
        self.assertEqual(steps, [{
            "tool": "process_audio",
            "arguments": {"pitch": 1.1, "speed": 1.2},
        }])

    def test_normalizes_native_envelope_from_direct_skill_name(self):
        raw = '{"steps":[{"tool":"process_audio","arguments":{"speed":1.2}}]}'
        steps, error = tool_runtime.normalize_tool_call(
            "process_audio", raw, {"process_audio"}
        )
        self.assertIsNone(error)
        self.assertEqual(steps, [{
            "tool": "process_audio",
            "arguments": {"speed": 1.2},
        }])

    def test_rejects_mismatched_direct_skill_envelope(self):
        raw = '{"steps":[{"tool":"web_search","arguments":{"query":"x"}}]}'
        steps, error = tool_runtime.normalize_tool_call(
            "process_audio", raw, {"process_audio", "web_search"}
        )
        self.assertIsNone(steps)
        self.assertIn("mismatched", error)


class FailedGroqToolCallRecoveryTests(unittest.TestCase):
    def test_extracts_rejected_direct_skill_call(self):
        error = SimpleNamespace(body={
            "error": {
                "failed_generation": '{"name":"web_search","arguments":{"query":"Yuki","news":true}}'
            }
        })
        self.assertEqual(
            llm_recovery.failed_tool_call(error),
            ("web_search", {"query": "Yuki", "news": True}),
        )

    def test_ignores_non_tool_or_malformed_generation(self):
        error = SimpleNamespace(body={"error": {"failed_generation": "not json"}})
        self.assertIsNone(llm_recovery.failed_tool_call(error))

    def test_ignores_missing_tool_name(self):
        error = SimpleNamespace(body={"error": {"failed_generation": '{"arguments":{}}'}})
        self.assertIsNone(llm_recovery.failed_tool_call(error))

    def test_unwraps_native_envelope_inside_rejected_direct_call(self):
        error = SimpleNamespace(body={"error": {"failed_generation":
            '{"name":"process_audio","arguments":{"steps":[{"tool":"process_audio","arguments":{"speed":1.25}}]}}'
        }})
        self.assertEqual(
            llm_recovery.failed_tool_call(error),
            ("process_audio", {"speed": 1.25}),
        )


if __name__ == "__main__":
    unittest.main()
