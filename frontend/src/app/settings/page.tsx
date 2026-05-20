"use client";

import { useState } from "react";
import { motion } from "framer-motion";
import { useTheme } from "next-themes";
import { toast } from "sonner";
import { Sun, Moon, Globe, User, Shield, Check } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { useAuthStore } from "@/stores/auth.store";
import { useTranslation } from "@/hooks/useTranslation";
import { authAPI } from "@/lib/api";
import { cn } from "@/lib/utils";

export default function SettingsPage() {
  const { user, language, setLanguage } = useAuthStore();
  const { t } = useTranslation();
  const { theme, setTheme } = useTheme();
  const [saving, setSaving] = useState(false);
  const [fullName, setFullName] = useState(user?.full_name || "");
  const [fullNameAr, setFullNameAr] = useState(user?.full_name_ar || "");
  const [org, setOrg] = useState(user?.organization || "");

  const handleSaveProfile = async () => {
    setSaving(true);
    try {
      await authAPI.updateProfile({ full_name: fullName, full_name_ar: fullNameAr, organization: org, preferred_language: language });
      toast.success(language === "ar" ? "تم حفظ الملف الشخصي" : "Profile saved");
    } catch {
      toast.error(language === "ar" ? "فشل الحفظ" : "Save failed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <AppShell title={t("settings")}>
      <div className="p-6 max-w-2xl mx-auto space-y-6">
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
          className="bg-card border border-border rounded-xl p-6">
          <div className="flex items-center gap-3 mb-6">
            <div className="w-8 h-8 rounded-lg gradient-brand flex items-center justify-center">
              <User size={16} className="text-white" />
            </div>
            <h2 className="font-semibold text-foreground">{language === "ar" ? "الملف الشخصي" : "Profile"}</h2>
          </div>
          <div className="space-y-4">
            <div>
              <label className="text-xs font-medium text-muted-foreground mb-1.5 block">{language === "ar" ? "البريد الإلكتروني" : "Email"}</label>
              <input value={user?.email || ""} disabled className="w-full px-3 py-2.5 rounded-lg border border-border bg-muted text-sm text-muted-foreground cursor-not-allowed" />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Full Name (EN)</label>
                <input value={fullName} onChange={e => setFullName(e.target.value)} className="w-full px-3 py-2.5 rounded-lg border border-border bg-background text-sm focus:outline-none focus:ring-2 focus:ring-ring" />
              </div>
              <div>
                <label className="text-xs font-medium text-muted-foreground mb-1.5 block">الاسم (AR)</label>
                <input value={fullNameAr} onChange={e => setFullNameAr(e.target.value)} dir="rtl" className="w-full px-3 py-2.5 rounded-lg border border-border bg-background text-sm focus:outline-none focus:ring-2 focus:ring-ring" />
              </div>
            </div>
            <button onClick={handleSaveProfile} disabled={saving}
              className="px-5 py-2.5 rounded-lg gradient-brand text-white text-sm font-medium hover:opacity-90 transition-opacity disabled:opacity-50">
              {saving ? "Saving..." : t("save")}
            </button>
          </div>
        </motion.div>

        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}
          className="bg-card border border-border rounded-xl p-6">
          <div className="flex items-center gap-3 mb-5">
            <div className="w-8 h-8 rounded-lg bg-violet-100 dark:bg-violet-900/30 flex items-center justify-center">
              <Globe size={16} className="text-violet-600 dark:text-violet-400" />
            </div>
            <h2 className="font-semibold text-foreground">{t("language")}</h2>
          </div>
          <div className="grid grid-cols-2 gap-3">
            {(["en", "ar"] as const).map((lang) => (
              <button key={lang} onClick={() => setLanguage(lang)}
                className={cn("flex items-center justify-between px-4 py-3 rounded-xl border text-sm font-medium transition-colors",
                  language === lang ? "border-primary bg-primary/5 text-primary" : "border-border hover:border-primary/30 text-foreground")}>
                <span>{lang === "en" ? "English" : "العربية"}</span>
                {language === lang && <Check size={14} />}
              </button>
            ))}
          </div>
        </motion.div>

        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }}
          className="bg-card border border-border rounded-xl p-6">
          <div className="flex items-center gap-3 mb-5">
            <div className="w-8 h-8 rounded-lg bg-amber-100 dark:bg-amber-900/30 flex items-center justify-center">
              <Sun size={16} className="text-amber-600 dark:text-amber-400" />
            </div>
            <h2 className="font-semibold text-foreground">{t("theme")}</h2>
          </div>
          <div className="grid grid-cols-2 gap-3">
            {(["light", "dark"] as const).map((th) => (
              <button key={th} onClick={() => setTheme(th)}
                className={cn("flex items-center justify-between px-4 py-3 rounded-xl border text-sm font-medium transition-colors",
                  theme === th ? "border-primary bg-primary/5 text-primary" : "border-border hover:border-primary/30 text-foreground")}>
                <span className="flex items-center gap-2">
                  {th === "light" ? <Sun size={14} /> : <Moon size={14} />}
                  {th === "light" ? t("lightMode") : t("darkMode")}
                </span>
                {theme === th && <Check size={14} />}
              </button>
            ))}
          </div>
        </motion.div>

        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.3 }}
          className="bg-card border border-border rounded-xl p-6">
          <div className="flex items-center gap-3 mb-4">
            <div className="w-8 h-8 rounded-lg bg-emerald-100 dark:bg-emerald-900/30 flex items-center justify-center">
              <Shield size={16} className="text-emerald-600 dark:text-emerald-400" />
            </div>
            <h2 className="font-semibold text-foreground">{language === "ar" ? "معلومات الحساب" : "Account Info"}</h2>
          </div>
          <div className="space-y-2 text-sm">
            <div className="flex justify-between py-2 border-b border-border">
              <span className="text-muted-foreground">Role</span>
              <span className="font-medium capitalize text-foreground">{user?.role}</span>
            </div>
            <div className="flex justify-between py-2 border-b border-border">
              <span className="text-muted-foreground">Username</span>
              <span className="font-medium text-foreground">@{user?.username}</span>
            </div>
            <div className="flex justify-between py-2">
              <span className="text-muted-foreground">Status</span>
              <span className={cn("font-medium", user?.is_active ? "text-emerald-500" : "text-red-500")}>
                {user?.is_active ? "Active" : "Disabled"}
              </span>
            </div>
          </div>
        </motion.div>
      </div>
    </AppShell>
  );
}
