import { createHash, randomBytes, randomUUID } from "node:crypto";
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";

let database: DatabaseSync | undefined;
function db() {
  if (database) return database;
  const path =
    process.env.DESK_SHARES_DB ?? resolve(".data/desk-shares.sqlite");
  mkdirSync(dirname(path), { recursive: true });
  const connection = new DatabaseSync(path);
  connection.exec(`PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS desk_shares (
      id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, topic TEXT NOT NULL,
      listed INTEGER NOT NULL, snapshot TEXT NOT NULL, imports INTEGER NOT NULL DEFAULT 0, updatedAt TEXT NOT NULL
    ); CREATE INDEX IF NOT EXISTS desk_listing ON desk_shares(listed,updatedAt);`);
  database = connection;
  return connection;
}
const digest = (token: string) =>
  createHash("sha256").update(token).digest("hex");
const fields = "id,title,topic,listed,imports,updatedAt";
function item(row: Record<string, unknown>) {
  return {
    ...row,
    listed: Boolean(row.listed),
    ...(typeof row.snapshot === "string"
      ? { snapshot: JSON.parse(row.snapshot) }
      : {}),
  };
}
export function publish(
  title: string,
  topic: string,
  listed: boolean,
  snapshot: unknown,
) {
  const id = randomUUID();
  const ownerToken = randomBytes(32).toString("base64url");
  db()
    .prepare(
      "INSERT INTO desk_shares (id,owner,title,topic,listed,snapshot,updatedAt) VALUES(?,?,?,?,?,?,?)",
    )
    .run(
      id,
      digest(ownerToken),
      title,
      topic,
      Number(listed),
      JSON.stringify(snapshot),
      new Date().toISOString(),
    );
  return { id, ownerToken };
}
export function browse(
  q: string,
  topic: string,
  popular: boolean,
  kind: string,
) {
  const order = popular ? "imports DESC, updatedAt DESC" : "updatedAt DESC";
  return db()
    .prepare(
      `SELECT ${fields} FROM desk_shares WHERE listed=1 AND instr(lower(title),lower(?))>0
    AND (?='' OR topic=?) AND (?='' OR EXISTS (
      SELECT 1 FROM json_each(snapshot,'$.blocks') block
      WHERE COALESCE(json_extract(block.value,'$.query.type'),'static')=?
    )) ORDER BY ${order},id LIMIT 200`,
    )
    .all(q, topic, topic, kind, kind)
    .map(item);
}
export function view(id: string, imported = false) {
  const row = imported
    ? db()
        .prepare(
          `UPDATE desk_shares SET imports=imports+1 WHERE id=? RETURNING ${fields}, snapshot`,
        )
        .get(id)
    : db()
        .prepare(`SELECT ${fields},snapshot FROM desk_shares WHERE id=?`)
        .get(id);
  return row ? item(row) : null;
}
export function manage(
  id: string,
  token: string,
  change?: { title?: string; topic?: string; listed?: boolean },
) {
  if (!change)
    return db()
      .prepare("DELETE FROM desk_shares WHERE id=? AND owner=?")
      .run(id, digest(token)).changes;
  return db()
    .prepare(
      "UPDATE desk_shares SET title=COALESCE(?,title), topic=COALESCE(?,topic), listed=COALESCE(?,listed), updatedAt=? WHERE id=? AND owner=?",
    )
    .run(
      change.title ?? null,
      change.topic ?? null,
      change.listed === undefined ? null : Number(change.listed),
      new Date().toISOString(),
      id,
      digest(token),
    ).changes;
}
