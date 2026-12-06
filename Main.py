import os
from pathlib import Path
from secrets import token_urlsafe

import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from pydantic import BaseModel, EmailStr, Field
from pwdlib import PasswordHash

app = FastAPI(title="Jinaqly API")
web_dir = Path(__file__).resolve().parent / "web"
app.mount("/assets", StaticFiles(directory=web_dir), name="assets")
password_hasher = PasswordHash.recommended()
bearer = HTTPBearer(auto_error=False)
sessions = {}


@app.get("/", include_in_schema=False)
def website():
    return FileResponse(web_dir / "index.html", headers={"Cache-Control": "no-cache"})


class LoginData(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class RegisterData(LoginData):
    full_name: str = Field(min_length=1, max_length=100)


def connect():
    return psycopg.connect(
        host="localhost",
        port=5432,
        dbname="Jinaqly",
        user="postgres", password=os.environ["DB_PASSWORD"],
        row_factory=dict_row,
    )


@app.get("/health")
def check_database():
    with connect() as conn:
        return conn.execute(
            """
            SELECT COUNT(*) AS table_count
            FROM information_schema.tables
            WHERE table_schema = 'jinaqly' AND table_type = 'BASE TABLE'
            """
        ).fetchone()


@app.post("/register", status_code=201)
def register(data: RegisterData):
    full_name = data.full_name.strip()
    if not full_name:
        raise HTTPException(status_code=422, detail="Р’РІРµРґРё РёРјСЏ")

    email = data.email.lower()
    hashed_password = password_hasher.hash(data.password)

    try:
        with connect() as conn:
            user = conn.execute(
                """
                INSERT INTO jinaqly.users (full_name, email, password_hash)
                VALUES (%s, %s, %s)
                RETURNING id, full_name, email
                """,
                (full_name, email, hashed_password),
            ).fetchone()

            conn.execute(
                """
                INSERT INTO jinaqly.workspaces (owner_id, name, kind)
                VALUES (%s, 'Р›РёС‡РЅС‹Рµ С„РёРЅР°РЅСЃС‹', 'personal')
                """,
                (user["id"],),
            )
    except UniqueViolation:
        raise HTTPException(status_code=409, detail="Р­С‚РѕС‚ email СѓР¶Рµ Р·Р°СЂРµРіРёСЃС‚СЂРёСЂРѕРІР°РЅ")

    return user


@app.post("/login")
def login(data: LoginData):
    with connect() as conn:
        user = conn.execute(
            "SELECT id, password_hash FROM jinaqly.users WHERE email = %s",
            (data.email.lower(),),
        ).fetchone()

    if user is None or not password_hasher.verify(data.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="РќРµРІРµСЂРЅС‹Р№ email РёР»Рё РїР°СЂРѕР»СЊ")

    token = token_urlsafe(32)
    sessions[token] = user["id"]
    return {"access_token": token, "token_type": "bearer"}


@app.post("/logout", status_code=204)
def logout(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if credentials:
        sessions.pop(credentials.credentials, None)


@app.get("/me")
def profile(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    user_id = sessions.get(credentials.credentials) if credentials else None
    if user_id is None:
        raise HTTPException(status_code=401, detail="Р’РѕР№РґРё РІ Р°РєРєР°СѓРЅС‚")

    with connect() as conn:
        user = conn.execute(
            "SELECT id, full_name, email FROM jinaqly.users WHERE id = %s",
            (user_id,),
        ).fetchone()

    if user is None:
        raise HTTPException(status_code=401, detail="Р’РѕР№РґРё РІ Р°РєРєР°СѓРЅС‚ СЃРЅРѕРІР°")

    return user


