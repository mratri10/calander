import asyncio
import csv
import io
import json
import os
import tempfile
import unittest

if "DATABASE_URL" not in os.environ:
    _tmp_db = tempfile.NamedTemporaryFile(prefix="special_days_test_", suffix=".db", delete=False)
    _tmp_db.close()
    os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"

from sqlalchemy import delete

import main
from main import SpecialDay, app, init_db


async def call_asgi(
    path: str,
    query: str = "",
    method: str = "GET",
    body: bytes = b"",
    headers: list | None = None,
):
    req_headers = [(b"origin", b"http://localhost:3000")]
    if headers:
        req_headers.extend(headers)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query.encode(),
        "headers": req_headers,
    }
    status_code = None
    resp_headers = {}
    resp_body = bytearray()
    sent = False
    done_event = asyncio.Event()

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await done_event.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = message["status"]
            resp_headers.update(
                {k.decode().lower(): v.decode() for k, v in message.get("headers", [])}
            )
        elif message["type"] == "http.response.body":
            resp_body.extend(message.get("body", b""))
            if not message.get("more_body", False):
                done_event.set()

    await app(scope, receive, send)
    return status_code, resp_headers, resp_body


def build_multipart_csv(filename: str, csv_bytes: bytes):
    boundary = "----TestBoundaryCalendarCSV12345"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: text/csv\r\n\r\n"
    ).encode("utf-8") + csv_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    headers = [
        (b"content-type", f"multipart/form-data; boundary={boundary}".encode("utf-8")),
        (b"content-length", str(len(body)).encode("utf-8")),
    ]
    return body, headers


class TestSpecialDaysAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        with main.SessionLocal() as db:
            db.execute(delete(SpecialDay))
            db.commit()

    def request(
        self,
        path: str,
        query: str = "",
        method: str = "GET",
        body: bytes = b"",
        headers: list | None = None,
    ):
        return asyncio.run(
            call_asgi(path, query=query, method=method, body=body, headers=headers)
        )

    def upload_csv(self, csv_text: str, query: str = "", filename: str = "holidays.csv", bom: bool = False):
        raw = csv_text.encode("utf-8-sig" if bom else "utf-8")
        body, headers = build_multipart_csv(filename, raw)
        return self.request(
            "/special-days/upload-csv",
            query=query,
            method="POST",
            body=body,
            headers=headers,
        )

    def test_root_and_old_calendar_routes_removed(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("access-control-allow-origin"), "*")
        data = json.loads(body)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["database"], "connected")

        # Old date display routes must no longer exist
        self.assertEqual(self.request("/calendar/today")[0], 404)
        self.assertEqual(self.request("/calendar/2026/12")[0], 404)
        self.assertEqual(self.request("/calendar/2026")[0], 404)

    def test_download_template_csv(self):
        status, headers, body = self.request("/special-days/template-csv")
        self.assertEqual(status, 200)
        self.assertIn("text/csv", headers["content-type"])
        self.assertIn("special_days_template.csv", headers["content-disposition"])

        rows = list(csv.DictReader(io.StringIO(body.decode("utf-8"))))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["category"], "holiday")
        self.assertEqual(rows[1]["category"], "cuti_bersama")

    def test_upload_download_edit_reupload_roundtrip(self):
        initial_csv = (
            "id,date,name,category,description,is_national\n"
            ",2026-01-01,Tahun Baru 2026 Masehi,holiday,Libur Nasional,true\n"
            ",2026-03-20,Cuti Bersama Idul Fitri,cuti_bersama,SKB 3 Menteri,true\n"
            ",2026-08-18,Ulang Tahun Kantor,company,Acara internal,false\n"
        )
        status, _, body = self.upload_csv(initial_csv)
        self.assertEqual(status, 200, body.decode())
        res = json.loads(body)
        self.assertEqual(res["inserted"], 3)
        self.assertEqual(res["updated"], 0)

        # Download existing CSV from database
        status, headers, csv_body = self.request("/special-days/download-csv", query="year=2026")
        self.assertEqual(status, 200)
        self.assertIn("special_days_2026.csv", headers["content-disposition"])

        downloaded_rows = list(csv.DictReader(io.StringIO(csv_body.decode("utf-8"))))
        self.assertEqual(len(downloaded_rows), 3)

        # Edit row 1 (keep its id, change name & description) and add a new row
        downloaded_rows[0]["name"] = "Tahun Baru 2026 (Updated)"
        downloaded_rows[0]["description"] = "Libur Nasional Resmi"
        downloaded_rows.append(
            {
                "id": "",
                "date": "2026-12-25",
                "name": "Hari Raya Natal",
                "category": "holiday",
                "description": "Libur Nasional",
                "is_national": "true",
            }
        )

        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=main.CSV_HEADERS)
        writer.writeheader()
        writer.writerows(downloaded_rows)

        status, _, body = self.upload_csv(buf.getvalue(), query="mode=upsert")
        self.assertEqual(status, 200, body.decode())
        res2 = json.loads(body)
        self.assertEqual(res2["inserted"], 1)
        self.assertEqual(res2["updated"], 3)

        # Verify via JSON API
        status, _, list_body = self.request("/special-days", query="year=2026")
        self.assertEqual(status, 200)
        items = json.loads(list_body)["items"]
        self.assertEqual(len(items), 4)
        self.assertEqual(items[0]["name"], "Tahun Baru 2026 (Updated)")

    def test_replace_mode_scoped_by_year(self):
        seed_csv = (
            "date,name,category,description,is_national\n"
            "2026-01-01,Tahun Baru 2026,holiday,,true\n"
            "2026-03-20,Cuti Bersama 2026,cuti_bersama,,true\n"
            "2027-01-01,Tahun Baru 2027,holiday,,true\n"
        )
        self.assertEqual(self.upload_csv(seed_csv)[0], 200)

        # Replace only 2026 with 1 row; 2027 must remain untouched
        replace_2026 = (
            "date,name,category,description,is_national\n"
            "2026-08-17,Hari Kemerdekaan RI,holiday,HUT RI,true\n"
        )
        status, _, body = self.upload_csv(replace_2026, query="mode=replace&year=2026")
        self.assertEqual(status, 200, body.decode())
        res = json.loads(body)
        self.assertEqual(res["deleted"], 2)
        self.assertEqual(res["inserted"], 1)
        self.assertEqual(res["year_scope"], 2026)

        all_items = json.loads(self.request("/special-days")[2])["items"]
        self.assertEqual(len(all_items), 2)
        self.assertEqual([i["date"] for i in all_items], ["2026-08-17", "2027-01-01"])

    def test_semicolon_bom_excel_csv_and_validation_rollback(self):
        excel_csv = (
            "date;name;category;description;is_national\n"
            "2026-05-01;Hari Buruh Internasional;holiday;May Day;ya\n"
        )
        status, _, body = self.upload_csv(excel_csv, bom=True)
        self.assertEqual(status, 200, body.decode())
        self.assertEqual(json.loads(body)["items"][0]["is_national"], True)

        # Invalid CSV must fail with 400 and leave existing data untouched
        bad_csv = (
            "date,name,category,description,is_national\n"
            "2026-99-99,Tanggal Salah,holiday,,true\n"
        )
        status, _, body = self.upload_csv(bad_csv, query="mode=replace")
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(self.request("/special-days")[2])["total"], 1)

    def test_json_filters_categories_and_crud(self):
        payload = json.dumps(
            {
                "date": "2026-03-21",
                "name": "Cuti Bersama Lebaran",
                "category": "Cuti Bersama",
                "description": "Hari kedua",
                "is_national": True,
            }
        ).encode("utf-8")
        status, _, body = self.request(
            "/special-days",
            method="POST",
            body=payload,
            headers=[(b"content-type", b"application/json")],
        )
        self.assertEqual(status, 201, body.decode())
        created = json.loads(body)
        self.assertEqual(created["category"], "cuti_bersama")
        item_id = created["id"]

        # Filter by category & search
        status, _, body = self.request(
            "/special-days", query="category=cuti_bersama&search=lebaran&month=3"
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["total"], 1)

        # Categories endpoint
        cats = json.loads(self.request("/special-days/categories")[2])["categories"]
        self.assertEqual(cats, [{"category": "cuti_bersama", "count": 1}])

        # Update via PUT
        upd = json.dumps({"description": "Diupdate via JSON"}).encode("utf-8")
        status, _, body = self.request(
            f"/special-days/{item_id}",
            method="PUT",
            body=upd,
            headers=[(b"content-type", b"application/json")],
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["description"], "Diupdate via JSON")

        # Delete via DELETE
        status, _, _ = self.request(f"/special-days/{item_id}", method="DELETE")
        self.assertEqual(status, 200)
        self.assertEqual(self.request(f"/special-days/{item_id}")[0], 404)


if __name__ == "__main__":
    unittest.main()
