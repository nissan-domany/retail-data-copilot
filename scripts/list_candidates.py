import os
import sys

import psycopg
from dotenv import load_dotenv

load_dotenv()
name_re = sys.argv[1]
brand_re = sys.argv[2] if len(sys.argv) > 2 else "."
with psycopg.connect(host="127.0.0.1", port=5432, user="copilot", dbname="copilot",
                     password=os.environ["POSTGRES_PASSWORD"]) as conn:
    cur = conn.cursor()
    cur.execute("SELECT code, name, brands, quantity_text, size_value, size_unit FROM products "
                "WHERE name ~* %s AND COALESCE(brands, '') ~* %s ORDER BY brands, name",
                (name_re, brand_re))
    for r in cur.fetchall():
        print(r)