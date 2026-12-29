import csv
import io
import os
from contextlib import asynccontextmanager
from datetime import date as DateType, datetime as DateTimeType
from typing import Dict, Generator, List, Literal, Optional, Tuple

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Integer,
    String,
    Text,
    UniqueConstraint,
    and_,
    create_engine,
    extract,
    func,
    or_,
    select,
    text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
import uvicorn

CSV_HEADERS = ["id", "date", "name", "category", "description", "is_national"]
DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://postgres:postgres@localhost:5432/calendar_db"
)


def normalize_database_url(raw_url: str) -> str:
    if raw_url.startswith("postgres://"):
        return raw_url.replace("postgres://", "postgresql+psycopg://", 1)
    if raw_url.startswith("postgresql://") and "+psycopg" not in raw_url:
        return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw_url


DATABASE_URL = normalize_database_url(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))

engine_kwargs = {"pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    engine_kwargs = {"connect_args": {"check_same_thread": False}}

engine = create_engine(DATABASE_URL, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class SpecialDay(Base):
    __tablename__ = "special_days"
    __table_args__ = (
        UniqueConstraint("date", "name", name="uq_special_days_date_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[DateType] = mapped_column(Date, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(
        String(50), nullable=False, default="other", index=True
    )
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_national: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[DateTimeType] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[DateTimeType] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Special Days Calendar API",
    description=(
        "REST API berbasis PostgreSQL untuk mengelola hari libur, cuti bersama, "
        "dan hari spesial lainnya melalui JSON maupun upload/download CSV."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def normalize_category(value: Optional[str]) -> str:
    cleaned = (value or "").strip().lower().replace(" ", "_")
    return cleaned or "other"


def parse_bool(value: Optional[str], category: str) -> bool:
    if value is None or str(value).strip() == "":
        return category in {"holiday", "cuti_bersama"}
    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "y", "ya"}:
        return True
    if normalized in {"false", "0", "no", "n", "tidak"}:
        return False
    raise ValueError(
        f"Nilai is_national '{value}' tidak valid (gunakan true/false atau 1/0)"
    )


class SpecialDayCreate(BaseModel):
    date: DateType = Field(..., examples=["2026-01-01"])
    name: str = Field(..., min_length=1, max_length=200, examples=["Tahun Baru 2026 Masehi"])
    category: str = Field(
        default="holiday",
        max_length=50,
        description="Contoh: holiday, cuti_bersama, religious, company, other",
    )
    description: Optional[str] = Field(default=None, examples=["Hari Libur Nasional"])
    is_national: bool = Field(default=True)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Nama hari spesial tidak boleh kosong")
        return cleaned

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        return normalize_category(v)

    @field_validator("description")
    @classmethod
    def validate_description(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class SpecialDayUpdate(BaseModel):
    date: Optional[DateType] = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    category: Optional[str] = Field(default=None, max_length=50)
    description: Optional[str] = None
    is_national: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Nama hari spesial tidak boleh kosong")
        return cleaned

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return normalize_category(v)


class SpecialDayResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    date: DateType
    name: str
    category: str
    description: Optional[str]
    is_national: bool
    created_at: DateTimeType
    updated_at: DateTimeType


class SpecialDayListResponse(BaseModel):
    total: int
    items: List[SpecialDayResponse]


class CategoryCount(BaseModel):
    category: str
    count: int


class CategoryListResponse(BaseModel):
    categories: List[CategoryCount]


class CsvUploadResponse(BaseModel):
    mode: Literal["upsert", "replace"]
    year_scope: Optional[int]
    total_rows: int
    inserted: int
    updated: int
    deleted: int
    items: List[SpecialDayResponse]


def build_filtered_query(
    year: Optional[int] = None,
    month: Optional[int] = None,
    category: Optional[str] = None,
    is_national: Optional[bool] = None,
    start_date: Optional[DateType] = None,
    end_date: Optional[DateType] = None,
    search: Optional[str] = None,
):
    conditions = []
    if year is not None:
        conditions.append(extract("year", SpecialDay.date) == year)
    if month is not None:
        conditions.append(extract("month", SpecialDay.date) == month)
    if category:
        conditions.append(SpecialDay.category == normalize_category(category))
    if is_national is not None:
        conditions.append(SpecialDay.is_national == is_national)
    if start_date is not None:
        conditions.append(SpecialDay.date >= start_date)
    if end_date is not None:
        conditions.append(SpecialDay.date <= end_date)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                SpecialDay.name.ilike(pattern),
                SpecialDay.description.ilike(pattern),
            )
        )

    stmt = select(SpecialDay)
    if conditions:
        stmt = stmt.where(and_(*conditions))
    return stmt.order_by(SpecialDay.date.asc(), SpecialDay.id.asc())


def parse_csv_rows(raw_bytes: bytes, year_scope: Optional[int] = None) -> List[Dict]:
    try:
        decoded = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=400,
            detail="File CSV harus menggunakan encoding UTF-8",
        ) from exc

    if not decoded.strip():
        raise HTTPException(status_code=400, detail="File CSV kosong")

    first_line = decoded.splitlines()[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","

    reader = csv.DictReader(io.StringIO(decoded), delimiter=delimiter)
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="Header CSV tidak ditemukan")

    normalized_headers = [h.strip().lower() for h in reader.fieldnames if h]
    missing_required = {"date", "name"} - set(normalized_headers)
    if missing_required:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Kolom wajib tidak ditemukan di CSV: {', '.join(sorted(missing_required))}. "
                f"Header yang didukung: {', '.join(CSV_HEADERS)}"
            ),
        )

    parsed_rows: List[Dict] = []
    seen_pairs: Dict[Tuple[DateType, str], int] = {}
    seen_ids: Dict[int, int] = {}
    errors: List[str] = []

    for row_idx, raw_row in enumerate(reader, start=2):
        row = {
            (k.strip().lower() if k else ""): (v.strip() if isinstance(v, str) else "")
            for k, v in raw_row.items()
        }

        if not any(row.values()):
            continue

        row_id: Optional[int] = None
        raw_id = row.get("id", "")
        if raw_id:
            try:
                row_id = int(raw_id)
                if row_id <= 0:
                    raise ValueError
            except ValueError:
                errors.append(f"Baris {row_idx}: id '{raw_id}' harus berupa angka bulat positif")
                continue
            if row_id in seen_ids:
                errors.append(
                    f"Baris {row_idx}: id {row_id} duplikat dengan baris {seen_ids[row_id]}"
                )
                continue
            seen_ids[row_id] = row_idx

        raw_date = row.get("date", "")
        try:
            parsed_date = DateType.fromisoformat(raw_date)
        except ValueError:
            errors.append(
                f"Baris {row_idx}: format date '{raw_date}' tidak valid (gunakan YYYY-MM-DD)"
            )
            continue

        if year_scope is not None and parsed_date.year != year_scope:
            errors.append(
                f"Baris {row_idx}: tanggal {parsed_date.isoformat()} tidak sesuai dengan year={year_scope}"
            )
            continue

        name = row.get("name", "")
        if not name:
            errors.append(f"Baris {row_idx}: kolom name wajib diisi")
            continue
        if len(name) > 200:
            errors.append(f"Baris {row_idx}: panjang name maksimal 200 karakter")
            continue

        pair_key = (parsed_date, name.lower())
        if pair_key in seen_pairs:
            errors.append(
                f"Baris {row_idx}: duplikat (date='{parsed_date.isoformat()}', name='{name}') dengan baris {seen_pairs[pair_key]}"
            )
            continue
        seen_pairs[pair_key] = row_idx

        category = normalize_category(row.get("category"))
        if len(category) > 50:
            errors.append(f"Baris {row_idx}: panjang category maksimal 50 karakter")
            continue

        description = row.get("description") or None

        try:
            is_national = parse_bool(row.get("is_national"), category=category)
        except ValueError as exc:
            errors.append(f"Baris {row_idx}: {exc}")
            continue

        parsed_rows.append(
            {
                "id": row_id,
                "date": parsed_date,
                "name": name,
                "category": category,
                "description": description,
                "is_national": is_national,
            }
        )

    if errors:
        raise HTTPException(
            status_code=400,
            detail={"message": "Validasi CSV gagal", "errors": errors},
        )

    if not parsed_rows:
        raise HTTPException(status_code=400, detail="Tidak ada baris data pada file CSV")

    return parsed_rows


@app.get("/")
def root(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {
        "name": "Special Days Calendar API",
        "version": "2.0.0",
        "status": "ok",
        "database": "connected",
        "endpoints": {
            "list_json": "/special-days",
            "categories": "/special-days/categories",
            "upload_csv": "/special-days/upload-csv?mode=upsert",
            "download_csv": "/special-days/download-csv",
            "template_csv": "/special-days/template-csv",
            "docs": "/docs",
        },
    }


@app.get("/special-days", response_model=SpecialDayListResponse)
def list_special_days(
    year: Optional[int] = Query(default=None, ge=1970, le=2099),
    month: Optional[int] = Query(default=None, ge=1, le=12),
    category: Optional[str] = Query(
        default=None,
        description="Filter kategori, mis: holiday, cuti_bersama, religious, company, other",
    ),
    is_national: Optional[bool] = Query(default=None),
    start_date: Optional[DateType] = Query(default=None),
    end_date: Optional[DateType] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = build_filtered_query(
        year=year,
        month=month,
        category=category,
        is_national=is_national,
        start_date=start_date,
        end_date=end_date,
        search=search,
    )
    items = list(db.scalars(stmt).all())
    return SpecialDayListResponse(total=len(items), items=items)


@app.get("/special-days/categories", response_model=CategoryListResponse)
def list_categories(db: Session = Depends(get_db)):
    rows = db.execute(
        select(SpecialDay.category, func.count(SpecialDay.id))
        .group_by(SpecialDay.category)
        .order_by(SpecialDay.category.asc())
    ).all()
    return CategoryListResponse(
        categories=[CategoryCount(category=cat, count=cnt) for cat, cnt in rows]
    )


@app.get("/special-days/template-csv")
def download_template_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(CSV_HEADERS)
    writer.writerow(
        ["", "2026-01-01", "Tahun Baru 2026 Masehi", "holiday", "Hari Libur Nasional", "true"]
    )
    writer.writerow(
        ["", "2026-03-20", "Cuti Bersama Idul Fitri", "cuti_bersama", "Cuti Bersama SKB 3 Menteri", "true"]
    )
    writer.writerow(
        ["", "2026-08-18", "Ulang Tahun Perusahaan", "company", "Acara internal kantor", "false"]
    )

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="special_days_template.csv"'
        },
    )


@app.get("/special-days/download-csv")
def download_special_days_csv(
    year: Optional[int] = Query(default=None, ge=1970, le=2099),
    month: Optional[int] = Query(default=None, ge=1, le=12),
    category: Optional[str] = Query(default=None),
    is_national: Optional[bool] = Query(default=None),
    db: Session = Depends(get_db),
):
    stmt = build_filtered_query(
        year=year,
        month=month,
        category=category,
        is_national=is_national,
    )
    items = list(db.scalars(stmt).all())

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(CSV_HEADERS)
    for item in items:
        writer.writerow(
            [
                item.id,
                item.date.isoformat(),
                item.name,
                item.category,
                item.description or "",
                "true" if item.is_national else "false",
            ]
        )

    suffix_parts = []
    if year is not None:
        suffix_parts.append(str(year))
    if month is not None:
        suffix_parts.append(f"{month:02d}")
    if category:
        suffix_parts.append(normalize_category(category))
    filename = (
        f"special_days_{'_'.join(suffix_parts)}.csv"
        if suffix_parts
        else "special_days.csv"
    )

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/special-days/upload-csv", response_model=CsvUploadResponse)
async def upload_special_days_csv(
    file: UploadFile = File(..., description="File CSV berisi daftar hari spesial"),
    mode: Literal["upsert", "replace"] = Query(
        default="upsert",
        description=(
            "upsert: update berdasarkan id atau (date, name), lalu insert data baru. "
            "replace: hapus data existing (semua atau sesuai filter year) lalu isi ulang dari CSV."
        ),
    ),
    year: Optional[int] = Query(
        default=None,
        ge=1970,
        le=2099,
        description="Opsional untuk mode=replace agar hanya mengganti data di tahun tertentu.",
    ),
    db: Session = Depends(get_db),
):
    if file.filename and not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400, detail="File harus berformat .csv"
        )

    raw_bytes = await file.read()
    parsed_rows = parse_csv_rows(raw_bytes, year_scope=year if mode == "replace" else None)

    inserted = 0
    updated = 0
    deleted = 0

    try:
        if mode == "replace":
            existing_stmt = select(SpecialDay)
            if year is not None:
                existing_stmt = existing_stmt.where(
                    extract("year", SpecialDay.date) == year
                )
            existing_items = list(db.scalars(existing_stmt).all())
            deleted = len(existing_items)
            for existing in existing_items:
                db.delete(existing)
            db.flush()

            new_items: List[SpecialDay] = []
            for row in parsed_rows:
                item = SpecialDay(
                    date=row["date"],
                    name=row["name"],
                    category=row["category"],
                    description=row["description"],
                    is_national=row["is_national"],
                )
                db.add(item)
                new_items.append(item)
                inserted += 1

            db.commit()
            for item in new_items:
                db.refresh(item)
            result_items = sorted(new_items, key=lambda x: (x.date, x.id))
        else:
            touched_items: List[SpecialDay] = []
            for row in parsed_rows:
                existing: Optional[SpecialDay] = None
                if row["id"] is not None:
                    existing = db.get(SpecialDay, row["id"])
                if existing is None:
                    existing = db.scalar(
                        select(SpecialDay).where(
                            SpecialDay.date == row["date"],
                            SpecialDay.name == row["name"],
                        )
                    )

                if existing is not None:
                    existing.date = row["date"]
                    existing.name = row["name"]
                    existing.category = row["category"]
                    existing.description = row["description"]
                    existing.is_national = row["is_national"]
                    updated += 1
                    touched_items.append(existing)
                else:
                    item = SpecialDay(
                        date=row["date"],
                        name=row["name"],
                        category=row["category"],
                        description=row["description"],
                        is_national=row["is_national"],
                    )
                    db.add(item)
                    inserted += 1
                    touched_items.append(item)

            db.commit()
            for item in touched_items:
                db.refresh(item)
            result_items = sorted(touched_items, key=lambda x: (x.date, x.id))
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Konflik data duplikat (date, name) saat menyimpan CSV ke database",
        ) from exc

    return CsvUploadResponse(
        mode=mode,
        year_scope=year if mode == "replace" else None,
        total_rows=len(parsed_rows),
        inserted=inserted,
        updated=updated,
        deleted=deleted,
        items=result_items,
    )


@app.get("/special-days/{special_day_id}", response_model=SpecialDayResponse)
def get_special_day(special_day_id: int, db: Session = Depends(get_db)):
    item = db.get(SpecialDay, special_day_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Data hari spesial tidak ditemukan")
    return item


@app.post(
    "/special-days",
    response_model=SpecialDayResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_special_day(payload: SpecialDayCreate, db: Session = Depends(get_db)):
    item = SpecialDay(
        date=payload.date,
        name=payload.name,
        category=payload.category,
        description=payload.description,
        is_national=payload.is_national,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Hari spesial dengan tanggal dan nama yang sama sudah ada",
        ) from exc
    db.refresh(item)
    return item


@app.put("/special-days/{special_day_id}", response_model=SpecialDayResponse)
def update_special_day(
    special_day_id: int, payload: SpecialDayUpdate, db: Session = Depends(get_db)
):
    item = db.get(SpecialDay, special_day_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Data hari spesial tidak ditemukan")

    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(item, field, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Hari spesial dengan tanggal dan nama yang sama sudah ada",
        ) from exc
    db.refresh(item)
    return item


@app.delete("/special-days/{special_day_id}")
def delete_special_day(special_day_id: int, db: Session = Depends(get_db)):
    item = db.get(SpecialDay, special_day_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Data hari spesial tidak ditemukan")
    db.delete(item)
    db.commit()
    return {"status": "deleted", "id": special_day_id}


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
