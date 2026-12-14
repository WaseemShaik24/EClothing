from decimal import Decimal
from django.core.management.base import BaseCommand

from Store.models import Coupon, Product


class Command(BaseCommand):
    help = "Idempotently seed default promo coupons and sample clothing products."

    def handle(self, *args, **options):
        coupons = [
            ("SIXTEEN10", 10, Decimal("500.00")),
            ("STYLE20", 20, Decimal("1500.00")),
        ]
        created_coupons = 0
        for code, pct, min_amt in coupons:
            _, created = Coupon.objects.get_or_create(
                code=code,
                defaults={
                    "discount_percent": pct,
                    "min_order_amount": min_amt,
                    "active": True,
                },
            )
            if created:
                created_coupons += 1

        sample_products = [
            ("Classic Linen Casual Shirt", "Shirts", Decimal("1899.00"), Decimal("1399.00"), "Breathable pure linen weave for all-day comfort.", 5, 20, "S,M,L,XL", True),
            ("Urban Slim Denim Jacket", "Jackets", Decimal("3499.00"), Decimal("2499.00"), "Stretch-cotton washed denim with twin chest pockets.", 5, 12, "M,L,XL", True),
            ("Relaxed Chino Trousers", "Pants", Decimal("2199.00"), Decimal("1599.00"), "Tapered ankle chinos crafted with soft twill.", 4, 18, "S,M,L,XL,XXL", False),
        ]
        created_products = 0
        for name, cat, orig, disc, feat, rating, stock, sizes, featured in sample_products:
            _, created = Product.objects.get_or_create(
                product_name=name,
                defaults={
                    "category": cat,
                    "original_price": orig,
                    "discounted_price": disc,
                    "features": feat,
                    "ratings": rating,
                    "stock": stock,
                    "sizes_available": sizes,
                    "is_featured": featured,
                },
            )
            if created:
                created_products += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seed complete: {created_coupons} coupons and {created_products} products added."
            )
        )
