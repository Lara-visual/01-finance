import random
from datetime import date, timedelta
from decimal import Decimal

import click
from flask.cli import with_appcontext

from . import db
from .models import Account, Category, Project, Transaction, User


def _month_start(value):
    return value.replace(day=1)


def _shift_month(value, months):
    month = value.month - 1 + months
    year = value.year + month // 12
    month = month % 12 + 1
    return date(year, month, 1)


def _add_months_items(month_start, today, accounts, categories, projects, users):
    items = [
        (3, "expense", 35000, "Аренда", None, "Основной счёт", "Аренда офиса за месяц"),
        (5, "income", 120000, "Проекты", "Сайт клиента", "Основной счёт", "Оплата по договору разработки"),
        (7, "expense", 18000, "Зарплата", "Сайт клиента", "Основной счёт", "Выплата подрядчику"),
        (9, "expense", 4500, "Реклама", "Продвижение", "Карта", "Рекламная кампания"),
        (12, "expense", 2800, "Сервисы", None, "Карта", "Подписки на сервисы"),
        (15, "expense", 6200, "Техника", "Внутренние", "Карта", "Канцелярия и техника"),
        (18, "income", 60000, "Абонементы", "Продвижение", "Основной счёт", "Абонентское обслуживание"),
        (20, "expense", 1500, "Транспорт", None, "Карта", "Такси и транспорт"),
        (22, "expense", 900, "Питание", None, "Карта", "Обеды в офисе"),
        (25, "expense", 7600, "Налоги", None, "Основной счёт", "Налоговые платежи"),
        (27, "expense", 3200, "Сервисы", "Внутренние", "Резервный", "Хостинг и домены"),
        (28, "income", 15000, "Прочие доходы", None, "Резервный", "Возврат по договору"),
    ]
    result = []
    for day, tx_type, amount, category, project, account, note in items:
        try:
            tx_date = date(month_start.year, month_start.month, day)
        except ValueError:
            continue
        if tx_date > today:
            continue
        result.append(
            {
                "date": tx_date,
                "type": tx_type,
                "amount": Decimal(amount),
                "category": categories[category],
                "project": projects[project] if project else None,
                "account": accounts[account],
                "note": note,
                "author": users["admin"] if tx_type == "income" else users["employee"],
            }
        )
    return result


@click.command("seed")
@click.option("--reset", is_flag=True, help="Удалить все данные и создать демо-набор заново.")
@with_appcontext
def seed_command(reset):
    """Заполнить базу демонстрационными данными за 3 месяца."""
    if reset:
        db.drop_all()
        db.create_all()
        click.echo("База очищена.")
    elif User.query.first():
        click.echo("Данные уже существуют. Запустите: flask seed --reset")
        return

    admin = User(name="Анна Смирнова", email="admin@example.com", role="admin")
    admin.set_password("admin123")
    employee = User(name="Игорь Петров", email="employee@example.com", role="employee")
    employee.set_password("employee123")
    db.session.add_all([admin, employee])
    db.session.flush()
    users = {"admin": admin, "employee": employee}

    accounts = {
        "Основной счёт": Account(name="Основной счёт", currency="₽", is_default=True),
        "Карта": Account(name="Карта", currency="₽"),
        "Резервный": Account(name="Резервный", currency="₽"),
    }
    db.session.add_all(accounts.values())
    db.session.flush()

    categories = {}
    category_seed = [
        ("Проекты", "income", "#0ea5e9"),
        ("Абонементы", "income", "#22c55e"),
        ("Прочие доходы", "income", "#84cc16"),
        ("Аренда", "expense", "#ef4444"),
        ("Зарплата", "expense", "#f97316"),
        ("Реклама", "expense", "#a855f7"),
        ("Сервисы", "expense", "#06b6d4"),
        ("Техника", "expense", "#64748b"),
        ("Транспорт", "expense", "#eab308"),
        ("Питание", "expense", "#ec4899"),
        ("Налоги", "expense", "#7c3aed"),
    ]
    for name, cat_type, color in category_seed:
        categories[name] = Category(name=name, type=cat_type, color=color, is_system=True)
    db.session.add_all(categories.values())
    db.session.flush()

    projects = {}
    project_seed = [
        ("Сайт клиента", "#6366f1", "active"),
        ("Продвижение", "#0ea5e9", "active"),
        ("Внутренние", "#94a3b8", "active"),
        ("Архив 2025", "#cbd5e1", "archived"),
    ]
    for name, color, status in project_seed:
        projects[name] = Project(name=name, color=color, status=status)
    db.session.add_all(projects.values())
    db.session.flush()

    today = date.today()
    months = [_shift_month(_month_start(today), -2), _shift_month(_month_start(today), -1), _month_start(today)]

    records = []
    for month_start in months:
        records.extend(
            _add_months_items(month_start, today, accounts, categories, projects, users)
        )

    rng = random.Random(42)
    small_categories = ["Транспорт", "Питание", "Сервисы", "Техника", "Реклама"]
    small_notes = [
        "Кофе для команды",
        "Проезд до клиента",
        "Мелкие расходы",
        "Оплата курьера",
        "Материалы для офиса",
        "Онлайн-сервис",
        "Такси на встречу",
        "Обед с подрядчиком",
        "Канцелярия",
        "Доставка документов",
    ]
    account_names = ["Карта", "Основной счёт", "Резервный"]
    project_names = [None, "Сайт клиента", "Продвижение", "Внутренние"]

    month_keys = {(m.year, m.month) for m in months}
    for offset in range(0, 92):
        current = today - timedelta(days=offset)
        if (current.year, current.month) not in month_keys:
            continue
        # 1–2 небольших расхода почти каждый день, чтобы дашборд был живым
        for _ in range(rng.choice([0, 1, 1, 2, 2])):
            category_name = rng.choice(small_categories)
            project_name = rng.choice(project_names)
            records.append(
                {
                    "date": current,
                    "type": "expense",
                    "amount": Decimal(rng.randrange(250, 4200)),
                    "category": categories[category_name],
                    "project": projects[project_name] if project_name and rng.random() > 0.35 else None,
                    "account": accounts[rng.choice(account_names)],
                    "note": rng.choice(small_notes),
                    "author": rng.choice([employee, admin]),
                }
            )

    # Пара свежих поступлений, чтобы в текущем месяце были и доходы
    for day_offset, amount, note in [
        (0, 18500, "Оплата консультации"),
        (0, 35000, "Оплата за поддержку"),
        (1, 24000, "Предоплата по проекту"),
    ]:
        current = today - timedelta(days=day_offset)
        if current.month == today.month:
            records.append(
                {
                    "date": current,
                    "type": "income",
                    "amount": Decimal(amount),
                    "category": categories["Проекты"],
                    "project": projects["Сайт клиента"],
                    "account": accounts["Основной счёт"],
                    "note": note,
                    "author": admin,
                }
            )

    # Гарантированные свежие расходы, чтобы дашборд текущего месяца не был пустым
    recent_expenses = [
        (0, 1200, "Транспорт", "Такси на встречу", "Карта"),
        (0, 2400, "Питание", "Обед с клиентом", "Карта"),
        (1, 3800, "Сервисы", "Оплата хостинга", "Основной счёт"),
        (1, 650, "Транспорт", "Метро и такси", "Карта"),
        (2, 5200, "Техника", "Кабель и аксессуары", "Карта"),
        (2, 1900, "Питание", "Кофе для команды", "Карта"),
        (3, 2700, "Реклама", "Продвижение поста", "Карта"),
        (4, 4100, "Сервисы", "Онлайн-сервис", "Резервный"),
        (5, 1100, "Транспорт", "Доставка документов", "Карта"),
    ]
    for day_offset, amount, category_name, note, account_name in recent_expenses:
        records.append(
            {
                "date": today - timedelta(days=day_offset),
                "type": "expense",
                "amount": Decimal(amount),
                "category": categories[category_name],
                "project": None,
                "account": accounts[account_name],
                "note": note,
                "author": employee,
            }
        )

    records.sort(key=lambda item: item["date"])

    for item in records:
        db.session.add(
            Transaction(
                date=item["date"],
                amount=item["amount"],
                type=item["type"],
                account_id=item["account"].id,
                category_id=item["category"].id,
                project_id=item["project"].id if item["project"] else None,
                note=item["note"],
                created_by=item["author"].id,
            )
        )

    db.session.commit()
    click.echo(f"Готово: {len(records)} операций за 3 месяца.")
    click.echo("Админ:    admin@example.com / admin123")
    click.echo("Сотрудник: employee@example.com / employee123")


def ensure_demo_data():
    """Создать демо-пользователей и демонстрационные данные, если их ещё нет.
    Идемпотентно: существующие данные не удаляются и не перезаписываются."""
    # 1. Пользователи — создаём только отсутствующих
    admin = User.query.filter_by(email="admin@example.com").first()
    if not admin:
        admin = User(name="Анна Смирнова", email="admin@example.com", role="admin")
        admin.set_password("admin123")
        db.session.add(admin)
        db.session.flush()

    employee = User.query.filter_by(email="employee@example.com").first()
    if not employee:
        employee = User(name="Игорь Петров", email="employee@example.com", role="employee")
        employee.set_password("employee123")
        db.session.add(employee)
        db.session.flush()

    # Если транзакции уже есть — демо-данные заполнены, ничего не делаем
    if Transaction.query.first():
        db.session.commit()
        return

    users = {"admin": admin, "employee": employee}

    # 2. Счета
    accounts = {}
    for name, currency, is_default in [
        ("Основной счёт", "₽", True),
        ("Карта", "₽", False),
        ("Резервный", "₽", False),
    ]:
        acc = Account.query.filter_by(name=name).first()
        if not acc:
            acc = Account(name=name, currency=currency, is_default=is_default)
            db.session.add(acc)
            db.session.flush()
        accounts[name] = acc

    # 3. Категории
    categories = {}
    for name, cat_type, color in [
        ("Проекты", "income", "#0ea5e9"),
        ("Абонементы", "income", "#22c55e"),
        ("Прочие доходы", "income", "#84cc16"),
        ("Аренда", "expense", "#ef4444"),
        ("Зарплата", "expense", "#f97316"),
        ("Реклама", "expense", "#a855f7"),
        ("Сервисы", "expense", "#06b6d4"),
        ("Техника", "expense", "#64748b"),
        ("Транспорт", "expense", "#eab308"),
        ("Питание", "expense", "#ec4899"),
        ("Налоги", "expense", "#7c3aed"),
    ]:
        cat = Category.query.filter_by(name=name).first()
        if not cat:
            cat = Category(name=name, type=cat_type, color=color, is_system=True)
            db.session.add(cat)
            db.session.flush()
        categories[name] = cat

    # 4. Проекты
    projects = {}
    for name, color, status in [
        ("Сайт клиента", "#6366f1", "active"),
        ("Продвижение", "#0ea5e9", "active"),
        ("Внутренние", "#94a3b8", "active"),
        ("Архив 2025", "#cbd5e1", "archived"),
    ]:
        proj = Project.query.filter_by(name=name).first()
        if not proj:
            proj = Project(name=name, color=color, status=status)
            db.session.add(proj)
            db.session.flush()
        projects[name] = proj

    # 5. Транзакции (аналогично команде seed, но без удаления существующих)
    def _month_start(value):
        return value.replace(day=1)

    def _shift_month(value, months):
        month = value.month - 1 + months
        year = value.year + month // 12
        month = month % 12 + 1
        return date(year, month, 1)

    today = date.today()
    months = [_shift_month(_month_start(today), -2), _shift_month(_month_start(today), -1), _month_start(today)]

    records = []
    for month_start in months:
        for day, tx_type, amount, category, project, account, note in [
            (3, "expense", 35000, "Аренда", None, "Основной счёт", "Аренда офиса за месяц"),
            (5, "income", 120000, "Проекты", "Сайт клиента", "Основной счёт", "Оплата по договору разработки"),
            (7, "expense", 18000, "Зарплата", "Сайт клиента", "Основной счёт", "Выплата подрядчику"),
            (9, "expense", 4500, "Реклама", "Продвижение", "Карта", "Рекламная кампания"),
            (12, "expense", 2800, "Сервисы", None, "Карта", "Подписки на сервисы"),
            (15, "expense", 6200, "Техника", "Внутренние", "Карта", "Канцелярия и техника"),
            (18, "income", 60000, "Абонементы", "Продвижение", "Основной счёт", "Абонентское обслуживание"),
            (20, "expense", 1500, "Транспорт", None, "Карта", "Такси и транспорт"),
            (22, "expense", 900, "Питание", None, "Карта", "Обеды в офисе"),
            (25, "expense", 7600, "Налоги", None, "Основной счёт", "Налоговые платежи"),
            (27, "expense", 3200, "Сервисы", "Внутренние", "Резервный", "Хостинг и домены"),
            (28, "income", 15000, "Прочие доходы", None, "Резервный", "Возврат по договору"),
        ]:
            try:
                tx_date = date(month_start.year, month_start.month, day)
            except ValueError:
                continue
            if tx_date > today:
                continue
            records.append({
                "date": tx_date,
                "type": tx_type,
                "amount": Decimal(amount),
                "category": categories[category],
                "project": projects[project] if project else None,
                "account": accounts[account],
                "note": note,
                "author": users["admin"] if tx_type == "income" else users["employee"],
            })

    rng = random.Random(42)
    small_categories = ["Транспорт", "Питание", "Сервисы", "Техника", "Реклама"]
    small_notes = [
        "Кофе для команды", "Проезд до клиента", "Мелкие расходы",
        "Оплата курьера", "Материалы для офиса", "Онлайн-сервис",
        "Такси на встречу", "Обед с подрядчиком", "Канцелярия",
        "Доставка документов",
    ]
    account_names = ["Карта", "Основной счёт", "Резервный"]
    project_names = [None, "Сайт клиента", "Продвижение", "Внутренние"]

    month_keys = {(m.year, m.month) for m in months}
    for offset in range(0, 92):
        current = today - timedelta(days=offset)
        if (current.year, current.month) not in month_keys:
            continue
        for _ in range(rng.choice([0, 1, 1, 2, 2])):
            category_name = rng.choice(small_categories)
            project_name = rng.choice(project_names)
            records.append({
                "date": current,
                "type": "expense",
                "amount": Decimal(rng.randrange(250, 4200)),
                "category": categories[category_name],
                "project": projects[project_name] if project_name and rng.random() > 0.35 else None,
                "account": accounts[rng.choice(account_names)],
                "note": rng.choice(small_notes),
                "author": rng.choice([employee, admin]),
            })

    for day_offset, amount, note in [
        (0, 18500, "Оплата консультации"),
        (0, 35000, "Оплата за поддержку"),
        (1, 24000, "Предоплата по проекту"),
    ]:
        current = today - timedelta(days=day_offset)
        if current.month == today.month:
            records.append({
                "date": current,
                "type": "income",
                "amount": Decimal(amount),
                "category": categories["Проекты"],
                "project": projects["Сайт клиента"],
                "account": accounts["Основной счёт"],
                "note": note,
                "author": admin,
            })

    recent_expenses = [
        (0, 1200, "Транспорт", "Такси на встречу", "Карта"),
        (0, 2400, "Питание", "Обед с клиентом", "Карта"),
        (1, 3800, "Сервисы", "Оплата хостинга", "Основной счёт"),
        (1, 650, "Транспорт", "Метро и такси", "Карта"),
        (2, 5200, "Техника", "Кабель и аксессуары", "Карта"),
        (2, 1900, "Питание", "Кофе для команды", "Карта"),
        (3, 2700, "Реклама", "Продвижение поста", "Карта"),
        (4, 4100, "Сервисы", "Онлайн-сервис", "Резервный"),
        (5, 1100, "Транспорт", "Доставка документов", "Карта"),
    ]
    for day_offset, amount, category_name, note, account_name in recent_expenses:
        records.append({
            "date": today - timedelta(days=day_offset),
            "type": "expense",
            "amount": Decimal(amount),
            "category": categories[category_name],
            "project": None,
            "account": accounts[account_name],
            "note": note,
            "author": employee,
        })

    records.sort(key=lambda item: item["date"])

    for item in records:
        db.session.add(Transaction(
            date=item["date"],
            amount=item["amount"],
            type=item["type"],
            account_id=item["account"].id,
            category_id=item["category"].id,
            project_id=item["project"].id if item["project"] else None,
            note=item["note"],
            created_by=item["author"].id,
        ))

    db.session.commit()
