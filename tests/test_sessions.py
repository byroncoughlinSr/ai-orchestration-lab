"""Unit tests for scripts.sessions. No network access."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import patch

from scripts import sessions
from scripts.config import MODEL_ID, PROJECT_ROOT, PROVIDER_ID
from scripts.sessions import submit_prompt
from scripts.sessions import get_pending_permissions
from scripts.sessions import reply_to_permission
from scripts.sessions import get_older_pending_permissions
from scripts.sessions import reply_to_older_permission
from scripts.gateway import GatewayError


class BuildSessionPayloadTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(
            sessions.build_session_payload(),
            {
                "agent": "plan",
                "model": {"id": MODEL_ID, "providerID": PROVIDER_ID},
                "location": {"directory": str(PROJECT_ROOT.resolve())},
            },
        )

    def test_custom_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = sessions.build_session_payload(
                agent="build",
                provider_id="anthropic",
                model_id="some-model",
                directory=Path(tmp),
            )
            self.assertEqual(payload["agent"], "build")
            self.assertEqual(
                payload["model"],
                {"id": "some-model", "providerID": "anthropic"},
            )
            self.assertEqual(
                payload["location"]["directory"], str(Path(tmp).resolve())
            )

    def test_payload_matches_v2_schema_keys(self):
        # POST /api/session allows only these keys (additionalProperties: false).
        payload = sessions.build_session_payload()
        self.assertLessEqual(
            set(payload), {"id", "agent", "model", "location"}
        )
        self.assertLessEqual(
            set(payload["model"]), {"id", "providerID", "variant"}
        )
        self.assertLessEqual(
            set(payload["location"]), {"directory", "workspaceID"}
        )

    def test_empty_agent(self):
        with self.assertRaises(ValueError):
            sessions.build_session_payload(agent="  ")

    def test_empty_provider_or_model(self):
        with self.assertRaises(ValueError):
            sessions.build_session_payload(provider_id="")
        with self.assertRaises(ValueError):
            sessions.build_session_payload(model_id=" ")

    def test_missing_directory(self):
        with self.assertRaises(ValueError):
            sessions.build_session_payload(
                directory=Path("/nonexistent/dir")
            )

    def test_file_is_not_a_directory(self):
        with tempfile.NamedTemporaryFile() as f:
            with self.assertRaises(ValueError):
                sessions.build_session_payload(directory=Path(f.name))


class CreateSessionTests(unittest.TestCase):
    def test_posts_payload_and_returns_session_data(self):
        session = {"id": "ses_test", "agent": "plan"}
        with mock.patch.object(
            sessions, "request", return_value={"data": session}
        ) as m:
            result = sessions.create_session(agent="plan")

        self.assertEqual(result, session)
        m.assert_called_once_with(
            method="POST",
            path="api/session",
            body=sessions.build_session_payload(agent="plan"),
            timeout=30,
        )

    def test_rejects_malformed_responses(self):
        bad_responses = [
            None,                         # empty body
            ["not", "a", "dict"],         # wrong top-level type
            {"id": "ses_test"},           # missing "data" wrapper
            {"data": "ses_test"},         # data is not an object
            {"data": {}},                 # no id
            {"data": {"id": ""}},         # empty id
            {"data": {"id": 123}},        # id is not a string
        ]
        for response in bad_responses:
            with self.subTest(response=response):
                with mock.patch.object(
                    sessions, "request", return_value=response
                ):
                    with self.assertRaises(RuntimeError):
                        sessions.create_session()

    def test_invalid_input_makes_no_request(self):
        with mock.patch.object(sessions, "request") as m:
            with self.assertRaises(ValueError):
                sessions.create_session(agent="")
        m.assert_not_called()


class TestSubmitPrompt(unittest.TestCase):

    @patch("scripts.sessions.request")
    def test_submit_prompt_uses_queue_by_default(self, mock_request):
        mock_request.return_value = {
            "data": {
                "id": "msg_test123",
                "sessionID": "ses_test123",
                "admittedSeq": 1,
            }
        }

        result = submit_prompt(
            "ses_test123",
            "Analyze this test question."
        )

        self.assertEqual(result["id"], "msg_test123")

        args = mock_request.call_args.kwargs

        self.assertEqual(args["method"], "POST")
        self.assertEqual(
            args["path"],
            "api/session/ses_test123/prompt"
        )
        self.assertEqual(
            args["body"],
            {
                "prompt": {
                    "text": "Analyze this test question."
                },
                "delivery": "queue",
                "resume": True,
            }
        )

    @patch("scripts.sessions.request")
    def test_submit_prompt_supports_steer(self, mock_request):
        mock_request.return_value = {
            "data": {
                "id": "msg_test456",
            }
        }

        submit_prompt(
            "ses_test123",
            "Change direction.",
            delivery="steer",
        )

        body = mock_request.call_args.kwargs["body"]
        self.assertEqual(body["delivery"], "steer")

    def test_submit_prompt_rejects_empty_session_id(self):
        with self.assertRaises(ValueError):
            submit_prompt("", "Test prompt")

    def test_submit_prompt_rejects_empty_text(self):
        with self.assertRaises(ValueError):
            submit_prompt("ses_test123", "   ")

    def test_submit_prompt_rejects_invalid_delivery(self):
        with self.assertRaises(ValueError):
            submit_prompt(
                "ses_test123",
                "Test prompt",
                delivery="invalid",
            )

    @patch("scripts.sessions.request")
    def test_submit_prompt_rejects_bad_response(self, mock_request):
        mock_request.return_value = {}

        with self.assertRaises(RuntimeError):
            submit_prompt("ses_test123", "Test prompt")


class TestGetPendingPermissions(unittest.TestCase):

    @patch("scripts.sessions.request")
    def test_returns_pending_permissions(self, mock_request):
        expected = [
            {
                "id": "per_test1",
                "action": "edit",
                "resources": ["shared/report.txt"],
            },
            {
                "id": "per_test2",
                "action": "bash",
                "resources": ["python script.py"],
            },
        ]

        mock_request.return_value = {"data": expected}

        result = get_pending_permissions("ses_test123")

        self.assertEqual(result, expected)

    @patch("scripts.sessions.request")
    def test_returns_empty_list(self, mock_request):
        mock_request.return_value = {"data": []}

        result = get_pending_permissions("ses_test123")

        self.assertEqual(result, [])

    @patch("scripts.sessions.request")
    def test_uses_correct_endpoint(self, mock_request):
        mock_request.return_value = {"data": []}

        get_pending_permissions("ses_test123")

        args = mock_request.call_args.kwargs

        self.assertEqual(args["method"], "GET")
        self.assertEqual(
            args["path"],
            "api/session/ses_test123/permission",
        )

    def test_rejects_empty_session_id(self):
        with self.assertRaises(ValueError):
            get_pending_permissions("")

    @patch("scripts.sessions.request")
    def test_rejects_missing_data(self, mock_request):
        mock_request.return_value = {}

        with self.assertRaises(RuntimeError):
            get_pending_permissions("ses_test123")

    @patch("scripts.sessions.request")
    def test_rejects_invalid_data_type(self, mock_request):
        mock_request.return_value = {"data": "not a list"}

        with self.assertRaises(RuntimeError):
            get_pending_permissions("ses_test123")


class TestReplyToPermission(unittest.TestCase):

    SESSION_ID = "ses_test123"
    REQUEST_ID = "per_test1"
    EXPECTED_PATH = "api/session/ses_test123/permission/per_test1/reply"

    # --- Successful replies ---

    @patch("scripts.sessions.request")
    def test_once_returns_none(self, mock_request):
        mock_request.return_value = None

        result = reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "once")

        self.assertIsNone(result)

    @patch("scripts.sessions.request")
    def test_reject_returns_none(self, mock_request):
        mock_request.return_value = None

        result = reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "reject")

        self.assertIsNone(result)

    @patch("scripts.sessions.request")
    def test_makes_exactly_one_request(self, mock_request):
        mock_request.return_value = None

        reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "once")

        mock_request.assert_called_once()

    @patch("scripts.sessions.request")
    def test_uses_post(self, mock_request):
        mock_request.return_value = None

        reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "once")

        self.assertEqual(mock_request.call_args.kwargs["method"], "POST")

    @patch("scripts.sessions.request")
    def test_uses_correct_endpoint(self, mock_request):
        mock_request.return_value = None

        reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "once")

        self.assertEqual(
            mock_request.call_args.kwargs["path"],
            self.EXPECTED_PATH,
        )

    @patch("scripts.sessions.request")
    def test_endpoint_uses_given_ids(self, mock_request):
        mock_request.return_value = None

        reply_to_permission("ses_other", "per_other", "reject")

        self.assertEqual(
            mock_request.call_args.kwargs["path"],
            "api/session/ses_other/permission/per_other/reply",
        )

    @patch("scripts.sessions.request")
    def test_uses_15_second_timeout(self, mock_request):
        mock_request.return_value = None

        reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "once")

        self.assertEqual(mock_request.call_args.kwargs["timeout"], 15)

    @patch("scripts.sessions.request")
    def test_once_body_without_message(self, mock_request):
        mock_request.return_value = None

        reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "once")

        self.assertEqual(
            mock_request.call_args.kwargs["body"],
            {"reply": "once"},
        )

    @patch("scripts.sessions.request")
    def test_reject_body_without_message(self, mock_request):
        mock_request.return_value = None

        reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "reject")

        self.assertEqual(
            mock_request.call_args.kwargs["body"],
            {"reply": "reject"},
        )

    # --- Optional message ---

    @patch("scripts.sessions.request")
    def test_reject_includes_message(self, mock_request):
        mock_request.return_value = None

        reply_to_permission(
            self.SESSION_ID,
            self.REQUEST_ID,
            "reject",
            message="Do not edit files outside shared/.",
        )

        self.assertEqual(
            mock_request.call_args.kwargs["body"],
            {
                "reply": "reject",
                "message": "Do not edit files outside shared/.",
            },
        )

    @patch("scripts.sessions.request")
    def test_once_includes_message(self, mock_request):
        mock_request.return_value = None

        reply_to_permission(
            self.SESSION_ID,
            self.REQUEST_ID,
            "once",
            message="Approved for this run only.",
        )

        self.assertEqual(
            mock_request.call_args.kwargs["body"],
            {
                "reply": "once",
                "message": "Approved for this run only.",
            },
        )

    @patch("scripts.sessions.request")
    def test_message_none_is_omitted(self, mock_request):
        mock_request.return_value = None

        reply_to_permission(
            self.SESSION_ID, self.REQUEST_ID, "reject", message=None
        )

        self.assertNotIn("message", mock_request.call_args.kwargs["body"])

    @patch("scripts.sessions.request")
    def test_empty_message_is_still_sent(self, mock_request):
        mock_request.return_value = None

        reply_to_permission(
            self.SESSION_ID, self.REQUEST_ID, "reject", message=""
        )

        self.assertEqual(mock_request.call_args.kwargs["body"]["message"], "")

    @patch("scripts.sessions.request")
    def test_body_has_only_expected_keys(self, mock_request):
        mock_request.return_value = None

        reply_to_permission(
            self.SESSION_ID, self.REQUEST_ID, "reject", message="No."
        )

        self.assertEqual(
            set(mock_request.call_args.kwargs["body"]),
            {"reply", "message"},
        )

    # --- Invalid input makes no request ---

    @patch("scripts.sessions.request")
    def test_rejects_empty_session_id(self, mock_request):
        with self.assertRaises(ValueError):
            reply_to_permission("", self.REQUEST_ID, "once")

        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_rejects_whitespace_session_id(self, mock_request):
        with self.assertRaises(ValueError):
            reply_to_permission("   ", self.REQUEST_ID, "once")

        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_rejects_empty_request_id(self, mock_request):
        with self.assertRaises(ValueError):
            reply_to_permission(self.SESSION_ID, "", "once")

        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_rejects_whitespace_request_id(self, mock_request):
        with self.assertRaises(ValueError):
            reply_to_permission(self.SESSION_ID, "  \t", "once")

        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_rejects_always(self, mock_request):
        with self.assertRaises(ValueError):
            reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "always")

        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_rejects_always_even_with_message(self, mock_request):
        with self.assertRaises(ValueError):
            reply_to_permission(
                self.SESSION_ID,
                self.REQUEST_ID,
                "always",
                message="Trust this forever.",
            )

        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_rejects_uppercase_reply(self, mock_request):
        with self.assertRaises(ValueError):
            reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "ONCE")

        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_rejects_reply_with_whitespace(self, mock_request):
        with self.assertRaises(ValueError):
            reply_to_permission(self.SESSION_ID, self.REQUEST_ID, " once ")

        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_rejects_empty_reply(self, mock_request):
        with self.assertRaises(ValueError):
            reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "")

        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_rejects_unknown_reply(self, mock_request):
        with self.assertRaises(ValueError):
            reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "allow")

        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_invalid_reply_error_names_allowed_values(self, mock_request):
        with self.assertRaises(ValueError) as ctx:
            reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "always")

        self.assertIn("'once' or 'reject'", str(ctx.exception))

    # --- Unexpected responses ---

    @patch("scripts.sessions.request")
    def test_rejects_true_response(self, mock_request):
        mock_request.return_value = True

        with self.assertRaises(RuntimeError):
            reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "once")

    @patch("scripts.sessions.request")
    def test_rejects_empty_dict_response(self, mock_request):
        mock_request.return_value = {}

        with self.assertRaises(RuntimeError):
            reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "once")

    @patch("scripts.sessions.request")
    def test_rejects_data_response(self, mock_request):
        mock_request.return_value = {"data": {"id": self.REQUEST_ID}}

        with self.assertRaises(RuntimeError):
            reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "reject")

    @patch("scripts.sessions.request")
    def test_rejects_string_response(self, mock_request):
        mock_request.return_value = "ok"

        with self.assertRaises(RuntimeError):
            reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "once")

    # --- Gateway errors ---

    @patch("scripts.sessions.request")
    def test_gateway_error_propagates(self, mock_request):
        mock_request.side_effect = GatewayError(
            "OpenWork returned HTTP 404 for POST ...",
            status_code=404,
        )

        with self.assertRaises(GatewayError) as ctx:
            reply_to_permission(self.SESSION_ID, self.REQUEST_ID, "once")

        self.assertEqual(ctx.exception.status_code, 404)


class TestGetOlderPendingPermissions(unittest.TestCase):
    SESSION = "ses_test123"

    @patch("scripts.sessions.request")
    def test_calls_older_list_endpoint(self, mock_request):
        mock_request.return_value = []
        get_older_pending_permissions(self.SESSION)
        mock_request.assert_called_once_with(
            method="GET", path="permission", timeout=15,
        )

    @patch("scripts.sessions.request")
    def test_filters_out_other_sessions(self, mock_request):
        mine = {"id": "per_1", "sessionID": self.SESSION, "permission": "read"}
        mock_request.return_value = [
            mine,
            {"id": "per_2", "sessionID": "ses_other", "permission": "bash"},
            {"id": "per_3", "permission": "edit"},
        ]
        self.assertEqual(
            get_older_pending_permissions(self.SESSION), [mine],
        )

    @patch("scripts.sessions.request")
    def test_returns_all_matching_requests(self, mock_request):
        a = {"id": "per_a", "sessionID": self.SESSION}
        b = {"id": "per_b", "sessionID": self.SESSION}
        mock_request.return_value = [a, b]
        self.assertEqual(get_older_pending_permissions(self.SESSION), [a, b])

    @patch("scripts.sessions.request")
    def test_empty_list_returns_empty(self, mock_request):
        mock_request.return_value = []
        self.assertEqual(get_older_pending_permissions(self.SESSION), [])

    @patch("scripts.sessions.request")
    def test_skips_non_dict_items(self, mock_request):
        mine = {"id": "per_1", "sessionID": self.SESSION}
        mock_request.return_value = ["junk", None, mine]
        self.assertEqual(get_older_pending_permissions(self.SESSION), [mine])

    @patch("scripts.sessions.request")
    def test_non_list_response_raises(self, mock_request):
        for bad in ({"data": []}, None, "x", True):
            mock_request.return_value = bad
            with self.assertRaises(RuntimeError):
                get_older_pending_permissions(self.SESSION)

    @patch("scripts.sessions.request")
    def test_empty_session_id_rejected_locally(self, mock_request):
        with self.assertRaises(ValueError):
            get_older_pending_permissions("  ")
        mock_request.assert_not_called()


class TestReplyToOlderPermission(unittest.TestCase):
    RID = "per_test123"

    @patch("scripts.sessions.request", return_value=True)
    def test_reply_once_accepted(self, mock_request):
        self.assertIsNone(reply_to_older_permission(self.RID, "once"))
        mock_request.assert_called_once_with(
            method="POST",
            path=f"permission/{self.RID}/reply",
            body={"reply": "once"},
            timeout=15,
        )

    @patch("scripts.sessions.request", return_value=True)
    def test_reject_accepted(self, mock_request):
        self.assertIsNone(reply_to_older_permission(self.RID, "reject"))
        self.assertEqual(
            mock_request.call_args.kwargs["body"], {"reply": "reject"},
        )

    @patch("scripts.sessions.request")
    def test_always_rejected_locally(self, mock_request):
        with self.assertRaises(ValueError):
            reply_to_older_permission(self.RID, "always")
        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_other_invalid_replies_rejected_locally(self, mock_request):
        for bad in ("ALWAYS", "Once", "allow", "approve", "", " once"):
            with self.assertRaises(ValueError):
                reply_to_older_permission(self.RID, bad)
        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_missing_request_id_rejected_locally(self, mock_request):
        for bad in ("", "   "):
            with self.assertRaises(ValueError):
                reply_to_older_permission(bad, "reject")
        with self.assertRaises(ValueError):
            reply_to_older_permission(None, "reject")
        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_invalid_request_id_rejected_locally(self, mock_request):
        for bad in ("ses_abc", "msg_abc", "abc", "PER_abc", " per_abc"):
            with self.assertRaises(ValueError):
                reply_to_older_permission(bad, "reject")
        mock_request.assert_not_called()

    @patch("scripts.sessions.request", return_value=True)
    def test_server_true_is_success(self, mock_request):
        self.assertIsNone(reply_to_older_permission(self.RID, "reject"))

    @patch("scripts.sessions.request")
    def test_server_false_raises(self, mock_request):
        mock_request.return_value = False
        with self.assertRaises(RuntimeError):
            reply_to_older_permission(self.RID, "reject")

    @patch("scripts.sessions.request")
    def test_non_true_responses_raise(self, mock_request):
        for bad in (None, 1, "true", {"data": True}, [True]):
            mock_request.return_value = bad
            with self.assertRaises(RuntimeError):
                reply_to_older_permission(self.RID, "reject")

    @patch("scripts.sessions.request")
    def test_server_404_propagates(self, mock_request):
        mock_request.side_effect = GatewayError(
            "OpenWork returned HTTP 404", status_code=404,
        )
        with self.assertRaises(GatewayError) as ctx:
            reply_to_older_permission(self.RID, "reject")
        self.assertEqual(ctx.exception.status_code, 404)

    @patch("scripts.sessions.request", return_value=True)
    def test_message_omitted_sends_only_reply(self, mock_request):
        reply_to_older_permission(self.RID, "reject")
        self.assertEqual(
            mock_request.call_args.kwargs["body"], {"reply": "reject"},
        )

    @patch("scripts.sessions.request", return_value=True)
    def test_message_supplied_sends_reply_and_message(self, mock_request):
        reply_to_older_permission(self.RID, "reject", message="Test only")
        self.assertEqual(
            mock_request.call_args.kwargs["body"],
            {"reply": "reject", "message": "Test only"},
        )

    @patch("scripts.sessions.request", return_value=True)
    def test_does_not_print(self, mock_request):
        with patch("builtins.print") as mock_print:
            reply_to_older_permission(self.RID, "once")
        mock_print.assert_not_called()


class TestSessionIdTypeValidation(unittest.TestCase):
    """Non-string session IDs raise ValueError before any request."""

    BAD_IDS = (None, 123, 1.5, ["ses_x"], {"id": "ses_x"}, b"ses_x")

    @patch("scripts.sessions.request")
    def test_submit_prompt_rejects_non_string(self, mock_request):
        for bad in self.BAD_IDS:
            with self.assertRaises(ValueError):
                submit_prompt(bad, "hello")
        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_get_pending_permissions_rejects_non_string(self, mock_request):
        for bad in self.BAD_IDS:
            with self.assertRaises(ValueError):
                get_pending_permissions(bad)
        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_reply_to_permission_rejects_non_string(self, mock_request):
        for bad in self.BAD_IDS:
            with self.assertRaises(ValueError):
                reply_to_permission(bad, "per_1", "reject")
        mock_request.assert_not_called()

    @patch("scripts.sessions.request")
    def test_get_older_pending_permissions_rejects_non_string(self, mock_request):
        for bad in self.BAD_IDS:
            with self.assertRaises(ValueError):
                get_older_pending_permissions(bad)
        mock_request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
