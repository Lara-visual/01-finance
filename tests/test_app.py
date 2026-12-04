from datetime import date

from conftest import login, make_transaction

from app import db
from app.models import Transaction, User


def test_login_and_logout(client, data):
    assert client.get("/login").status_code == 200

    response = login(client, "admin@example.com", "admin123")
    assert response.status_code == 200
    assert b"Admin" in response.data

    response = client.post("/logout", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_employee_cannot_edit_foreign_transaction(client, app, data):
    with app.app_context():
        admin = User.query.filter_by(role="admin").one()
        tx = make_transaction(
            created_by=admin.id,
            amount=1500,
            tx_type="expense",
            category_id=data["expense_id"],
            account_id=data["account_id"],
            note="Чужая для сотрудника операция",
            project_id=data["project_id"],
        )
        db.session.add(tx)
        db.session.commit()
        tx_id = tx.id

    login(client, "employee@example.com", "employee123")

    assert client.get(f"/transactions/{tx_id}/edit").status_code == 403

    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert "Чужая для сотрудника операция".encode("utf-8") not in dashboard.data


def test_add_expense_changes_dashboard(client, app, data):
    login(client, "admin@example.com", "admin123")
    assert "Тестовая аренда".encode("utf-8") not in client.get("/").data

    response = client.post(
        "/transactions/new",
        data={
            "date": date.today().isoformat(),
            "amount": "1500",
            "type": "expense",
            "account": str(data["account_id"]),
            "category": str(data["expense_id"]),
            "project": str(data["project_id"]),
            "note": "Тестовая аренда",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Операция добавлена".encode("utf-8") in response.data

    with app.app_context():
        tx = Transaction.query.filter_by(note="Тестовая аренда").one()
        assert float(tx.amount) == 1500.0
        assert tx.type == "expense"

    assert "Тестовая аренда".encode("utf-8") in client.get("/").data


def test_csv_export_has_bom(client, data):
    login(client, "admin@example.com", "admin123")

    response = client.get("/transactions/export.csv")
    assert response.status_code == 200
    assert response.data.startswith(b"\xef\xbb\xbf")

    text = response.data.decode("utf-8-sig")
    assert "Дата" in text
    assert "Статья" in text
    assert "Комментарий" in text
