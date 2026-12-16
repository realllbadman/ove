"""Admin API — HTTP Basic Auth on every route.

  GET    /stats
  GET    /orders            GET /orders/{id}   PATCH /orders/{id}   DELETE /orders/{id}
  GET    /bookings          GET /bookings/{id} PATCH /bookings/{id} DELETE /bookings/{id}
  GET    /products
  POST   /products/{slug}/coa   (multipart: file + coa_lab + purity)
  GET    /test-reports      POST /test-reports (multipart)
  PATCH  /test-reports/{id} DELETE /test-reports/{id}
"""
import json
import os
import secrets
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import (APIRouter, Depends, File, Form, HTTPException, UploadFile,
                     status)
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Booking, Coupon, Order, Product, Review, TestReport
from backend.schemas import (BookingOut, BookingUpdate, CouponCreate,
                             CouponOut, CouponUpdate, OrderOut, OrderUpdate,
                             ReviewOut, ReviewUpdate)

router = APIRouter()
security = HTTPBasic()

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "changeme123")

COA_DIR = Path(__file__).resolve().parent.parent.parent / "static" / "coa"
REPORTS_DIR = COA_DIR.parent / "reports"
ALLOWED_COA_TYPES = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
}


def require_admin(credentials: HTTPBasicCredentials = Depends(security)):
    user_ok = secrets.compare_digest(credentials.username, ADMIN_USERNAME)
    pass_ok = secrets.compare_digest(credentials.password, ADMIN_PASSWORD)
    if not (user_ok and pass_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


# ─── Stats ───────────────────────────────────────────────────────
@router.get("/stats")
def stats(_: str = Depends(require_admin), db: Session = Depends(get_db)):
    now = datetime.utcnow()
    month_start = datetime(now.year, now.month, 1)
    return {
        "total_orders": db.query(Order).count(),
        "pending_orders": db.query(Order).filter(Order.status == "pending").count(),
        "orders_this_month": db.query(Order)
        .filter(Order.created_at >= month_start).count(),
        "total_bookings": db.query(Booking).count(),
        "pending_bookings": db.query(Booking)
        .filter(Booking.status == "pending").count(),
    }


# ─── Orders ──────────────────────────────────────────────────────
@router.get("/orders", response_model=list[OrderOut])
def list_orders(_: str = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(Order).order_by(Order.created_at.desc()).all()


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: int, _: str = Depends(require_admin),
              db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.patch("/orders/{order_id}", response_model=OrderOut)
def update_order(order_id: int, payload: OrderUpdate,
                 _: str = Depends(require_admin), db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(order, key, value)
    db.commit()
    db.refresh(order)
    return order


@router.delete("/orders/{order_id}", status_code=204)
def delete_order(order_id: int, _: str = Depends(require_admin),
                 db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    db.delete(order)
    db.commit()


# ─── Bookings / inquiries ────────────────────────────────────────
@router.get("/bookings", response_model=list[BookingOut])
def list_bookings(_: str = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(Booking).order_by(Booking.created_at.desc()).all()


@router.get("/bookings/{booking_id}", response_model=BookingOut)
def get_booking(booking_id: int, _: str = Depends(require_admin),
                db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    return booking


@router.patch("/bookings/{booking_id}", response_model=BookingOut)
def update_booking(booking_id: int, payload: BookingUpdate,
                   _: str = Depends(require_admin), db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(booking, key, value)
    db.commit()
    db.refresh(booking)
    return booking


@router.delete("/bookings/{booking_id}", status_code=204)
def delete_booking(booking_id: int, _: str = Depends(require_admin),
                   db: Session = Depends(get_db)):
    booking = db.get(Booking, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    db.delete(booking)
    db.commit()


# ─── Products + COA management ───────────────────────────────────
def _product_dict(p: Product) -> dict:
    return {
        "id": p.id, "slug": p.slug, "name": p.name, "category": p.category,
        "purity": p.purity, "price": p.price, "in_stock": bool(p.in_stock),
        "badge": p.badge, "coa_file": p.coa_file, "coa_lab": p.coa_lab,
    }


@router.get("/products")
def list_products(_: str = Depends(require_admin), db: Session = Depends(get_db)):
    return [_product_dict(p) for p in db.query(Product).order_by(Product.name).all()]


@router.post("/products/{slug}/coa")
async def upload_coa(
    slug: str,
    file: UploadFile = File(None),
    coa_lab: str = Form(None),
    purity: str = Form(None),
    _: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    product = db.query(Product).filter(Product.slug == slug).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    # Text fields (lab name / purity) can be updated with or without a file.
    if coa_lab is not None:
        product.coa_lab = coa_lab or None
    if purity is not None:
        product.purity = purity or None

    if file is not None and file.filename:
        ext = ALLOWED_COA_TYPES.get((file.content_type or "").lower())
        if not ext:
            raise HTTPException(
                status_code=400,
                detail="COA must be a PDF, PNG, JPG, or WEBP file",
            )
        COA_DIR.mkdir(parents=True, exist_ok=True)
        fname = f"{slug}-{uuid.uuid4().hex[:8]}{ext}"
        dest = COA_DIR / fname
        with dest.open("wb") as out:
            out.write(await file.read())
        product.coa_file = f"/static/coa/{fname}"

    db.commit()
    db.refresh(product)
    return _product_dict(product)


@router.delete("/products/{slug}/coa")
def remove_coa(
    slug: str,
    _: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Remove a product's COA — clears the link, the lab name, and deletes the
    uploaded file from disk. Product reverts to 'COA pending'."""
    product = db.query(Product).filter(Product.slug == slug).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    old = product.coa_file
    product.coa_file = None
    product.coa_lab = None
    db.commit()

    # best-effort delete of the file on disk (only inside static/coa/)
    if old and old.startswith("/static/coa/"):
        f = COA_DIR / Path(old).name
        try:
            if f.resolve().parent == COA_DIR.resolve() and f.exists():
                f.unlink()
        except OSError:
            pass

    db.refresh(product)
    return _product_dict(product)


# ─── Test reports ────────────────────────────────────────────────
def _clean(v):
    v = (v or "").strip()
    return v or None


def _check_report_fields(db: Session, product_slug, verify_url):
    if product_slug and not db.query(Product).filter(Product.slug == product_slug).first():
        raise HTTPException(status_code=400, detail="Unknown product")
    # only real web links — never javascript:/data: URLs in a public href
    if verify_url and not verify_url.lower().startswith(("https://", "http://")):
        raise HTTPException(status_code=400, detail="Verification link must start with https://")


def _report_dict(r: TestReport) -> dict:
    return {
        "id": r.id, "title": r.title, "product_slug": r.product_slug, "lab": r.lab,
        "report_number": r.report_number, "tested_on": r.tested_on,
        "verify_url": r.verify_url, "file": r.file, "published": bool(r.published),
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@router.get("/test-reports")
def list_test_reports(_: str = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(TestReport).order_by(TestReport.created_at.desc()).all()
    return [_report_dict(r) for r in rows]


@router.post("/test-reports", status_code=201)
async def upload_test_report(
    file: UploadFile = File(...),
    title: str = Form(...),
    lab: str = Form(...),
    product_slug: str = Form(None),
    report_number: str = Form(None),
    tested_on: str = Form(None),
    verify_url: str = Form(None),
    published: bool = Form(True),
    _: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    title, lab = _clean(title), _clean(lab)
    if not title or not lab:
        raise HTTPException(status_code=400, detail="Title and testing lab are required")
    product_slug, verify_url = _clean(product_slug), _clean(verify_url)
    _check_report_fields(db, product_slug, verify_url)

    ext = ALLOWED_COA_TYPES.get((file.content_type or "").lower())
    if not ext:
        raise HTTPException(status_code=400, detail="Report must be a PDF, PNG, JPG, or WEBP file")
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"report-{uuid.uuid4().hex[:12]}{ext}"
    with (REPORTS_DIR / fname).open("wb") as out:
        out.write(await file.read())

    r = TestReport(
        title=title, lab=lab, product_slug=product_slug,
        report_number=_clean(report_number), tested_on=_clean(tested_on),
        verify_url=verify_url, file=f"/static/reports/{fname}",
        published=1 if published else 0,
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return _report_dict(r)


@router.patch("/test-reports/{report_id}")
def update_test_report(
    report_id: int,
    payload: dict,
    _: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    r = db.query(TestReport).filter(TestReport.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    fields = {"title", "lab", "product_slug", "report_number", "tested_on", "verify_url"}
    updates = {k: _clean(v) for k, v in payload.items() if k in fields}
    if "title" in updates and not updates["title"]:
        raise HTTPException(status_code=400, detail="Title is required")
    if "lab" in updates and not updates["lab"]:
        raise HTTPException(status_code=400, detail="Testing lab is required")
    _check_report_fields(db, updates.get("product_slug"), updates.get("verify_url"))
    for k, v in updates.items():
        setattr(r, k, v)
    if "published" in payload:
        r.published = 1 if payload["published"] else 0
    db.commit()
    db.refresh(r)
    return _report_dict(r)


@router.delete("/test-reports/{report_id}")
def delete_test_report(
    report_id: int,
    _: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    r = db.query(TestReport).filter(TestReport.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    old = r.file
    db.delete(r)
    db.commit()
    # best-effort delete of the file (only inside static/reports/)
    if old and old.startswith("/static/reports/"):
        f = REPORTS_DIR / Path(old).name
        try:
            if f.resolve().parent == REPORTS_DIR.resolve() and f.exists():
                f.unlink()
        except OSError:
            pass
    return {"ok": True}


# ─── Coupons ─────────────────────────────────────────────────────
@router.get("/coupons", response_model=list[CouponOut])
def list_coupons(_: str = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(Coupon).order_by(Coupon.created_at.desc()).all()


@router.post("/coupons", response_model=CouponOut, status_code=201)
def create_coupon(payload: CouponCreate, _: str = Depends(require_admin),
                  db: Session = Depends(get_db)):
    code = payload.code.strip().upper()
    if db.query(Coupon).filter(Coupon.code == code).first():
        raise HTTPException(status_code=409, detail="Coupon code already exists")
    data = payload.model_dump()
    data["code"] = code
    data["active"] = 1 if payload.active else 0
    coupon = Coupon(**data)
    db.add(coupon)
    db.commit()
    db.refresh(coupon)
    return coupon


@router.patch("/coupons/{coupon_id}", response_model=CouponOut)
def update_coupon(coupon_id: int, payload: CouponUpdate,
                  _: str = Depends(require_admin), db: Session = Depends(get_db)):
    coupon = db.get(Coupon, coupon_id)
    if not coupon:
        raise HTTPException(status_code=404, detail="Coupon not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        if key == "active":
            value = 1 if value else 0
        setattr(coupon, key, value)
    db.commit()
    db.refresh(coupon)
    return coupon


@router.delete("/coupons/{coupon_id}", status_code=204)
def delete_coupon(coupon_id: int, _: str = Depends(require_admin),
                  db: Session = Depends(get_db)):
    coupon = db.get(Coupon, coupon_id)
    if not coupon:
        raise HTTPException(status_code=404, detail="Coupon not found")
    db.delete(coupon)
    db.commit()


# ─── Reviews (moderation) ────────────────────────────────────────
@router.get("/reviews", response_model=list[ReviewOut])
def list_reviews(_: str = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(Review).order_by(Review.created_at.desc()).all()


@router.patch("/reviews/{review_id}", response_model=ReviewOut)
def update_review(review_id: int, payload: ReviewUpdate,
                  _: str = Depends(require_admin), db: Session = Depends(get_db)):
    review = db.get(Review, review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")
    if payload.approved is not None:
        review.approved = 1 if payload.approved else 0
    db.commit()
    db.refresh(review)
    return review


@router.delete("/reviews/{review_id}", status_code=204)
def delete_review(review_id: int, _: str = Depends(require_admin),
                  db: Session = Depends(get_db)):
    review = db.get(Review, review_id)
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")
    db.delete(review)
    db.commit()
