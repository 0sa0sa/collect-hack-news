"""Shared by every bench script: where the data is, how each side reads it, and the four queries.

Before reads the 144 gzipped files as they were downloaded (one GeoJSON feature per line,
named .csv.gz); every query parses the JSON again. After reads one Parquet file written
once by convert.py. The queries are the same SQL over the same columns.
"""
import time

import duckdb

DATA = "/work/cache/data"
GLOB = f"{DATA}/*/*.csv.gz"
PARQUET = "/tmp/baltics.parquet"          # inside the container, outside the data directory

# A line is one JSON object with commas inside, so read it as one VARCHAR column:
# a delimiter that never occurs, no quoting, no type sniffing.
RAW = (f"read_csv('{GLOB}', header=false, columns={{'line': 'VARCHAR'}}, delim='\\x01', "
       "quote='', escape='', auto_detect=false, filename=true)")
HEIGHT = "nullif(json_extract(line, '$.properties.height')::DOUBLE, -1)"
CONF = "nullif(json_extract(line, '$.properties.confidence')::DOUBLE, -1)"

GEOM = "ST_GeomFromGeoJSON(json_extract(line, '$.geometry'))"

# Before: the same columns, computed from the raw lines on every query.
# (DuckDB drops the columns a query does not use, so only geometry_bytes parses the shapes.)
CSV = f"(SELECT {HEIGHT} AS height, {CONF} AS confidence, {GEOM} AS geometry FROM {RAW})"
PQ = f"read_parquet('{PARQUET}')"
SOURCES = {"csv": CSV, "parquet": PQ}

QUERIES = {
    "count": "SELECT count(*) AS buildings FROM {src}",
    "has_values": "SELECT count(*) AS buildings, count(height) AS with_height, "
                  "count(confidence) AS with_confidence FROM {src}",
    "confidence_bins": "SELECT floor(confidence * 10) / 10 AS bin, count(*) AS n FROM {src} "
                       "GROUP BY ALL ORDER BY bin NULLS FIRST",
    # Touches the big column: total size of every shape as WKB (= 9 bytes + per ring 4 + 16 per vertex).
    "geometry_bytes": "SELECT sum(octet_length(ST_AsWKB(geometry)))::BIGINT AS wkb_bytes FROM {src}",
}

# After: the conversion, the article's writer settings (ZSTD level 22, 15,000-row groups),
# without its Hilbert sort, which needs the spatial extension (not in the offline wheel).
CONVERT = """COPY (
  SELECT regexp_extract(filename, 'data/([^/]+)/', 1) AS region,
         {height} AS height,
         {conf} AS confidence,
         {geom} AS geometry
  FROM {raw}
) TO '{out}' (FORMAT 'PARQUET', CODEC 'ZSTD', COMPRESSION_LEVEL {level}, ROW_GROUP_SIZE 15000)"""


def convert_sql(out: str, level: int) -> str:
    return CONVERT.format(height=HEIGHT, conf=CONF, geom=GEOM, raw=RAW, out=out, level=level)


def connect() -> duckdb.DuckDBPyConnection:
    return duckdb.connect()   # in-memory database, default threads (= the container's 2 CPUs)


def run(con, sql: str) -> tuple[list, float]:
    t = time.perf_counter()
    rows = con.execute(sql).fetchall()
    return rows, time.perf_counter() - t
