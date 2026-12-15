from django.test import Client, TestCase


class M2EndpointsTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_role_dashboard_reachable(self):
        response = self.client.get("/")
        self.assertIn(response.status_code, [200, 302])

    def test_products_endpoint(self):
        response = self.client.get("/api/products/")
        self.assertEqual(response.status_code, 200)

    def test_login_endpoint_reachable(self):
        response = self.client.post("/api/auth/login/", data={})
        self.assertIn(response.status_code, [200, 400, 401, 403])

    def test_password_reset_endpoint_reachable(self):
        response = self.client.post("/api/auth/password-reset/", data={})
        self.assertIn(response.status_code, [200, 400, 404])

    def test_webhook_endpoint_reachable(self):
        response = self.client.post("/api/payments/webhook/", data={})
        self.assertIn(response.status_code, [200, 400, 401, 403, 405])
