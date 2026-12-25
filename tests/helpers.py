from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.main import app


class Shopper:
    def __init__(self, client, diet="nonveg", city="Bengaluru", allergens=(), budget=None):
        body = {"diet": diet, "city": city, "allergens": list(allergens)}
        if budget:
            body["budget"] = budget
        self.client = client
        token = client.post("/api/eval/token", json=body).json()["token"]
        self.headers = {"Authorization": f"Bearer {token}"}

    def request(self, method, path, body=None, status=200):
        response = self.client.request(method, path, headers=self.headers, json=body)
        assert response.status_code == status, response.text
        return response.json()

    def cart(self):
        return self.request("GET", "/api/cart")

    def change(self, dish_id, quantity=None, operation="add", status=200, **restrictions):
        body = {"dish_id": dish_id, "operation": operation}
        if quantity is not None:
            body["quantity"] = quantity
        if restrictions:
            body["restrictions"] = restrictions
        return self.request("POST", "/api/cart/items", body, status)

    def limits(self, status=200, **limits):
        return self.request("PATCH", "/api/cart/limits", limits, status)

    def profile(self, **changes):
        return self.request("PATCH", "/api/profile", changes)


def quantities(cart):
    return {item["dish"]["id"]: item["quantity"] for item in cart["items"]}


def in_parallel(actions):
    with ThreadPoolExecutor(len(actions)) as pool:
        return [future.result() for future in [pool.submit(action) for action in actions]]


def status_of(user, method, path, body):
    return lambda: TestClient(app).request(method, path, headers=user.headers, json=body).status_code
