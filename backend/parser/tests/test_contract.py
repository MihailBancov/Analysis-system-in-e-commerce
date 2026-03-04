import unittest

from app.api_contract import problem_details, success_response


class ApiContractTests(unittest.TestCase):
    def test_success_envelope_shape(self) -> None:
        response = success_response({"ok": True})

        self.assertEqual(response, {"data": {"ok": True}, "error": None})

    def test_problem_details_shape(self) -> None:
        error = problem_details(
            title="Not Found",
            status=404,
            detail="listing not found",
            instance="/api/v1/products/123",
        )

        self.assertEqual(error["title"], "Not Found")
        self.assertEqual(error["status"], 404)
        self.assertEqual(error["detail"], "listing not found")
        self.assertEqual(error["instance"], "/api/v1/products/123")
        self.assertEqual(error["type"], "about:blank")


if __name__ == "__main__":
    unittest.main()
