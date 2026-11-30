import asyncio
from types import SimpleNamespace
import unittest

import groq_orchestrator


class GroqOrchestratorTests(unittest.TestCase):
    def test_short_and_tool_requests_stay_on_single_call_path(self):
        self.assertFalse(groq_orchestrator.should_orchestrate([
            {"role": "user", "content": "hey, what's up"}
        ]))
        self.assertFalse(groq_orchestrator.should_orchestrate([
            {"role": "user", "content": "x " * 1000}
        ], tools=[{"type": "function"}]))

    def test_long_multi_part_request_is_eligible(self):
        request = "Please research and compare these approaches. " + ("Include tradeoffs and recommendations. " * 30)
        self.assertTrue(groq_orchestrator.should_orchestrate([
            {"role": "user", "content": request}
        ]))

    def test_image_requests_are_not_distributed(self):
        self.assertFalse(groq_orchestrator.should_orchestrate([
            {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "https://example.com/image.png"}}]}
        ]))

    def test_plan_parser_rejects_invalid_or_single_task_plans(self):
        self.assertEqual(groq_orchestrator._parse_plan("not json"), [])
        self.assertEqual(groq_orchestrator._parse_plan('{"tasks":[{"title":"one","instruction":"only one"}]}'), [])

    def test_plan_parser_deduplicates_and_caps_tasks(self):
        raw = '{"tasks":[' + ",".join(
            '{"title":"task %d","instruction":"instruction %d"}' % (i, i)
            for i in range(10)
        ) + ']}'
        tasks = groq_orchestrator._parse_plan(raw)
        self.assertEqual(len(tasks), groq_orchestrator.MAX_TASKS)

    def test_distributed_flow_plans_runs_workers_and_synthesizes(self):
        async def scenario():
            calls = {"coordinator": 0, "worker": 0}

            async def fake_call(messages, *, max_tokens, pool_role):
                if pool_role == "coordinator":
                    calls["coordinator"] += 1
                    if calls["coordinator"] == 1:
                        return SimpleNamespace(content='{"tasks":[{"title":"A","instruction":"Do A"},{"title":"B","instruction":"Do B"}]}')
                    return SimpleNamespace(content="one coherent final answer")
                calls["worker"] += 1
                return SimpleNamespace(content="result " + str(calls["worker"]))

            result = await groq_orchestrator.run_distributed(
                [
                    {"role": "system", "content": "Yuki identity and safety rules"},
                    {"role": "user", "content": "Please research and compare this large topic. " + ("details " * 200)},
                ],
                max_tokens=900,
                call_model=fake_call,
            )
            self.assertEqual(result.content, "one coherent final answer")
            self.assertEqual(calls["coordinator"], 2)
            self.assertEqual(calls["worker"], 2)

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
