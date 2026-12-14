import json
import os
import zlib
from decimal import Decimal, InvalidOperation

import joblib
import numpy as np
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import User, auth
from django.db.models import Avg, Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from .models import (
    Cart_Home_Page,
    ContactMessage,
    Coupon,
    Order,
    OrderItem,
    Product,
    Review,
    Wishlist,
)
from .services import (
    apply_coupon_discount,
    calculate_fit_recommendation,
    compute_store_analytics,
    export_orders_csv,
    export_products_csv,
)

# ---------------------- Helpers & Decorators ----------------------
staff_required = user_passes_test(
    lambda u: u.is_authenticated and u.is_staff,
    login_url='adminloginpage',
)


def _deterministic_code(value, modulo):
    return zlib.crc32(value.encode('utf-8')) % modulo


def _parse_decimal(raw_value, default=None):
    if raw_value is None or str(raw_value).strip() == '':
        return default
    try:
        return Decimal(str(raw_value).strip())
    except (InvalidOperation, ValueError):
        return None


def _get_cart_user(request):
    if request.user.is_authenticated:
        return request.user
    user, _ = User.objects.get_or_create(username="guest_user")
    return user


# ---------------------- Public & Customer Views ----------------------
def index(request):
    featured_products = Product.objects.filter(is_featured=True)[:6]
    latest_products = Product.objects.order_by('-id')[:6]
    if not featured_products.exists():
        featured_products = latest_products[:3]
    categories = Product.objects.values('category').annotate(total=Count('id')).order_by('-total')[:6]
    return render(request, 'index.html', {
        'featured_products': featured_products,
        'latest_products': latest_products,
        'categories': categories,
    })


def about(request):
    total_products = Product.objects.count()
    total_orders = Order.objects.count()
    total_customers = User.objects.filter(is_staff=False).exclude(username="guest_user").count()
    return render(request, 'about.html', {
        'total_products': total_products,
        'total_orders': total_orders,
        'total_customers': total_customers,
    })


def contact(request):
    if request.method == "POST":
        name = request.POST.get('name', '').strip()
        email = request.POST.get('email', '').strip()
        subject = request.POST.get('subject', '').strip()
        message_text = request.POST.get('message', '').strip()

        if not (name and email and subject and message_text):
            messages.error(request, "Please fill in all fields before submitting.")
            return render(request, 'contact.html')

        ContactMessage.objects.create(
            name=name,
            email=email,
            subject=subject,
            message=message_text,
        )
        messages.success(request, "Thank you! Your message has been sent to our team.")
        return redirect('contactpage')

    return render(request, 'contact.html')


def products(request):
    search = request.GET.get('search', '').strip()
    category = request.GET.get('category', '').strip()
    sort = request.GET.get('sort', 'newest').strip()

    qs = Product.objects.all()
    if search:
        qs = qs.filter(
            Q(product_name__icontains=search)
            | Q(category__icontains=search)
            | Q(features__icontains=search)
        )
    if category:
        qs = qs.filter(category__iexact=category)

    if sort == 'price_asc':
        qs = qs.order_by('discounted_price', 'original_price')
    elif sort == 'price_desc':
        qs = qs.order_by('-discounted_price', '-original_price')
    elif sort == 'rating':
        qs = qs.order_by('-ratings', '-id')
    else:
        qs = qs.order_by('-id')

    categories = Product.objects.values_list('category', flat=True).distinct()
    wishlisted_ids = set()
    if request.user.is_authenticated:
        wishlisted_ids = set(
            Wishlist.objects.filter(user=request.user).values_list('product_id', flat=True)
        )

    return render(request, 'products.html', {
        'products': qs,
        'categories': categories,
        'selected_category': category,
        'search_query': search,
        'selected_sort': sort,
        'wishlisted_ids': wishlisted_ids,
    })


def product_detail(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    reviews = product.reviews.select_related('user').all()
    avg_rating = reviews.aggregate(avg=Avg('rating'))['avg']
    in_wishlist = False
    if request.user.is_authenticated:
        in_wishlist = Wishlist.objects.filter(user=request.user, product=product).exists()

    # "Complete the Look" / Smart Style Recommendations
    related_products = Product.objects.exclude(id=product.id).filter(
        Q(category__iexact=product.category) | Q(is_featured=True)
    ).distinct()[:3]
    if related_products.count() < 3:
        related_products = Product.objects.exclude(id=product.id).order_by('-ratings')[:3]

    return render(request, 'product_detail.html', {
        'product': product,
        'reviews': reviews,
        'avg_rating': round(avg_rating, 1) if avg_rating else product.ratings,
        'in_wishlist': in_wishlist,
        'related_products': related_products,
    })


@login_required(login_url='loginpage')
def add_review(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    if request.method == "POST":
        comment = request.POST.get('comment', '').strip()
        try:
            rating = int(request.POST.get('rating', 5))
            rating = max(1, min(5, rating))
        except ValueError:
            rating = 5

        if not comment:
            messages.error(request, "Please write a short review comment.")
            return redirect('product_detail', product_id=product.id)

        Review.objects.create(
            product=product,
            user=request.user,
            rating=rating,
            comment=comment,
        )
        avg = product.reviews.aggregate(avg=Avg('rating'))['avg']
        if avg:
            product.ratings = round(avg)
            product.save(update_fields=['ratings'])
        messages.success(request, "Your review has been posted!")
    return redirect('product_detail', product_id=product.id)


def fit_advisor(request):
    """Interactive AI-style Size & Outfit Recommender for clothing shoppers."""
    recommendation = None
    recommended_products = []

    if request.method == "POST":
        try:
            height_cm = float(request.POST.get('height_cm', 170))
            weight_kg = float(request.POST.get('weight_kg', 68))
        except ValueError:
            messages.error(request, "Please enter valid numeric height and weight.")
            return render(request, 'fit_advisor.html')

        fit_pref = request.POST.get('fit_pref', 'Regular')
        occasion = request.POST.get('occasion', 'Casual')
        rec = calculate_fit_recommendation(height_cm, weight_kg, fit_pref, occasion)
        recommendation = rec.to_dict()

        recommended_products = Product.objects.filter(
            Q(sizes_available__icontains=rec.size) | Q(category__icontains=occasion)
        ).order_by('-ratings')[:6]
        if not recommended_products.exists():
            recommended_products = Product.objects.order_by('-ratings')[:6]

    return render(request, 'fit_advisor.html', {
        'recommendation': recommendation,
        'recommended_products': recommended_products,
    })


# ---------------------- Auth Views ----------------------
def register(request):
    if request.method == "POST":
        fn = request.POST.get('fname', '').strip()
        ln = request.POST.get('lname', '').strip()
        un = request.POST.get('uname', '').strip()
        em = request.POST.get('email', '').strip()
        ps = request.POST.get('psw', '')
        ps1 = request.POST.get('psw1', '')

        if not (un and em and ps):
            messages.error(request, "Username, email, and password are required.")
            return render(request, "register.html")

        if ps != ps1:
            messages.info(request, "Passwords do not match")
            return render(request, "register.html")

        if User.objects.filter(username=un).exists():
            messages.info(request, "Username already exists")
            return render(request, "register.html")
        if User.objects.filter(email=em).exists():
            messages.info(request, "Email already registered")
            return render(request, "register.html")

        user = User.objects.create_user(
            first_name=fn, last_name=ln, username=un, email=em, password=ps
        )
        user.is_staff = False
        user.save()
        messages.success(request, "Registration successful. Please login.")
        return redirect('loginpage')

    return render(request, "register.html")


def login(request):
    if request.user.is_authenticated:
        if request.user.is_staff:
            return redirect('adminhomepage')
        return redirect('indexpage')

    if request.method == "POST":
        un = request.POST.get('uname', '').strip()
        ps = request.POST.get('psw', '')
        user = auth.authenticate(username=un, password=ps)

        if user is not None:
            if user.is_staff:
                messages.error(request, "Admins cannot log in from customer login.")
                return redirect('loginpage')

            auth.login(request, user)
            return redirect('indexpage')

        messages.error(request, "Invalid credentials")
        return render(request, "login.html")

    return render(request, "login.html")


def logout(request):
    auth.logout(request)
    messages.success(request, "Successfully logged out.")
    return redirect('indexpage')


# ---------------------- Wishlist Views ----------------------
@login_required(login_url='loginpage')
def toggle_wishlist(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    item = Wishlist.objects.filter(user=request.user, product=product).first()
    if item:
        item.delete()
        messages.info(request, f"Removed '{product.product_name}' from your wishlist.")
    else:
        Wishlist.objects.create(user=request.user, product=product)
        messages.success(request, f"Saved '{product.product_name}' to your wishlist!")
    return redirect(request.META.get('HTTP_REFERER', 'productspage'))


@login_required(login_url='loginpage')
def wishlist_view(request):
    items = Wishlist.objects.filter(user=request.user).select_related('product').order_by('-added_at')
    return render(request, 'wishlist.html', {'wishlist_items': items})


# ---------------------- Cart & Checkout Views ----------------------
def add_to_cart(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    user = _get_cart_user(request)

    try:
        quantity = int(request.POST.get('quantity', 1))
        if quantity < 1:
            quantity = 1
    except (ValueError, TypeError):
        quantity = 1

    size = request.POST.get('size', 'M').strip() or 'M'

    cart_item = Cart_Home_Page.objects.filter(user=user, product=product, size=size).first()
    if cart_item:
        cart_item.quantity += quantity
        cart_item.save()
    else:
        Cart_Home_Page.objects.create(
            user=user,
            product=product,
            product_name=product.product_name,
            original_price=float(product.original_price),
            discounted_price=float(product.effective_price),
            size=size,
            quantity=quantity,
        )

    messages.success(request, f"{product.product_name} (Size {size}) added to your cart!")
    return redirect(request.META.get('HTTP_REFERER', 'productspage'))


def view_cart(request):
    user = _get_cart_user(request)
    cart_items = Cart_Home_Page.objects.filter(user=user).select_related('product')
    total_amount = round(sum(item.total_price for item in cart_items), 2)
    return render(request, "cart.html", {'cart_items': cart_items, 'total_amount': total_amount})


def update_cart(request, cart_item_id):
    user = _get_cart_user(request)
    cart_item = get_object_or_404(Cart_Home_Page, id=cart_item_id, user=user)
    if request.method == "POST":
        action = request.POST.get('action')
        if action == 'increase':
            cart_item.quantity += 1
        elif action == 'decrease' and cart_item.quantity > 1:
            cart_item.quantity -= 1
        cart_item.save()
        messages.success(request, "Cart updated successfully!")
    return redirect('cart')


def remove_from_cart(request, cart_item_id):
    user = _get_cart_user(request)
    cart_item = get_object_or_404(Cart_Home_Page, id=cart_item_id, user=user)
    cart_item.delete()
    messages.success(request, "Product removed from cart.")
    return redirect('cart')


@login_required(login_url='loginpage')
def checkout(request):
    cart_items = Cart_Home_Page.objects.filter(user=request.user).select_related('product')
    if not cart_items.exists():
        messages.warning(request, "Your cart is empty. Add items before checking out.")
        return redirect('productspage')

    subtotal = Decimal(str(round(sum(item.total_price for item in cart_items), 2)))
    discount_amount = Decimal('0.00')
    applied_coupon = None
    coupon_code = request.POST.get('coupon_code', '').strip().upper() if request.method == "POST" else ''

    if coupon_code:
        discount_amount, applied_coupon, warning = apply_coupon_discount(subtotal, coupon_code)
        if warning:
            messages.warning(request, warning)

    final_total = max(subtotal - discount_amount, Decimal('0.00'))

    if request.method == "POST" and 'place_order' in request.POST:
        full_name = request.POST.get('full_name', '').strip()
        phone = request.POST.get('phone', '').strip()
        address = request.POST.get('address', '').strip()
        city = request.POST.get('city', '').strip()
        pincode = request.POST.get('pincode', '').strip()
        payment_method = request.POST.get('payment_method', 'COD')

        if not (full_name and phone and address and city and pincode):
            messages.error(request, "Please complete all shipping address fields.")
            return render(request, 'checkout.html', {
                'cart_items': cart_items,
                'subtotal': subtotal,
                'discount_amount': discount_amount,
                'final_total': final_total,
                'applied_coupon': applied_coupon,
            })

        order = Order.objects.create(
            user=request.user,
            full_name=full_name,
            phone=phone,
            address=address,
            city=city,
            pincode=pincode,
            payment_method=payment_method,
            coupon_code=applied_coupon,
            discount_amount=discount_amount,
            total_amount=final_total,
            status='Confirmed' if payment_method != 'COD' else 'Pending',
        )

        for item in cart_items:
            OrderItem.objects.create(
                order=order,
                product=item.product,
                product_name=item.product_name,
                size=item.size,
                price=Decimal(str(item.discounted_price)),
                quantity=item.quantity,
            )
            if item.product.stock >= item.quantity:
                item.product.stock -= item.quantity
                item.product.save(update_fields=['stock'])

        cart_items.delete()
        messages.success(request, f"Order #{order.id} placed successfully!")
        return redirect('my_orders')

    return render(request, 'checkout.html', {
        'cart_items': cart_items,
        'subtotal': subtotal,
        'discount_amount': discount_amount,
        'final_total': final_total,
        'applied_coupon': applied_coupon,
        'active_coupons': Coupon.objects.filter(active=True),
    })


@login_required(login_url='loginpage')
def my_orders(request):
    orders = Order.objects.filter(user=request.user).prefetch_related('items')
    return render(request, 'my_orders.html', {'orders': orders})


@login_required(login_url='loginpage')
def order_invoice(request, order_id):
    if request.user.is_staff:
        order = get_object_or_404(Order.objects.prefetch_related('items'), id=order_id)
    else:
        order = get_object_or_404(Order.objects.prefetch_related('items'), id=order_id, user=request.user)
    return render(request, 'order_invoice.html', {'order': order})


# ---------------------- Admin Views ----------------------
def adminlogin(request):
    if request.user.is_authenticated:
        if request.user.is_staff:
            return redirect('adminhomepage')
        auth.logout(request)
        messages.warning(request, "You were logged in as a customer. Please log in as admin.")
        return redirect('adminloginpage')

    if request.method == "POST":
        un = request.POST.get('uname', '').strip()
        ps = request.POST.get('psw', '')
        user = auth.authenticate(username=un, password=ps)

        if user is not None and user.is_staff:
            auth.login(request, user)
            return redirect('adminhomepage')

        messages.error(request, "Invalid admin credentials")
        return redirect('adminloginpage')

    return render(request, "adminlogin.html")


@staff_required
def adminhome(request):
    analytics = compute_store_analytics()
    total_customers = User.objects.filter(is_staff=False).exclude(username="guest_user").count()
    low_stock_products = Product.objects.filter(stock__lte=5).order_by('stock')[:5]
    recent_orders = Order.objects.select_related('user').all()[:5]
    recent_messages = ContactMessage.objects.all()[:5]

    return render(request, 'adminhome.html', {
        'total_products': analytics['total_products'],
        'total_orders': analytics['total_orders'],
        'total_revenue': Decimal(str(analytics['total_revenue'])).quantize(Decimal('0.01')),
        'total_customers': total_customers,
        'low_stock_products': low_stock_products,
        'recent_orders': recent_orders,
        'recent_messages': recent_messages,
        'category_labels_json': json.dumps(analytics['category_labels']),
        'category_counts_json': json.dumps(analytics['category_counts']),
        'status_labels_json': json.dumps(analytics['status_labels']),
        'status_counts_json': json.dumps(analytics['status_counts']),
    })


def adminlogout(request):
    auth.logout(request)
    messages.success(request, "You have been logged out successfully.")
    return redirect('adminloginpage')


@staff_required
def view_products(request):
    search = request.GET.get('search', '').strip()
    category = request.GET.get('category', '').strip()

    products_qs = Product.objects.all().order_by('-id')
    if search:
        products_qs = products_qs.filter(product_name__icontains=search)
    if category:
        products_qs = products_qs.filter(category__iexact=category)

    categories = Product.objects.values_list('category', flat=True).distinct()

    return render(request, 'admin_view_product.html', {
        'products': products_qs,
        'categories': categories,
    })


@staff_required
def delete_product(request, product_id):
    if request.method == "POST":
        product = get_object_or_404(Product, id=product_id)
        Cart_Home_Page.objects.filter(product=product).delete()
        product.delete()
        messages.success(request, f"Product '{product.product_name}' has been deleted successfully!")
        return redirect('viewproducts')

    messages.error(request, "Invalid request method.")
    return redirect('viewproducts')


@staff_required
def edit_product(request, product_id):
    pr = get_object_or_404(Product, id=product_id)

    if request.method == "POST":
        pr.product_name = request.POST.get('product_name', pr.product_name).strip()
        pr.category = request.POST.get('category', pr.category).strip()

        orig_price = _parse_decimal(request.POST.get('original_price'), pr.original_price)
        if orig_price is None:
            messages.error(request, "Original price must be a valid number.")
            return redirect('edit_product', product_id=product_id)
        pr.original_price = orig_price

        disc_price = _parse_decimal(request.POST.get('discounted_price'), pr.discounted_price)
        if request.POST.get('discounted_price', '').strip() and disc_price is None:
            messages.error(request, "Discounted price must be a valid number.")
            return redirect('edit_product', product_id=product_id)
        pr.discounted_price = disc_price

        pr.features = request.POST.get('features', pr.features)
        pr.sizes_available = request.POST.get('sizes_available', pr.sizes_available).strip() or "S,M,L,XL"
        pr.is_featured = request.POST.get('is_featured') == 'on'

        try:
            pr.stock = max(0, int(request.POST.get('stock', pr.stock)))
        except ValueError:
            pass

        if request.FILES.get('product_image'):
            pr.product_image = request.FILES['product_image']

        ratings = request.POST.get('ratings', '').strip()
        try:
            pr.ratings = max(1, min(5, int(ratings))) if ratings else pr.ratings
        except ValueError:
            pass

        pr.save()
        messages.success(request, "Product updated successfully!")
        return redirect('viewproducts')

    return render(request, 'edit_product.html', {'pr': pr})


@staff_required
def addproducts(request):
    if request.method == "POST":
        product_name = request.POST.get('product_name', '').strip()
        category = request.POST.get('category', '').strip()
        original_price = _parse_decimal(request.POST.get('original_price'))
        discounted_price = _parse_decimal(request.POST.get('discounted_price'))
        features = request.POST.get('features', '').strip()
        sizes_available = request.POST.get('sizes_available', 'S,M,L,XL').strip() or 'S,M,L,XL'
        is_featured = request.POST.get('is_featured') == 'on'
        product_image = request.FILES.get('product_image')

        if not product_name or not category or original_price is None:
            messages.error(request, "Product name, category, and a valid original price are required.")
            return render(request, 'addproducts.html')

        if request.POST.get('discounted_price', '').strip() and discounted_price is None:
            messages.error(request, "Discounted price must be a valid number.")
            return render(request, 'addproducts.html')

        try:
            ratings = max(1, min(5, int(request.POST.get('ratings', 4) or 4)))
        except ValueError:
            ratings = 4

        try:
            stock = max(0, int(request.POST.get('stock', 25) or 25))
        except ValueError:
            stock = 25

        Product.objects.create(
            product_name=product_name,
            category=category,
            original_price=original_price,
            discounted_price=discounted_price,
            features=features,
            ratings=ratings,
            stock=stock,
            sizes_available=sizes_available,
            is_featured=is_featured,
            product_image=product_image,
        )

        if "save_add_another" in request.POST:
            return render(request, 'addproducts.html', {
                'success_message': 'Product added successfully! You can add another one.'
            })

        messages.success(request, f"Product '{product_name}' added successfully!")
        return redirect('viewproducts')

    return render(request, 'addproducts.html')


@staff_required
def manage_users(request):
    users = User.objects.exclude(username="guest_user").order_by('-date_joined')
    return render(request, 'manage_users.html', {'users': users})


@staff_required
def toggle_user_active(request, user_id):
    if request.method == "POST":
        target = get_object_or_404(User, id=user_id)
        if target == request.user:
            messages.error(request, "You cannot deactivate your own admin account.")
        else:
            target.is_active = not target.is_active
            target.save(update_fields=['is_active'])
            state = "activated" if target.is_active else "deactivated"
            messages.success(request, f"User '{target.username}' {state}.")
    return redirect('manage_users')


@staff_required
def manage_orders(request):
    orders = Order.objects.select_related('user').prefetch_related('items').all()
    return render(request, 'manage_orders.html', {
        'orders': orders,
        'status_choices': Order.STATUS_CHOICES,
    })


@staff_required
def update_order_status(request, order_id):
    if request.method == "POST":
        order = get_object_or_404(Order, id=order_id)
        new_status = request.POST.get('status')
        valid_statuses = {choice[0] for choice in Order.STATUS_CHOICES}
        if new_status in valid_statuses:
            order.status = new_status
            order.save(update_fields=['status'])
            messages.success(request, f"Order #{order.id} updated to '{new_status}'.")
    return redirect('manage_orders')


@staff_required
def manage_coupons(request):
    if request.method == "POST":
        code = request.POST.get('code', '').strip().upper()
        try:
            discount_percent = max(1, min(90, int(request.POST.get('discount_percent', 10))))
        except ValueError:
            discount_percent = 10
        min_order = _parse_decimal(request.POST.get('min_order_amount'), Decimal('0.00')) or Decimal('0.00')

        if code:
            Coupon.objects.update_or_create(
                code=code,
                defaults={
                    'discount_percent': discount_percent,
                    'min_order_amount': min_order,
                    'active': True,
                },
            )
            messages.success(request, f"Coupon '{code}' ({discount_percent}% OFF) saved!")
        else:
            messages.error(request, "Coupon code cannot be empty.")
        return redirect('manage_coupons')

    coupons = Coupon.objects.all().order_by('-id')
    return render(request, 'manage_coupons.html', {'coupons': coupons})


@staff_required
def toggle_coupon(request, coupon_id):
    if request.method == "POST":
        coupon = get_object_or_404(Coupon, id=coupon_id)
        coupon.active = not coupon.active
        coupon.save(update_fields=['active'])
        messages.info(request, f"Coupon '{coupon.code}' {'enabled' if coupon.active else 'disabled'}.")
    return redirect('manage_coupons')


# ---------------------- ML Sales Prediction ----------------------
def sales_form(request):
    return render(request, 'sales.html')


def predict_sales(request):
    prediction = None
    if request.method == 'POST':
        try:
            model_path = os.path.join(settings.BASE_DIR, 'model', 'Sales_prediction_model.pkl')
            model = joblib.load(model_path)

            fat_map = {'Low Fat': 0, 'Regular': 1, 'Non-Edible': 0}
            size_map = {'Small': 0, 'Medium': 1, 'High': 2}
            loc_map = {'Tier 1': 0, 'Tier 2': 1, 'Tier 3': 2}
            type_map = {
                'Grocery Store': 0,
                'Supermarket Type1': 1,
                'Supermarket Type2': 2,
                'Supermarket Type3': 3,
            }
            item_type_map = {
                'Dairy': 4, 'Soft Drinks': 14, 'Meat': 10, 'Fruits and Vegetables': 6,
                'Household': 9, 'Baking Goods': 0, 'Snack Foods': 13, 'Frozen Foods': 5,
                'Breakfast': 1, 'Health and Hygiene': 8, 'Hard Drinks': 7, 'Canned': 3,
                'Breads': 2, 'Starchy Foods': 15, 'Others': 11, 'Seafood': 12,
            }

            item_id = _deterministic_code(request.POST.get('Item_Identifier', ''), 1000)
            weight = float(request.POST.get('Item_Weight', 0) or 0)
            fat = fat_map.get(request.POST.get('Item_Fat_Content'), 0)
            visibility = float(request.POST.get('Item_Visibility', 0) or 0)
            item_type = item_type_map.get(request.POST.get('Item_Type'), 0)
            mrp = float(request.POST.get('Item_MRP', 0) or 0)
            outlet_id = _deterministic_code(request.POST.get('Outlet_Identifier', ''), 100)
            year = int(request.POST.get('Outlet_Establishment_Year', 1999) or 1999)
            size = size_map.get(request.POST.get('Outlet_Size'), 0)
            location = loc_map.get(request.POST.get('Outlet_Location_Type'), 0)
            outlet_type = type_map.get(request.POST.get('Outlet_Type'), 0)

            features = np.array([[
                item_id, weight, fat, visibility, item_type,
                mrp, outlet_id, year, size, location, outlet_type,
            ]])

            result = model.predict(features)
            prediction = round(float(result[0]), 2)

        except Exception as e:
            messages.error(request, f"Prediction Error: {str(e)}")

    return render(request, 'sales.html', {'prediction': prediction})


# ---------------------- CSV Exports ----------------------
@staff_required
@require_GET
def export_orders(request):
    csv_data = export_orders_csv()
    response = HttpResponse(csv_data, content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="sixteen_orders.csv"'
    return response


@staff_required
@require_GET
def export_products(request):
    csv_data = export_products_csv()
    response = HttpResponse(csv_data, content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="sixteen_products.csv"'
    return response


# ---------------------- RESTful JSON APIs ----------------------
@require_GET
def api_products(request):
    search = request.GET.get("search", "").strip()
    category = request.GET.get("category", "").strip()
    qs = Product.objects.all().order_by("-id")
    if search:
        qs = qs.filter(Q(product_name__icontains=search) | Q(category__icontains=search))
    if category:
        qs = qs.filter(category__iexact=category)

    items = [
        {
            "id": p.id,
            "product_name": p.product_name,
            "category": p.category,
            "original_price": float(p.original_price),
            "discounted_price": float(p.discounted_price) if p.discounted_price is not None else None,
            "effective_price": float(p.effective_price),
            "discount_percent": p.discount_percent,
            "stock": p.stock,
            "sizes": p.size_list,
            "ratings": p.ratings,
            "is_featured": p.is_featured,
        }
        for p in qs
    ]
    return JsonResponse({"count": len(items), "products": items})


@require_GET
def api_product_detail(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    reviews = list(
        product.reviews.select_related("user").values("user__username", "rating", "comment", "created_at")
    )
    return JsonResponse({
        "id": product.id,
        "product_name": product.product_name,
        "category": product.category,
        "original_price": float(product.original_price),
        "effective_price": float(product.effective_price),
        "discount_percent": product.discount_percent,
        "stock": product.stock,
        "sizes": product.size_list,
        "ratings": product.ratings,
        "reviews": reviews,
    })


@require_POST
def api_fit_advisor(request):
    try:
        payload = json.loads(request.body.decode("utf-8")) if request.body else request.POST
        height_cm = float(payload.get("height_cm", 170))
        weight_kg = float(payload.get("weight_kg", 68))
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid numeric height_cm or weight_kg."}, status=400)

    fit_pref = str(payload.get("fit_pref", "Regular"))
    occasion = str(payload.get("occasion", "Casual"))
    rec = calculate_fit_recommendation(height_cm, weight_kg, fit_pref, occasion)
    return JsonResponse(rec.to_dict())


@staff_required
@require_GET
def api_analytics(request):
    return JsonResponse(compute_store_analytics())
