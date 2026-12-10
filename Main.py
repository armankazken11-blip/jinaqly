import os
from datetime import date
from decimal import Decimal
from pathlib import Path
from secrets import token_urlsafe
from typing import Literal

import psycopg
from psycopg.rows import dict_row
from psycopg.errors import UniqueViolation, IntegrityError
from fastapi import FastAPI, Depends, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from pwdlib import PasswordHash

app = FastAPI(title="Jinaqly API")

password_hash = PasswordHash.recommended()
security = HTTPBearer(auto_error=False)
sessions = {}

WEB_DIR = Path(__file__).resolve().parent / "web"
app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")


def connect():
    return psycopg.connect(
        host="localhost",
        port=5432,
        dbname="Jinaqly",
        user="postgres",
        password=os.environ["Armanloh1"],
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


@app.post("/login")
def login(data: LoginData):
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

    token = token_urlsafe(32)
    sessions[token] = user["id"]

    return {
        "access_token": token,
        "token_type": "bearer"
    }


def get_user_id(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    if not credentials or credentials.credentials not in sessions:
        raise HTTPException(401, "Войди в аккаунт")

    return sessions[credentials.credentials]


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
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    if credentials:
        sessions.pop(credentials.credentials, None)

    return Response(status_code=204)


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
                SELECT
                    id,
                    workspace_id,
                    name,
                    kind,
                    currency_code,
                    opening_balance
                FROM jinaqly.accounts
                WHERE workspace_id = %s
                ORDER BY id
            """, (workspace_id,))

            return cur.fetchall()


# Накопления, долги и сотрудники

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


    # Получение накоплений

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


    # Создание накопления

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


    # Получение долгов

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


    # Создание долга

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


    # Получение сотрудников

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


    # Добавление сотрудника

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