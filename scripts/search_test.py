import os
import sys

import httpx
import psycopg
from dotenv import load_dotenv

load_dotenv()
query = " ".join(sys.argv[1:]) or "vegan snack with low sugar"

vec = httpx.post("http://localhost:11434/api/embed",
                 json={"model": "bge-m3", "input": [query]}, timeout=120).json()["embeddings"][0]

with psycopg.connect(host="localhost", port=5432, dbname="copilot", user="copilot",
                     password=os.environ["POSTGRES_PASSWORD"]) as conn:
    rows = conn.execute(
        "SELECT name, brands, sugars_g, embedding <=> %s::vector AS dist "
        "FROM products ORDER BY dist LIMIT 5", (str(vec),)).fetchall()
for name, brands, sugar, dist in rows:
    print(f"{dist:.3f}  {name} ({brands}) sugar={sugar}")