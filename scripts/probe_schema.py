import os

import psycopg
from dotenv import load_dotenv

load_dotenv()
with psycopg.connect(host="127.0.0.1", port=5432, user="copilot", dbname="copilot",
                     password=os.environ["POSTGRES_PASSWORD"]) as conn:
    cur = conn.cursor()
    cur.execute("select table_name, column_name, data_type from information_schema.columns "
                "where table_schema='public' order by table_name, ordinal_position")
    for r in cur.fetchall():
        print(r)
    for col in ("labels", "analysis_tags", "allergens"):
        print(f"\n-- tags in {col} matching organic/gluten/palm/peanut/vegan")
        cur.execute(f"select tag, count(*) from products, unnest({col}) as tag "
                    "where tag ~ 'organic|gluten|palm|peanut|vegan' "
                    "group by tag order by 2 desc limit 20")
        for r in cur.fetchall():
            print(r)