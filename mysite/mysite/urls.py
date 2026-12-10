from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

from shopapp.views import order_receipt


urlpatterns = [
    path('admin/', admin.site.urls),
    path('shop/', include('shopapp.urls')),
    path('myauth/', include('myauth.urls')),
]

if settings.DEBUG:
    urlpatterns.append(
        path("media/orders/receipts/<path:filename>", order_receipt)
    )
    urlpatterns.extend(
        static(
            settings.MEDIA_URL + "products/",
            document_root=settings.MEDIA_ROOT / "products",
        )
    )
