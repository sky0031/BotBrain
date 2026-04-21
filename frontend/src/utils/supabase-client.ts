import { createBrowserClient } from '@supabase/ssr'
import { Database } from '@/types/database.types'
import { isOfflineMode } from '@/utils/offline-mode'
import { createOfflineSupabaseClient } from '@/utils/supabase-noop-client'

export function createSupabaseClient() {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL
  const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY

  // Offline mode: return the in-process no-op client instead of talking
  // to a real Supabase project. This lets the OSS build run without any
  // backend configuration (see utils/offline-mode.ts).
  if (isOfflineMode() || !supabaseUrl || !supabaseAnonKey) {
    if (!isOfflineMode()) {
      throw new Error(
        'Missing Supabase environment variables. Please set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY, or enable offline mode with NEXT_PUBLIC_BOTBRAIN_OFFLINE=1.'
      )
    }
    return createOfflineSupabaseClient() as ReturnType<typeof createBrowserClient<Database>>
  }

  // The createBrowserClient from @supabase/ssr handles cookies automatically
  // in browser environments with the correct settings for production
  return createBrowserClient<Database>(
    supabaseUrl,
    supabaseAnonKey
  )
} 
