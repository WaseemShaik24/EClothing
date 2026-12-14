from django.urls import path
from . import views

urlpatterns = [
    path("index/", views.index, name="indexpage"),
    path("about/", views.about, name="aboutpage"),
    path("contact/", views.contact, name="contactpage"),
    path("products/", views.products, name="productspage"),
    path("products/<int:product_id>/", views.product_detail, name="product_detail"),
    path("products/<int:product_id>/review/", views.add_review, name="add_review"),
    path("fit-advisor/", views.fit_advisor, name="fit_advisor"),

    # Auth URLs
    path("login/", views.login, name="loginpage"),
    path("register/", views.register, name="registerpage"),
    path("logout/", views.logout, name="logoutpage"),

    # Wishlist URLs
    path("wishlist/", views.wishlist_view, name="wishlist"),
    path("wishlist/toggle/<int:product_id>/", views.toggle_wishlist, name="toggle_wishlist"),

    # Cart & Checkout URLs
    path("cart/", views.view_cart, name="cart"),
    path("add_to_cart/<int:product_id>/", views.add_to_cart, name="add_to_cart"),
    path("update_cart/<int:cart_item_id>/", views.update_cart, name="update_cart"),
    path("remove_from_cart/<int:cart_item_id>/", views.remove_from_cart, name="remove_from_cart"),
    path("checkout/", views.checkout, name="checkout"),
    path("orders/", views.my_orders, name="my_orders"),
    path("orders/<int:order_id>/invoice/", views.order_invoice, name="order_invoice"),

    # Admin URLs
    path("adminlogin/", views.adminlogin, name="adminloginpage"),
    path("adminhome/", views.adminhome, name="adminhomepage"),
    path("adminlogout/", views.adminlogout, name="adminlogoutpage"),
    path("addproducts/", views.addproducts, name="addproducts"),
    path("admin_view_product/", views.view_products, name="viewproducts"),
    path("delete_product/<int:product_id>/", views.delete_product, name="delete_product"),
    path("edit_product/<int:product_id>/", views.edit_product, name="edit_product"),
    path("admin_users/", views.manage_users, name="manage_users"),
    path("admin_users/toggle/<int:user_id>/", views.toggle_user_active, name="toggle_user_active"),
    path("admin_orders/", views.manage_orders, name="manage_orders"),
    path("admin_orders/update/<int:order_id>/", views.update_order_status, name="update_order_status"),
    path("admin_coupons/", views.manage_coupons, name="manage_coupons"),
    path("admin_coupons/toggle/<int:coupon_id>/", views.toggle_coupon, name="toggle_coupon"),
    path("admin_orders/export/", views.export_orders, name="export_orders"),
    path("admin_products/export/", views.export_products, name="export_products"),

    # RESTful JSON APIs
    path("api/products/", views.api_products, name="api_products"),
    path("api/products/<int:product_id>/", views.api_product_detail, name="api_product_detail"),
    path("api/fit-advisor/", views.api_fit_advisor, name="api_fit_advisor"),
    path("api/analytics/", views.api_analytics, name="api_analytics"),

    # Sales Prediction URLs
    path("sales/", views.sales_form, name="sales"),
    path("predictsales/", views.predict_sales, name="predictsales"),
]
