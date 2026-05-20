/**
 * Global auth store using Zustand with localStorage persistence.
 * Manages user session, tokens, and language preference.
 * 
 * key features include:
 * - User state management (login/logout)
 * - Language preference handling with RTL support
 * - Token storage and clearing on logout
 * - Hydration state to ensure UI only renders after loading persisted data
 */

"use client";

import { create } from "zustand";
import { persist, createJSONStorage } from "zustand/middleware";
import { User, Language } from "@/types";
import { tokenStorage } from "@/lib/api";

interface AuthState {
  user: User | null;
  isAuthenticated: boolean;
  language: Language;
  isHydrated: boolean;

  setUser: (user: User) => void;
  setLanguage: (lang: Language) => void;
  login: (user: User, accessToken: string, refreshToken: string) => void;
  logout: () => void;
  setHydrated: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      user: null,
      isAuthenticated: false,
      language: "en" as Language,
      isHydrated: false,

      setUser: (user) => set({ user, isAuthenticated: true }),

      setLanguage: (language) => {
        set({ language });
        if (typeof document !== "undefined") {
          document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
          document.documentElement.lang = language;
        }
      },

      login: (user, accessToken, refreshToken) => {
        tokenStorage.set(accessToken, refreshToken);
        const lang = (user.preferred_language as Language) ?? "en";
        if (typeof document !== "undefined") {
          document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
          document.documentElement.lang = lang;
        }
        set({ user, isAuthenticated: true, language: lang });
      },

      logout: () => {
        tokenStorage.clear();
        set({ user: null, isAuthenticated: false });
        if (typeof window !== "undefined") {
          window.location.href = "/auth/login";
        }
      },

      setHydrated: () => set({ isHydrated: true }),
    }),
    {
      name: "analytics-auth",
      storage: createJSONStorage(() =>
        typeof window !== "undefined" ? localStorage : ({} as Storage)
      ),
      // Only persist these fields — not isHydrated
      partialize: (state) => ({
        user: state.user,
        isAuthenticated: state.isAuthenticated,
        language: state.language,
      }),
      onRehydrateStorage: () => (state) => {
        state?.setHydrated();
      },
    }
  )
);
