/**
 * Offline mode support for BotBrain OSS.
 *
 * When `NEXT_PUBLIC_BOTBRAIN_OFFLINE=1`, the frontend runs without Supabase:
 *   - No login required; a built-in guest identity is used.
 *   - All Supabase CRUD calls are routed through a no-op client that
 *     returns `{ data: [], error: null }` (or equivalent), so existing
 *     feature code that reads from tables like `audit_logs`, `missions`,
 *     `user_profiles`, etc. keeps compiling and running — it just
 *     shows empty state instead of throwing.
 *
 * Useful when running against a local ROS simulation (see go2_sim_pkg)
 * or any standalone rosbridge where you just want to drive/view the
 * robot without setting up a Supabase project.
 */

import type { User } from '@supabase/supabase-js';

export const OFFLINE_ENV_VAR = 'NEXT_PUBLIC_BOTBRAIN_OFFLINE';

/**
 * True when the frontend is configured to run without Supabase.
 *
 * IMPORTANT: we deliberately use the *literal* `process.env.NEXT_PUBLIC_...`
 * access pattern below. Next.js only inlines `NEXT_PUBLIC_*` values into
 * client bundles when they appear as literal property accesses at build
 * time — `process.env[someVariable]` does NOT get replaced and reads as
 * `undefined` in the browser.
 */
export function isOfflineMode(): boolean {
  return process.env.NEXT_PUBLIC_BOTBRAIN_OFFLINE === '1';
}

/**
 * The stand-in user returned by the no-op Supabase auth layer in offline
 * mode. It has the minimum shape used by BotBrain's UI (id, email,
 * display_name in user_metadata).
 */
export const OFFLINE_GUEST_USER: User = {
  id: 'offline-guest-0000-0000-0000-000000000000',
  aud: 'authenticated',
  role: 'authenticated',
  email: 'guest@localhost',
  app_metadata: {},
  user_metadata: {
    display_name: 'Offline Guest',
    full_name: 'Offline Guest',
  },
  created_at: new Date(0).toISOString(),
  updated_at: new Date(0).toISOString(),
} as unknown as User;

/**
 * Shape of the session object the no-op auth layer hands back.
 * Kept intentionally small — only what BotBrain's providers touch.
 */
export const OFFLINE_GUEST_SESSION = {
  access_token: 'offline-access-token',
  refresh_token: 'offline-refresh-token',
  token_type: 'bearer',
  expires_in: 86400,
  expires_at: Math.floor(Date.now() / 1000) + 86400,
  user: OFFLINE_GUEST_USER,
};
