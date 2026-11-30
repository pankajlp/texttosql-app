"""Natural language -> SQL using an OpenAI-compatible LLM, with an offline fallback.

Works with OpenAI, DeepSeek, Groq, Together, Ollama, etc. by setting OPENAI_BASE_URL.
If no API key is configured the app runs in DEMO mode using a tiny rule-based
generator so you can still build and test the container end-to-end.
"""
import os
import re

SYSTEM_PROMPT = """You are an expert data analyst that writes SQLite SQL.
Given a database schema and a question, return ONE valid read-only SQL SELECT
statement that answers it. Rules:
- Output SQL only. No explanation, no markdown fences, no trailing semicolon.
- Use only tables and columns from the provided schema.
- Never write INSERT, UPDATE, DELETE, DROP, ALTER or any statement that modifies data.
"""


def _strip_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:sql)?", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"```$", "", text).strip()
    return text.rstrip(";").strip()


def _demo_generate(question: str) -> str:
    """Very small keyword-based fallback so the app works with no API key."""
    q = question.lower()
    if "country" in q:
        return (
            "SELECT country, COUNT(*) AS customers "
            "FROM customers GROUP BY country ORDER BY customers DESC"
        )
    if "customer" in q and ("how many" in q or "number of" in q or "count " in q):
        return "SELECT COUNT(*) AS customer_count FROM customers"
    if "revenue" in q or "sales" in q or "total spent" in q:
        return (
            "SELECT c.name, SUM(o.quantity * p.price) AS revenue "
            "FROM orders o "
            "JOIN customers c ON c.id = o.customer_id "
            "JOIN products p ON p.id = o.product_id "
            "GROUP BY c.name ORDER BY revenue DESC"
        )
    if "product" in q and ("popular" in q or "most" in q or "best" in q):
        return (
            "SELECT p.name, SUM(o.quantity) AS units_sold "
            "FROM orders o JOIN products p ON p.id = o.product_id "
            "GROUP BY p.name ORDER BY units_sold DESC"
        )
    if "product" in q:
        return "SELECT name, category, price FROM products ORDER BY price DESC"
    if "order" in q:
        return "SELECT * FROM orders ORDER BY order_date DESC"
    return "SELECT * FROM customers"


def generate_sql(question: str, schema: str) -> tuple[str, str]:
    """Return (sql, mode) where mode is 'llm' or 'demo'."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return _demo_generate(question), "demo"

    from openai import OpenAI

    client = OpenAI(
        api_key=api_key,
        base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
    )
    model = os.getenv("MODEL", "gpt-4o-mini")
    resp = client.chat.completions.create(
        model=model,
        temperature=0,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Schema:\n{schema}\n\nQuestion: {question}\n\nSQL:",
            },
        ],
    )
    return _strip_fences(resp.choices[0].message.content or ""), "llm"
