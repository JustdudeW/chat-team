import os
import sqlite3
import time

from flask import Flask, g, jsonify, request, send_from_directory

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "chat.db")
DAY_MS = 24 * 60 * 60 * 1000
MAX_IMG = 300_000  # максимум для аватарок (в символах)

app = Flask(__name__, static_folder=None)


def now_ms():
    return int(time.time() * 1000)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    db = g.pop("db", None)
    if db:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS chats(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, avatar TEXT NOT NULL, status TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL, uid TEXT NOT NULL,
            author TEXT NOT NULL, text TEXT NOT NULL, created_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS stories(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT NOT NULL, author TEXT NOT NULL, text TEXT NOT NULL,
            image TEXT NOT NULL, color TEXT NOT NULL, created_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS story_views(
            story_id INTEGER NOT NULL, uid TEXT NOT NULL, name TEXT NOT NULL,
            viewed_at INTEGER NOT NULL, PRIMARY KEY(story_id, uid));
        CREATE TABLE IF NOT EXISTS users(
            uid TEXT PRIMARY KEY, name TEXT NOT NULL,
            bio TEXT NOT NULL DEFAULT '', avatar TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS members(
            chat_id INTEGER NOT NULL, uid TEXT NOT NULL, PRIMARY KEY(chat_id, uid));
    """)
    # новые колонки для старой базы (если колонка уже есть — просто пропускаем)
    for col in ("avatar_img TEXT NOT NULL DEFAULT ''",
                "kind TEXT NOT NULL DEFAULT 'group'",
                "owner TEXT NOT NULL DEFAULT ''",
                "dm_key TEXT NOT NULL DEFAULT ''"):
        try:
            db.execute("ALTER TABLE chats ADD COLUMN " + col)
        except sqlite3.OperationalError:
            pass
    if db.execute("SELECT COUNT(*) FROM chats").fetchone()[0] == 0:
        db.execute("INSERT INTO chats(id,name,avatar,status) VALUES(1,'Общий чат','О','')")
    db.commit()
    db.close()


def can_access(db, chat_id, uid):
    """Группы открыты всем, личные чаты — только двоим участникам."""
    chat = db.execute("SELECT kind FROM chats WHERE id=?", (chat_id,)).fetchone()
    if not chat:
        return False
    if chat["kind"] == "group":
        return True
    return db.execute("SELECT 1 FROM members WHERE chat_id=? AND uid=?",
                      (chat_id, uid)).fetchone() is not None


@app.get("/")
def index():
    return send_from_directory(BASE, "viza.html")


# ---------- Профили ----------

@app.post("/api/users/<uid>")
def save_user(uid):
    d = request.json
    name = d["name"].strip()[:25]
    bio = d.get("bio", "")[:80]
    avatar = d.get("avatar", "")
    if not name:
        return jsonify(error="no name"), 400
    if len(avatar) > MAX_IMG:
        avatar = ""
    db = get_db()
    db.execute("INSERT INTO users(uid,name,bio,avatar) VALUES(?,?,?,?) "
               "ON CONFLICT(uid) DO UPDATE SET name=excluded.name, bio=excluded.bio, avatar=excluded.avatar",
               (uid, name, bio, avatar))
    # старые сообщения и истории подхватывают новое имя
    db.execute("UPDATE messages SET author=? WHERE uid=?", (name, uid))
    db.execute("UPDATE stories SET author=? WHERE uid=?", (name, uid))
    db.commit()
    return jsonify(ok=True)


@app.get("/api/users/<uid>")
def get_user(uid):
    row = get_db().execute("SELECT uid,name,bio,avatar FROM users WHERE uid=?", (uid,)).fetchone()
    if not row:
        return jsonify(error="not found"), 404
    return jsonify(dict(row))


# ---------- Чаты ----------

@app.get("/api/chats")
def list_chats():
    uid = request.args.get("uid", "")
    db = get_db()
    rows = db.execute("""
        SELECT c.id, c.kind, c.name, c.avatar_img, c.owner,
               (SELECT COUNT(*) FROM members m WHERE m.chat_id=c.id) AS members,
               (SELECT text FROM messages m WHERE m.chat_id=c.id ORDER BY m.id DESC LIMIT 1) AS last
        FROM chats c
        WHERE c.kind='group' OR c.id IN (SELECT chat_id FROM members WHERE uid=?)
        ORDER BY c.id DESC""", (uid,)).fetchall()
    result = []
    for r in rows:
        chat = dict(r)
        chat["avatar"] = chat["name"][:1].upper()
        if chat["kind"] == "dm":
            # в личке название и фото — это собеседник
            other = db.execute(
                "SELECT u.uid, u.name, u.avatar FROM members m JOIN users u ON u.uid=m.uid "
                "WHERE m.chat_id=? AND m.uid != ?", (chat["id"], uid)).fetchone()
            if other:
                chat["name"] = other["name"]
                chat["avatar"] = other["name"][:1].upper()
                chat["avatar_img"] = other["avatar"]
                chat["other_uid"] = other["uid"]
        result.append(chat)
    return jsonify(result)


@app.post("/api/chats")
def create_chat():
    d = request.json
    name = d["name"].strip()[:40]
    if not name:
        return jsonify(error="empty"), 400
    db = get_db()
    cur = db.execute("INSERT INTO chats(name,avatar,status,owner) VALUES(?,?,?,?)",
                     (name, name[0].upper(), "", d["uid"]))
    db.execute("INSERT INTO members(chat_id, uid) VALUES(?,?)", (cur.lastrowid, d["uid"]))
    db.commit()
    return jsonify(id=cur.lastrowid)


@app.post("/api/chats/<int:chat_id>/join")
def join_chat(chat_id):
    db = get_db()
    db.execute("INSERT OR IGNORE INTO members(chat_id, uid) "
               "SELECT id, ? FROM chats WHERE id=? AND kind='group'", (request.json["uid"], chat_id))
    db.commit()
    return jsonify(ok=True)


@app.get("/api/chats/<int:chat_id>/members")
def chat_members(chat_id):
    rows = get_db().execute(
        "SELECT u.uid, u.name, u.bio, u.avatar FROM members m JOIN users u ON u.uid=m.uid "
        "WHERE m.chat_id=? ORDER BY u.name", (chat_id,)).fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/chats/<int:chat_id>/edit")
def edit_chat(chat_id):
    d = request.json
    db = get_db()
    chat = db.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()
    # менять группу может её создатель (у «Общего чата» создателя нет — может любой)
    if not chat or chat["kind"] != "group" or chat["owner"] not in ("", d["uid"]):
        return jsonify(error="forbidden"), 403
    name = d["name"].strip()[:40] or chat["name"]
    img = d.get("avatar_img", chat["avatar_img"])
    if len(img) > MAX_IMG:
        return jsonify(error="big image"), 400
    db.execute("UPDATE chats SET name=?, avatar_img=? WHERE id=?", (name, img, chat_id))
    db.commit()
    return jsonify(ok=True)


@app.post("/api/dm")
def open_dm():
    d = request.json
    db = get_db()
    if not db.execute("SELECT 1 FROM users WHERE uid=?", (d["other"],)).fetchone():
        return jsonify(error="no user"), 404
    key = ":".join(sorted([d["uid"], d["other"]]))
    row = db.execute("SELECT id FROM chats WHERE dm_key=?", (key,)).fetchone()
    if row:
        return jsonify(id=row["id"])
    cur = db.execute("INSERT INTO chats(name,avatar,status,kind,dm_key) VALUES('','','','dm',?)", (key,))
    db.execute("INSERT INTO members(chat_id, uid) VALUES(?,?)", (cur.lastrowid, d["uid"]))
    db.execute("INSERT INTO members(chat_id, uid) VALUES(?,?)", (cur.lastrowid, d["other"]))
    db.commit()
    return jsonify(id=cur.lastrowid)


# ---------- Сообщения ----------

@app.get("/api/chats/<int:chat_id>/messages")
def get_messages(chat_id):
    db = get_db()
    if not can_access(db, chat_id, request.args.get("uid", "")):
        return jsonify(error="forbidden"), 403
    after = request.args.get("after", 0, type=int)
    rows = db.execute(
        "SELECT id,uid,author,text,created_at FROM messages "
        "WHERE chat_id=? AND id>? ORDER BY id LIMIT 500", (chat_id, after)).fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/chats/<int:chat_id>/messages")
def send_message(chat_id):
    d = request.json
    text = d["text"].strip()[:2000]
    db = get_db()
    if not text or not can_access(db, chat_id, d["uid"]):
        return jsonify(error="bad"), 400
    db.execute("INSERT INTO messages(chat_id,uid,author,text,created_at) VALUES(?,?,?,?,?)",
               (chat_id, d["uid"], d["author"][:40], text, now_ms()))
    db.commit()
    return jsonify(ok=True)


# ---------- Истории ----------

@app.get("/api/stories")
def list_stories():
    db = get_db()
    old = now_ms() - DAY_MS
    db.execute("DELETE FROM story_views WHERE story_id IN (SELECT id FROM stories WHERE created_at < ?)", (old,))
    db.execute("DELETE FROM stories WHERE created_at < ?", (old,))
    db.commit()
    rows = db.execute("SELECT *, created_at AS createdAt FROM stories ORDER BY id").fetchall()
    return jsonify([dict(r) for r in rows])


@app.post("/api/stories")
def add_story():
    d = request.json
    db = get_db()
    db.execute("INSERT INTO stories(uid, author, text, image, color, created_at) VALUES(?,?,?,?,?,?)",
               (d["uid"], d["author"], d["text"], d["image"], d["color"], now_ms()))
    db.commit()
    return jsonify(ok=True)


@app.delete("/api/stories/<int:story_id>")
def delete_story(story_id):
    db = get_db()
    uid = request.args["uid"]
    db.execute("DELETE FROM story_views WHERE story_id IN (SELECT id FROM stories WHERE id=? AND uid=?)", (story_id, uid))
    db.execute("DELETE FROM stories WHERE id=? AND uid=?", (story_id, uid))
    db.commit()
    return jsonify(ok=True)


@app.post("/api/stories/<int:story_id>/view")
def view_story(story_id):
    d = request.json
    db = get_db()
    # просмотр записывается один раз; автор свою историю не «просматривает»
    db.execute("INSERT OR IGNORE INTO story_views(story_id, uid, name, viewed_at) "
               "SELECT id, ?, ?, ? FROM stories WHERE id=? AND uid != ?",
               (d["uid"], d["name"], now_ms(), story_id, d["uid"]))
    db.commit()
    return jsonify(ok=True)


@app.get("/api/stories/<int:story_id>/views")
def story_views(story_id):
    db = get_db()
    own = db.execute("SELECT 1 FROM stories WHERE id=? AND uid=?", (story_id, request.args["uid"])).fetchone()
    if not own:  # список видит только автор
        return jsonify(error="forbidden"), 403
    rows = db.execute("SELECT name, viewed_at FROM story_views WHERE story_id=? ORDER BY viewed_at DESC",
                      (story_id,)).fetchall()
    return jsonify([dict(r) for r in rows])


if __name__ == "__main__":
    init_db()
    # 0.0.0.0 — чтобы друзья из твоей сети могли зайти по твоему IP
    app.run(host="0.0.0.0", port=5000)
