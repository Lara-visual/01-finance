"""Сквозные проверки и скриншоты для кейса «ДДС-Лайт».

Запуск (из папки cases/01-finance, при работающем run.py):
    ..\\..\\.venv\\Scripts\\python.exe scripts\\capture.py
"""

import sqlite3
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5001"
CASE_DIR = Path(__file__).resolve().parents[1]
ROOT = CASE_DIR.parents[1]
SHOTS = ROOT / "docs" / "screenshots" / "01-finance"
REPORTS = ROOT / "docs" / "testing"
DB_PATH = CASE_DIR / "instance" / "finance.db"

checks = []


def check(name, condition, detail=""):
    checks.append((name, bool(condition), detail))
    print(("OK   " if condition else "FAIL ") + name + (f" — {detail}" if detail else ""))


def login(page, email, password):
    page.goto(f"{BASE}/login")
    page.fill("#email", email)
    page.fill("#password", password)
    page.click("button[type=submit]")
    page.wait_for_url(f"{BASE}/")
    page.wait_for_selector("text=Дашборд")


def shot(page, name, full_page=True):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / name), full_page=full_page)
    print(f"     screenshot: {name}")


def no_horizontal_scroll(page):
    return page.evaluate(
        "() => ({scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth})"
    )


def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    admin_id = conn.execute("select id from users where role='admin' limit 1").fetchone()[0]
    employee_id = conn.execute("select id from users where role='employee' limit 1").fetchone()[0]
    foreign_tx = conn.execute(
        "select id from transactions where created_by=? limit 1", (admin_id,)
    ).fetchone()[0]
    employee_tx_count = conn.execute(
        "select count(*) from transactions where created_by=?", (employee_id,)
    ).fetchone()[0]
    conn.close()

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        # ---------- desktop: admin ----------
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        page.goto(f"{BASE}/login")
        shot(page, "01-login.png", full_page=False)
        check("Страница входа открывается", page.locator("h2").inner_text() == "Вход в систему")

        login(page, "admin@example.com", "admin123")
        check("Вход администратора", "Анна Смирнова" in page.locator(".user-meta").inner_text())
        check("Админ видит раздел «Пользователи»", page.locator("a", has_text="Пользователи").count() == 1)
        shot(page, "02-dashboard.png")

        page.goto(f"{BASE}/transactions")
        check("Журнал операций открывается", page.locator("h1").inner_text() == "Операции")
        shot(page, "03-transactions.png")

        page.goto(f"{BASE}/transactions/new")
        check("Форма новой операции открывается", page.locator("h1").inner_text() == "Новая операция")
        shot(page, "04-transaction-form.png")

        # реальный сценарий: добавить расход через форму
        page.fill("#amount", "1500")
        page.select_option("#account", "1")
        page.select_option("#category", "4")
        page.select_option("#project", "1")
        page.fill("#note", "Тестовая операция 1500")
        page.click("main form button[type=submit]")
        page.wait_for_selector(".flash-success")
        check(
            "Расход 1 500 ₽ добавлен через форму",
            "Операция добавлена." in page.locator(".flash-success").inner_text(),
        )
        row = page.locator("tbody tr", has_text="Тестовая операция 1500")
        check("Новая операция видна в журнале", row.count() == 1)

        # удалить тестовую операцию через интерфейс с подтверждением
        page.on("dialog", lambda dialog: dialog.accept())
        row.locator("button", has_text="Удал.").click()
        page.wait_for_selector(".flash-info")
        check(
            "Операция удаляется с подтверждением",
            "Операция удалена." in page.locator(".flash-info").inner_text(),
        )
        check(
            "После удаления операции нет в журнале",
            page.locator("tbody tr", has_text="Тестовая операция 1500").count() == 0,
        )

        page.goto(f"{BASE}/reports?group=project")
        check("Отчёт по проектам открывается", page.locator("h1").inner_text() == "Отчёты")
        shot(page, "05-reports.png")

        page.goto(f"{BASE}/directories")
        check("Справочники открываются", page.locator("h1").inner_text() == "Справочники")
        shot(page, "06-directories.png")

        page.goto(f"{BASE}/users")
        check("Раздел пользователей открывается", page.locator("h1").inner_text() == "Пользователи")
        shot(page, "07-users.png")

        page.goto(f"{BASE}/profile")
        check("Профиль открывается", page.locator("h1").inner_text() == "Профиль")
        shot(page, "08-profile.png")

        # CSV: BOM и разделитель
        response = context.request.get(f"{BASE}/transactions/export.csv")
        body = response.body()
        check("CSV отдаётся со статусом 200", response.status == 200)
        check("CSV начинается с BOM (EF BB BF)", body[:3] == b"\xef\xbb\xbf")
        check("CSV содержит кириллицу", "Дата;Тип;Сумма".encode("utf-8") in body)

        # ---------- desktop: employee ----------
        employee_context = browser.new_context(viewport={"width": 1440, "height": 1000})
        employee_page = employee_context.new_page()
        login(employee_page, "employee@example.com", "employee123")
        check("Вход сотрудника", "Игорь Петров" in employee_page.locator(".user-meta").inner_text())
        nav_text = employee_page.locator(".nav").inner_text()
        check("Сотрудник не видит «Справочники»", "Справочники" not in nav_text)
        check("Сотрудник не видит «Пользователи»", "Пользователи" not in nav_text)
        shot(employee_page, "09-employee-dashboard.png")

        employee_page.goto(f"{BASE}/transactions")
        summary = employee_page.locator(".filter-summary").inner_text()
        check(
            "Сотрудник видит только свои операции",
            f"Найдено: {employee_tx_count}" in summary,
            f"ожидалось {employee_tx_count}",
        )

        response = employee_page.goto(f"{BASE}/users")
        check("Сотруднику закрыт раздел пользователей (403)", response.status == 403)
        response = employee_page.goto(f"{BASE}/transactions/{foreign_tx}/edit")
        check("Сотруднику закрыта чужая операция (403)", response.status == 403)
        shot(employee_page, "10-employee-403.png", full_page=False)

        # ---------- mobile 375 и 360 ----------
        mobile_context = browser.new_context(
            viewport={"width": 375, "height": 812},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
        )
        mobile = mobile_context.new_page()
        login(mobile, "admin@example.com", "admin123")
        metrics = no_horizontal_scroll(mobile)
        check(
            "Дашборд 375 px без горизонтального скролла",
            metrics["scroll"] <= metrics["client"] + 1,
            str(metrics),
        )
        shot(mobile, "11-mobile-dashboard.png")

        mobile.goto(f"{BASE}/transactions")
        metrics = no_horizontal_scroll(mobile)
        check(
            "Операции 375 px без горизонтального скролла",
            metrics["scroll"] <= metrics["client"] + 1,
            str(metrics),
        )
        shot(mobile, "12-mobile-transactions.png")

        mobile.set_viewport_size({"width": 360, "height": 800})
        mobile.goto(f"{BASE}/reports")
        metrics = no_horizontal_scroll(mobile)
        check(
            "Отчёты 360 px без горизонтального скролла",
            metrics["scroll"] <= metrics["client"] + 1,
            str(metrics),
        )
        shot(mobile, "13-mobile-reports.png")

        mobile.goto(f"{BASE}/")
        mobile.click("[data-menu-toggle]")
        mobile.wait_for_selector(".sidebar.is-open")
        check("Мобильное меню открывается", "is-open" in mobile.locator("[data-sidebar]").get_attribute("class"))
        shot(mobile, "14-mobile-menu.png", full_page=False)

        browser.close()

    # ---------- отчёт ----------
    passed = sum(1 for _, ok, _ in checks if ok)
    lines = [
        "# Тестирование MVP №1 «ДДС-Лайт»",
        "",
        f"Дата прогона: {datetime.now().strftime('%d.%m.%Y %H:%M')}",
        f"Проверок: {len(checks)}, успешно: {passed}, ошибок: {len(checks) - passed}.",
        "",
        "| № | Проверка | Результат | Комментарий |",
        "|---|----------|-----------|-------------|",
    ]
    for index, (name, ok, detail) in enumerate(checks, 1):
        lines.append(f"| {index} | {name} | {'✅' if ok else '❌'} | {detail} |")
    lines += ["", "Скриншоты: `docs/screenshots/01-finance/`.", ""]
    (REPORTS / "01-finance-test-report.md").write_text("\n".join(lines), encoding="utf-8")

    print(f"\nИтого: {passed}/{len(checks)} проверок прошли.")
    if passed != len(checks):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
