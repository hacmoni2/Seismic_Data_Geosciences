"""Carga los catálogos sísmicos (system/dist/data/**/events.json) en PostgreSQL.

Crea la tabla `events` (todos los catálogos, columna catalog_id) y las vistas
por catálogo. Es idempotente: si ya hay datos, no vuelve a cargar
(usar RELOAD=1 para recargar).
"""
import json, os, sys, time
from pathlib import Path

DATA = Path(os.environ.get("DATA_DIR", "/data"))
DSN = os.environ.get("DATABASE_URL", "postgresql://seismic:seismic@db:5432/seismic")
DRY = "--dry-run" in sys.argv

# nombre en el JSON -> columna SQL, tipo
COLS = [
    ("id", "id", "text"), ("time", "time", "timestamptz"),
    ("latitude", "latitude", "double precision"), ("longitude", "longitude", "double precision"),
    ("depth", "depth", "double precision"), ("mag", "mag", "double precision"),
    ("magType", "mag_type", "text"), ("net", "net", "text"),
    ("locationSource", "location_source", "text"), ("magSource", "mag_source", "text"),
    ("horizontalError", "horizontal_error", "double precision"),
    ("depthError", "depth_error", "double precision"), ("magError", "mag_error", "double precision"),
    ("updated", "updated", "text"), ("place", "place", "text"), ("status", "status", "text"),
    ("file", "source_file", "text"), ("event_type", "event_type", "text"),
    ("event_url", "event_url", "text"), ("source_record", "source_record", "integer"),
    ("raw_depth", "raw_depth", "text"), ("raw_magnitude", "raw_magnitude", "text"),
    ("raw_utc_date", "raw_utc_date", "text"), ("raw_utc_time", "raw_utc_time", "text"),
    ("raw_local_date", "raw_local_date", "text"), ("raw_local_time", "raw_local_time", "text"),
    ("raw_status", "raw_status", "text"),
]


def sources():
    """(catalog_id, ruta events.json) leyendo catalogs.json."""
    cat = json.loads((DATA / "catalogs.json").read_text(encoding="utf-8"))
    out = []
    for c in cat["catalogs"]:
        rel = c["events_url"].removeprefix("data/")
        out.append((c["id"], DATA / rel))
    return out


def clean(v):
    return None if v == "" else v


def rows_of(catalog_id, path):
    d = json.loads(path.read_text(encoding="utf-8"))
    idx = {name: i for i, name in enumerate(d["fields"])}
    for r in d["rows"]:
        yield [catalog_id] + [clean(r[idx[j]]) if j in idx else None for j, _, _ in COLS]


def main():
    srcs = sources()
    if DRY:
        for cid, p in srcs:
            print(cid, p.name, sum(1 for _ in rows_of(cid, p)), "filas")
        return
    import psycopg
    for i in range(60):
        try:
            conn = psycopg.connect(DSN, autocommit=True); break
        except Exception as e:
            print("esperando a postgres...", e); time.sleep(2)
    else:
        sys.exit("No se pudo conectar a postgres")
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS events (catalog_id text NOT NULL, "
                + ", ".join(f"{c} {t}" for _, c, t in COLS)
                + ", PRIMARY KEY (catalog_id, id))")
    cur.execute("SELECT count(*) FROM events")
    n = cur.fetchone()[0]
    if n and os.environ.get("RELOAD") != "1":
        print(f"events ya tiene {n} filas; nada que cargar."); return
    cur.execute("TRUNCATE events")
    names = ["catalog_id"] + [c for _, c, _ in COLS]
    for cid, p in srcs:
        with cur.copy(f"COPY events ({','.join(names)}) FROM STDIN") as cp:
            k = 0
            for row in rows_of(cid, p):
                cp.write_row(row); k += 1
        print(cid, k, "filas")
    cur.execute("CREATE INDEX IF NOT EXISTS events_time_idx ON events (time)")
    cur.execute("CREATE INDEX IF NOT EXISTS events_mag_idx ON events (mag)")
    cur.execute("CREATE INDEX IF NOT EXISTS events_cat_idx ON events (catalog_id)")
    for cid, _ in srcs:
        v = "events_" + cid.replace("-", "_")
        cur.execute(f"CREATE OR REPLACE VIEW {v} AS SELECT * FROM events WHERE catalog_id = '{cid}'")
    cur.execute("ANALYZE events")
    print("Carga completa.")


main()
