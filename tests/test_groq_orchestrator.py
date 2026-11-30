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
        self.assertIsNone(groq_orchestrator._parse_plan("not json"))
        self.assertIsNone(groq_orchestrator._parse_plan('{"goal":"one task","tasks":[{"title":"one","instruction":"only one"}]}'))

    def test_plan_parser_deduplicates_and_caps_tasks(self):
        raw = '{"goal":"test goal","tasks":[' + ",".join(
            '{"title":"task %d","instruction":"instruction %d"}' % (i, i)
            for i in range(40)
        ) + ']}'
        plan = groq_orchestrator._parse_plan(raw)
        self.assertEqual(len(plan["tasks"]), groq_orchestrator.MAX_TASKS)

    def test_distributed_flow_plans_runs_workers_and_synthesizes(self):
        async def scenario():
            calls = {"coordinator": 0, "worker": 0}
            worker_prompts = []

            async def fake_call(messages, *, max_tokens, pool_role):
                if pool_role == "coordinator":
                    calls["coordinator"] += 1
                    if calls["coordinator"] == 1:
                        return SimpleNamespace(content='{"goal":"Compare the supplied topic","tasks":[{"title":"A","instruction":"Do A using excerpt A"},{"title":"B","instruction":"Do B using excerpt B"}]}')
                    return SimpleNamespace(content="one coherent final answer")
                calls["worker"] += 1
                worker_prompts.append(messages[-1]["content"])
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
            self.assertTrue(all("Original conversation context" not in prompt for prompt in worker_prompts))
            self.assertTrue(all("Overall goal: Compare the supplied topic" in prompt for prompt in worker_prompts))

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
