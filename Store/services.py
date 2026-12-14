import csv
import io
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from django.db.models import Count, Sum

from .models import Coupon, Order, Product


@dataclass(frozen=True)
class FitRecommendation:
    size: str
    chest: str
    fit_pref: str
    occasion: str
    bmi: float
    tip: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def calculate_fit_recommendation(
    height_cm: float,
    weight_kg: float,
    fit_pref: str = "Regular",
    occasion: str = "Casual",
) -> FitRecommendation:
    """Compute a clothing size recommendation from body metrics and fit preference."""
    height_m = max(height_cm / 100.0, 1.2)
    bmi = weight_kg / (height_m * height_m)

    score = (weight_kg * 0.65) + (height_cm * 0.25) + (bmi * 0.8)
    if fit_pref == "Relaxed":
        score += 4.0
    elif fit_pref == "Slim":
        score -= 3.0

    if score < 102:
        size, chest = "S", "36–38 in"
    elif score < 114:
        size, chest = "M", "38–40 in"
    elif score < 126:
        size, chest = "L", "40–42 in"
    elif score < 138:
        size, chest = "XL", "42–44 in"
    else:
        size, chest = "XXL", "44–46 in"

    tip = (
        f"For a {fit_pref.lower()} {occasion.lower()} look at {int(height_cm)} cm / {int(weight_kg)} kg, "
        f"size {size} gives you the best shoulder drape and comfort."
    )
    return FitRecommendation(
        size=size,
        chest=chest,
        fit_pref=fit_pref,
        occasion=occasion,
        bmi=round(bmi, 1),
        tip=tip,
    )


def apply_coupon_discount(subtotal: Decimal, coupon_code: str) -> tuple[Decimal, str | None, str | None]:
    """Validate a coupon code and return (discount_amount, applied_code, warning_message)."""
    code = coupon_code.strip().upper()
    if not code:
        return Decimal("0.00"), None, None

    coupon = Coupon.objects.filter(code__iexact=code, active=True).first()
    if not coupon:
        return Decimal("0.00"), None, f"Coupon '{code}' is invalid or expired."

    if subtotal < coupon.min_order_amount:
        return (
            Decimal("0.00"),
            None,
            f"Coupon '{coupon.code}' requires a minimum order of ₹{coupon.min_order_amount}.",
        )

    discount = (subtotal * Decimal(coupon.discount_percent) / Decimal("100")).quantize(Decimal("0.01"))
    return discount, coupon.code, None


def compute_store_analytics() -> dict[str, Any]:
    """Aggregate live store metrics for the admin dashboard and analytics API."""
    total_revenue = (
        Order.objects.exclude(status="Cancelled").aggregate(total=Sum("total_amount"))["total"]
        or Decimal("0.00")
    )
    category_rows = list(
        Product.objects.values("category").annotate(count=Count("id")).order_by("-count")[:6]
    )
    status_rows = list(
        Order.objects.values("status").annotate(count=Count("id")).order_by("status")
    )
    return {
        "total_revenue": float(total_revenue),
        "total_orders": Order.objects.count(),
        "total_products": Product.objects.count(),
        "category_labels": [row["category"] for row in category_rows],
        "category_counts": [row["count"] for row in category_rows],
        "status_labels": [row["status"] for row in status_rows],
        "status_counts": [row["count"] for row in status_rows],
    }


def export_orders_csv() -> str:
    """Serialize all orders into a CSV string."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "Order ID", "Username", "Full Name", "Phone", "City",
        "Payment Method", "Coupon", "Discount", "Total Amount", "Status", "Created At",
    ])
    for order in Order.objects.select_related("user").all():
        writer.writerow([
            order.id,
            order.user.username,
            order.full_name,
            order.phone,
            order.city,
            order.payment_method,
            order.coupon_code or "",
            str(order.discount_amount),
            str(order.total_amount),
            order.status,
            order.created_at.strftime("%Y-%m-%d %H:%M"),
        ])
    return buffer.getvalue()


def export_products_csv() -> str:
    """Serialize the product catalog into a CSV string."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "ID", "Product Name", "Category", "Original Price",
        "Discounted Price", "Stock", "Sizes", "Ratings", "Featured",
    ])
    for product in Product.objects.all().order_by("id"):
        writer.writerow([
            product.id,
            product.product_name,
            product.category,
            str(product.original_price),
            str(product.discounted_price or ""),
            product.stock,
            product.sizes_available,
            product.ratings,
            "Yes" if product.is_featured else "No",
        ])
    return buffer.getvalue()
