import calendar
from datetime import date
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
import uvicorn

app = FastAPI(
    title="Personal Calendar Viewer API",
    description="REST API JSON untuk menampilkan kalender di aplikasi mobile.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

MIN_YEAR = 1970
MAX_YEAR = 2099

NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
NAMA_HARI_SINGKAT = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
NAMA_BULAN = [
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
]
NAMA_BULAN_SINGKAT = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "Mei",
    "Jun",
    "Jul",
    "Agu",
    "Sep",
    "Okt",
    "Nov",
    "Des",
]


class DayInfo(BaseModel):
    date: str
    year: int
    month: int
    day: int
    weekday: int
    day_name: str
    day_short: str
    is_weekend: bool
    is_today: bool
    in_current_month: bool


class MonthRef(BaseModel):
    year: int
    month: int
    month_name: str


class MonthCalendarResponse(BaseModel):
    year: int
    month: int
    month_name: str
    month_short: str
    is_leap_year: bool
    total_days: int
    first_weekday: int
    weekday_headers: List[str]
    weekday_short_headers: List[str]
    prev_month: Optional[MonthRef]
    next_month: Optional[MonthRef]
    days: List[DayInfo]
    weeks: List[List[DayInfo]]


class MonthSummary(BaseModel):
    month: int
    month_name: str
    month_short: str
    total_days: int
    first_day_weekday: int
    first_day_name: str
    days: Optional[List[DayInfo]] = None


class YearCalendarResponse(BaseModel):
    year: int
    is_leap_year: bool
    total_days: int
    months: List[MonthSummary]


class TodayResponse(BaseModel):
    date: str
    year: int
    month: int
    month_name: str
    month_short: str
    day: int
    weekday: int
    day_name: str
    day_short: str
    is_weekend: bool
    week_number: int
    day_of_year: int


def validate_year(year: int) -> None:
    if not (MIN_YEAR <= year <= MAX_YEAR):
        raise HTTPException(
            status_code=400,
            detail=f"Tahun harus antara {MIN_YEAR} sampai {MAX_YEAR}",
        )


def validate_month(month: int) -> None:
    if not (1 <= month <= 12):
        raise HTTPException(
            status_code=400,
            detail="Bulan harus antara 1 sampai 12",
        )


def build_month_calendar(
    year: int, month: int, first_weekday: int = 0
) -> MonthCalendarResponse:
    validate_year(year)
    validate_month(month)

    today = date.today()
    cal = calendar.Calendar(firstweekday=first_weekday)
    _, total_days = calendar.monthrange(year, month)

    days: List[DayInfo] = []
    weeks: List[List[DayInfo]] = []
    current_week: List[DayInfo] = []

    for y, m, d, weekday in cal.itermonthdays4(year, month):
        in_current_month = m == month
        day_info = DayInfo(
            date=f"{y:04d}-{m:02d}-{d:02d}",
            year=y,
            month=m,
            day=d,
            weekday=weekday,
            day_name=NAMA_HARI[weekday],
            day_short=NAMA_HARI_SINGKAT[weekday],
            is_weekend=weekday >= 5,
            is_today=(y, m, d) == (today.year, today.month, today.day),
            in_current_month=in_current_month,
        )
        if in_current_month:
            days.append(day_info)

        current_week.append(day_info)
        if len(current_week) == 7:
            weeks.append(current_week)
            current_week = []

    if month == 1:
        prev_year, prev_m = year - 1, 12
    else:
        prev_year, prev_m = year, month - 1

    if month == 12:
        next_year, next_m = year + 1, 1
    else:
        next_year, next_m = year, month + 1

    prev_month = (
        MonthRef(year=prev_year, month=prev_m, month_name=NAMA_BULAN[prev_m - 1])
        if prev_year >= MIN_YEAR
        else None
    )
    next_month = (
        MonthRef(year=next_year, month=next_m, month_name=NAMA_BULAN[next_m - 1])
        if next_year <= MAX_YEAR
        else None
    )

    weekday_headers = NAMA_HARI[first_weekday:] + NAMA_HARI[:first_weekday]
    weekday_short_headers = (
        NAMA_HARI_SINGKAT[first_weekday:] + NAMA_HARI_SINGKAT[:first_weekday]
    )

    return MonthCalendarResponse(
        year=year,
        month=month,
        month_name=NAMA_BULAN[month - 1],
        month_short=NAMA_BULAN_SINGKAT[month - 1],
        is_leap_year=calendar.isleap(year),
        total_days=total_days,
        first_weekday=first_weekday,
        weekday_headers=weekday_headers,
        weekday_short_headers=weekday_short_headers,
        prev_month=prev_month,
        next_month=next_month,
        days=days,
        weeks=weeks,
    )


@app.get("/")
def root():
    return {
        "name": "Personal Calendar Viewer API",
        "version": "1.0.0",
        "status": "ok",
        "endpoints": {
            "today": "/calendar/today",
            "month_json": "/calendar/{year}/{month}?first_weekday=0",
            "month_text": "/calendar/{year}/{month}/text?first_weekday=0",
            "year_json": "/calendar/{year}?include_days=false",
            "docs": "/docs",
        },
    }


@app.get("/calendar/today", response_model=TodayResponse)
def get_today_json():
    today = date.today()
    weekday = today.weekday()
    return TodayResponse(
        date=today.isoformat(),
        year=today.year,
        month=today.month,
        month_name=NAMA_BULAN[today.month - 1],
        month_short=NAMA_BULAN_SINGKAT[today.month - 1],
        day=today.day,
        weekday=weekday,
        day_name=NAMA_HARI[weekday],
        day_short=NAMA_HARI_SINGKAT[weekday],
        is_weekend=weekday >= 5,
        week_number=today.isocalendar().week,
        day_of_year=today.timetuple().tm_yday,
    )


@app.get("/calendar/{year}", response_model=YearCalendarResponse)
def get_year_calendar_json(
    year: int,
    include_days: bool = Query(
        False, description="Sertakan daftar lengkap hari untuk setiap bulan"
    ),
    first_weekday: int = Query(
        0,
        ge=0,
        le=6,
        description="Hari pertama dalam seminggu (0=Senin, 6=Minggu)",
    ),
):
    validate_year(year)
    is_leap = calendar.isleap(year)
    months: List[MonthSummary] = []

    for m in range(1, 13):
        first_day_wd, total_days = calendar.monthrange(year, m)
        month_days = (
            build_month_calendar(year, m, first_weekday=first_weekday).days
            if include_days
            else None
        )
        months.append(
            MonthSummary(
                month=m,
                month_name=NAMA_BULAN[m - 1],
                month_short=NAMA_BULAN_SINGKAT[m - 1],
                total_days=total_days,
                first_day_weekday=first_day_wd,
                first_day_name=NAMA_HARI[first_day_wd],
                days=month_days,
            )
        )

    return YearCalendarResponse(
        year=year,
        is_leap_year=is_leap,
        total_days=366 if is_leap else 365,
        months=months,
    )


@app.get("/calendar/{year}/{month}", response_model=MonthCalendarResponse)
def get_calendar_json(
    year: int,
    month: int,
    first_weekday: int = Query(
        0,
        ge=0,
        le=6,
        description="Hari pertama dalam seminggu (0=Senin, 6=Minggu)",
    ),
):
    return build_month_calendar(year, month, first_weekday=first_weekday)


@app.get("/calendar/{year}/{month}/text", response_class=PlainTextResponse)
def get_calendar_text(
    year: int,
    month: int,
    first_weekday: int = Query(
        0,
        ge=0,
        le=6,
        description="Hari pertama dalam seminggu (0=Senin, 6=Minggu)",
    ),
):
    validate_year(year)
    validate_month(month)
    text_cal = calendar.TextCalendar(firstweekday=first_weekday)
    return text_cal.formatmonth(year, month)


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
