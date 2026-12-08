"""
Tests for restocking API endpoints.
"""
import pytest


def _forecasts_by_sku(client):
    return {f["item_sku"]: f for f in client.get("/api/demand").json()}


class TestRestockEndpoints:
    """Test suite for restock-order endpoints."""

    def test_demand_forecasts_include_restock_fields(self, client):
        """Forecast records carry the cost, stock and lead time used for restocking."""
        data = client.get("/api/demand").json()
        assert len(data) > 0

        for forecast in data:
            assert isinstance(forecast["unit_cost"], (int, float))
            assert isinstance(forecast["current_stock"], int)
            assert isinstance(forecast["lead_time_days"], int)
            assert forecast["unit_cost"] > 0
            assert forecast["current_stock"] >= 0
            assert forecast["lead_time_days"] > 0

    def test_create_restock_order(self, client):
        """Test submitting a restock order."""
        forecasts = _forecasts_by_sku(client)
        skus = list(forecasts)[:2]
        payload = {"items": [{"sku": sku, "quantity": 5} for sku in skus]}

        response = client.post("/api/restock-orders", json=payload)
        assert response.status_code == 201

        order = response.json()
        assert order["order_number"].startswith("RST-")
        assert len(order["items"]) == 2
        assert "submitted_at" in order
        assert "expected_delivery" in order

    def test_restock_order_total_uses_server_prices(self, client):
        """Total cost is computed from forecast unit costs."""
        forecasts = _forecasts_by_sku(client)
        sku = next(iter(forecasts))
        quantity = 7

        order = client.post(
            "/api/restock-orders", json={"items": [{"sku": sku, "quantity": quantity}]}
        ).json()

        expected = quantity * forecasts[sku]["unit_cost"]
        assert abs(order["total_cost"] - expected) < 0.01
        assert abs(order["items"][0]["line_total"] - expected) < 0.01

    def test_restock_order_lead_time_is_longest_item(self, client):
        """Order lead time is the max lead time across its items."""
        forecasts = _forecasts_by_sku(client)
        skus = list(forecasts)
        payload = {"items": [{"sku": sku, "quantity": 1} for sku in skus]}

        order = client.post("/api/restock-orders", json=payload).json()

        expected = max(f["lead_time_days"] for f in forecasts.values())
        assert order["lead_time_days"] == expected

    def test_create_restock_order_empty_items(self, client):
        """An order with no items is rejected."""
        response = client.post("/api/restock-orders", json={"items": []})
        assert response.status_code == 400
        assert "detail" in response.json()

    def test_create_restock_order_unknown_sku(self, client):
        """An unknown SKU is rejected."""
        response = client.post(
            "/api/restock-orders", json={"items": [{"sku": "NOPE-000", "quantity": 1}]}
        )
        assert response.status_code == 400
        assert "unknown sku" in response.json()["detail"].lower()

    @pytest.mark.parametrize("quantity", [0, -3])
    def test_create_restock_order_invalid_quantity(self, client, quantity):
        """Zero and negative quantities are rejected."""
        sku = next(iter(_forecasts_by_sku(client)))
        response = client.post(
            "/api/restock-orders", json={"items": [{"sku": sku, "quantity": quantity}]}
        )
        assert response.status_code == 400

    def test_get_restock_orders_includes_submitted_order(self, client):
        """A submitted order appears in the list, newest first."""
        sku = next(iter(_forecasts_by_sku(client)))
        created = client.post(
            "/api/restock-orders", json={"items": [{"sku": sku, "quantity": 2}]}
        ).json()

        response = client.get("/api/restock-orders")
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, list)
        # Data is shared in memory across tests, so check by id rather than count.
        assert data[0]["id"] == created["id"]
