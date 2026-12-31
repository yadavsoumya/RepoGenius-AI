from fastapi import FastAPI, HTTPException

from database import connect
from security import allow_login, hash_password

PAGE_SIZE = 20
app = FastAPI(title="Notes API")


@app.post("/users")
def register(name: str, password: str):
    with connect() as db:
        db.execute("INSERT INTO users VALUES (?, ?)", (name, hash_password(password)))
    return {"name": name}


@app.post("/login")
def login(name: str, password: str):
    if not allow_login(name):
        raise HTTPException(429, "Too many attempts. Try again in a minute.")
    row = connect().execute("SELECT password FROM users WHERE name = ?", (name,)).fetchone()
    if not row or row[0] != hash_password(password):
        raise HTTPException(401, "Wrong name or password.")
    return {"name": name}


@app.get("/notes")
def list_notes(page: int = 1):
    offset = (page - 1) * PAGE_SIZE
    return connect().execute("SELECT * FROM notes LIMIT ? OFFSET ?", (PAGE_SIZE, offset)).fetchall()


@app.get("/users")
def list_users():
    return connect().execute("SELECT name FROM users").fetchall()
