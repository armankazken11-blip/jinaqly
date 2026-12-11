import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from typing import Literal

import psycopg
from psycopg.rows import dict_row
from psycopg.errors import UniqueViolation, IntegrityError
from fastapi import FastAPI, Depends, HTTPException, Response, Cookie
from fastapi.responses import FileResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from pwdlib import PasswordHash

app = FastAPI(title="Jinaqly API")

password_hash = PasswordHash.recommended()
security = HTTPBearer(auto_error=False)
sessions = {}
sessions_lock = Lock()

ACCESS_TOKEN_MINUTES = 15
REFRESH_TOKEN_DAYS = 30

WEB_DIR = Path(__file__).resolve().parent / "web"
app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")


def connect():
    return psycopg.connect(
        host="localhost",
        port=5432,
        dbname="Jinaqly",
        user="postgres",
        password=os.environ["DB_PASSWORD"],
        row_factory=dict_row
    )


class LoginData(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class RegisterData(LoginData):
    full_name: str = Field(min_length=4, max_length=100)


class AccountData(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["cash", "bank", "savings"]
    currency_code: Literal["KZT", "USD", "EUR", "TRY"] = "KZT"
    opening_balance: Decimal = Field(
        default=Decimal("0"),
        max_digits=16,
        decimal_places=2,
        ge=Decimal("-99999999999999.99"),
        le=Decimal("99999999999999.99")
    )


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(WEB_DIR / "index.html")


@app.get("/health")
def check_database():
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT COUNT(*) AS table_count
                FROM information_schema.tables
                WHERE table_schema = 'jinaqly'
                  AND table_type = 'BASE TABLE'
            """)
            return cur.fetchone()


@app.post("/register", status_code=201)
def register(data: RegisterData):
    name = data.full_name.strip()
    email = str(data.email).strip().lower()

    if len(name) < 4:
        raise HTTPException(
            400,
            "Имя должно содержать минимум 4 символа"
        )

    hashed = password_hash.hash(data.password)

    try:
        with connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO jinaqly.users
                        (full_name, email, password_hash)
                    VALUES (%s, %s, %s)
                    RETURNING id, full_name, email
                """, (name, email, hashed))

                user = cur.fetchone()

                cur.execute("""
                    INSERT INTO jinaqly.workspaces
                        (owner_id, name, kind)
                    VALUES (%s, %s, %s)
                """, (
                    user["id"],
                    "Личные финансы",
                    "personal"
                ))

        return user

    except UniqueViolation:
        raise HTTPException(
            409,
            "Этот email уже зарегистрирован"
        )


def hash_token(token):
    return sha256(token.encode()).hexdigest()


def create_access_token(user_id, session_id):
    token = token_urlsafe(32)
    now = datetime.now(timezone.utc)

    with sessions_lock:
        expired = [
            key for key, value in sessions.items()
            if value["expires_at"] <= now
        ]

        for key in expired:
            sessions.pop(key, None)

        sessions[token] = {
            "user_id": user_id,
            "session_id": session_id,
            "expires_at": now + timedelta(
                minutes=ACCESS_TOKEN_MINUTES
            )
        }

    return token


def set_refresh_cookie(response, token, expires_at):
    response.set_cookie(
        key="refresh_token",
        value=token,
        expires=expires_at,
        httponly=True,
        samesite="strict",
        secure=False,
        path="/"
    )

    response.headers["Cache-Control"] = "no-store"


@app.post("/login")
def login(data: LoginData, response: Response):
    email = str(data.email).strip().lower()

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, password_hash
                FROM jinaqly.users
                WHERE email = %s
            """, (email,))

            user = cur.fetchone()

    if not user or not password_hash.verify(
        data.password,
        user["password_hash"]
    ):
        raise HTTPException(
            401,
            "Неверный email или пароль"
        )

    refresh_token = token_urlsafe(48)

    expires_at = datetime.now(timezone.utc) + timedelta(
        days=REFRESH_TOKEN_DAYS
    )

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO jinaqly.auth_sessions
                    (user_id, refresh_hash, expires_at)
                VALUES (%s, %s, %s)
                RETURNING id
            """, (
                user["id"],
                hash_token(refresh_token),
                expires_at
            ))

            session_id = cur.fetchone()["id"]

    token = create_access_token(user["id"], session_id)

    set_refresh_cookie(response, refresh_token, expires_at)

    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_MINUTES * 60
    }


@app.post("/refresh")
def refresh(
    response: Response,
    refresh_token: str | None = Cookie(default=None)
):
    if not refresh_token:
        raise HTTPException(401, "Refresh Token отсутствует")

    new_refresh_token = token_urlsafe(48)

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE jinaqly.auth_sessions
                SET refresh_hash = %s
                WHERE refresh_hash = %s
                  AND expires_at > CURRENT_TIMESTAMP
                RETURNING id, user_id, expires_at
            """, (
                hash_token(new_refresh_token),
                hash_token(refresh_token)
            ))

            session = cur.fetchone()

            if not session:
                raise HTTPException(
                    401,
                    "Сессия истекла или недействительна"
                )

    token = create_access_token(
        session["user_id"],
        session["id"]
    )

    set_refresh_cookie(
        response,
        new_refresh_token,
        session["expires_at"]
    )

    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_MINUTES * 60
    }


def get_user_id(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    if not credentials:
        raise HTTPException(401, "Войди в аккаунт")

    token = credentials.credentials

    with sessions_lock:
        session = sessions.get(token)

        if not session:
            raise HTTPException(401, "Недействительный Access Token")

        if session["expires_at"] <= datetime.now(timezone.utc):
            sessions.pop(token, None)
            raise HTTPException(401, "Access Token истёк")

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id
                FROM jinaqly.auth_sessions
                WHERE id = %s
                  AND user_id = %s
                  AND expires_at > CURRENT_TIMESTAMP
            """, (
                session["session_id"],
                session["user_id"]
            ))

            if not cur.fetchone():
                raise HTTPException(401, "Сессия завершена")

    return session["user_id"]


@app.get("/me")
def profile_me(user_id: int = Depends(get_user_id)):
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, full_name, email
                FROM jinaqly.users
                WHERE id = %s
            """, (user_id,))

            user = cur.fetchone()

    if not user:
        raise HTTPException(401, "Войди в аккаунт")

    return user


@app.post("/logout", status_code=204)
def logout(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    refresh_token: str | None = Cookie(default=None)
):
    session = None
    revoked_ids = set()

    if credentials:
        with sessions_lock:
            session = sessions.get(credentials.credentials)

    with connect() as conn:
        with conn.cursor() as cur:
            if refresh_token:
                cur.execute("""
                    DELETE FROM jinaqly.auth_sessions
                    WHERE refresh_hash = %s
                    RETURNING id
                """, (hash_token(refresh_token),))

                row = cur.fetchone()

                if row:
                    revoked_ids.add(row["id"])

            if session:
                cur.execute("""
                    DELETE FROM jinaqly.auth_sessions
                    WHERE id = %s
                """, (session["session_id"],))

                revoked_ids.add(session["session_id"])

    with sessions_lock:
        keys = [
            key for key, value in sessions.items()
            if value["session_id"] in revoked_ids
        ]

        for key in keys:
            sessions.pop(key, None)

    response = Response(status_code=204)
    response.delete_cookie(
        key="refresh_token",
        path="/",
        httponly=True,
        samesite="strict"
    )

    return response


def get_workspace_id(cur, user_id):
    cur.execute("""
        SELECT id
        FROM jinaqly.workspaces
        WHERE owner_id = %s
          AND kind = 'personal'
    """, (user_id,))

    workspace = cur.fetchone()

    if not workspace:
        raise HTTPException(
            404,
            "Рабочее пространство не найдено"
        )

    return workspace["id"]


@app.post("/accounts", status_code=201)
def create_account(
    data: AccountData,
    user_id: int = Depends(get_user_id)
):
    name = data.name.strip()

    if not name:
        raise HTTPException(400, "Введите название счета")

    with connect() as conn:
        with conn.cursor() as cur:
            workspace_id = get_workspace_id(cur, user_id)

            cur.execute("""
                INSERT INTO jinaqly.accounts
                    (
                        workspace_id,
                        name,
                        kind,
                        currency_code,
                        opening_balance
                    )
                VALUES (%s, %s, %s, %s, %s)
                RETURNING
                    id,
                    workspace_id,
                    name,
                    kind,
                    currency_code,
                    opening_balance
            """, (
                workspace_id,
                name,
                data.kind,
                data.currency_code,
                data.opening_balance
            ))

            return cur.fetchone()


@app.get("/accounts")
def get_accounts(user_id: int = Depends(get_user_id)):
    with connect() as conn:
        with conn.cursor() as cur:
            workspace_id = get_workspace_id(cur, user_id)

            cur.execute("""
                SELECT a.id, a.workspace_id, a.name, a.kind,
                       a.currency_code, a.opening_balance,
                       b.balance
                FROM jinaqly.accounts a
                JOIN jinaqly.account_balances b
                    ON b.account_id = a.id
                    AND b.workspace_id = a.workspace_id
                WHERE a.workspace_id = %s
                ORDER BY a.id
            """, (workspace_id,))

            return cur.fetchall()

        
Currency = Literal["KZT", "USD", "EUR", "TRY"]


class SavingsData(BaseModel):
    name: str = Field(min_length=1, max_length=100)

    target_amount: Decimal = Field(
        gt=0,
        max_digits=16,
        decimal_places=2
    )

    opening_balance: Decimal = Field(
        default=0,
        ge=0,
        max_digits=16,
        decimal_places=2
    )

    currency_code: Currency = "KZT"
    target_date: date | None = None


class DebtData(BaseModel):
    person_name: str = Field(
        min_length=1,
        max_length=100
    )

    direction: Literal["receivable", "payable"]

    original_amount: Decimal = Field(
        gt=0,
        max_digits=16,
        decimal_places=2
    )

    currency_code: Currency = "KZT"
    started_on: date = Field(default_factory=date.today)
    due_on: date | None = None


class EmployeeData(BaseModel):
    full_name: str = Field(min_length=1, max_length=100)
    job_title: str = Field(min_length=1, max_length=100)

    hired_on: date = Field(default_factory=date.today)

    pay_type: Literal[
        "fixed",
        "hourly",
        "per_shift"
    ] = "fixed"

    pay_rate: Decimal = Field(
        gt=0,
        max_digits=16,
        decimal_places=2
    )

    currency_code: Currency = "KZT"


def install(app, connect, get_user_id, get_workspace_id):

    def clean(value):
        value = value.strip()

        if not value:
            raise HTTPException(
                400,
                "Заполните обязательные поля"
            )

        return value

    def business_workspace(cur, user_id):
        cur.execute("""
            SELECT id
            FROM jinaqly.users
            WHERE id = %s
            FOR UPDATE
        """, (user_id,))

        if not cur.fetchone():
            raise HTTPException(401, "Войдите в аккаунт")

        cur.execute("""
            SELECT id
            FROM jinaqly.workspaces
            WHERE owner_id = %s
              AND kind = 'business'
            ORDER BY id
            LIMIT 1
        """, (user_id,))

        row = cur.fetchone()

        if row:
            return row["id"]

        cur.execute("""
            INSERT INTO jinaqly.workspaces
                (owner_id, name, kind)
            VALUES (%s, 'Мой бизнес', 'business')
            RETURNING id
        """, (user_id,))

        return cur.fetchone()["id"]


    @app.get("/savings")
    def list_savings(user_id: int = Depends(get_user_id)):
        with connect() as conn, conn.cursor() as cur:
            wid = get_workspace_id(cur, user_id)

            cur.execute("""
                SELECT *
                FROM jinaqly.savings_goal_progress
                WHERE workspace_id = %s
                ORDER BY goal_id
            """, (wid,))

            return cur.fetchall()


    @app.post("/savings", status_code=201)
    def create_savings(
        data: SavingsData,
        user_id: int = Depends(get_user_id)
    ):
        name = clean(data.name)

        try:
            with connect() as conn, conn.cursor() as cur:
                wid = get_workspace_id(cur, user_id)

                cur.execute("""
                    INSERT INTO jinaqly.accounts
                        (
                            workspace_id,
                            name,
                            kind,
                            currency_code,
                            opening_balance
                        )
                    VALUES (%s, %s, 'savings', %s, %s)
                    RETURNING id
                """, (
                    wid,
                    name,
                    data.currency_code,
                    data.opening_balance
                ))

                aid = cur.fetchone()["id"]

                cur.execute("""
                    INSERT INTO jinaqly.savings_goals
                        (
                            workspace_id,
                            account_id,
                            name,
                            target_amount,
                            target_date
                        )
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id
                """, (
                    wid,
                    aid,
                    name,
                    data.target_amount,
                    data.target_date
                ))

                gid = cur.fetchone()["id"]

                cur.execute("""
                    SELECT *
                    FROM jinaqly.savings_goal_progress
                    WHERE workspace_id = %s
                      AND goal_id = %s
                """, (wid, gid))

                return cur.fetchone()

        except IntegrityError:
            raise HTTPException(
                409,
                "Не удалось создать цель: проверьте данные"
            )


    @app.get("/debts")
    def list_debts(user_id: int = Depends(get_user_id)):
        with connect() as conn, conn.cursor() as cur:
            wid = get_workspace_id(cur, user_id)

            cur.execute("""
                SELECT b.*, d.started_on, d.due_on
                FROM jinaqly.debt_balances b
                JOIN jinaqly.debts d
                    ON d.id = b.debt_id
                    AND d.workspace_id = b.workspace_id
                WHERE b.workspace_id = %s
                ORDER BY b.debt_id
            """, (wid,))

            return cur.fetchall()


    @app.post("/debts", status_code=201)
    def create_debt(
        data: DebtData,
        user_id: int = Depends(get_user_id)
    ):
        if data.due_on and data.due_on < data.started_on:
            raise HTTPException(
                400,
                "Дата возврата раньше даты долга"
            )

        with connect() as conn, conn.cursor() as cur:
            wid = get_workspace_id(cur, user_id)

            cur.execute("""
                INSERT INTO jinaqly.debts
                    (
                        workspace_id,
                        person_name,
                        direction,
                        original_amount,
                        currency_code,
                        started_on,
                        due_on
                    )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (
                wid,
                clean(data.person_name),
                data.direction,
                data.original_amount,
                data.currency_code,
                data.started_on,
                data.due_on
            ))

            did = cur.fetchone()["id"]

            cur.execute("""
                SELECT b.*, d.started_on, d.due_on
                FROM jinaqly.debt_balances b
                JOIN jinaqly.debts d
                    ON d.id = b.debt_id
                    AND d.workspace_id = b.workspace_id
                WHERE b.workspace_id = %s
                  AND b.debt_id = %s
            """, (wid, did))

            return cur.fetchone()


    @app.get("/employees")
    def list_employees(
        user_id: int = Depends(get_user_id)
    ):
        with connect() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT
                    e.id,
                    e.full_name,
                    e.job_title,
                    e.hired_on,
                    e.pay_type,
                    e.pay_rate,
                    e.currency_code
                FROM jinaqly.employees e
                JOIN jinaqly.workspaces w
                    ON w.id = e.workspace_id
                WHERE w.owner_id = %s
                  AND w.kind = 'business'
                ORDER BY e.id
            """, (user_id,))

            return cur.fetchall()


    @app.post("/employees", status_code=201)
    def create_employee(
        data: EmployeeData,
        user_id: int = Depends(get_user_id)
    ):
        with connect() as conn, conn.cursor() as cur:
            wid = business_workspace(cur, user_id)

            cur.execute("""
                INSERT INTO jinaqly.employees
                    (
                        workspace_id,
                        full_name,
                        job_title,
                        hired_on,
                        pay_type,
                        pay_rate,
                        currency_code
                    )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING
                    id,
                    full_name,
                    job_title,
                    hired_on,
                    pay_type,
                    pay_rate,
                    currency_code
            """, (
                wid,
                clean(data.full_name),
                clean(data.job_title),
                data.hired_on,
                data.pay_type,
                data.pay_rate,
                data.currency_code
            ))

            return cur.fetchone()


install(app, connect, get_user_id, get_workspace_id)

class OperationData(BaseModel):
    kind: Literal["income", "expense", "transfer"]
    account_id: int
    category_id: int | None = None
    destination_account_id: int | None = None
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    note: str | None = Field(default=None, max_length=200)


@app.post("/categories/defaults")
def create_default_categories(user_id: int = Depends(get_user_id)):
    defaults = {
        "income": ["Зарплата", "Подарки", "Подработка", "Прочее"],
        "expense": ["Продукты", "Транспорт", "Одежда", "Развлечения",
                    "Здоровье", "Образование", "Прочее"]
    }

    with connect() as conn, conn.cursor() as cur:
        wid = get_workspace_id(cur, user_id)

        for kind, names in defaults.items():
            for name in names:
                cur.execute("""
                    INSERT INTO jinaqly.categories
                        (workspace_id, name, kind)
                    VALUES (%s, %s, %s)
                    ON CONFLICT DO NOTHING
                """, (wid, name, kind))

    return {"status": "ok"}


@app.get("/categories")
def get_categories(user_id: int = Depends(get_user_id)):
    with connect() as conn, conn.cursor() as cur:
        wid = get_workspace_id(cur, user_id)

        cur.execute("""
            SELECT id, name, kind
            FROM jinaqly.categories
            WHERE workspace_id = %s
            ORDER BY name
        """, (wid,))

        return cur.fetchall()


@app.get("/operations")
def get_operations(user_id: int = Depends(get_user_id)):
    with connect() as conn, conn.cursor() as cur:
        wid = get_workspace_id(cur, user_id)

        cur.execute("""
            SELECT o.*, a.name AS account_name,
                   c.name AS category_name,
                   d.name AS destination_name
            FROM jinaqly.operations o
            JOIN jinaqly.accounts a
                ON a.id = o.account_id
                AND a.workspace_id = o.workspace_id
            LEFT JOIN jinaqly.categories c
                ON c.id = o.category_id
                AND c.workspace_id = o.workspace_id
            LEFT JOIN jinaqly.accounts d
                ON d.id = o.destination_account_id
                AND d.workspace_id = o.workspace_id
            WHERE o.workspace_id = %s
            ORDER BY o.occurred_on DESC, o.id DESC
        """, (wid,))

        return cur.fetchall()


@app.post("/operations", status_code=201)
def create_operation(
    data: OperationData,
    user_id: int = Depends(get_user_id)
):
    with connect() as conn, conn.cursor() as cur:
        wid = get_workspace_id(cur, user_id)

        cur.execute("""
            SELECT id, currency_code
            FROM jinaqly.accounts
            WHERE id = %s AND workspace_id = %s
        """, (data.account_id, wid))

        account = cur.fetchone()

        if not account:
            raise HTTPException(404, "Счёт не найден")

        currency = account["currency_code"]
        destination = None

        if data.kind == "transfer":
            cur.execute("""
                SELECT balance
                FROM jinaqly.account_balances
                WHERE account_id = %s
                  AND workspace_id = %s
            """, (data.account_id, wid))

            source_balance = cur.fetchone()

            if not source_balance or source_balance["balance"] < data.amount:
                raise HTTPException(400, "Недостаточно средств")
            if data.account_id == data.destination_account_id:
                raise HTTPException(400, "Выберите разные счета")

            cur.execute("""
                SELECT id, currency_code
                FROM jinaqly.accounts
                WHERE id = %s AND workspace_id = %s
            """, (data.destination_account_id, wid))

            destination = cur.fetchone()

            if not destination:
                raise HTTPException(404, "Счёт получателя не найден")

            if destination["currency_code"] != currency:
                raise HTTPException(
                    400, "Выберите счета с одинаковой валютой"
                )

        else:
            cur.execute("""
                SELECT id
                FROM jinaqly.categories
                WHERE id = %s AND workspace_id = %s
                  AND kind = %s
            """, (data.category_id, wid, data.kind))

            if not cur.fetchone():
                raise HTTPException(400, "Выберите категорию")

        cur.execute("""
            INSERT INTO jinaqly.operations (
                workspace_id, kind, account_id,
                category_id, amount, currency_code,
                destination_account_id,
                destination_amount,
                destination_currency_code, note
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """, (
            wid,
            data.kind,
            data.account_id,
            None if destination else data.category_id,
            data.amount,
            currency,
            destination["id"] if destination else None,
            data.amount if destination else None,
            currency if destination else None,
            data.note
        ))

        return cur.fetchone()


class OperationUpdate(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    note: str | None = Field(default=None, max_length=200)

@app.patch("/operations/{operation_id}")
def update_operation(
    operation_id: int,
    data: OperationUpdate,
    user_id: int = Depends(get_user_id)
):
    with connect() as conn, conn.cursor() as cur:
        wid = get_workspace_id(cur, user_id)

        cur.execute("""
            UPDATE jinaqly.operations
            SET amount = %s,
                note = %s,
                destination_amount = CASE
                    WHEN kind = 'transfer' THEN %s
                    ELSE NULL
                END
            WHERE id = %s AND workspace_id = %s
              AND (kind <> 'transfer'
                   OR currency_code = destination_currency_code)
            RETURNING id
        """, (
            data.amount,
            data.note,
            data.amount,
            operation_id,
            wid
        ))

        result = cur.fetchone()

        if not result:
            raise HTTPException(404, "Операция не найдена или недоступна для изменения")

        return result


@app.delete("/operations/{operation_id}", status_code=204)
def delete_operation(
    operation_id: int,
    user_id: int = Depends(get_user_id)
):
    try:
        with connect() as conn, conn.cursor() as cur:
            wid = get_workspace_id(cur, user_id)

            cur.execute("""
                DELETE FROM jinaqly.operations
                WHERE id = %s AND workspace_id = %s
                RETURNING id
            """, (operation_id, wid))

            if not cur.fetchone():
                raise HTTPException(404, "Операция не найдена")

    except IntegrityError:
        raise HTTPException(409, "Операция связана с другими записями")

    return Response(status_code=204)


class BudgetData(BaseModel):
    category_id: int
    limit_amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    currency_code: Currency = "KZT"


@app.post("/budgets", status_code=201)
def create_budget(
    data: BudgetData,
    user_id: int = Depends(get_user_id)
):
    with connect() as conn, conn.cursor() as cur:
        wid = get_workspace_id(cur, user_id)

        cur.execute("""
            SELECT id FROM jinaqly.categories
            WHERE id = %s AND workspace_id = %s
              AND kind = 'expense'
        """, (data.category_id, wid))

        if not cur.fetchone():
            raise HTTPException(400, "Выберите категорию расходов")

        cur.execute("""
            INSERT INTO jinaqly.budgets (
                workspace_id, category_id,
                month_start, currency_code, limit_amount
            )
            VALUES (
                %s, %s,
                date_trunc('month', CURRENT_DATE)::date,
                %s, %s
            )
            ON CONFLICT (
                workspace_id, category_id,
                month_start, currency_code
            )
            DO UPDATE SET limit_amount = EXCLUDED.limit_amount
            RETURNING id
        """, (
            wid,
            data.category_id,
            data.currency_code,
            data.limit_amount
        ))

        return cur.fetchone()


@app.get("/budgets")
def get_budgets(user_id: int = Depends(get_user_id)):
    with connect() as conn, conn.cursor() as cur:
        wid = get_workspace_id(cur, user_id)

        cur.execute("""
            SELECT b.id, b.limit_amount, b.currency_code,
                   c.name AS category_name,
                   COALESCE(SUM(o.amount), 0) AS spent,
                   b.limit_amount - COALESCE(SUM(o.amount), 0)
                       AS remaining
            FROM jinaqly.budgets b
            JOIN jinaqly.categories c
                ON c.id = b.category_id
                AND c.workspace_id = b.workspace_id
            LEFT JOIN jinaqly.operations o
                ON o.category_id = b.category_id
                AND o.workspace_id = b.workspace_id
                AND o.currency_code = b.currency_code
                AND o.kind = 'expense'
                AND o.occurred_on >= b.month_start
                AND o.occurred_on <
                    b.month_start + INTERVAL '1 month'
            WHERE b.workspace_id = %s
              AND b.month_start =
                  date_trunc('month', CURRENT_DATE)::date
            GROUP BY b.id, b.limit_amount,
                     b.currency_code, c.name
            ORDER BY b.id
        """, (wid,))

        return cur.fetchall()