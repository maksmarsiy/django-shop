from string import ascii_letters
from random import choices
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.core.files.base import ContentFile
from django.http import Http404
from django.test import RequestFactory, TestCase
from django.urls import reverse

from shopapp.models import Order, Product
from shopapp.views import order_receipt


class ProductCreateViewTestCase(TestCase):
    def setUp(self) -> None:
        self.product_name = "".join(choices(ascii_letters, k=10))
        user = User.objects.create_user(username="catalog-editor")
        user.user_permissions.add(Permission.objects.get(codename="add_product"))
        self.client.force_login(user)

    def test_create_product(self):
        response = self.client.post(
            reverse('shopapp:product_create'),
            {

                "name": self.product_name,
                "price": "123.45",
                "description": "product description",
                "discount": 10,
            }
        )
        self.assertRedirects(response, reverse('shopapp:products_list'))
        self.assertTrue(
            Product.objects.filter(name=self.product_name).exists()
        )


class ProductDetailsTestCase(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.product = Product.objects.create(name="Best Product")

    def test_get_product(self):
        response = self.client.get(
            reverse(
                'shopapp:product_details',
                kwargs={"pk": self.product.pk},
            ),
        )
        self.assertEqual(response.status_code, 200)

    def test_get_product_and_check_links(self):
        response = self.client.get(
            reverse(
                'shopapp:product_details',
                kwargs={"pk": self.product.pk},
            ),
        )
        self.assertContains(response, self.product.name)


class ProductsListTestCase(TestCase):
    fixtures = [
        'products-fixture.json',
    ]

    def test_products(self):
        response = self.client.get(reverse('shopapp:products_list'))
        self.assertQuerySetEqual(
            Product.objects.filter(archived=False).all(),
            values=(p.pk for p in response.context['products']),
            transform=lambda p: p.pk,
        )
        self.assertTemplateUsed(response, 'shopapp/products-list.html')


class OrdersListViewTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username='customer')
        cls.own_order = Order.objects.create(user=cls.user, delivery_address="Own address")
        other_user = User.objects.create_user(username="other-customer")
        cls.other_order = Order.objects.create(user=other_user, delivery_address="Other address")

    def setUp(self):
        self.client.force_login(self.user)

    def test_orders_view(self):
        response = self.client.get(reverse('shopapp:orders_list'))
        self.assertContains(response, "Own address")
        self.assertNotContains(response, "Other address")

    def test_order_details_require_ownership_or_view_permission(self):
        own_url = reverse("shopapp:order_details", args=[self.own_order.pk])
        other_url = reverse("shopapp:order_details", args=[self.other_order.pk])
        self.assertEqual(self.client.get(own_url).status_code, 200)
        self.assertEqual(self.client.get(other_url).status_code, 404)
        self.user.user_permissions.add(Permission.objects.get(codename="view_order"))
        self.assertContains(self.client.get(other_url), "Other address")
        self.assertContains(self.client.get(reverse("shopapp:orders_list")), "Other address")

    def test_orders_view_not_authenticated(self):
        self.client.logout()
        response = self.client.get(reverse('shopapp:orders_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn(str(settings.LOGIN_URL), response.url)

    def test_receipt_requires_ownership_or_view_permission(self):
        order = self.other_order
        request = RequestFactory().get("/media/orders/receipts/receipt.pdf")
        request.user = self.user
        with TemporaryDirectory() as media_root, self.settings(MEDIA_ROOT=media_root):
            order.receipt.save("receipt.pdf", ContentFile(b"receipt"))
            with self.assertRaises(Http404):
                order_receipt(request, "receipt.pdf")

            request.user = order.user
            response = order_receipt(request, "receipt.pdf")
            try:
                self.assertEqual(b"".join(response.streaming_content), b"receipt")
                self.assertIn("attachment", response["Content-Disposition"])
            finally:
                response.close()


class ProductsExportViewTestCase(TestCase):
    fixtures = [
        'products-fixture.json',
    ]

    def test_get_products_view(self):
        user = User.objects.create_user(username="exporter")
        user.user_permissions.add(Permission.objects.get(codename="view_product"))
        self.client.force_login(user)
        response = self.client.get(reverse('shopapp:products-export'))
        self.assertEqual(response.status_code, 200)
        products = Product.objects.order_by('pk').all()
        expected_data = [
            {
                "pk": product.pk,
                "name": product.name,
                "price": str(product.price),
                "archived": product.archived,
            }
            for product in products
        ]
        products_data = response.json()
        self.assertEqual(
            products_data["products"],
            expected_data,
        )


class ShopPermissionsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="staff", is_staff=True)
        cls.product = Product.objects.create(name="Monitor")

    def test_public_reads_and_protected_writes_and_exports(self):
        api_list = reverse("shopapp:product-list")
        api_detail = reverse("shopapp:product-detail", args=[self.product.pk])
        self.assertEqual(self.client.get(api_list).status_code, 200)
        self.assertEqual(self.client.get(api_detail).status_code, 200)
        self.assertEqual(self.client.post(reverse("shopapp:product_create")).status_code, 302)

        self.client.force_login(self.user)
        requests = [
            (self.client.post, api_list),
            (self.client.patch, api_detail),
            (self.client.delete, api_detail),
            (self.client.post, reverse("shopapp:product_create")),
            (self.client.post, reverse("shopapp:product_update", args=[self.product.pk])),
            (self.client.post, reverse("shopapp:product_delete", args=[self.product.pk])),
            (self.client.post, reverse("shopapp:product-upload-csv")),
            (self.client.post, reverse("admin:import_products_csv")),
            (self.client.get, reverse("shopapp:product-download-csv")),
            (self.client.get, reverse("shopapp:products-export")),
        ]
        for request, url in requests:
            with self.subTest(url=url, method=request.__name__):
                self.assertEqual(request(url).status_code, 403)

    def test_api_checks_the_permission_for_each_operation(self):
        api_list = reverse("shopapp:product-list")
        api_detail = reverse("shopapp:product-detail", args=[self.product.pk])
        self.client.force_login(self.user)
        self.user.user_permissions.add(Permission.objects.get(codename="add_product"))
        self.assertEqual(self.client.post(api_list, {"name": "Keyboard"}).status_code, 201)
        self.assertEqual(self.client.patch(api_detail, {"name": "Display"}).status_code, 403)
        self.user.user_permissions.add(Permission.objects.get(codename="change_product"))
        self.assertEqual(
            self.client.patch(api_detail, '{"name":"Display"}', content_type="application/json").status_code,
            200,
        )
        self.assertEqual(self.client.delete(api_detail).status_code, 403)
        self.user.user_permissions.add(Permission.objects.get(codename="delete_product"))
        self.assertEqual(self.client.delete(api_detail).status_code, 204)

    def test_csv_export_with_view_permission(self):
        self.user.user_permissions.add(Permission.objects.get(codename="view_product"))
        self.client.force_login(self.user)
        response = self.client.get(reverse("shopapp:product-download-csv"))
        self.assertContains(response, "Monitor")
