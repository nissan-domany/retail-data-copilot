from pathlib import Path
import urllib.request
import pyarrow.parquet as pq

# Standard file path in the dataset repo. If you get a 404, open "Files and versions" on the dataset page and copy the real file link.
URL = "https://huggingface.co/datasets/openfoodfacts/product-database/resolve/main/food.parquet"
DEST = Path("data/food.parquet")

DEST.parent.mkdir(exist_ok=True)
if not DEST.exists():
    print("Downloading (several GB, may take a while)...")
    urllib.request.urlretrieve(URL, DEST)

f = pq.ParquetFile(DEST)
print("rows:", f.metadata.num_rows)
print(f.schema_arrow)