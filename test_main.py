import asyncio
import json
import unittest

from main import app


async def call_asgi(path: str, query: str = "", method: str = "GET"):
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query.encode(),
        "headers": [(b"origin", b"http://localhost:3000")],
    }
    status = None
    headers = {}
    body = bytearray()

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
            headers.update(
                {k.decode().lower(): v.decode() for k, v in message.get("headers", [])}
            )
        elif message["type"] == "http.response.body":
            body.extend(message.get("body", b""))

    await app(scope, receive, send)
    return status, headers, body.decode()


class TestCalendarAPI(unittest.TestCase):
    def request(self, path: str, query: str = "", method: str = "GET"):
        return asyncio.run(call_asgi(path, query=query, method=method))

    def test_root_and_cors(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("access-control-allow-origin"), "*")
        data = json.loads(body)
        self.assertEqual(data["status"], "ok")
        self.assertIn("endpoints", data)

    def test_today_endpoint(self):
        status, _, body = self.request("/calendar/today")
        self.assertEqual(status, 200)
        data = json.loads(body)
        for key in ("date", "year", "month", "day", "day_name", "month_name", "week_number"):
            self.assertIn(key, data)

    def test_month_calendar_default(self):
        status, _, body = self.request("/calendar/2026/12")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["month_name"], "Desember")
        self.assertEqual(data["total_days"], 31)
        self.assertEqual(len(data["days"]), 31)
        self.assertTrue(all(len(week) == 7 for week in data["weeks"]))
        self.assertEqual(data["weekday_headers"][0], "Senin")
        self.assertEqual(
            data["prev_month"], {"year": 2026, "month": 11, "month_name": "November"}
        )
        self.assertEqual(
            data["next_month"], {"year": 2027, "month": 1, "month_name": "Januari"}
        )

    def test_month_calendar_sunday_first(self):
        status, _, body = self.request("/calendar/2026/12", query="first_weekday=6")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["weekday_headers"][0], "Minggu")
        self.assertEqual(data["weeks"][0][0]["day_name"], "Minggu")

    def test_year_boundaries(self):
        status, _, body = self.request("/calendar/1970/1")
        self.assertEqual(status, 200)
        self.assertIsNone(json.loads(body)["prev_month"])

        status, _, body = self.request("/calendar/2099/12")
        self.assertEqual(status, 200)
        self.assertIsNone(json.loads(body)["next_month"])

    def test_leap_year(self):
        status, _, body = self.request("/calendar/2024")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["is_leap_year"])
        self.assertEqual(data["total_days"], 366)
        self.assertEqual(data["months"][1]["total_days"], 29)
        self.assertIsNone(data["months"][0]["days"])

        status, _, body = self.request("/calendar/2024", query="include_days=true")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)["months"][1]["days"]), 29)

    def test_plain_text_endpoint(self):
        status, headers, body = self.request("/calendar/2026/12/text")
        self.assertEqual(status, 200)
        self.assertIn("text/plain", headers.get("content-type", ""))
        self.assertIn("December 2026", body)

    def test_validation_errors(self):
        self.assertEqual(self.request("/calendar/2026/13")[0], 400)
        self.assertEqual(self.request("/calendar/1969/1")[0], 400)
        self.assertEqual(self.request("/calendar/2100/1")[0], 400)
        self.assertEqual(
            self.request("/calendar/2026/12", query="first_weekday=7")[0], 422
        )


if __name__ == "__main__":
    unittest.main()
