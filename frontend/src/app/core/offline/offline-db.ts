/** Minimal IndexedDB queue for offline expense drafts (no Dexie dependency). */

export interface LocalOfflineDraft {
  id: string;
  user_id: string;
  payload_json: string;
  created_at: string;
  status: 'queued' | 'failed';
  last_error?: string | null;
}

const DB_NAME = 'eq-finance-offline';
const DB_VERSION = 2;
const STORE = 'drafts';

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === 'undefined') {
      reject(new Error('IndexedDB unavailable'));
      return;
    }
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE)) {
        const store = db.createObjectStore(STORE, { keyPath: 'id' });
        store.createIndex('by_user', 'user_id', { unique: false });
      } else {
        const tx = req.transaction;
        const store = tx?.objectStore(STORE);
        if (store && !store.indexNames.contains('by_user')) {
          store.createIndex('by_user', 'user_id', { unique: false });
        }
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error ?? new Error('IndexedDB open failed'));
  });
}

function txDone(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error ?? new Error('IndexedDB tx failed'));
    tx.onabort = () => reject(tx.error ?? new Error('IndexedDB tx aborted'));
  });
}

export async function enqueueLocalDraft(
  user_id: string,
  payload_json: string,
): Promise<LocalOfflineDraft> {
  if (!user_id) throw new Error('user_id required for offline drafts');
  JSON.parse(payload_json); // validate
  const draft: LocalOfflineDraft = {
    id: crypto.randomUUID(),
    user_id,
    payload_json,
    created_at: new Date().toISOString(),
    status: 'queued',
    last_error: null,
  };
  const db = await openDb();
  const tx = db.transaction(STORE, 'readwrite');
  tx.objectStore(STORE).put(draft);
  await txDone(tx);
  db.close();
  return draft;
}

export async function listLocalDrafts(user_id: string): Promise<LocalOfflineDraft[]> {
  const db = await openDb();
  const tx = db.transaction(STORE, 'readonly');
  const store = tx.objectStore(STORE);
  let rows: LocalOfflineDraft[];
  if (store.indexNames.contains('by_user')) {
    const req = store.index('by_user').getAll(user_id);
    rows = await new Promise<LocalOfflineDraft[]>((resolve, reject) => {
      req.onsuccess = () => resolve((req.result as LocalOfflineDraft[]) ?? []);
      req.onerror = () => reject(req.error ?? new Error('IndexedDB list failed'));
    });
  } else {
    const req = store.getAll();
    const all = await new Promise<LocalOfflineDraft[]>((resolve, reject) => {
      req.onsuccess = () => resolve((req.result as LocalOfflineDraft[]) ?? []);
      req.onerror = () => reject(req.error ?? new Error('IndexedDB list failed'));
    });
    rows = all.filter((r) => r.user_id === user_id);
  }
  await txDone(tx);
  db.close();
  return rows.sort((a, b) => a.created_at.localeCompare(b.created_at));
}

export async function deleteLocalDraft(id: string): Promise<void> {
  const db = await openDb();
  const tx = db.transaction(STORE, 'readwrite');
  tx.objectStore(STORE).delete(id);
  await txDone(tx);
  db.close();
}

export async function clearLocalDraftsForUser(user_id: string): Promise<void> {
  const rows = await listLocalDrafts(user_id);
  if (!rows.length) return;
  const db = await openDb();
  const tx = db.transaction(STORE, 'readwrite');
  const store = tx.objectStore(STORE);
  for (const row of rows) {
    store.delete(row.id);
  }
  await txDone(tx);
  db.close();
}

export async function clearAllLocalDrafts(): Promise<void> {
  const db = await openDb();
  const tx = db.transaction(STORE, 'readwrite');
  tx.objectStore(STORE).clear();
  await txDone(tx);
  db.close();
}

export async function markLocalDraftFailed(id: string, last_error: string): Promise<void> {
  const db = await openDb();
  const tx = db.transaction(STORE, 'readwrite');
  const store = tx.objectStore(STORE);
  const getReq = store.get(id);
  const row = await new Promise<LocalOfflineDraft | undefined>((resolve, reject) => {
    getReq.onsuccess = () => resolve(getReq.result as LocalOfflineDraft | undefined);
    getReq.onerror = () => reject(getReq.error ?? new Error('IndexedDB get failed'));
  });
  if (row) {
    row.status = 'failed';
    row.last_error = last_error;
    store.put(row);
  }
  await txDone(tx);
  db.close();
}
