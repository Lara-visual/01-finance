import csv
import io
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from . import db
from .models import Account, Category, Project, Transaction, User

main_bp = Blueprint("main", __name__)

PAGE_SIZE = 15


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)

    return wrapper


def _parse_date(raw):
    if not raw:
        return None
    try:
        return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    except (ValueError, AttributeError):
        return None


def _parse_int(raw):
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _parse_amount(raw):
    raw = (raw or "").replace(" ", "").replace(",", ".")
    if not raw:
        return None
    try:
        value = Decimal(raw)
    except (InvalidOperation, TypeError):
        return None
    if value <= 0:
        return None
    return value.quantize(Decimal("0.01"))


def _visible_transactions():
    query = Transaction.query
    if not current_user.is_admin:
        query = query.filter(Transaction.created_by == current_user.id)
    return query


def _preset_period(name):
    today = date.today()
    if name == "prev_month":
        first = today.replace(day=1)
        last = first - timedelta(days=1)
        return last.replace(day=1), last
    if name == "quarter":
        start_month = ((today.month - 1) // 3) * 3 + 1
        return date(today.year, start_month, 1), today
    if name == "year":
        return date(today.year, 1, 1), today
    if name == "all":
        earliest = db.session.query(func.min(Transaction.date)).scalar()
        return earliest or today, today
    return today.replace(day=1), today


def _dashboard_period():
    preset = request.args.get("period", "month")
    date_from = _parse_date(request.args.get("from"))
    date_to = _parse_date(request.args.get("to"))
    if date_from or date_to:
        date_from = date_from or date(2000, 1, 1)
        date_to = date_to or date.today()
        if date_from > date_to:
            date_from, date_to = date_to, date_from
        return date_from, date_to, "custom"
    date_from, date_to = _preset_period(preset)
    return date_from, date_to, preset


def _filters():
    result = {}
    for key in ("from", "to", "type", "account", "category", "project", "employee", "q"):
        value = (request.args.get(key) or "").strip()
        if value:
            result[key] = value
    return result


def _apply_filters(query):
    args = request.args

    date_from = _parse_date(args.get("from"))
    date_to = _parse_date(args.get("to"))
    if date_from:
        query = query.filter(Transaction.date >= date_from)
    if date_to:
        query = query.filter(Transaction.date <= date_to)

    tx_type = args.get("type")
    if tx_type in ("income", "expense"):
        query = query.filter(Transaction.type == tx_type)

    account_id = _parse_int(args.get("account"))
    if account_id:
        query = query.filter(Transaction.account_id == account_id)

    category_id = _parse_int(args.get("category"))
    if category_id:
        query = query.filter(Transaction.category_id == category_id)

    project_id = _parse_int(args.get("project"))
    if project_id:
        query = query.filter(Transaction.project_id == project_id)

    if current_user.is_admin:
        employee_id = _parse_int(args.get("employee"))
        if employee_id:
            query = query.filter(Transaction.created_by == employee_id)

    term = (args.get("q") or "").strip()
    if term:
        like = f"%{term}%"
        query = query.join(Category, Transaction.category_id == Category.id).filter(
            or_(Transaction.note.ilike(like), Category.name.ilike(like))
        )

    return query


def _taxonomy():
    return {
        "accounts": Account.query.order_by(Account.name).all(),
        "categories": Category.query.order_by(Category.type.desc(), Category.name).all(),
        "projects": Project.query.order_by(Project.name).all(),
        "users": User.query.order_by(User.name).all(),
    }


def _csv_response(filename, header, rows):
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(header)
    writer.writerows(rows)
    return Response(
        buffer.getvalue(),
        content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _fmt_amount(value):
    return f"{Decimal(value or 0):.2f}".replace(".", ",")


def _build_chart(buckets):
    width, height, pad = 720, 190, 14
    peak = max([max(b["income"], b["expense"]) for b in buckets] or [0]) or 1
    count = len(buckets)

    def points(key):
        parts = []
        for index, bucket in enumerate(buckets):
            x = pad + (width - 2 * pad) * index / (count - 1 if count > 1 else 1)
            y = height - pad - (height - 2 * pad) * bucket[key] / peak
            parts.append(f"{x:.1f},{y:.1f}")
        return " ".join(parts)

    def area(key):
        line = points(key)
        if not line:
            return ""
        first_x = pad
        last_x = width - pad if count > 1 else pad
        base = height - pad
        return f"M{first_x},{base} L{line.replace(' ', ' L')} L{last_x},{base} Z"

    return {
        "width": width,
        "height": height,
        "pad": pad,
        "income": points("income"),
        "expense": points("expense"),
        "income_area": area("income"),
        "expense_area": area("expense"),
        "labels": [buckets[0]["label"], buckets[len(buckets) // 2]["label"], buckets[-1]["label"]]
        if buckets
        else ["", "", ""],
    }


def _daily_buckets(date_from, date_to, transactions):
    days = (date_to - date_from).days + 1
    buckets = []
    index = {}

    if days <= 62:
        cursor = date_from
        while cursor <= date_to:
            item = {
                "key": cursor,
                "label": cursor.strftime("%d.%m"),
                "income": Decimal("0"),
                "expense": Decimal("0"),
            }
            buckets.append(item)
            index[cursor] = item
            cursor += timedelta(days=1)
        for tx in transactions:
            item = index.get(tx.date)
            if item:
                item[tx.type] += Decimal(tx.amount or 0)
    else:
        cursor = date_from.replace(day=1)
        while cursor <= date_to:
            item = {
                "key": cursor,
                "label": cursor.strftime("%m.%Y"),
                "income": Decimal("0"),
                "expense": Decimal("0"),
            }
            buckets.append(item)
            index[(cursor.year, cursor.month)] = item
            cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        for tx in transactions:
            item = index.get((tx.date.year, tx.date.month))
            if item:
                item[tx.type] += Decimal(tx.amount or 0)

    return buckets


def _transaction_form_data(tx=None):
    if tx:
        return {
            "date": tx.date.isoformat(),
            "amount": f"{Decimal(tx.amount):.2f}",
            "type": tx.type,
            "account": str(tx.account_id),
            "category": str(tx.category_id),
            "project": str(tx.project_id or ""),
            "note": tx.note or "",
        }
    default_account = Account.query.filter_by(is_default=True).first() or Account.query.first()
    return {
        "date": request.args.get("date") or date.today().isoformat(),
        "amount": "",
        "type": request.args.get("type") if request.args.get("type") in ("income", "expense") else "expense",
        "account": str(default_account.id) if default_account else "",
        "category": "",
        "project": "",
        "note": "",
    }


def _validate_transaction(form):
    errors = []
    tx_date = _parse_date(form.get("date"))
    amount = _parse_amount(form.get("amount"))
    tx_type = form.get("type")
    account_id = _parse_int(form.get("account"))
    category_id = _parse_int(form.get("category"))
    project_id = _parse_int(form.get("project"))

    if not tx_date:
        errors.append("Укажите корректную дату операции.")
    if amount is None:
        errors.append("Сумма должна быть больше нуля.")
    if tx_type not in ("income", "expense"):
        errors.append("Выберите тип операции.")
    account = db.session.get(Account, account_id) if account_id else None
    if not account:
        errors.append("Выберите счёт.")
    category = db.session.get(Category, category_id) if category_id else None
    if not category:
        errors.append("Выберите статью.")
    elif tx_type in ("income", "expense") and category.type != tx_type:
        errors.append("Тип статьи не совпадает с типом операции.")
    project = db.session.get(Project, project_id) if project_id else None
    if project_id and not project:
        errors.append("Проект не найден.")

    note = (form.get("note") or "").strip()
    if len(note) > 500:
        errors.append("Комментарий не должен превышать 500 символов.")

    if errors:
        return None, errors

    return {
        "date": tx_date,
        "amount": amount,
        "type": tx_type,
        "account_id": account.id,
        "category_id": category.id,
        "project_id": project.id if project else None,
        "note": note,
    }, []


# ---------------------------------------------------------------------------
# dashboard
# ---------------------------------------------------------------------------

@main_bp.route("/")
@login_required
def dashboard():
    date_from, date_to, preset = _dashboard_period()
    transactions = (
        _visible_transactions()
        .filter(Transaction.date >= date_from, Transaction.date <= date_to)
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .all()
    )

    income = sum((Decimal(tx.amount) for tx in transactions if tx.type == "income"), Decimal("0"))
    expense = sum((Decimal(tx.amount) for tx in transactions if tx.type == "expense"), Decimal("0"))
    balance = income - expense

    expense_by_category = {}
    for tx in transactions:
        if tx.type != "expense":
            continue
        name = tx.category.name if tx.category else "Без статьи"
        color = tx.category.color if tx.category else "#94a3b8"
        item = expense_by_category.setdefault(name, {"name": name, "color": color, "amount": Decimal("0")})
        item["amount"] += Decimal(tx.amount)
    category_rows = sorted(expense_by_category.values(), key=lambda row: row["amount"], reverse=True)
    for row in category_rows:
        row["pct"] = float(row["amount"] / expense * 100) if expense else 0

    buckets = _daily_buckets(date_from, date_to, transactions)
    chart = _build_chart(buckets)

    account_balances = []
    raw_balances = (
        _visible_transactions()
        .with_entities(
            Transaction.account_id,
            Transaction.type,
            func.coalesce(func.sum(Transaction.amount), 0),
        )
        .group_by(Transaction.account_id, Transaction.type)
        .all()
    )
    balance_map = {}
    for account_id, tx_type, total in raw_balances:
        balance_map.setdefault(account_id, Decimal("0"))
        balance_map[account_id] += Decimal(total) if tx_type == "income" else -Decimal(total)
    for account in Account.query.order_by(Account.name).all():
        if account.id in balance_map:
            account_balances.append({"name": account.name, "amount": balance_map[account.id]})

    return render_template(
        "dashboard.html",
        date_from=date_from,
        date_to=date_to,
        preset=preset,
        income=income,
        expense=expense,
        balance=balance,
        category_rows=category_rows,
        chart=chart,
        buckets=buckets,
        recent=transactions[:8],
        account_balances=account_balances,
        tx_count=len(transactions),
    )


# ---------------------------------------------------------------------------
# transactions
# ---------------------------------------------------------------------------

@main_bp.route("/transactions")
@login_required
def transactions():
    query = _apply_filters(_visible_transactions()).order_by(
        Transaction.date.desc(), Transaction.id.desc()
    )
    page = _parse_int(request.args.get("page")) or 1
    pagination = query.paginate(page=page, per_page=PAGE_SIZE, error_out=False)

    totals = {"income": Decimal("0"), "expense": Decimal("0")}
    for tx in query.all():
        totals[tx.type] += Decimal(tx.amount)

    return render_template(
        "transactions.html",
        pagination=pagination,
        transactions=pagination.items,
        filters=_filters(),
        totals=totals,
        **_taxonomy(),
    )


@main_bp.route("/transactions/new", methods=["GET", "POST"])
@login_required
def transaction_new():
    form_data = _transaction_form_data()

    if request.method == "POST":
        form_data.update({key: request.form.get(key, "") for key in form_data})
        data, errors = _validate_transaction(form_data)
        if errors:
            for error in errors:
                flash(error, "error")
        else:
            tx = Transaction(**data, created_by=current_user.id)
            db.session.add(tx)
            db.session.commit()
            flash("Операция добавлена.", "success")
            return redirect(url_for("main.transactions"))

    return render_template(
        "transaction_form.html",
        form=form_data,
        mode="new",
        transaction=None,
        **_taxonomy(),
    )


@main_bp.route("/transactions/<int:tx_id>/edit", methods=["GET", "POST"])
@login_required
def transaction_edit(tx_id):
    tx = db.session.get(Transaction, tx_id)
    if not tx:
        abort(404)
    if not current_user.is_admin and tx.created_by != current_user.id:
        abort(403)

    form_data = _transaction_form_data(tx)

    if request.method == "POST":
        form_data.update({key: request.form.get(key, "") for key in form_data})
        data, errors = _validate_transaction(form_data)
        if errors:
            for error in errors:
                flash(error, "error")
        else:
            for key, value in data.items():
                setattr(tx, key, value)
            db.session.commit()
            flash("Изменения сохранены.", "success")
            return redirect(url_for("main.transactions"))

    return render_template(
        "transaction_form.html",
        form=form_data,
        mode="edit",
        transaction=tx,
        **_taxonomy(),
    )


@main_bp.route("/transactions/<int:tx_id>/delete", methods=["POST"])
@login_required
def transaction_delete(tx_id):
    tx = db.session.get(Transaction, tx_id)
    if not tx:
        abort(404)
    if not current_user.is_admin and tx.created_by != current_user.id:
        abort(403)
    db.session.delete(tx)
    db.session.commit()
    flash("Операция удалена.", "info")
    return redirect(url_for("main.transactions"))


@main_bp.route("/transactions/export.csv")
@login_required
def transactions_export():
    rows = _apply_filters(_visible_transactions()).order_by(
        Transaction.date.desc(), Transaction.id.desc()
    ).all()
    body = []
    for tx in rows:
        body.append(
            [
                tx.date.strftime("%d.%m.%Y"),
                "Доход" if tx.type == "income" else "Расход",
                _fmt_amount(tx.amount),
                tx.account.name if tx.account else "",
                tx.category.name if tx.category else "",
                tx.project.name if tx.project else "",
                tx.note or "",
                tx.author.name if tx.author else "",
            ]
        )
    return _csv_response(
        f"operations-{date.today().isoformat()}.csv",
        ["Дата", "Тип", "Сумма", "Счёт", "Статья", "Проект", "Комментарий", "Автор"],
        body,
    )


# ---------------------------------------------------------------------------
# directories
# ---------------------------------------------------------------------------

def _directory_state():
    entity = request.args.get("edit", "")
    edit_id = _parse_int(request.args.get("id"))
    state = {"entity": "", "item": None}
    if entity not in ("account", "category", "project") or not edit_id:
        return state
    model = {"account": Account, "category": Category, "project": Project}[entity]
    item = db.session.get(model, edit_id)
    if item:
        state = {"entity": entity, "item": item}
    return state


@main_bp.route("/directories", methods=["GET", "POST"])
@admin_required
def directories():
    if request.method == "POST":
        entity = request.form.get("entity")
        action = request.form.get("action")
        item_id = _parse_int(request.form.get("id"))
        name = (request.form.get("name") or "").strip()

        try:
            if action == "create":
                if not name:
                    raise ValueError("Название не может быть пустым.")
                if entity == "account":
                    make_default = bool(request.form.get("is_default"))
                    if make_default:
                        Account.query.update({Account.is_default: False})
                    db.session.add(
                        Account(
                            name=name,
                            currency=(request.form.get("currency") or "₽").strip() or "₽",
                            is_default=make_default,
                        )
                    )
                    db.session.commit()
                    flash("Счёт добавлен.", "success")
                elif entity == "category":
                    cat_type = request.form.get("type")
                    if cat_type not in ("income", "expense"):
                        raise ValueError("Выберите тип статьи.")
                    db.session.add(
                        Category(
                            name=name,
                            type=cat_type,
                            color=request.form.get("color") or "#14b8a6",
                        )
                    )
                    db.session.commit()
                    flash("Статья добавлена.", "success")
                elif entity == "project":
                    db.session.add(
                        Project(
                            name=name,
                            color=request.form.get("color") or "#6366f1",
                            status=request.form.get("status") or "active",
                        )
                    )
                    db.session.commit()
                    flash("Проект добавлен.", "success")
                else:
                    raise ValueError("Неизвестный справочник.")

            elif action == "update":
                model = {"account": Account, "category": Category, "project": Project}.get(entity)
                if not model:
                    raise ValueError("Неизвестный справочник.")
                item = db.session.get(model, item_id)
                if not item:
                    raise ValueError("Запись не найдена.")
                if not name:
                    raise ValueError("Название не может быть пустым.")
                item.name = name
                if entity == "account":
                    item.currency = (request.form.get("currency") or "₽").strip() or "₽"
                    if request.form.get("is_default"):
                        Account.query.update({Account.is_default: False})
                        item.is_default = True
                elif entity == "category":
                    cat_type = request.form.get("type")
                    if cat_type not in ("income", "expense"):
                        raise ValueError("Выберите тип статьи.")
                    if item.transactions.count() and item.type != cat_type:
                        raise ValueError("Нельзя менять тип статьи, у которой уже есть операции.")
                    item.type = cat_type
                    item.color = request.form.get("color") or item.color
                elif entity == "project":
                    item.color = request.form.get("color") or item.color
                    item.status = request.form.get("status") or item.status
                db.session.commit()
                flash("Изменения сохранены.", "success")

            elif action == "delete":
                model = {"account": Account, "category": Category, "project": Project}.get(entity)
                if not model:
                    raise ValueError("Неизвестный справочник.")
                item = db.session.get(model, item_id)
                if not item:
                    raise ValueError("Запись не найдена.")
                if item.transactions.count():
                    raise ValueError("Нельзя удалить запись: она используется в операциях.")
                if entity == "account" and Account.query.count() <= 1:
                    raise ValueError("Нельзя удалить последний счёт.")
                db.session.delete(item)
                db.session.commit()
                flash("Запись удалена.", "info")
            else:
                raise ValueError("Неизвестное действие.")

        except ValueError as error:
            db.session.rollback()
            flash(str(error), "error")

        return redirect(url_for("main.directories"))

    return render_template(
        "directories.html",
        state=_directory_state(),
        **_taxonomy(),
    )


# ---------------------------------------------------------------------------
# reports
# ---------------------------------------------------------------------------

def _report_data(group):
    date_from, date_to, preset = _dashboard_period()
    transactions = (
        _apply_filters(_visible_transactions())
        .filter(Transaction.date >= date_from, Transaction.date <= date_to)
        .all()
    )

    grouped = {}
    for tx in transactions:
        if group == "project":
            label = tx.project.name if tx.project else "Без проекта"
        elif group == "employee":
            label = tx.author.name if tx.author else "Без автора"
        else:
            label = tx.category.name if tx.category else "Без статьи"
        item = grouped.setdefault(
            label, {"name": label, "income": Decimal("0"), "expense": Decimal("0"), "count": 0}
        )
        item[tx.type] += Decimal(tx.amount)
        item["count"] += 1

    rows = list(grouped.values())
    for row in rows:
        row["balance"] = row["income"] - row["expense"]
        row["turnover"] = row["income"] + row["expense"]
    rows.sort(key=lambda row: row["turnover"], reverse=True)

    peak = max([row["turnover"] for row in rows] or [Decimal("0")]) or Decimal("1")
    for row in rows:
        row["pct"] = float(row["turnover"] / peak * 100)

    totals = {
        "income": sum((row["income"] for row in rows), Decimal("0")),
        "expense": sum((row["expense"] for row in rows), Decimal("0")),
        "count": sum(row["count"] for row in rows),
    }
    totals["balance"] = totals["income"] - totals["expense"]
    return date_from, date_to, preset, rows, totals


@main_bp.route("/reports")
@login_required
def reports():
    group = request.args.get("group", "category")
    if group not in ("category", "project", "employee"):
        group = "category"
    date_from, date_to, preset, rows, totals = _report_data(group)
    return render_template(
        "reports.html",
        group=group,
        date_from=date_from,
        date_to=date_to,
        preset=preset,
        rows=rows,
        totals=totals,
        filters=_filters(),
    )


@main_bp.route("/reports/export.csv")
@login_required
def reports_export():
    group = request.args.get("group", "category")
    if group not in ("category", "project", "employee"):
        group = "category"
    _, _, _, rows, totals = _report_data(group)
    titles = {"category": "Статья", "project": "Проект", "employee": "Сотрудник"}
    body = [
        [row["name"], _fmt_amount(row["income"]), _fmt_amount(row["expense"]), _fmt_amount(row["balance"])]
        for row in rows
    ]
    body.append(
        ["Итого", _fmt_amount(totals["income"]), _fmt_amount(totals["expense"]), _fmt_amount(totals["balance"])]
    )
    return _csv_response(
        f"report-{group}-{date.today().isoformat()}.csv",
        [titles[group], "Доход", "Расход", "Итог"],
        body,
    )


# ---------------------------------------------------------------------------
# users & profile
# ---------------------------------------------------------------------------

@main_bp.route("/users", methods=["GET", "POST"])
@admin_required
def users():
    if request.method == "POST":
        user = db.session.get(User, _parse_int(request.form.get("user_id")))
        role = request.form.get("role")
        if not user:
            flash("Пользователь не найден.", "error")
        elif role not in ("admin", "employee"):
            flash("Некорректная роль.", "error")
        elif user.id == current_user.id and role != "admin":
            flash("Нельзя снять роль администратора с самого себя.", "error")
        elif user.is_admin and role != "admin" and User.query.filter_by(role="admin").count() <= 1:
            flash("В системе должен остаться хотя бы один администратор.", "error")
        else:
            user.role = role
            db.session.commit()
            flash(f"Роль пользователя {user.name} обновлена.", "success")
        return redirect(url_for("main.users"))

    return render_template(
        "users.html",
        users=User.query.order_by(User.role.desc(), User.name).all(),
    )


@main_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        if len(name) < 2:
            flash("Имя должно содержать минимум 2 символа.", "error")
        else:
            current_user.name = name
            db.session.commit()
            flash("Имя обновлено.", "success")
            return redirect(url_for("main.profile"))

    stats = {
        "total": _visible_transactions().count(),
        "mine": Transaction.query.filter_by(created_by=current_user.id).count(),
        "sum": db.session.query(func.coalesce(func.sum(Transaction.amount), 0))
        .filter(Transaction.created_by == current_user.id)
        .scalar(),
    }
    return render_template("profile.html", stats=stats)


@main_bp.route("/profile/password", methods=["POST"])
@login_required
def profile_password():
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")

    if not current_user.check_password(current):
        flash("Текущий пароль указан неверно.", "error")
    elif len(new) < 6:
        flash("Новый пароль должен быть не короче 6 символов.", "error")
    elif new != confirm:
        flash("Новые пароли не совпадают.", "error")
    else:
        current_user.set_password(new)
        db.session.commit()
        flash("Пароль изменён.", "success")

    return redirect(url_for("main.profile"))
