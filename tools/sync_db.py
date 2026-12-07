"""Daten zwischen Supabase und der lokalen Datenbank kopieren – ohne etwas zu verlieren.

    python -m tools.sync_db holen             # Supabase  → lokal (einmal, zu Beginn der lokalen Phase)
    python -m tools.sync_db pruefen           # nur vergleichen, nichts schreiben
    python -m tools.sync_db zurueck           # lokal → Supabase (beim Online-Gehen; vorher lokale Sicherung)
    python -m tools.sync_db wiederherstellen wr_backup_20261231_1200   # Sicherung → Supabase

Die lokale Datenbank ist `postgresql://localhost:5432/wortradar` (Option --lokal). Die Supabase-Adresse liest
das Werkzeug zur Laufzeit selbst aus der DATABASE_URL in der .env (nicht aus der Shell-Umgebung).

Kern ist `copy_all()`: ersetzt ALLE Daten der WortRadar-Tabellen im Ziel durch die der Quelle und tauscht dabei
die Nutzer-ID aus (Supabase-UUID ↔ „local“). Alles in einer Transaktion; stimmen die Zeilenzahlen am Ende nicht,
wird zurückgerollt.
"""
from __future__ import annotations

import argparse
import json
import re
import socket
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import psycopg2
import psycopg2.extensions
import psycopg2.extras
from psycopg2 import sql

from core import pg

ROOT = Path(__file__).resolve().parent.parent
SYNC_FILE = ROOT / "data" / "sync.json"
LOKAL_DSN = "postgresql://localhost:5432/wortradar"
APP_PORT = 8000

# Alle WortRadar-Tabellen in Fremdschlüssel-Reihenfolge (Eltern vor Kindern).
# Neue Tabelle in einer Migration → hier eintragen (tests/test_sync_db.py prüft die Vollständigkeit).
TABLES: list[str] = [
    "public.lemmas", "public.dictionary", "public.documents", "public.lines", "public.tokens",
    "public.knowledge", "public.test_answers", "public.meta", "public.lexikon",
    "songs.songs", "songs.song_isrcs", "songs.song_translations", "songs.lines", "songs.words",
    "songs.occurrences", "songs.line_translations", "songs.occurrence_translations", "songs.cards",
    "songs.translation_cache", "songs.llm_usage", "songs.app_config",
    "songs.playlists", "songs.playlist_songs", "songs.card_states", "songs.reviews", "songs.settings",
]
# Gibt es in einer älteren Datenbank noch nicht (kommt mit einer späteren Migration).
OPTIONAL: set[str] = {"songs.app_config"}
# Kinder von public.documents (keine eigene user_id-Spalte): gehören dem Nutzer des Dokuments.
DOC_CHILDREN: set[str] = {"public.lines", "public.tokens"}
# Nicht kopieren, gehört zur Datenbank selbst.
IGNORED_TABLES: set[str] = {"public.schema_migrations"}
# Spalte, deren Maximum zeigt, ob sich eine Tabelle seit dem Holen verändert hat (ergänzt die Zeilenzahl).
MARKER_COLUMNS = ("updated_at", "reviewed_at", "added_at", "created_at")


class SyncAbbruch(Exception):
    """Fachlicher Abbruch mit deutscher Meldung für den Nutzer (nichts wurde im Ziel verändert)."""


# ─── Adressen ────────────────────────────────────────────────────────────────
def is_local(dsn: str) -> bool:
    return (urlparse(dsn).hostname or "") in ("", "localhost", "127.0.0.1")


def with_db(dsn: str, name: str) -> str:
    u = urlparse(dsn)
    return urlunparse(u._replace(path="/" + name))


def read_env_value(text: str, key: str) -> str | None:
    """Wert einer Zeile KEY=value aus dem Text einer .env-Datei (ohne Anführungszeichen)."""
    value = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == key:
            value = v.strip().strip('"').strip("'")
    return value or None


def supabase_dsn() -> str:
    """DATABASE_URL aus der .env des Projekts. Muss ein entfernter Host sein, sonst Abbruch."""
    from songs import config  # noqa: PLC0415

    if not config.ENV_FILE.exists():
        raise SyncAbbruch("Keine .env im Projektordner – Supabase-Adresse (DATABASE_URL) unbekannt.")
    url = read_env_value(config.ENV_FILE.read_text(encoding="utf-8"), "DATABASE_URL")
    if not url:
        raise SyncAbbruch("In der .env steht keine DATABASE_URL.")
    if is_local(url):
        raise SyncAbbruch("Die DATABASE_URL in der .env zeigt auf einen lokalen Host, nicht auf Supabase.")
    return url


def app_running() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", APP_PORT), timeout=0.5):
            return True
    except OSError:
        return False


# ─── Hilfen auf einer Verbindung ─────────────────────────────────────────────
def _split(table: str) -> tuple[str, str]:
    schema, name = table.split(".", 1)
    return schema, name


def _ident(table: str) -> sql.Composable:
    schema, name = _split(table)
    return sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier(name))


def existing_tables(cur) -> set[str]:
    cur.execute(
        "SELECT table_schema || '.' || table_name FROM information_schema.tables "
        "WHERE table_schema IN ('public', 'songs') AND table_type = 'BASE TABLE'"
    )
    return {r[0] for r in cur.fetchall()} - IGNORED_TABLES


def columns(cur, table: str) -> list[str]:
    schema, name = _split(table)
    cur.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s "
        "ORDER BY ordinal_position", (schema, name))
    return [r[0] for r in cur.fetchall()]


def migration_names(cur) -> set[str]:
    cur.execute("SELECT to_regclass('public.schema_migrations') IS NOT NULL")
    if not cur.fetchone()[0]:
        return set()
    cur.execute("SELECT name FROM public.schema_migrations")
    return {r[0] for r in cur.fetchall()}


def set_identity(cur, uid: str) -> None:
    """RLS gilt auch für den Eigentümer (FORCE ROW LEVEL SECURITY): Nutzer und Worker-Rechte melden."""
    cur.execute("SELECT set_config('app.user_id', %s, false), set_config('app.worker', '1', false)", (uid,))


def open_read(dsn: str, uid: str):
    raw = psycopg2.connect(dsn, keepalives=1, keepalives_idle=30, connect_timeout=15)
    raw.set_session(isolation_level=psycopg2.extensions.ISOLATION_LEVEL_REPEATABLE_READ,
                    readonly=True, autocommit=False)
    set_identity(raw.cursor(), uid)
    return raw


def user_ids(cur, tables: list[str]) -> dict[tuple[str, str], int]:
    """(Tabelle, user_id) → Anzahl, für alle vorhandenen Tabellen mit einer user_id-Spalte."""
    found: dict[tuple[str, str], int] = {}
    for t in tables:
        if "user_id" not in columns(cur, t):
            continue
        cur.execute(sql.SQL("SELECT user_id, count(*) FROM {} GROUP BY 1").format(_ident(t)))
        for uid, n in cur.fetchall():
            found[(t, uid)] = n
    return found


def _fremde(found: dict[tuple[str, str], int], erlaubt: set[str]) -> list[tuple[str, str, int]]:
    return sorted((t, u, n) for (t, u), n in found.items() if u not in erlaubt)


def _nur(cur, table: str, uid: str, nur_nutzer: bool) -> tuple[sql.Composable, tuple]:
    """WHERE-Teil, der bei `nur_nutzer` nur die Zeilen des Nutzers `uid` auswählt (gemeinsame Tabellen: alles)."""
    if not nur_nutzer:
        return sql.SQL(""), ()
    if table in DOC_CHILDREN:
        return sql.SQL(" WHERE doc_id IN (SELECT id FROM public.documents WHERE user_id = %s)"), (uid,)
    if "user_id" in columns(cur, table):
        return sql.SQL(" WHERE user_id = %s"), (uid,)
    return sql.SQL(""), ()


def count_rows(cur, table: str, uid: str = "", nur_nutzer: bool = False) -> int:
    where, params = _nur(cur, table, uid, nur_nutzer)
    cur.execute(sql.SQL("SELECT count(*) FROM {}").format(_ident(table)) + where, params)
    return cur.fetchone()[0]


def alle_nutzer(cur, found: dict[tuple[str, str], int]) -> set[str]:
    """Alle bekannten Nutzer-IDs: aus den Tabellen und (wenn lesbar) aus auth.users."""
    users = {u for (_, u) in found if u}
    try:
        cur.execute("SELECT id::text FROM auth.users")
        users |= {r[0] for r in cur.fetchall()}
    except psycopg2.Error:
        cur.connection.rollback()
    return users


def lexikon_fremde(cur, users: set[str], erlaubt: set[str]) -> list[tuple[str, str, int]]:
    """public.lexikon ist per Zeilensicherheit nur für den jeweiligen Nutzer sichtbar: je Nutzer einzeln zählen."""
    out = []
    if "public.lexikon" not in existing_tables(cur):
        return out
    for u in sorted(users - erlaubt):
        set_identity(cur, u)
        n = count_rows(cur, "public.lexikon")
        if n:
            out.append(("public.lexikon", u, n))
    return out


def marker(cur, table: str) -> str | None:
    cols = columns(cur, table)
    for c in MARKER_COLUMNS:
        if c in cols:
            cur.execute(sql.SQL("SELECT max({})::text FROM {}").format(sql.Identifier(c), _ident(table)))
            return cur.fetchone()[0]
    return None


def snapshot(dsn: str, uid: str) -> dict:
    """Zeilenzahl und Änderungsmarke je Tabelle (nur lesen)."""
    raw = open_read(dsn, uid)
    try:
        cur = raw.cursor()
        have = existing_tables(cur)
        return {
            "zeilen": {t: count_rows(cur, t) for t in TABLES if t in have},
            "marker": {t: m for t in TABLES if t in have and (m := marker(cur, t)) is not None},
        }
    finally:
        raw.close()


# ─── Der Kern ────────────────────────────────────────────────────────────────
def copy_all(src_dsn: str, dst_dsn: str, src_uid: str, dst_uid: str, *, dry_run: bool = False,
             nur_nutzer: bool = False, log=lambda msg: None) -> dict[str, tuple[int, int]]:
    """Ersetzt alle Daten im Ziel durch die der Quelle (Nutzer-ID src_uid → dst_uid).

    `nur_nutzer`: aus der Quelle nur die Zeilen von src_uid (plus die gemeinsamen Katalog-Tabellen) übernehmen;
    Daten anderer Nutzer in der Quelle werden weder kopiert noch verändert.

    Rückgabe: Tabelle → (Zeilen in der Quelle, Zeilen im Ziel nach dem Kopieren). Bei `dry_run` wird nichts
    migriert oder geschrieben; das Ziel zeigt dann den aktuellen Stand.
    Wirft SyncAbbruch, ohne das Ziel zu verändern, wenn etwas nicht stimmt."""
    src = open_read(src_dsn, src_uid)
    dst = psycopg2.connect(dst_dsn, keepalives=1, keepalives_idle=30, connect_timeout=15)
    try:
        scur = src.cursor()
        # 1. Prüfungen, die nur lesen (vor jeder Änderung am Ziel, auch vor dem Migrieren).
        s_have = existing_tables(scur)
        s_tables = [t for t in TABLES if t in s_have]
        unbekannt = sorted(s_have - set(TABLES))
        if unbekannt:
            raise SyncAbbruch("Tabellen in der Quelle, die tools/sync_db.TABLES nicht kennt (würden verloren gehen): "
                              + ", ".join(unbekannt))
        fehlt = [t for t in TABLES if t not in s_have and t not in OPTIONAL]
        if fehlt:
            raise SyncAbbruch("Tabellen fehlen in der Quelle: " + ", ".join(fehlt))
        found_s = user_ids(scur, s_tables)
        fremde = [] if nur_nutzer else _fremde(found_s, {src_uid, ""}) + lexikon_fremde(
            scur, alle_nutzer(scur, found_s), {src_uid, ""})
        set_identity(scur, src_uid)
        if fremde:
            raise SyncAbbruch(_fremde_text("Quelle", src_uid, fremde))

        dst.autocommit = True
        dcur = dst.cursor()
        set_identity(dcur, dst_uid)              # Zeilensicherheit gilt auch für den Eigentümer: Worker-Sicht
        d_have = existing_tables(dcur)
        found_d = user_ids(dcur, [t for t in TABLES if t in d_have])
        d_fremde = _fremde(found_d, {dst_uid, ""}) + lexikon_fremde(dcur, alle_nutzer(dcur, found_d), {dst_uid, ""})
        set_identity(dcur, dst_uid)
        if d_fremde:
            raise SyncAbbruch(_fremde_text("Ziel", dst_uid, d_fremde))

        # 2. Ziel auf den Stand der Migrationen bringen.
        if not dry_run:
            applied = pg.migrate(dst_dsn)
            if applied:
                log("Migrationen im Ziel angewendet: " + ", ".join(applied))
            d_have = existing_tables(dcur)
        unbekannt_d = sorted(d_have - set(TABLES))
        if unbekannt_d:
            raise SyncAbbruch("Tabellen im Ziel, die tools/sync_db.TABLES nicht kennt: " + ", ".join(unbekannt_d))
        zu_neu = sorted(migration_names(scur) - migration_names(dcur))
        if zu_neu and not dry_run:
            raise SyncAbbruch("Die Quelle hat Migrationen, die dem Ziel fehlen (Code zu alt?): " + ", ".join(zu_neu))
        fehlt_d = [t for t in s_tables if t not in d_have]
        if fehlt_d and not dry_run:
            raise SyncAbbruch("Tabellen fehlen im Ziel: " + ", ".join(fehlt_d))

        counts_src = {t: count_rows(scur, t, src_uid, nur_nutzer) for t in s_tables}
        if dry_run:
            return {t: (counts_src[t], count_rows(dcur, t) if t in d_have else 0) for t in s_tables}

        # 3. Kopieren: eine Transaktion im Ziel.
        dst.autocommit = False
        dcur = dst.cursor()
        set_identity(dcur, dst_uid)
        dcur.execute(sql.SQL("TRUNCATE {} RESTART IDENTITY CASCADE").format(
            sql.SQL(", ").join(_ident(t) for t in TABLES if t in d_have)))
        try:
            for i, t in enumerate(s_tables):
                n = _copy_table(src, dst, dcur, t, src_uid, dst_uid, i, nur_nutzer)
                log(f"  {t}: {n} Zeilen")
            _fix_sequences(dcur, s_tables)
            result = {t: (counts_src[t], count_rows(dcur, t)) for t in s_tables}
            falsch = [f"{t} ({a} → {b})" for t, (a, b) in result.items() if a != b]
            if falsch:
                raise SyncAbbruch("Zeilenzahlen stimmen nicht überein: " + ", ".join(falsch))
            dst.commit()
        except BaseException:
            dst.rollback()
            raise
        return result
    finally:
        src.close()
        dst.close()


def _fremde_text(seite: str, uid: str, fremde: list[tuple[str, str, int]]) -> str:
    zeilen = "\n".join(f"  {t}: user_id „{u}“ ({n} Zeilen)" for t, u, n in fremde)
    return (f"{seite}: Es gibt Daten anderer Nutzer als „{uid}“. Aus Sicherheitsgründen wird nichts kopiert "
            f"(es würden Daten anderer Nutzer verloren gehen oder vermischt):\n{zeilen}")


def _copy_table(src, dst, dcur, table: str, src_uid: str, dst_uid: str, index: int, nur_nutzer: bool = False) -> int:
    scur = src.cursor()
    s_cols, d_cols = columns(scur, table), set(columns(dcur, table))
    cols = [c for c in s_cols if c in d_cols]
    ui = cols.index("user_id") if "user_id" in cols else None
    query = sql.SQL("SELECT {} FROM {}").format(sql.SQL(", ").join(map(sql.Identifier, cols)), _ident(table))
    insert = sql.SQL("INSERT INTO {} ({}) VALUES %s").format(
        _ident(table), sql.SQL(", ").join(map(sql.Identifier, cols)))
    n = 0
    reader = src.cursor(name=f"sync_{index}")        # serverseitig: große Tabellen nicht komplett in den Speicher
    reader.itersize = 5000
    where, params = _nur(scur, table, src_uid, nur_nutzer)
    reader.execute(query + where, params)
    while True:
        rows = reader.fetchmany(5000)
        if not rows:
            break
        if ui is not None and src_uid != dst_uid:
            rows = [tuple(dst_uid if (j == ui and v == src_uid) else v for j, v in enumerate(r)) for r in rows]
        psycopg2.extras.execute_values(dcur, insert, rows, page_size=1000)
        n += len(rows)
    reader.close()
    return n


def _fix_sequences(dcur, tables: list[str]) -> None:
    """Nach dem Kopieren mit festen IDs müssen die Zähler hinter die größte ID."""
    for t in tables:
        schema, name = _split(t)
        dcur.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s "
            "AND column_default LIKE 'nextval%%'", (schema, name))
        for (col,) in dcur.fetchall():
            dcur.execute(
                sql.SQL("SELECT setval(pg_get_serial_sequence(%s, %s), COALESCE(MAX({}), 0) + 1, false) FROM {}")
                .format(sql.Identifier(col), _ident(t)), (t, col))


# ─── Kommandozeile ───────────────────────────────────────────────────────────
def _tabelle(result: dict[str, tuple[int, int]]) -> str:
    w = max(len(t) for t in result) if result else 10
    return "\n".join(f"  {t:<{w}}  {a:>9}  {b:>9}" for t, (a, b) in result.items())


def _lese_sync() -> dict:
    if not SYNC_FILE.exists():
        raise SyncAbbruch("data/sync.json fehlt – erst `python -m tools.sync_db holen` ausführen.")
    return json.loads(SYNC_FILE.read_text(encoding="utf-8"))


def _schreibe_sync(daten: dict) -> None:
    SYNC_FILE.parent.mkdir(exist_ok=True)
    SYNC_FILE.write_text(json.dumps(daten, indent=2, ensure_ascii=False), encoding="utf-8")


def _lokal(args) -> str:
    dsn = args.lokal or LOKAL_DSN
    if not is_local(dsn):
        raise SyncAbbruch("--lokal muss ein lokaler Host sein.")
    return dsn


def _bestaetigen(frage: str, wort: str) -> None:
    antwort = input(f"{frage}\nZum Bestätigen „{wort}“ eintippen: ").strip()
    if antwort != wort:
        raise SyncAbbruch("Abgebrochen (nichts geändert).")


def _nur_ohne_app() -> None:
    if app_running():
        raise SyncAbbruch(f"WortRadar läuft noch (Port {APP_PORT}). Erst die App beenden: kill $(lsof -ti :{APP_PORT})")


def _supabase_uid(dsn: str, explicit: str | None) -> str:
    raw = open_read(dsn, "")
    try:
        cur = raw.cursor()
        have = existing_tables(cur)
        found = user_ids(cur, [t for t in TABLES if t in have])
    finally:
        raw.close()
    users: dict[str, int] = {}
    for (_, u), n in found.items():
        if u != "":
            users[u] = users.get(u, 0) + n
    if explicit:
        return explicit
    if not users:
        raise SyncAbbruch("In Supabase gibt es keine Nutzerdaten.")
    if len(users) > 1:
        liste = "\n".join(f"  {u}: {n} Zeilen" for u, n in sorted(users.items()))
        raise SyncAbbruch("In Supabase gibt es mehrere Nutzer-IDs. Mit `nutzer` ansehen, wem was gehört, dann "
                          "`holen --nutzer <id>` (holt nur die Daten dieses Nutzers):\n" + liste)
    return next(iter(users))


def cmd_holen(args) -> None:
    lokal, remote = _lokal(args), supabase_dsn()
    _nur_ohne_app()
    uid = _supabase_uid(remote, args.nutzer)
    # Nicht aus Versehen lokale Arbeit überschreiben.
    lokal_daten = 0
    try:
        raw = open_read(lokal, "local")
        try:
            cur = raw.cursor()
            have = existing_tables(cur)
            lokal_daten = sum(count_rows(cur, t) for t in ("public.documents", "public.knowledge", "public.lexikon",
                                                          "songs.playlists", "songs.reviews") if t in have)
        finally:
            raw.close()
    except psycopg2.OperationalError as e:
        raise SyncAbbruch(f"Lokale Datenbank nicht erreichbar ({e}). Läuft Postgres? brew services start postgresql@16")
    if (SYNC_FILE.exists() or lokal_daten) and not args.trocken:
        if not args.neu:
            raise SyncAbbruch("Lokal gibt es schon Daten (oder data/sync.json). `holen` würde sie ÜBERSCHREIBEN. "
                              "Nur mit --neu, wenn du das wirklich willst.")
        _bestaetigen("Lokalen Stand (inkl. Lernfortschritt) durch Supabase ersetzen?", "LOKAL ÜBERSCHREIBEN")
    print(f"Hole Supabase-Nutzer {uid} → lokal …")
    result = copy_all(remote, lokal, uid, "local", dry_run=args.trocken, nur_nutzer=bool(args.nutzer), log=print)
    print(f"\n  {'Tabelle':<34}{'Quelle':>9}  {'Ziel':>9}\n{_tabelle(result)}")
    if args.trocken:
        print("\nTrockenlauf: nichts geschrieben.")
        return
    snap = snapshot(remote, uid)
    _schreibe_sync({"supabase_uid": uid, "geholt_am": datetime.now().isoformat(timespec="seconds"), **snap})
    print("\nFertig. data/sync.json gespeichert.")


def cmd_nutzer(args) -> None:
    """Nur lesen: wem gehören die Daten in Supabase? (Zeilen je Tabelle, ein paar Titel, wenn lesbar die E-Mail)"""
    raw = open_read(supabase_dsn(), "")
    try:
        cur = raw.cursor()
        have = existing_tables(cur)
        found = user_ids(cur, [t for t in TABLES if t in have])
        users = sorted({u for (_, u) in found if u != ""})
        emails: dict[str, str] = {}
        try:
            cur.execute("SELECT id::text, email FROM auth.users")
            emails = {i: e for i, e in cur.fetchall()}
        except psycopg2.Error:
            raw.rollback()
            set_identity(raw.cursor(), "")
        for u in users:
            total = sum(n for (_, uu), n in found.items() if uu == u)
            print(f"\n{u}  ·  {emails.get(u, 'E-Mail nicht lesbar' if u != 'local' else 'ohne Login (lokaler Modus)')}  ·  {total} Zeilen")
            for (t, uu), n in sorted(found.items()):
                if uu == u:
                    print(f"    {t:<28}{n:>6}")
            if "public.lexikon" in have:                  # nur mit der Sicht des Nutzers sichtbar (Zeilensicherheit)
                set_identity(cur, u)
                n_lex = count_rows(cur, "public.lexikon")
                if n_lex:
                    print(f"    {'public.lexikon':<28}{n_lex:>6}")
                set_identity(cur, "")
            for table, col, label in (("public.documents", "title", "Texte"), ("songs.playlists", "title", "Sammlungen")):
                if table not in have or "user_id" not in columns(cur, table):
                    continue
                cur.execute(sql.SQL("SELECT {} FROM {} WHERE user_id = %s ORDER BY 1 LIMIT 5").format(
                    sql.Identifier(col), _ident(table)), (u,))
                titel = [r[0] for r in cur.fetchall()]
                if titel:
                    print(f"    {label}: " + " · ".join(str(t)[:40] for t in titel))
    finally:
        raw.close()


def _veraendert(remote: str, uid: str, alt: dict) -> list[str]:
    jetzt = snapshot(remote, uid)
    diffs = [t for t in sorted(set(jetzt["zeilen"]) | set(alt.get("zeilen", {})))
             if jetzt["zeilen"].get(t) != alt.get("zeilen", {}).get(t)
             or jetzt["marker"].get(t) != alt.get("marker", {}).get(t)]
    return diffs


def cmd_pruefen(args) -> None:
    lokal, remote = _lokal(args), supabase_dsn()
    sync = _lese_sync()
    uid = sync["supabase_uid"]
    a, b = snapshot(lokal, "local"), snapshot(remote, uid)
    print(f"  {'Tabelle':<34}{'lokal':>9}  {'Supabase':>9}")
    for t in TABLES:
        if t in a["zeilen"] or t in b["zeilen"]:
            print(f"  {t:<34}{a['zeilen'].get(t, '-'):>9}  {b['zeilen'].get(t, '-'):>9}")
    diffs = _veraendert(remote, uid, sync)
    if diffs:
        print("\nSupabase hat sich seit `holen` VERÄNDERT: " + ", ".join(diffs))
    else:
        print("\nSupabase ist unverändert seit `holen`.")


def _backup_name() -> str:
    return "wr_backup_" + datetime.now().strftime("%Y%m%d_%H%M")


def _create_db(lokal_dsn: str, name: str) -> str:
    raw = psycopg2.connect(with_db(lokal_dsn, "postgres"))
    raw.autocommit = True
    try:
        raw.cursor().execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    finally:
        raw.close()
    return with_db(lokal_dsn, name)


def cmd_zurueck(args) -> None:
    lokal, remote = _lokal(args), supabase_dsn()
    _nur_ohne_app()
    sync = _lese_sync()
    uid = args.nutzer or sync["supabase_uid"]
    diffs = _veraendert(remote, uid, sync)
    if diffs and not args.trotzdem:
        raise SyncAbbruch("Supabase hat sich seit `holen` verändert (" + ", ".join(diffs) + "). Zurückspielen würde "
                          "diese Änderungen überschreiben. Mit --trotzdem erzwingen.")
    name = _backup_name()
    backup = _create_db(lokal, name)
    print(f"Sicherung von Supabase → lokale Datenbank {name} …")
    copy_all(remote, backup, uid, uid, log=print)
    _bestaetigen(f"Supabase-Daten durch den lokalen Stand ersetzen? (Sicherung: {name})", "ZURÜCK")
    print("Spiele lokalen Stand nach Supabase …")
    result = copy_all(lokal, remote, "local", uid, log=print)
    print(f"\n  {'Tabelle':<34}{'lokal':>9}  {'Supabase':>9}\n{_tabelle(result)}")
    _schreibe_sync({**sync, "zurueck_am": datetime.now().isoformat(timespec="seconds"), "sicherung": name,
                    **snapshot(remote, uid)})
    print(f"\nFertig. Bei Problemen: python -m tools.sync_db wiederherstellen {name}")


def cmd_wiederherstellen(args) -> None:
    lokal, remote = _lokal(args), supabase_dsn()
    if not re.fullmatch(r"wr_backup_\d{8}_\d{4}", args.name):
        raise SyncAbbruch("Name der Sicherung muss wr_backup_JJJJMMTT_HHMM heißen.")
    sync = _lese_sync()
    uid = args.nutzer or sync["supabase_uid"]
    _bestaetigen(f"Supabase-Daten durch die Sicherung {args.name} ersetzen?", "ZURÜCK")
    result = copy_all(with_db(lokal, args.name), remote, uid, uid, log=print)
    print(f"\n  {'Tabelle':<34}{'Sicherung':>9}  {'Supabase':>9}\n{_tabelle(result)}\n\nFertig.")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tools.sync_db", description=__doc__.split("\n\n")[0])
    p.add_argument("--lokal", help=f"lokale Datenbank (Standard {LOKAL_DSN})")
    sub = p.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("holen", help="Supabase → lokal")
    h.add_argument("--nutzer", help="nur die Daten dieser Supabase-Nutzer-ID holen (andere Nutzer bleiben unberührt)")
    h.add_argument("--neu", action="store_true", help="vorhandene lokale Daten überschreiben (mit Rückfrage)")
    h.add_argument("--trocken", action="store_true", help="nur prüfen und zählen, nichts schreiben")
    h.set_defaults(fn=cmd_holen)
    sub.add_parser("pruefen", help="vergleichen, nichts schreiben").set_defaults(fn=cmd_pruefen)
    sub.add_parser("nutzer", help="zeigt, wem die Supabase-Daten gehören (nur lesen)").set_defaults(fn=cmd_nutzer)
    z = sub.add_parser("zurueck", help="lokal → Supabase (mit Sicherung)")
    z.add_argument("--nutzer")
    z.add_argument("--trotzdem", action="store_true", help="auch wenn sich Supabase seit `holen` verändert hat")
    z.set_defaults(fn=cmd_zurueck)
    w = sub.add_parser("wiederherstellen", help="Sicherung → Supabase")
    w.add_argument("name")
    w.add_argument("--nutzer")
    w.set_defaults(fn=cmd_wiederherstellen)
    args = p.parse_args(argv)
    try:
        args.fn(args)
    except SyncAbbruch as e:
        print(f"\nABBRUCH: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
