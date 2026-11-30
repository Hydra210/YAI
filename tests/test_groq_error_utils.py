import unittest

import groq_error_utils as ge


class GroqErrorUtilsTests(unittest.TestCase):
    def test_organization_restriction_requires_specific_marker(self):
        class Restricted(Exception):
            body = {"error": {"code": "organization_restricted", "type": "invalid_request_error", "message": "org restricted"}}
        class ToolError(Exception):
            body = {"error": {"code": "tool_use_failed", "type": "invalid_request_error", "message": "Tool call validation failed"}}
        self.assertTrue(ge.is_organization_restricted(Restricted("bad request")))
        self.assertFalse(ge.is_organization_restricted(ToolError("bad request")))

    def test_model_permission_blocks_are_separate_from_org_restrictions(self):
        class ModelBlocked(Exception):
            body = {"error": {"code": "model_permission_blocked_org", "type": "permissions_error", "message": "model blocked"}}
        error = ModelBlocked("forbidden")
        self.assertTrue(ge.is_model_permission_error(error))
        self.assertFalse(ge.is_organization_restricted(error))

    def test_safe_message_redacts_credentials_and_failed_generation(self):
        class Error(Exception):
            body = {"error": {"code": "tool_use_failed", "message": "bad gsk_abcdefghijklmnopqrstuvwxyz failed_generation: private text"}}
        message = ge.safe_message(Error("bad"))
        self.assertNotIn("gsk_abcdefghijklmnopqrstuvwxyz", message)
        self.assertNotIn("private text", message)


if __name__ == "__main__":
    unittest.main()
