import asyncio
import unittest

import groq_monitor


class GroqOrganizationPoolTests(unittest.TestCase):
    def setUp(self):
        self.old_states = groq_monitor._STATES
        self.old_lock = groq_monitor._LOCK
        self.old_fallback = groq_monitor._FALLBACK_TPM
        self.old_utilization = groq_monitor._TPM_UTILIZATION
        groq_monitor._STATES = {}
        groq_monitor._LOCK = asyncio.Lock()
        groq_monitor._FALLBACK_TPM = 1000
        groq_monitor._TPM_UTILIZATION = 0.5

    def tearDown(self):
        groq_monitor._STATES = self.old_states
        groq_monitor._LOCK = self.old_lock
        groq_monitor._FALLBACK_TPM = self.old_fallback
        groq_monitor._TPM_UTILIZATION = self.old_utilization

    def test_concurrent_requests_spread_across_independent_organizations(self):
        async def scenario():
            pools = [("org-one-secret", "groq org #1"), ("org-two-secret", "groq org #2")]
            first, second = await asyncio.gather(
                groq_monitor.reserve_best(pools, "test-model", 100),
                groq_monitor.reserve_best(pools, "test-model", 100),
            )
            return first, second

        first, second = asyncio.run(scenario())
        self.assertEqual(first, 0)
        self.assertEqual(second, 1)
        snapshot = groq_monitor.snapshot()
        self.assertEqual(snapshot["active_requests"], 2)
        self.assertEqual(snapshot["total_requests"], 2)

    def test_request_larger_than_every_individual_pool_is_rejected(self):
        async def scenario():
            return await groq_monitor.reserve_best(
                [("org-one-secret", "groq org #1"), ("org-two-secret", "groq org #2")],
                "test-model",
                501,
            )

        with self.assertRaisesRegex(ValueError, "every configured Groq organization"):
            asyncio.run(scenario())

    def test_reservations_are_tracked_per_organization(self):
        async def scenario():
            pools = [("org-one-secret", "groq org #1"), ("org-two-secret", "groq org #2")]
            await groq_monitor.reserve_best(pools, "test-model", 120)
            await groq_monitor.reserve_best(pools, "test-model", 80)

        asyncio.run(scenario())
        snapshot = groq_monitor.snapshot()
        self.assertEqual(snapshot["known_accounts"], 2)
        self.assertEqual({pool["requests"] for pool in snapshot["pools"]}, {1})


    def test_cancelled_request_releases_its_in_flight_slot(self):
        async def scenario():
            pools = [("org-one-secret", "groq org #1")]
            await groq_monitor.reserve_best(pools, "test-model", 100)

        asyncio.run(scenario())
        groq_monitor.release_reservation("org-one-secret", "groq org #1")
        snapshot = groq_monitor.snapshot()
        self.assertEqual(snapshot["active_requests"], 0)
        self.assertEqual(snapshot["pools"][0]["status"], "cancelled")


    def test_registered_org_shows_live_reserved_tpm_usage(self):
        async def scenario():
            await groq_monitor.reserve_best([("org-secret", "groq key #1")], "test-model", 100)

        asyncio.run(scenario())
        pool = groq_monitor.snapshot()["pools"][0]
        self.assertEqual(pool["tpm_limit"], 500)
        self.assertEqual(pool["tpm_used"], 100)
        self.assertEqual(pool["tpm_remaining"], 400)

    def test_provider_limit_without_remaining_header_caps_safe_request_budget(self):
        groq_monitor.record_response(
            "org-secret", "test-model", {"x-ratelimit-limit-tokens": "400"}, None, "groq key #1"
        )
        self.assertEqual(groq_monitor.max_request_budget(["org-secret"]), 400)

    def test_unknown_provider_limits_show_safe_capacity_without_fake_usage(self):
        groq_monitor.register_key("test-secret", "groq key #1")
        snapshot = groq_monitor.snapshot()
        self.assertEqual(snapshot["combined_tpm_limit"], 500)
        self.assertEqual(snapshot["combined_tpm_remaining"], 500)
        self.assertEqual(snapshot["combined_tpm_used"], 0)

    def test_aggregate_capacity_includes_hidden_env_keys_without_listing_them(self):
        async def scenario():
            await groq_monitor.reserve_best(
                [("env-org-secret", "groq key #1")], "test-model", 100
            )
            await groq_monitor.reserve_best(
                [("saved-org-secret", "groq key #2")], "test-model", 100
            )

        asyncio.run(scenario())
        snapshot = groq_monitor.snapshot(
            allowed_labels={"groq key #2"},
            aggregate_labels={"groq key #1", "groq key #2"},
        )
        self.assertEqual(len(snapshot["pools"]), 1)
        self.assertEqual(snapshot["known_accounts"], 2)
        self.assertEqual(snapshot["total_requests"], 2)
        self.assertEqual(snapshot["combined_tpm_limit"], 1000)


if __name__ == "__main__":
    unittest.main()
