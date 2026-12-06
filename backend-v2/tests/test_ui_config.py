"""API-тесты этапа 5 «Динамический UI»: конфигурация модулей интерфейса.

Проверяем контракт ``GET/PUT /api/ui/config`` поверх ``gis.sites.ui_modules``:

* пустой конфиг = все модули включены (обратная совместимость);
* админ сохраняет флаги, GET возвращает изменённую конфигурацию;
* повторный PUT идемпотентен и не плодит записи аудита;
* оператор/viewer получают 403, конфигурация не меняется;
* неизвестный id модуля / не-boolean → 422 с понятным текстом;
* конфигурация хранится per-site, у новой площадки — дефолт;
* ``audit.audit_log`` получает ``ui.config_updated`` с актором и diff и остаётся
  append-only.

Изоляция: ``conftest`` не чистит ``gis.sites`` (там живут seeded-данные), поэтому
модуль сам снимает snapshot ``ui_modules`` всех площадок до теста и возвращает
его в teardown — даже если тест упал. Временная вторая площадка удаляется в
``finally``. Записи аудита не удаляются: журнал append-only.
"""

from __future__ import annotations

import copy
import uuid

import pyotp
import pytest
from sqlalchemy import func, select, text, update

from app.core.security import create_access_token
from app.db.session import SessionLocal
from app.models import AuditLog, Employee, MfaFactor, Role, Site

#: Каталог этапа 5 в порядке ``sort_order`` (он же порядок ответа API).
MODULE_ORDER = [
    "lighting_masts",
    "lines",
    "cables",
    "schema",
    "inspections",
    "defects",
    "documents",
    "photos",
    "history",
]

GROUP_ITEMS = {
    "modules": MODULE_ORDER[:6],
    "asset_tabs": MODULE_ORDER[6:],
}


# --- фикстуры/утилиты -------------------------------------------------------


@pytest.fixture(autouse=True)
def restore_site_ui_modules():
    """Snapshot/restore ``gis.sites.ui_modules``: conftest площадки не чистит.

    Без этого PUT-тесты оставили бы выключенные модули в тестовой БД и
    повлияли бы на последующие прогоны (и на ручную проверку UI).
    """
    db = SessionLocal()
    try:
        snapshot = {
            site.id: copy.deepcopy(site.ui_modules)
            for site in db.scalars(select(Site)).all()
        }
    finally:
        db.close()

    yield

    db = SessionLocal()
    try:
        for site_id, stored in snapshot.items():
            db.execute(update(Site).where(Site.id == site_id).values(ui_modules=stored))
        db.commit()
    finally:
        db.close()


def _active_site() -> dict:
    db = SessionLocal()
    try:
        site = db.scalar(
            select(Site).where(Site.is_active.is_(True)).order_by(Site.created_at)
        )
        assert site is not None, "в тестовой БД нет активной площадки — выполните seed.py"
        return {"id": site.id, "code": site.code, "name": site.name}
    finally:
        db.close()


def _stored_modules(site_id: uuid.UUID | None = None) -> dict:
    """Сырое значение ``ui_modules`` из БД (не resolved-конфигурация)."""
    db = SessionLocal()
    try:
        if site_id is None:
            site = db.scalar(
                select(Site).where(Site.is_active.is_(True)).order_by(Site.created_at)
            )
        else:
            site = db.get(Site, site_id)
        assert site is not None, "площадка не найдена"
        return copy.deepcopy(site.ui_modules or {})
    finally:
        db.close()


def _set_active_modules(modules: dict) -> None:
    db = SessionLocal()
    try:
        db.execute(
            update(Site)
            .where(Site.is_active.is_(True))
            .values(ui_modules=copy.deepcopy(modules))
        )
        db.commit()
    finally:
        db.close()


def _max_audit_id() -> int:
    db = SessionLocal()
    try:
        return db.scalar(select(func.max(AuditLog.id))) or 0
    finally:
        db.close()


def _audit_rows(
    *,
    action: str | None = None,
    entity_id: str | None = None,
    since_id: int = 0,
) -> list[dict]:
    """Новые строки журнала (append-only) в виде словарей."""
    db = SessionLocal()
    try:
        stmt = select(AuditLog).where(AuditLog.id > since_id)
        if action is not None:
            stmt = stmt.where(AuditLog.action == action)
        if entity_id is not None:
            stmt = stmt.where(AuditLog.entity_id == entity_id)
        rows = db.scalars(stmt.order_by(AuditLog.id)).all()
        return [
            {
                "id": row.id,
                "action": row.action,
                "entity": row.entity,
                "entity_id": row.entity_id,
                "result": row.result,
                "actor_id": row.actor_id,
                "actor_tab_no": row.actor_tab_no,
                "actor_role": row.actor_role,
                "detail": row.detail,
                "payload": copy.deepcopy(row.payload),
            }
            for row in rows
        ]
    finally:
        db.close()


def _reset_totp_counter(tab_no: str) -> None:
    """Снять replay-защиту TOTP, чтобы тест не зависел от соседних тестов."""
    db = SessionLocal()
    try:
        employee = db.scalar(select(Employee).where(Employee.tab_no == tab_no))
        if employee is not None:
            db.execute(
                update(MfaFactor)
                .where(MfaFactor.employee_id == employee.id)
                .values(last_counter=None)
            )
            db.commit()
    finally:
        db.close()


def _operator_headers(client, operator_secret: str) -> tuple[dict, uuid.UUID]:
    """Реальный вход оператора 000002 (пароль + TOTP)."""
    _reset_totp_counter("000002")
    login = client.post("/api/auth/login", json={"tab_no": "000002", "password": "operator123"})
    assert login.status_code == 200, login.text
    body = login.json()
    assert body.get("mfa_required") is True, body

    verify = client.post(
        "/api/auth/mfa/verify",
        json={
            "challenge_token": body["challenge_token"],
            "code": pyotp.TOTP(operator_secret).now(),
        },
    )
    assert verify.status_code == 200, verify.text

    db = SessionLocal()
    try:
        employee_id = db.scalar(select(Employee.id).where(Employee.tab_no == "000002"))
        assert employee_id is not None
    finally:
        db.close()
    return {"Authorization": f"Bearer {verify.json()['access_token']}"}, employee_id


def _viewer_headers() -> tuple[dict, uuid.UUID]:
    """Токен сотрудника роли viewer без пароля/2FA — для проверки 403."""
    db = SessionLocal()
    try:
        role = db.scalar(select(Role).where(Role.code == "viewer"))
        assert role is not None, "роль viewer не найдена — выполните seed.py"
        employee = Employee(
            id=uuid.uuid4(),
            tab_no=f"U{uuid.uuid4().hex[:6].upper()}",
            full_name="Наблюдатель ui-config QA",
            role_id=role.id,
            status="active",
            otp_channel="manual",
        )
        db.add(employee)
        db.commit()
        token = create_access_token(
            str(employee.id), role="viewer", session_id=str(uuid.uuid4())
        )
        return {"Authorization": f"Bearer {token}"}, employee.id
    finally:
        db.close()


def _drop_employee(employee_id: uuid.UUID) -> None:
    db = SessionLocal()
    try:
        employee = db.get(Employee, employee_id)
        if employee is not None:
            db.delete(employee)
            db.commit()
    finally:
        db.close()


@pytest.fixture
def extra_site():
    """Вторая площадка для проверки per-site хранения; удаляется в finally."""
    site_id = uuid.uuid4()
    db = SessionLocal()
    try:
        db.add(
            Site(
                id=site_id,
                code=f"qa{uuid.uuid4().hex[:8]}",
                name="Площадка QA ui-config",
                is_active=False,
            )
        )
        db.commit()
    finally:
        db.close()
    try:
        yield site_id
    finally:
        db = SessionLocal()
        try:
            site = db.get(Site, site_id)
            if site is not None:
                db.delete(site)
                db.commit()
        finally:
            db.close()


# --- GET: дефолт ------------------------------------------------------------


def test_get_config_default_all_enabled(client, admin_headers):
    """Пустой ``ui_modules`` → все модули включены, форма стабильна.

    Это и есть обратная совместимость: старые данные (``{}``) не меняют UI.
    """
    _set_active_modules({})
    active = _active_site()

    response = client.get("/api/ui/config", headers=admin_headers)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["version"] == 1
    assert isinstance(body["catalog_version"], str) and body["catalog_version"]
    assert body["has_overrides"] is False
    assert body["site"] == {
        "id": str(active["id"]),
        "code": active["code"],
        "name": active["name"],
    }

    # Полный каталог, ровно известные id — никаких «лишних» ключей.
    assert list(body["modules"]) == MODULE_ORDER
    assert set(body["modules"]) == set(MODULE_ORDER)
    assert all(enabled is True for enabled in body["modules"].values())

    items = body["items"]
    assert [item["id"] for item in items] == MODULE_ORDER
    assert all(item["enabled"] is True and item["default_enabled"] is True for item in items)
    assert all(item["label"] and item["description"] for item in items)
    assert [item["sort_order"] for item in items] == sorted(
        item["sort_order"] for item in items
    )
    assert {item["kind"] for item in items[:6]} == {"module"}
    assert {item["kind"] for item in items[6:]} == {"card_tab"}

    groups = {group["code"]: group for group in body["groups"]}
    assert set(groups) == set(GROUP_ITEMS)
    for code, expected_items in GROUP_ITEMS.items():
        assert groups[code]["items"] == expected_items
        assert groups[code]["label"]

    # Форма стабильна: повторный GET отдаёт ровно тот же документ.
    repeated = client.get("/api/ui/config", headers=admin_headers)
    assert repeated.status_code == 200
    assert repeated.json() == body

    # Ничего не записалось в БД: дефолт — это отсутствие overrides.
    assert _stored_modules() == {}


# --- PUT: сохранение, идемпотентность, аудит --------------------------------


def test_put_admin_persists_flags_and_writes_audit(client, admin_headers):
    """Админ сохраняет флаги → GET возвращает; повтор идемпотентен; аудит с diff."""
    _set_active_modules({})
    active = _active_site()
    since = _max_audit_id()

    updated = client.put(
        "/api/ui/config",
        headers=admin_headers,
        json={"modules": {"lighting_masts": False, "cables": False}},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()

    assert body["changed"] is True
    assert body["changed_modules"] == {
        "lighting_masts": {"from": True, "to": False},
        "cables": {"from": True, "to": False},
    }
    assert body["modules"]["lighting_masts"] is False
    assert body["modules"]["cables"] is False
    # Частичное обновление: остальные модули не тронуты.
    for module_id in set(MODULE_ORDER) - {"lighting_masts", "cables"}:
        assert body["modules"][module_id] is True
    assert body["has_overrides"] is True
    assert set(body["modules"]) == set(MODULE_ORDER)

    # GET после PUT возвращает сохранённую конфигурацию (без служебных changed).
    got = client.get("/api/ui/config", headers=admin_headers)
    assert got.status_code == 200, got.text
    fetched = got.json()
    for key in ("version", "catalog_version", "site", "modules", "items", "groups", "has_overrides"):
        assert fetched[key] == body[key], f"GET/PUT расходятся по полю {key}"

    # В JSONB лежит полный resolved-снимок, а не только переданный diff.
    stored = _stored_modules()
    assert stored == body["modules"]
    assert set(stored) == set(MODULE_ORDER)

    # Аудит: ровно одно событие ui.config_updated с актором и diff.
    rows = _audit_rows(action="ui.config_updated", since_id=since)
    assert len(rows) == 1, rows
    event = rows[0]
    assert event["entity"] == "ui_config"
    assert event["entity_id"] == str(active["id"])
    assert event["result"] == "ok"
    assert event["actor_id"] is not None
    assert event["actor_tab_no"] == "000001"
    assert event["actor_role"] == "admin"
    assert "Мачты освещения" in event["detail"] and "выключен" in event["detail"]

    payload = event["payload"]
    assert payload["site_id"] == str(active["id"])
    assert payload["changed"] == body["changed_modules"]
    assert payload["before"]["lighting_masts"] is True
    assert payload["after"]["lighting_masts"] is False
    assert payload["after"]["defects"] is True

    # Идемпотентность: тот же PUT → changed=false, новой записи аудита нет.
    repeated = client.put(
        "/api/ui/config",
        headers=admin_headers,
        json={"modules": {"lighting_masts": False, "cables": False}},
    )
    assert repeated.status_code == 200, repeated.text
    repeated_body = repeated.json()
    assert repeated_body["changed"] is False
    assert repeated_body["changed_modules"] == {}
    assert repeated_body["modules"] == body["modules"]
    assert _stored_modules() == stored
    assert len(_audit_rows(action="ui.config_updated", since_id=since)) == 1

    # Журнал append-only: UPDATE запрещён триггером, исходная строка цела.
    db = SessionLocal()
    try:
        try:
            db.execute(
                text("update audit.audit_log set detail='подмена' where id=:id"),
                {"id": event["id"]},
            )
            db.commit()
            raise AssertionError("журнал аудита должен быть неизменяемым (append-only)")
        except AssertionError:
            raise
        except Exception as exc:  # noqa: BLE001 - ожидаем ошибку триггера БД
            assert "append-only" in str(exc)
            db.rollback()
    finally:
        db.close()

    fresh = _audit_rows(action="ui.config_updated", since_id=since)
    assert [row["detail"] for row in fresh] == [event["detail"]]


# --- PUT: права -------------------------------------------------------------


def test_put_forbidden_for_operator_and_viewer(client, admin_headers, operator_secret):
    """Оператор и viewer получают 403, конфигурация не меняется."""
    _set_active_modules({})
    since = _max_audit_id()
    viewer_headers, viewer_id = _viewer_headers()
    try:
        operator_headers, operator_id = _operator_headers(client, operator_secret)

        # GET доступен любому авторизованному (any auth), PUT — только админу.
        for headers in (operator_headers, viewer_headers):
            readable = client.get("/api/ui/config", headers=headers)
            assert readable.status_code == 200, readable.text
            assert readable.json()["has_overrides"] is False

        for headers in (operator_headers, viewer_headers):
            denied = client.put(
                "/api/ui/config",
                headers=headers,
                json={"modules": {"defects": False}},
            )
            assert denied.status_code == 403, denied.text
            assert denied.json()["code"] == "perm.denied"
            assert "администратор" in denied.json()["detail"].lower()

        # Конфигурация не изменилась ни в API, ни в БД.
        body = client.get("/api/ui/config", headers=admin_headers).json()
        assert body["has_overrides"] is False
        assert all(body["modules"].values())
        assert _stored_modules() == {}
        assert _audit_rows(action="ui.config_updated", since_id=since) == []

        # Отказы попали в журнал с актором — append-only аудит фиксирует 403.
        denied_rows = _audit_rows(action="perm.denied", since_id=since)
        assert any(
            row["actor_id"] == operator_id and row["actor_role"] == "operator"
            for row in denied_rows
        )
        assert any(
            row["actor_id"] == viewer_id and row["actor_role"] == "viewer"
            for row in denied_rows
        )
    finally:
        _drop_employee(viewer_id)
        # Не съедаем TOTP-окно соседним тестам (test_undo_restore тоже входит
        # оператором): после проверки снимаем replay-защиту.
        _reset_totp_counter("000002")


# --- PUT: валидация ---------------------------------------------------------


def test_put_validation_rejects_unknown_and_non_boolean(client, admin_headers):
    """Неизвестный id → 422 ui.unknown_module; не-boolean → 422 validation.failed."""
    _set_active_modules({})
    since = _max_audit_id()

    unknown = client.put(
        "/api/ui/config", headers=admin_headers, json={"modules": {"teleport": False}}
    )
    assert unknown.status_code == 422, unknown.text
    problem = unknown.json()
    assert problem["code"] == "ui.unknown_module"
    assert "teleport" in problem["detail"]
    assert problem["fields"] == {"modules.teleport": "Неизвестный модуль"}

    # Смешанный запрос атомарен: валидный флаг не применяется, если есть неизвестный.
    mixed = client.put(
        "/api/ui/config",
        headers=admin_headers,
        json={"modules": {"lines": False, "teleport": True}},
    )
    assert mixed.status_code == 422
    assert mixed.json()["code"] == "ui.unknown_module"
    assert _stored_modules() == {}

    for bad_value in ("false", 0, None):
        response = client.put(
            "/api/ui/config",
            headers=admin_headers,
            json={"modules": {"lighting_masts": bad_value}},
        )
        assert response.status_code == 422, (bad_value, response.text)
        problem = response.json()
        assert problem["code"] == "validation.failed"
        assert "modules.lighting_masts" in problem["fields"]
        # Русский текст вместо «Input should be a valid boolean».
        assert "ожидается да/нет" in problem["detail"]

    # После всех отказов конфигурация дефолтная и аудит изменений пуст.
    assert _stored_modules() == {}
    assert _audit_rows(action="ui.config_updated", since_id=since) == []
    body = client.get("/api/ui/config", headers=admin_headers).json()
    assert body["has_overrides"] is False
    assert all(body["modules"].values())


# --- per-site ---------------------------------------------------------------


def test_config_is_stored_per_site_and_default_for_new_site(client, admin_headers, extra_site):
    """У каждой площадки свой конфиг; новая площадка получает дефолт «всё включено»."""
    _set_active_modules({})
    active = _active_site()

    # Новая площадка без сохранённого конфига — дефолт.
    default = client.get(f"/api/ui/config?site_id={extra_site}", headers=admin_headers)
    assert default.status_code == 200, default.text
    assert default.json()["site"]["id"] == str(extra_site)
    assert default.json()["has_overrides"] is False
    assert all(default.json()["modules"].values())

    # Сохраняем флаг только для второй площадки.
    updated = client.put(
        f"/api/ui/config?site_id={extra_site}",
        headers=admin_headers,
        json={"modules": {"defects": False}},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["changed"] is True
    assert updated.json()["modules"]["defects"] is False

    # Активная площадка не затронута.
    active_config = client.get("/api/ui/config", headers=admin_headers).json()
    assert active_config["site"]["id"] == str(active["id"])
    assert active_config["has_overrides"] is False
    assert all(active_config["modules"].values())

    extra_config = client.get(
        f"/api/ui/config?site_id={extra_site}", headers=admin_headers
    ).json()
    assert extra_config["has_overrides"] is True
    assert extra_config["modules"]["defects"] is False
    assert extra_config["modules"]["lighting_masts"] is True

    assert _stored_modules() == {}
    extra_stored = _stored_modules(extra_site)
    assert set(extra_stored) == set(MODULE_ORDER)
    assert extra_stored["defects"] is False
    assert extra_stored["cables"] is True

    # Несуществующая площадка — понятная 404, а не молчаливый дефолт.
    missing = client.get(f"/api/ui/config?site_id={uuid.uuid4()}", headers=admin_headers)
    assert missing.status_code == 404
    assert missing.json()["code"] == "resource.not_found"


# --- обратная совместимость -------------------------------------------------


def test_ui_config_requires_auth_and_old_endpoints_intact(client, admin_headers):
    """GET требует вход; старые эндпоинты по-прежнему отвечают 200."""
    anonymous = client.get("/api/ui/config")
    assert anonymous.status_code == 401
    assert anonymous.json()["code"] == "auth.unauthorized"

    for path in (
        "/api/site",
        "/api/sites",
        "/api/assets?limit=1",
        "/api/topology/graph",
        "/api/map/layers",
        "/api/audit?limit=1",
        "/api/me",
        "/api/ui/config",
    ):
        response = client.get(path, headers=admin_headers)
        assert response.status_code == 200, f"{path}: {response.status_code} {response.text}"

    # Конфигурация ссылается на ту же активную площадку, что отдаёт /api/site.
    site = client.get("/api/site", headers=admin_headers).json()
    config = client.get("/api/ui/config", headers=admin_headers).json()
    assert config["site"]["id"] == site["id"]
    assert config["site"]["code"] == site["code"]
