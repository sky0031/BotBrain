'use client';

import { useEffect } from 'react';
import { useSupabase } from '@/contexts/SupabaseProvider';
import { useRouter } from 'next/navigation';
import Login from '@/components/login';
import { isOfflineMode } from '@/utils/offline-mode';

// Force dynamic rendering to prevent static generation issues
export const dynamic = 'force-dynamic';

export default function Home() {
  const { user, loading } = useSupabase();
  const router = useRouter();

  useEffect(() => {
    // Set page title
    document.title = 'Home - BotBot';
  }, []);

  useEffect(() => {
    // Offline mode: skip the login form entirely and head to the
    // dashboard. Avoids showing the login flash while the no-op
    // Supabase client fires its microtask SIGNED_IN event.
    if (isOfflineMode()) {
      router.replace('/dashboard');
      return;
    }
    // If user is already logged in, redirect to dashboard
    if (!loading && user) {
      router.push('/dashboard');
    }
  }, [user, loading, router]);

  // Offline mode: keep the loading indicator up while the router
  // transitions to /dashboard, so we never flash the login form.
  if (isOfflineMode()) {
    return (
      <div className="w-full h-screen flex items-center justify-center">
        <div className="text-gray-600 dark:text-gray-400">
          <div className="flex items-center gap-2">
            <div className="w-4 h-4 border-2 border-primary dark:border-botbot-accent border-t-transparent rounded-full animate-spin"></div>
            Loading offline workspace...
          </div>
        </div>
      </div>
    );
  }

  // Show loading while checking auth
  if (loading) {
    return (
      <div className="w-full h-screen flex items-center justify-center">
        <div className="text-gray-600 dark:text-gray-400">
          <div className="flex items-center gap-2">
            <div className="w-4 h-4 border-2 border-primary dark:border-botbot-accent border-t-transparent rounded-full animate-spin"></div>
            Loading...
          </div>
        </div>
      </div>
    );
  }

  // Show login only if no user
  if (!user) {
    return (
      <div>
        <Login />
      </div>
    );
  }

  // Return null while redirecting
  return null;
}