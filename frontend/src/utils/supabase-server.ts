import { createServerClient, type CookieOptions } from '@supabase/ssr'
import { createClient } from '@supabase/supabase-js'
import { NextRequest, NextResponse } from 'next/server'
import { Database } from '@/types/database.types'
import { isOfflineMode } from '@/utils/offline-mode'
import { createOfflineSupabaseClient } from '@/utils/supabase-noop-client'

// For middleware - needs cookie handling
export function createSupabaseServerClient(request: NextRequest) {
  let response = NextResponse.next({
    request: {
      headers: request.headers,
    },
  })

  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL
  const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY

  if (isOfflineMode() || !supabaseUrl || !supabaseAnonKey) {
    if (!isOfflineMode()) {
      throw new Error(
        'Missing Supabase environment variables. Please set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY, or enable offline mode with NEXT_PUBLIC_BOTBRAIN_OFFLINE=1.'
      )
    }
    // Offline shim: the middleware path calls `.auth.getSession()`; the
    // no-op client returns a guest session so routes stay reachable.
    return { supabase: createOfflineSupabaseClient() as any, response }
  }

  const supabase = createServerClient<Database>(
    supabaseUrl,
    supabaseAnonKey,
    {
      cookies: {
        get(name: string) {
          return request.cookies.get(name)?.value
        },
        set(name: string, value: string, options: CookieOptions) {
          request.cookies.set({
            name,
            value,
            ...options,
          })
          response = NextResponse.next({
            request: {
              headers: request.headers,
            },
          })
          response.cookies.set({
            name,
            value,
            ...options,
          })
        },
        remove(name: string, options: CookieOptions) {
          request.cookies.set({
            name,
            value: '',
            ...options,
          })
          response = NextResponse.next({
            request: {
              headers: request.headers,
            },
          })
          response.cookies.set({
            name,
            value: '',
            ...options,
          })
        },
      },
    }
  )

  return { supabase, response }
}

// For API routes - simple client without cookie handling
export function createSupabaseApiClient() {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL
  const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY

  if (isOfflineMode() || !supabaseUrl || !supabaseAnonKey) {
    if (!isOfflineMode()) {
      throw new Error(
        'Missing Supabase environment variables. Please set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY, or enable offline mode with NEXT_PUBLIC_BOTBRAIN_OFFLINE=1.'
      )
    }
    return createOfflineSupabaseClient() as unknown as ReturnType<typeof createClient<Database>>
  }

  return createClient<Database>(
    supabaseUrl,
    supabaseAnonKey
  )
} 
