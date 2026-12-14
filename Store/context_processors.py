from .models import Cart_Home_Page, Wishlist


def store_counts(request):
    cart_count = 0
    wishlist_count = 0
    if request.user.is_authenticated:
        cart_count = sum(
            Cart_Home_Page.objects.filter(user=request.user).values_list('quantity', flat=True)
        )
        wishlist_count = Wishlist.objects.filter(user=request.user).count()
    return {
        'nav_cart_count': cart_count,
        'nav_wishlist_count': wishlist_count,
    }
