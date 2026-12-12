import { randomUUID } from "node:crypto";
import { existsSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";

let database: DatabaseSync | undefined;
function db() {
  if (database) return database;
  const legacyPath = resolve(".data/desk-shares.sqlite");
  const path = process.env.RESEARCH_CANVAS_SHARES_DB ?? process.env.DESK_SHARES_DB ??
    (existsSync(legacyPath) ? legacyPath : resolve(".data/research-canvas-shares.sqlite"));
  mkdirSync(dirname(path), { recursive: true });
  const connection = new DatabaseSync(path);
  connection.exec("PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL; BEGIN IMMEDIATE");
  try {
    if (connection.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_shares'").get()) {
      connection.exec("ALTER TABLE desk_shares RENAME TO research_canvas_shares; DROP INDEX IF EXISTS desk_listing");
    }
    connection.exec(`
    CREATE TABLE IF NOT EXISTS research_canvas_shares (
      id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, topic TEXT NOT NULL,
      listed INTEGER NOT NULL, snapshot TEXT NOT NULL, imports INTEGER NOT NULL DEFAULT 0, updatedAt TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS research_canvas_listing ON research_canvas_shares(listed,updatedAt);
    CREATE INDEX IF NOT EXISTS research_canvas_owner ON research_canvas_shares(owner,updatedAt);
    CREATE TABLE IF NOT EXISTS research_canvas_live_shares (
      threadId TEXT PRIMARY KEY, id TEXT NOT NULL UNIQUE, listed INTEGER NOT NULL,
      topic TEXT NOT NULL, updatedAt TEXT NOT NULL, title TEXT NOT NULL,
      kinds TEXT NOT NULL, revision INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS research_canvas_live_listing ON research_canvas_live_shares(listed,updatedAt);
    `);
    // Preserve live links created before the library indexed dashboard details.
    const columns = new Set(connection.prepare("PRAGMA table_info(research_canvas_live_shares)")
      .all().map(column => column.name));
    for (const [column, definition] of Object.entries({
      title: "TEXT NOT NULL DEFAULT '공유 대시보드'",
      kinds: "TEXT NOT NULL DEFAULT '[]'",
      revision: "INTEGER NOT NULL DEFAULT -1",
    })) {
      if (!columns.has(column)) connection.exec(
        `ALTER TABLE research_canvas_live_shares ADD COLUMN ${column} ${definition}`,
      );
    }
    connection.exec("COMMIT");
  } catch (error) {
    connection.exec("ROLLBACK");
    connection.close();
    throw error;
  }
  database = connection;
  return connection;
}
// Legacy owner values are token hashes. Never assign them to a signed-in user.
const ownerKey = (userId: string) => `user:${userId}`;
const fields = "id,title,topic,listed,imports,updatedAt";
function item({ live, ...row }: Record<string, unknown>) {
  return {
    ...row,
    listed: Boolean(row.listed),
    ...(live ? { live: true } : {}),
    ...(typeof row.snapshot === "string"
      ? { snapshot: JSON.parse(row.snapshot) }
      : {}),
  };
}
export function publicationsByOwner(userId: string) {
  return db()
    .prepare(`SELECT ${fields} FROM research_canvas_shares WHERE owner=? ORDER BY updatedAt DESC,id`)
    .all(ownerKey(userId))
    .map(item);
}

export function publish(
  userId: string,
  title: string,
  topic: string,
  listed: boolean,
  snapshot: unknown,
) {
  const id = randomUUID();
  db()
    .prepare(
      "INSERT INTO research_canvas_shares (id,owner,title,topic,listed,snapshot,updatedAt) VALUES(?,?,?,?,?,?,?)",
    )
    .run(
      id,
      ownerKey(userId),
      title,
      topic,
      Number(listed),
      JSON.stringify(snapshot),
      new Date().toISOString(),
    );
  return { id };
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
      `SELECT ${fields},NULL AS live FROM research_canvas_shares WHERE listed=1 AND instr(lower(title),lower(?))>0
    AND (?='' OR topic=?) AND (?='' OR EXISTS (
      SELECT 1 FROM json_each(snapshot,'$.blocks') block
      WHERE COALESCE(json_extract(block.value,'$.query.type'),'static')=?
    ))
    UNION ALL
    SELECT id,title,topic,listed,0 AS imports,updatedAt,1 AS live
    FROM research_canvas_live_shares WHERE listed=1 AND instr(lower(title),lower(?))>0
    AND (?='' OR topic=?) AND (?='' OR EXISTS (SELECT 1 FROM json_each(kinds) WHERE value=?))
    ORDER BY ${order},id LIMIT 200`,
    )
    .all(q, topic, topic, kind, kind, q, topic, topic, kind, kind)
    .map(item);
}
export function view(id: string, imported = false) {
  const row = imported
    ? db()
        .prepare(
          `UPDATE research_canvas_shares SET imports=imports+1 WHERE id=? RETURNING ${fields}, snapshot`,
        )
        .get(id)
    : db()
        .prepare(`SELECT ${fields},snapshot FROM research_canvas_shares WHERE id=?`)
        .get(id);
  return row ? item(row) : null;
}
export function manage(
  id: string,
  userId: string,
  change?: { title?: string; topic?: string; listed?: boolean },
) {
  if (!change)
    return db()
      .prepare("DELETE FROM research_canvas_shares WHERE id=? AND owner=?")
      .run(id, ownerKey(userId)).changes;
  return db()
    .prepare(
      "UPDATE research_canvas_shares SET title=COALESCE(?,title), topic=COALESCE(?,topic), listed=COALESCE(?,listed), updatedAt=? WHERE id=? AND owner=?",
    )
    .run(
      change.title ?? null,
      change.topic ?? null,
      change.listed === undefined ? null : Number(change.listed),
      new Date().toISOString(),
      id,
      ownerKey(userId),
    ).changes;
}

type LiveShare = {
  id: string;
  threadId: string;
  listed: boolean;
  topic: string;
  updatedAt: string;
};

function liveShare(row: Record<string, unknown>): LiveShare {
  return {
    id: String(row.id),
    threadId: String(row.threadId),
    listed: Boolean(row.listed),
    topic: String(row.topic),
    updatedAt: String(row.updatedAt),
  };
}

export function findLiveShare(key: "id" | "threadId", value: string) {
  const row = db().prepare(`SELECT * FROM research_canvas_live_shares WHERE ${key}=?`).get(value);
  return row ? liveShare(row) : null;
}

type LiveListing = { title: string; kinds: string[]; revision: number };

export function saveLiveShare(threadId: string, listed: boolean, topic: string, listing: LiveListing) {
  const row = db().prepare(`
    INSERT INTO research_canvas_live_shares (threadId,id,listed,topic,updatedAt,title,kinds,revision)
    VALUES(?,?,?,?,?,?,?,?)
    ON CONFLICT(threadId) DO UPDATE SET
      listed=excluded.listed, topic=excluded.topic,
      updatedAt=CASE WHEN listed<>excluded.listed OR topic<>excluded.topic THEN excluded.updatedAt ELSE updatedAt END,
      title=CASE WHEN excluded.revision >= revision THEN excluded.title ELSE title END,
      kinds=CASE WHEN excluded.revision >= revision THEN excluded.kinds ELSE kinds END,
      revision=max(revision,excluded.revision)
    RETURNING *
  `).get(threadId, randomUUID(), Number(listed), topic, new Date().toISOString(),
    listing.title, JSON.stringify(listing.kinds), listing.revision);
  return liveShare(row!);
}

export function revokeLiveShare(threadId: string) {
  db().prepare("DELETE FROM research_canvas_live_shares WHERE threadId=?").run(threadId);
}

export function refreshLiveListing(id: string, listing: LiveListing) {
  db().prepare(`
    UPDATE research_canvas_live_shares SET title=?,kinds=?,revision=? WHERE id=? AND revision<?
  `).run(listing.title, JSON.stringify(listing.kinds), listing.revision, id, listing.revision);
}
