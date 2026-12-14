from django.contrib import admin
from .models import (
    Product,
    Cart_Home_Page,
    Wishlist,
    Review,
    Coupon,
    Order,
    OrderItem,
    ContactMessage,
)

admin.site.register(Product)
admin.site.register(Cart_Home_Page)
admin.site.register(Wishlist)
admin.site.register(Review)
admin.site.register(Coupon)
admin.site.register(Order)
admin.site.register(OrderItem)
admin.site.register(ContactMessage)
