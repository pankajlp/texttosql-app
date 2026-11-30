"""FastAPI app: serves the UI and exposes /api/query for Text-to-SQL."""
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pathlib import Path

from app import db, llm

app = FastAPI(title="TextToSQL", version="1.0.0")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@app.on_event("startup")
def _startup() -> None:
    db.init_db()


class QueryRequest(BaseModel):
    question: str


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/schema")
def schema() -> dict:
    return {"schema": db.get_schema()}


@app.post("/api/query")
def query(req: QueryRequest) -> dict:
    schema = db.get_schema()
    try:
        sql, mode = llm.generate_sql(req.question, schema)
    except Exception as exc:  # LLM/network errors
        return {"error": f"Failed to generate SQL: {exc}"}

    try:
        columns, rows = db.run_query(sql)
    except Exception as exc:  # invalid or unsafe SQL
        return {"sql": sql, "mode": mode, "error": str(exc)}

    return {"sql": sql, "mode": mode, "columns": columns, "rows": rows}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
