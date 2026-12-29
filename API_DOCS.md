# Personal Calendar Viewer API Documentation

REST API JSON untuk menampilkan kalender di aplikasi mobile (Flutter, React Native, Android/Kotlin, iOS/Swift).

## Quick Import

- **Postman / Insomnia / Bruno / Hoppscotch / Apidog:** Import [`postman_collection.json`](./postman_collection.json) or [`openapi.json`](./openapi.json).
- **Live Swagger UI (when server is running):** `http://127.0.0.1:8000/docs`
- **Live OpenAPI JSON (when server is running):** `http://127.0.0.1:8000/openapi.json`

## Base URLs

Start the API locally:

```bash
.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

| Client | Base URL |
| :--- | :--- |
| Local / iOS Simulator | `http://127.0.0.1:8000` |
| Android Emulator | `http://10.0.2.2:8000` |
| Physical Device (same Wi-Fi) | `http://<your-computer-lan-ip>:8000` |

---

## Endpoints

### 1. Health & API Info
`GET /`

Returns service status and available endpoint paths.

**Response `200 OK`:**
```json
{
  "name": "Personal Calendar Viewer API",
  "version": "1.0.0",
  "status": "ok",
  "endpoints": {
    "today": "/calendar/today",
    "month_json": "/calendar/{year}/{month}?first_weekday=0",
    "month_text": "/calendar/{year}/{month}/text?first_weekday=0",
    "year_json": "/calendar/{year}?include_days=false",
    "docs": "/docs"
  }
}
```

---

### 2. Today's Date Info
`GET /calendar/today`

Returns current date metadata (`weekday` uses `0 = Senin` through `6 = Minggu`).

**Response `200 OK`:**
```json
{
  "date": "2026-12-29",
  "year": 2026,
  "month": 12,
  "month_name": "Desember",
  "month_short": "Des",
  "day": 29,
  "weekday": 1,
  "day_name": "Selasa",
  "day_short": "Sel",
  "is_weekend": false,
  "week_number": 53,
  "day_of_year": 363
}
```

---

### 3. Monthly Calendar (JSON)
`GET /calendar/{year}/{month}`

Returns full month metadata, a flat list of days in the month (`days`), and a 7-column calendar grid (`weeks`) including leading/trailing padding days so mobile UIs can render a calendar grid directly.

**Path Parameters:**
| Parameter | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `year` | `integer` | `1970`–`2099` | Target year |
| `month` | `integer` | `1`–`12` | Target month |

**Query Parameters:**
| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `first_weekday` | `integer` | `0` | First day of week (`0`=Senin, `6`=Minggu) |

**Response `200 OK`:**
```json
{
  "year": 2026,
  "month": 12,
  "month_name": "Desember",
  "month_short": "Des",
  "is_leap_year": false,
  "total_days": 31,
  "first_weekday": 0,
  "weekday_headers": ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"],
  "weekday_short_headers": ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"],
  "prev_month": {
    "year": 2026,
    "month": 11,
    "month_name": "November"
  },
  "next_month": {
    "year": 2027,
    "month": 1,
    "month_name": "Januari"
  },
  "days": [
    {
      "date": "2026-12-01",
      "year": 2026,
      "month": 12,
      "day": 1,
      "weekday": 1,
      "day_name": "Selasa",
      "day_short": "Sel",
      "is_weekend": false,
      "is_today": false,
      "in_current_month": true
    }
  ],
  "weeks": [
    [
      {
        "date": "2026-11-30",
        "year": 2026,
        "month": 11,
        "day": 30,
        "weekday": 0,
        "day_name": "Senin",
        "day_short": "Sen",
        "is_weekend": false,
        "is_today": false,
        "in_current_month": false
      }
    ]
  ]
}
```

> Note: `prev_month` is `null` for `1970-01`, and `next_month` is `null` for `2099-12`.

---

### 4. Yearly Calendar (JSON)
`GET /calendar/{year}`

Returns a 12-month overview for the requested year.

**Path Parameters:**
| Parameter | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `year` | `integer` | `1970`–`2099` | Target year |

**Query Parameters:**
| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `include_days` | `boolean` | `false` | Include the full `days` array inside each month |
| `first_weekday` | `integer` | `0` | First day of week (`0`=Senin, `6`=Minggu) |

**Response `200 OK`:**
```json
{
  "year": 2026,
  "is_leap_year": false,
  "total_days": 365,
  "months": [
    {
      "month": 1,
      "month_name": "Januari",
      "month_short": "Jan",
      "total_days": 31,
      "first_day_weekday": 3,
      "first_day_name": "Kamis",
      "days": null
    }
  ]
}
```

---

### 5. Monthly Calendar (Plain Text)
`GET /calendar/{year}/{month}/text`

Returns a plain-text formatted calendar (`text/plain`). Supports `?first_weekday=0..6`.

---

## Error Responses

| Status | Cause | Example Body |
| :--- | :--- | :--- |
| `400 Bad Request` | `year` outside `1970`–`2099` or `month` outside `1`–`12` | `{"detail": "Bulan harus antara 1 sampai 12"}` |
| `422 Unprocessable Entity` | Non-integer path/query values or `first_weekday` outside `0`–`6` | FastAPI validation error object |

---

## Mobile Fetch Example (JavaScript / React Native)

```js
const response = await fetch("http://10.0.2.2:8000/calendar/2026/12?first_weekday=6");
if (!response.ok) {
  const err = await response.json();
  throw new Error(err.detail);
}
const calendar = await response.json();
console.log(calendar.month_name, calendar.weeks.length);
```
