"""
Tests for task and purchase order API endpoints.

State is in-memory and shared across the test session, so each test creates the
records it needs and only asserts on those, never on global counts.
"""
import pytest


@pytest.fixture
def new_task(client):
    """Create a task via the API and return the response body."""
    response = client.post(
        "/api/tasks",
        json={"title": "Review stock levels", "priority": "high", "dueDate": "2025-12-31"},
    )
    assert response.status_code == 201
    return response.json()


class TestTasksEndpoints:
    """Test suite for /api/tasks (previously missing, caused a 404 on every page load)."""

    def test_get_tasks_returns_list(self, client):
        """Test that listing tasks succeeds and returns a list."""
        response = client.get("/api/tasks")
        assert response.status_code == 200
        assert isinstance(response.json(), list)

    def test_create_task(self, client):
        """Test creating a task returns the client's task shape."""
        response = client.post(
            "/api/tasks",
            json={"title": "  Order sensors  ", "priority": "low", "dueDate": "2025-11-01"},
        )
        assert response.status_code == 201

        task = response.json()
        assert task["title"] == "Order sensors"  # whitespace trimmed
        assert task["priority"] == "low"
        assert task["dueDate"] == "2025-11-01"
        assert task["status"] == "pending"
        # String ids must not collide with the client's numeric mock-task ids
        assert isinstance(task["id"], str)

    def test_create_task_blank_title(self, client):
        """Test that a blank title is rejected."""
        response = client.post(
            "/api/tasks", json={"title": "   ", "priority": "low", "dueDate": "2025-11-01"}
        )
        assert response.status_code == 400
        assert "detail" in response.json()

    def test_create_task_missing_due_date(self, client):
        """Test that a missing required field fails validation."""
        response = client.post("/api/tasks", json={"title": "No date"})
        assert response.status_code == 422

    def test_created_task_is_listed_newest_first(self, client, new_task):
        """Test that a created task appears first in the list."""
        tasks = client.get("/api/tasks").json()
        assert tasks[0]["id"] == new_task["id"]

    def test_toggle_task(self, client, new_task):
        """Test toggling flips pending <-> completed."""
        response = client.patch(f"/api/tasks/{new_task['id']}")
        assert response.status_code == 200
        assert response.json()["status"] == "completed"

        response = client.patch(f"/api/tasks/{new_task['id']}")
        assert response.json()["status"] == "pending"

    def test_toggle_nonexistent_task(self, client):
        """Test toggling an unknown task returns 404."""
        response = client.patch("/api/tasks/nonexistent-999")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_delete_task(self, client, new_task):
        """Test deleting removes the task."""
        response = client.delete(f"/api/tasks/{new_task['id']}")
        assert response.status_code == 200

        ids = [t["id"] for t in client.get("/api/tasks").json()]
        assert new_task["id"] not in ids

    def test_delete_nonexistent_task(self, client):
        """Test deleting an unknown task returns 404."""
        response = client.delete("/api/tasks/nonexistent-999")
        assert response.status_code == 404


class TestPurchaseOrderEndpoints:
    """Test suite for /api/purchase-orders (previously missing)."""

    @staticmethod
    def _po_payload(backlog_item_id):
        return {
            "backlog_item_id": backlog_item_id,
            "supplier_name": "Acme Components",
            "quantity": 350,
            "unit_cost": 12.5,
            "expected_delivery_date": "2025-12-20",
            "notes": "Rush",
        }

    def test_create_and_get_purchase_order(self, client):
        """Test creating a PO, then fetching it by backlog item and via /api/backlog."""
        # Pick a backlog item that does not have a PO yet (state persists in-process)
        backlog = client.get("/api/backlog").json()
        item = next((b for b in backlog if not b["has_purchase_order"]), None)
        if item is None:
            pytest.skip("All backlog items already have purchase orders")

        response = client.post("/api/purchase-orders", json=self._po_payload(item["id"]))
        assert response.status_code == 201
        po = response.json()
        assert po["backlog_item_id"] == item["id"]
        assert po["supplier_name"] == "Acme Components"
        assert po["status"] == "pending"
        assert po["quantity"] == 350

        fetched = client.get(f"/api/purchase-orders/{item['id']}")
        assert fetched.status_code == 200
        assert fetched.json()["id"] == po["id"]

        # The backlog list must now report the item as having a PO
        updated = {b["id"]: b for b in client.get("/api/backlog").json()}
        assert updated[item["id"]]["has_purchase_order"] is True

        # A second PO for the same backlog item is rejected
        duplicate = client.post("/api/purchase-orders", json=self._po_payload(item["id"]))
        assert duplicate.status_code == 400

    def test_create_purchase_order_unknown_backlog_item(self, client):
        """Test creating a PO for an unknown backlog item returns 404."""
        response = client.post("/api/purchase-orders", json=self._po_payload("nonexistent-999"))
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_create_purchase_order_invalid_quantity(self, client):
        """Test that a non-positive quantity is rejected."""
        backlog = client.get("/api/backlog").json()
        payload = self._po_payload(backlog[0]["id"])
        payload["quantity"] = 0
        response = client.post("/api/purchase-orders", json=payload)
        assert response.status_code == 400

    def test_get_nonexistent_purchase_order(self, client):
        """Test fetching a PO that does not exist returns 404."""
        response = client.get("/api/purchase-orders/nonexistent-999")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()
