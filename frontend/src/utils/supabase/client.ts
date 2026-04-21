import { createBrowserClient } from '@supabase/ssr'
import { isOfflineMode } from '@/utils/offline-mode'
import { createOfflineSupabaseClient } from '@/utils/supabase-noop-client'

export function createClient() {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL
  const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY

  if (isOfflineMode() || !supabaseUrl || !supabaseAnonKey) {
    if (!isOfflineMode()) {
      throw new Error(
        'Missing Supabase environment variables. Please set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY, or enable offline mode with NEXT_PUBLIC_BOTBRAIN_OFFLINE=1.'
      )
    }
    return createOfflineSupabaseClient() as ReturnType<typeof createBrowserClient>
  }

  return createBrowserClient(
    supabaseUrl,
    supabaseAnonKey
  )
}
