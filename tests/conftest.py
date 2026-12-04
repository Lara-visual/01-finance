import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app, db
from app.models import Account, Category, Project, Transaction, User


@pytest.fixture()
def app(tmp_path, monkeypatch):
    # Важно: URI нужно задать до create_app(), иначе движок SQLite уже будет
    # привязан к рабочей базе и тесты могут повредить демо-данные.
    db_file = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.delenv("FLASK_ENV", raising=False)

    app = create_app()
    app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
        SECRET_KEY="test-secret",
    )
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def data(app):
    with app.app_context():
        admin = User(name="Admin", email="admin@example.com", role="admin")
        admin.set_password("admin123")
        employee = User(name="Employee", email="employee@example.com", role="employee")
        employee.set_password("employee123")

        account = Account(name="Основной", is_default=True)
        income = Category(name="Продажи", type="income")
        expense = Category(name="Аренда", type="expense")
        project = Project(name="Сайт")

        db.session.add_all([admin, employee, account, income, expense, project])
        db.session.commit()

        return {
            "account_id": account.id,
            "income_id": income.id,
            "expense_id": expense.id,
            "project_id": project.id,
        }


def login(client, email, password):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )


def make_transaction(created_by, amount, tx_type, category_id, account_id, note, project_id=None):
    return Transaction(
        date=date.today(),
        amount=amount,
        type=tx_type,
        account_id=account_id,
        category_id=category_id,
        project_id=project_id,
        note=note,
        created_by=created_by,
    )
