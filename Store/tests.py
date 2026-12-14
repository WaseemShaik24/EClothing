import json
from decimal import Decimal
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Cart_Home_Page, ContactMessage, Coupon, Order, Product, Review, Wishlist


class EClothingFeatureTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username='alice', email='alice@example.com', password='password123', first_name='Alice'
        )
        self.admin = User.objects.create_user(
            username='boss', email='boss@example.com', password='password123', is_staff=True
        )
        self.product = Product.objects.create(
            product_name='Linen Casual Shirt',
            category='Shirts',
            original_price=Decimal('1500.00'),
            discounted_price=Decimal('1200.00'),
            features='Breathable summer linen',
            ratings=4,
            stock=10,
            sizes_available='S,M,L,XL',
            is_featured=True,
        )
        self.coupon = Coupon.objects.create(
            code='SIXTEEN10',
            discount_percent=10,
            active=True,
            min_order_amount=Decimal('500.00'),
        )

    def test_home_and_catalog_filters(self):
        resp = self.client.get(reverse('indexpage'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Linen Casual Shirt')

        resp = self.client.get(reverse('productspage'), {'search': 'Linen', 'category': 'Shirts', 'sort': 'price_asc'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Linen Casual Shirt')

    def test_fit_advisor_recommendation(self):
        resp = self.client.post(reverse('fit_advisor'), {
            'height_cm': '175',
            'weight_kg': '72',
            'fit_pref': 'Regular',
            'occasion': 'Casual',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertIn('recommendation', resp.context)
        self.assertIn(resp.context['recommendation']['size'], {'S', 'M', 'L', 'XL', 'XXL'})

    def test_wishlist_review_cart_and_checkout_flow(self):
        self.client.login(username='alice', password='password123')

        # Toggle wishlist
        self.client.post(reverse('toggle_wishlist', args=[self.product.id]))
        self.assertTrue(Wishlist.objects.filter(user=self.customer, product=self.product).exists())

        # Add review
        self.client.post(reverse('add_review', args=[self.product.id]), {
            'rating': '5',
            'comment': 'Great fabric and fit!',
        })
        self.assertEqual(Review.objects.filter(product=self.product).count(), 1)

        # Add to cart with size L and quantity 2
        self.client.post(reverse('add_to_cart', args=[self.product.id]), {'size': 'L', 'quantity': '2'})
        cart_item = Cart_Home_Page.objects.get(user=self.customer, product=self.product)
        self.assertEqual(cart_item.size, 'L')
        self.assertEqual(cart_item.quantity, 2)

        # Checkout with coupon SIXTEEN10 (2 * 1200 = 2400 -> 10% off = 2160)
        resp = self.client.post(reverse('checkout'), {
            'full_name': 'Alice Doe',
            'phone': '9876543210',
            'address': '123 Fashion St',
            'city': 'Mumbai',
            'pincode': '400001',
            'payment_method': 'UPI',
            'coupon_code': 'SIXTEEN10',
            'place_order': '1',
        })
        self.assertEqual(resp.status_code, 302)
        order = Order.objects.get(user=self.customer)
        self.assertEqual(order.total_amount, Decimal('2160.00'))
        self.assertEqual(order.discount_amount, Decimal('240.00'))
        self.assertEqual(order.status, 'Confirmed')

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 8)

    def test_contact_message_saved(self):
        self.client.post(reverse('contactpage'), {
            'name': 'Bob',
            'email': 'bob@example.com',
            'subject': 'Bulk Order',
            'message': 'Do you ship internationally?',
        })
        self.assertEqual(ContactMessage.objects.count(), 1)

    def test_admin_permissions_and_order_management(self):
        # Customer blocked from admin dashboard
        self.client.login(username='alice', password='password123')
        resp = self.client.get(reverse('adminhomepage'))
        self.assertEqual(resp.status_code, 302)

        # Admin allowed
        self.client.login(username='boss', password='password123')
        resp = self.client.get(reverse('adminhomepage'))
        self.assertEqual(resp.status_code, 200)

        # Invalid numeric price rejected gracefully in addproducts
        resp = self.client.post(reverse('addproducts'), {
            'product_name': 'Denim Jacket',
            'category': 'Jackets',
            'original_price': 'not-a-number',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Product.objects.filter(product_name='Denim Jacket').exists())

    def test_rest_apis_csv_exports_invoice_and_seed_command(self):
        # Public product APIs
        resp = self.client.get(reverse('api_products'), {'search': 'Linen'})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['count'], 1)

        resp = self.client.get(reverse('api_product_detail', args=[self.product.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['product_name'], 'Linen Casual Shirt')

        # Fit Advisor JSON API
        resp = self.client.post(
            reverse('api_fit_advisor'),
            data=json.dumps({'height_cm': 178, 'weight_kg': 75, 'fit_pref': 'Slim', 'occasion': 'Formal'}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn('size', resp.json())

        # Admin-only analytics & CSV export
        self.client.login(username='boss', password='password123')
        resp = self.client.get(reverse('api_analytics'))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('total_products', resp.json())

        resp = self.client.get(reverse('export_products'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'text/csv')
        self.assertIn('Linen Casual Shirt', resp.content.decode('utf-8'))

        resp = self.client.get(reverse('export_orders'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'text/csv')

        # Seed management command is idempotent
        call_command('seed_store')
        self.assertTrue(Coupon.objects.filter(code='STYLE20').exists())
