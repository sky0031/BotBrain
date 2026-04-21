/**
 * No-op Supabase client used when BotBrain runs in offline mode.
 *
 * Why this exists:
 *   BotBrain OSS was designed to store mission / audit / user-profile
 *   data in a Supabase project. A lot of UI code calls `supabase.from(...)`
 *   or `supabase.auth.getSession()` at import time or during render.
 *   If Supabase is not configured, those calls must not throw, and they
 *   must not surface real errors into the UI — the features that depend
 *   on a database simply show empty state.
 *
 *   Rather than guarding every caller with `if (!offline)`, we return
 *   this drop-in shim wherever `createClient()` is called in offline
 *   mode. Every method resolves successfully with empty data.
 *
 * Shape coverage:
 *   - `.auth.*`          : getSession / getUser / onAuthStateChange /
 *                          signOut / signInWithPassword / signUp /
 *                          updateUser / resetPasswordForEmail
 *   - `.from(table)`     : chainable query builder — `.select/.insert/
 *                          .update/.delete/.upsert/.eq/.gt/.lt/.order/
 *                          .limit/.range/.in/.match/...` all return the
 *                          same chainable thenable; awaiting yields
 *                          `{ data: [], error: null, count: 0 }`.
 *                          `.single()` / `.maybeSingle()` yield
 *                          `{ data: null, error: null }`.
 *   - `.storage.from(b)` : upload / download / remove / list /
 *                          getPublicUrl (synchronous).
 *   - `.channel(name)`   : `.on().subscribe()` chain, no-op.
 *   - `.rpc(fn, args)`   : resolves to `{ data: null, error: null }`.
 *
 * This is not an attempt at a perfect Supabase shim; it covers every
 * API path currently hit by the BotBrain frontend codebase.
 */

import type { SupabaseClient } from '@supabase/supabase-js';
import { OFFLINE_GUEST_SESSION, OFFLINE_GUEST_USER } from './offline-mode';

type AnyResult = {
  data: unknown;
  error: null;
  count: number;
  status: number;
  statusText: string;
};

const OK_LIST: AnyResult = {
  data: [],
  error: null,
  count: 0,
  status: 200,
  statusText: 'OK',
};

const OK_SINGLE: AnyResult = {
  data: null,
  error: null,
  count: 0,
  status: 200,
  statusText: 'OK',
};

// ---------------------------------------------------------------------------
// Offline persistence layer (a.k.a. "poor man's Postgres")
// ---------------------------------------------------------------------------
// A handful of tables are too important for the frontend UX to be simple
// no-ops. `robots`, in particular: the Fleet page reads from it, writes
// to it and re-reads to rerender — without persistence you cannot add a
// robot in offline mode at all.
//
// For those tables we store rows as JSON in localStorage and implement a
// minimal PostgREST-ish query builder on top. Everything else still uses
// the pure no-op builder above.

const OFFLINE_STORAGE_PREFIX = 'botbrain_offline_table_';
const PERSISTED_TABLES = new Set<string>(['robots']);

function genId(): string {
  if (
    typeof crypto !== 'undefined' &&
    typeof (crypto as Crypto & { randomUUID?: () => string }).randomUUID === 'function'
  ) {
    return (crypto as Crypto & { randomUUID: () => string }).randomUUID();
  }
  // Fallback: not a valid UUID but fine for offline use.
  return `offline-${Math.random().toString(36).slice(2)}-${Date.now().toString(36)}`;
}

function readTable(table: string): Record<string, unknown>[] {
  if (typeof window === 'undefined') return [];
  try {
    const raw = window.localStorage.getItem(OFFLINE_STORAGE_PREFIX + table);
    return raw ? (JSON.parse(raw) as Record<string, unknown>[]) : [];
  } catch {
    return [];
  }
}

function writeTable(table: string, rows: Record<string, unknown>[]): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(OFFLINE_STORAGE_PREFIX + table, JSON.stringify(rows));
  } catch (e) {
    // Quota exhausted or storage disabled. Surface once; offline mode is
    // best-effort and refusing to persist is better than crashing the UI.
    console.warn('[offline-supabase] Failed to persist table', table, e);
  }
}

type PendingOp =
  | { kind: 'select' }
  | { kind: 'insert'; values: Record<string, unknown> | Record<string, unknown>[] }
  | { kind: 'update'; values: Record<string, unknown> }
  | { kind: 'delete' }
  | { kind: 'upsert'; values: Record<string, unknown> | Record<string, unknown>[] };

/**
 * Minimal PostgREST-compatible query builder backed by localStorage.
 *
 * Supports the subset used by the BotBrain frontend: select / insert /
 * update / delete / upsert, filters (eq/neq/gt/gte/lt/lte/in/is/match/
 * like/ilike), ordering, limit/range and single/maybeSingle terminators.
 * Mutations followed by `.select()` return the mutated rows, matching
 * Supabase's `RETURNING` behaviour.
 */
function makePersistedBuilder(table: string): any {
  let op: PendingOp = { kind: 'select' };
  const filters: Array<(row: Record<string, unknown>) => boolean> = [];
  let orderField: string | null = null;
  let orderAscending = true;
  let limit: number | null = null;
  let singleMode: 'single' | 'maybeSingle' | null = null;
  let returnMutated = false;

  const now = () => new Date().toISOString();

  const cloneRows = (rows: Record<string, unknown>[]) =>
    rows.map((r) => ({ ...r }));

  const execute = (): AnyResult => {
    const rows = readTable(table);
    const matches = (r: Record<string, unknown>) => filters.every((f) => f(r));

    if (op.kind === 'select') {
      let data = rows.filter(matches);
      if (orderField) {
        const field = orderField;
        const asc = orderAscending;
        data = [...data].sort((a, b) => {
          const va = a[field] as any;
          const vb = b[field] as any;
          if (va === vb) return 0;
          const cmp = va == null ? -1 : vb == null ? 1 : va < vb ? -1 : 1;
          return asc ? cmp : -cmp;
        });
      }
      if (limit !== null) data = data.slice(0, limit);
      if (singleMode) {
        return {
          data: data[0] ?? null,
          error: null,
          count: data.length,
          status: 200,
          statusText: 'OK',
        };
      }
      return {
        data,
        error: null,
        count: data.length,
        status: 200,
        statusText: 'OK',
      };
    }

    if (op.kind === 'insert' || op.kind === 'upsert') {
      const rawValues = Array.isArray(op.values) ? op.values : [op.values];
      const nowIso = now();
      const inserted = rawValues.map((v) => ({
        id: (v as { id?: string }).id ?? genId(),
        created_at: (v as { created_at?: string }).created_at ?? nowIso,
        updated_at: (v as { updated_at?: string }).updated_at ?? nowIso,
        ...v,
      }));
      writeTable(table, [...rows, ...inserted]);
      const data = returnMutated
        ? singleMode
          ? inserted[0] ?? null
          : inserted
        : null;
      return {
        data,
        error: null,
        count: inserted.length,
        status: 201,
        statusText: 'Created',
      };
    }

    if (op.kind === 'update') {
      const nowIso = now();
      const changed: Record<string, unknown>[] = [];
      const nextRows = rows.map((r) => {
        if (!matches(r)) return r;
        const merged = { ...r, ...op.values, updated_at: nowIso };
        changed.push(merged);
        return merged;
      });
      writeTable(table, nextRows);
      const data = returnMutated
        ? singleMode
          ? changed[0] ?? null
          : changed
        : null;
      return {
        data,
        error: null,
        count: changed.length,
        status: 200,
        statusText: 'OK',
      };
    }

    if (op.kind === 'delete') {
      const keep = rows.filter((r) => !matches(r));
      const removed = rows.length - keep.length;
      writeTable(table, keep);
      return {
        data: returnMutated ? cloneRows(rows.filter(matches)) : null,
        error: null,
        count: removed,
        status: 200,
        statusText: 'OK',
      };
    }

    return OK_SINGLE;
  };

  const self: any = {
    // --- Mutations & selects --------------------------------------------
    select(_cols?: string, _opts?: unknown) {
      if (op.kind === 'insert' || op.kind === 'update' || op.kind === 'upsert') {
        returnMutated = true;
      } else {
        op = { kind: 'select' };
      }
      return self;
    },
    insert(values: Record<string, unknown> | Record<string, unknown>[]) {
      op = { kind: 'insert', values };
      return self;
    },
    update(values: Record<string, unknown>) {
      op = { kind: 'update', values };
      return self;
    },
    delete() {
      op = { kind: 'delete' };
      return self;
    },
    upsert(values: Record<string, unknown> | Record<string, unknown>[]) {
      op = { kind: 'upsert', values };
      return self;
    },

    // --- Filters --------------------------------------------------------
    eq(col: string, val: unknown) {
      filters.push((r) => r[col] === val);
      return self;
    },
    neq(col: string, val: unknown) {
      filters.push((r) => r[col] !== val);
      return self;
    },
    gt(col: string, val: any) {
      filters.push((r) => (r[col] as any) > val);
      return self;
    },
    gte(col: string, val: any) {
      filters.push((r) => (r[col] as any) >= val);
      return self;
    },
    lt(col: string, val: any) {
      filters.push((r) => (r[col] as any) < val);
      return self;
    },
    lte(col: string, val: any) {
      filters.push((r) => (r[col] as any) <= val);
      return self;
    },
    in(col: string, vals: unknown[]) {
      filters.push((r) => vals.includes(r[col]));
      return self;
    },
    is(col: string, val: unknown) {
      filters.push((r) => r[col] === val);
      return self;
    },
    match(conditions: Record<string, unknown>) {
      filters.push((r) =>
        Object.entries(conditions).every(([k, v]) => r[k] === v),
      );
      return self;
    },
    like(col: string, pattern: string) {
      const re = new RegExp('^' + pattern.replace(/%/g, '.*') + '$');
      filters.push((r) => re.test(String(r[col] ?? '')));
      return self;
    },
    ilike(col: string, pattern: string) {
      const re = new RegExp('^' + pattern.replace(/%/g, '.*') + '$', 'i');
      filters.push((r) => re.test(String(r[col] ?? '')));
      return self;
    },
    not(_col: string, _op: string, _val: unknown) {
      // Not expanding the full negation matrix — callers that care about
      // this path generally fall back on empty data, which is fine here.
      return self;
    },
    or(_expr: string) {
      return self;
    },
    filter(_col: string, _op: string, _val: unknown) {
      return self;
    },
    contains(_col: string, _val: unknown) {
      return self;
    },
    containedBy(_col: string, _val: unknown) {
      return self;
    },

    // --- Modifiers ------------------------------------------------------
    order(col: string, opts?: { ascending?: boolean }) {
      orderField = col;
      orderAscending = opts?.ascending ?? true;
      return self;
    },
    limit(n: number) {
      limit = n;
      return self;
    },
    range(from: number, to: number) {
      limit = Math.max(0, to - from + 1);
      return self;
    },
    returns() {
      return self;
    },
    throwOnError() {
      return self;
    },

    // --- Terminators ----------------------------------------------------
    single() {
      singleMode = 'single';
      return self;
    },
    maybeSingle() {
      singleMode = 'maybeSingle';
      return self;
    },
    csv() {
      return Promise.resolve({ data: '', error: null });
    },

    // --- Thenable -------------------------------------------------------
    then(resolve: (v: AnyResult) => void, reject?: (e: unknown) => void) {
      try {
        resolve(execute());
      } catch (e) {
        if (reject) reject(e);
      }
    },
    catch(_cb?: (e: unknown) => void) {
      return self;
    },
    finally(cb?: () => void) {
      if (cb) cb();
      return self;
    },
  };

  return self;
}

/**
 * Build a thenable proxy that mimics PostgrestFilterBuilder.
 *
 * Every property access returns a function; calling that function
 * returns the same proxy (keeping chaining intact). `then` is
 * implemented explicitly so `await` resolves to an empty success.
 *
 * `single` / `maybeSingle` switch the pending result shape to a
 * single-row response (data: null).
 */
function makeQueryBuilder(singleShape = false): any {
  const result: AnyResult = singleShape ? OK_SINGLE : OK_LIST;

  const proxy: any = new Proxy(function () {}, {
    get(_target, prop: string | symbol) {
      if (prop === 'then') {
        return (resolve: (v: AnyResult) => void) => resolve(result);
      }
      if (prop === 'catch' || prop === 'finally') {
        // Promise-like tail — nothing to catch here.
        return (cb?: any) => {
          if (prop === 'finally' && typeof cb === 'function') cb();
          return proxy;
        };
      }
      if (prop === 'single' || prop === 'maybeSingle') {
        return () => makeQueryBuilder(true);
      }
      if (prop === 'csv') {
        return () => Promise.resolve({ data: '', error: null });
      }
      if (prop === 'count') {
        return 0;
      }
      // Symbols (iterator, toPrimitive, etc.) — avoid returning functions
      // that would confuse JSON.stringify / template literals.
      if (typeof prop === 'symbol') {
        return undefined;
      }
      // Any other PostgREST builder method: select / insert / update /
      // delete / upsert / eq / neq / gt / gte / lt / lte / like / ilike /
      // is / in / contains / containedBy / range / overlaps / match /
      // or / order / limit / range / returns / explain / throwOnError ...
      return (..._args: unknown[]) => proxy;
    },
  });

  return proxy;
}

function makeAuth() {
  return {
    async getSession() {
      return { data: { session: OFFLINE_GUEST_SESSION }, error: null };
    },
    async getUser() {
      return { data: { user: OFFLINE_GUEST_USER }, error: null };
    },
    onAuthStateChange(
      cb: (event: string, session: typeof OFFLINE_GUEST_SESSION | null) => void,
    ) {
      // Fire a single SIGNED_IN event so downstream UI reaches its
      // "authenticated" state without waiting for a real OAuth flow.
      // Use a microtask to match Supabase's real async behavior.
      queueMicrotask(() => {
        try {
          cb('SIGNED_IN', OFFLINE_GUEST_SESSION);
        } catch {
          /* ignored */
        }
      });
      return {
        data: {
          subscription: {
            id: 'offline-subscription',
            callback: cb,
            unsubscribe() {
              /* no-op */
            },
          },
        },
      };
    },
    async signOut() {
      return { error: null };
    },
    async signInWithPassword(_credentials: unknown) {
      return {
        data: { session: OFFLINE_GUEST_SESSION, user: OFFLINE_GUEST_USER },
        error: null,
      };
    },
    async signInWithOAuth(_params: unknown) {
      return { data: { provider: 'offline', url: null }, error: null };
    },
    async signUp(_credentials: unknown) {
      return {
        data: { session: OFFLINE_GUEST_SESSION, user: OFFLINE_GUEST_USER },
        error: null,
      };
    },
    async updateUser(_attributes: unknown) {
      return { data: { user: OFFLINE_GUEST_USER }, error: null };
    },
    async resetPasswordForEmail(_email: string, _options?: unknown) {
      return { data: {}, error: null };
    },
    async refreshSession(_args?: unknown) {
      return {
        data: { session: OFFLINE_GUEST_SESSION, user: OFFLINE_GUEST_USER },
        error: null,
      };
    },
    async setSession(_args: unknown) {
      return {
        data: { session: OFFLINE_GUEST_SESSION, user: OFFLINE_GUEST_USER },
        error: null,
      };
    },
    async exchangeCodeForSession(_args: unknown) {
      return {
        data: { session: OFFLINE_GUEST_SESSION, user: OFFLINE_GUEST_USER },
        error: null,
      };
    },
  };
}

function makeStorageBucket() {
  return {
    async upload(path: string, _file: unknown, _options?: unknown) {
      return { data: { path, id: 'offline', fullPath: path }, error: null };
    },
    async download(_path: string) {
      return { data: new Blob([]), error: null };
    },
    async remove(_paths: string[]) {
      return { data: [], error: null };
    },
    async list(_prefix?: string, _options?: unknown) {
      return { data: [], error: null };
    },
    async move(_from: string, _to: string) {
      return { data: {}, error: null };
    },
    async copy(_from: string, _to: string) {
      return { data: {}, error: null };
    },
    getPublicUrl(path: string) {
      // Synchronous in real Supabase — keep the same contract.
      return { data: { publicUrl: `offline:///${path}` } };
    },
    async createSignedUrl(path: string, _expiresIn: number) {
      return { data: { signedUrl: `offline:///${path}` }, error: null };
    },
    async createSignedUrls(paths: string[], _expiresIn: number) {
      return {
        data: paths.map((p) => ({ path: p, signedUrl: `offline:///${p}`, error: null })),
        error: null,
      };
    },
  };
}

function makeStorage() {
  return {
    from(_bucket: string) {
      return makeStorageBucket();
    },
    async listBuckets() {
      return { data: [], error: null };
    },
    async getBucket(_id: string) {
      return { data: null, error: null };
    },
  };
}

function makeChannel(name: string) {
  const channel: any = {
    topic: name,
    on() {
      return channel;
    },
    subscribe(cb?: (status: string) => void) {
      if (typeof cb === 'function') {
        queueMicrotask(() => cb('SUBSCRIBED'));
      }
      return channel;
    },
    async unsubscribe() {
      return 'ok';
    },
    send() {
      return Promise.resolve('ok');
    },
  };
  return channel;
}

/**
 * Build a full no-op Supabase client.
 *
 * The returned object satisfies the surface area used across the
 * BotBrain frontend. It is typed as `SupabaseClient` so call sites
 * remain unchanged — `createSupabaseClient()` etc. can just return
 * this in offline mode.
 */
export function createOfflineSupabaseClient(): SupabaseClient {
  const client = {
    auth: makeAuth(),
    storage: makeStorage(),
    from(table: string) {
      if (PERSISTED_TABLES.has(table)) {
        return makePersistedBuilder(table);
      }
      return makeQueryBuilder();
    },
    rpc(_fn: string, _args?: unknown) {
      return makeQueryBuilder(true);
    },
    channel(name: string) {
      return makeChannel(name);
    },
    getChannels() {
      return [] as unknown[];
    },
    async removeChannel(_channel: unknown) {
      return 'ok';
    },
    async removeAllChannels() {
      return ['ok'];
    },
    // realtime-related placeholder used by @supabase/supabase-js
    realtime: {
      channels: [] as unknown[],
      connect() {
        /* no-op */
      },
      disconnect() {
        /* no-op */
      },
    },
  };

  return client as unknown as SupabaseClient;
}
