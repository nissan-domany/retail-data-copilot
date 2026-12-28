"""Print the answer for one question together with the cards the model saw."""
import os
import sys

import psycopg
from dotenv import load_dotenv

from retail_data_copilot.app import Question, ask

sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()

question = sys.argv[1]
result = ask(Question(question=question))
print("ANSWER:\n", result["answer"], "\n")
print("CAVEATS:", result["caveats"], " UNSUPPORTED:", result["unsupported"], "\n")
with psycopg.connect(host="127.0.0.1", port=5432, dbname="copilot", user="copilot",
                     password=os.environ["POSTGRES_PASSWORD"]) as conn:
    cur = conn.cursor()
    for s in result["sources"]:
        cur.execute("SELECT card FROM products WHERE code = %s", (s["code"],))
        print(f"--- [{s['ref']}] {s['name']}\n{cur.fetchone()[0]}\n")