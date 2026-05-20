"use client";

import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import Link from "next/link";
import {
  Upload, MessageSquare, BarChart3, ArrowRight,
  Sparkles, TrendingUp, FileText, AlertCircle,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { KPICard } from "@/components/analytics/KPICard";
import { analyticsAPI } from "@/lib/api";
import { useAuthStore } from "@/stores/auth.store";
import { useTranslation } from "@/hooks/useTranslation";
import { cn } from "@/lib/utils";
import type { DashboardSummary } from "@/types";

function InsightIcon({ type }: { type: string }) {
  const icons = {
    trend: TrendingUp,
    anomaly: AlertCircle,
    forecast: BarChart3,
    summary: Sparkles,
  };
  const Icon = icons[type as keyof typeof icons] ?? Sparkles;
  return <Icon size={14} />;
}

const quickActions = [
  {
    key: "uploadDocument",
    href: "/documents",
    icon: Upload,
    gradient: "from-sky-500 to-cyan-500",
  },
  {
    key: "startChat",
    href: "/chat",
    icon: MessageSquare,
    gradient: "from-violet-500 to-purple-600",
  },
  {
    key: "analytics",
    href: "/analytics",
    icon: BarChart3,
    gradient: "from-emerald-500 to-teal-500",
  },
] as const;

export default function DashboardPage() {
  const { user, language } = useAuthStore();
  const { t, isRTL } = useTranslation();

  const { data: dashboard, isLoading } = useQuery<DashboardSummary>({
    queryKey: ["dashboard"],
    queryFn: () => analyticsAPI.getDashboard().then((r) => r.data),
    staleTime: 1000 * 60 * 2,
  });

  const greeting = language === "ar"
    ? `مرحباً بعودتك، ${user?.full_name_ar || user?.full_name}`
    : `Welcome back, ${user?.full_name}`;

  return (
    <AppShell title={t("dashboard")}>
      <div className="p-6 space-y-8 max-w-7xl mx-auto">

        {/* Greeting Banner */}
        <motion.div
          initial={{ opacity: 0, y: -8 }}
          animate={{ opacity: 1, y: 0 }}
          className="rounded-2xl gradient-brand p-6 text-white overflow-hidden relative"
        >
          <div className="absolute inset-0 opacity-10">
            <div className="absolute -top-8 -right-8 w-48 h-48 rounded-full bg-white" />
            <div className="absolute -bottom-12 -left-12 w-64 h-64 rounded-full bg-white" />
          </div>
          <div className="relative">
            <p className="text-white/80 text-sm mb-1">{new Date().toLocaleDateString(language === "ar" ? "ar-AE" : "en-US", { weekday: "long", year: "numeric", month: "long", day: "numeric" })}</p>
            <h2 className="text-2xl font-bold">{greeting}</h2>
            <p className="text-white/75 text-sm mt-1.5">
              {language === "ar"
                ? "منصة التحليلات الذكية - مدعومة بالذكاء الاصطناعي"
                : "AI-powered analytics platform ready for insights"}
            </p>
          </div>
        </motion.div>

        {/* KPI Grid */}
        <section>
          <h2 className="text-sm font-semibold text-muted-foreground uppercase tracking-wider mb-4">
            {language === "ar" ? "المؤشرات الرئيسية" : "Key Metrics"}
          </h2>
          {isLoading ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {[0, 1, 2].map((i) => (
                <div key={i} className="bg-card border border-border rounded-xl p-5 h-28 skeleton" />
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {dashboard?.kpis.map((kpi, i) => (
                <KPICard key={i} metric={kpi} index={i} language={language} />
              ))}
            </div>
          )}
        </section>

        {/* Quick Actions + Insights */}
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">

          {/* Quick Actions */}
          <div className="lg:col-span-2 space-y-4">
            <h2 className="text-sm font-semibold text-muted-foreground uppercase tracking-wider">
              {t("quickActions")}
            </h2>
            <div className="space-y-3">
              {quickActions.map(({ key, href, icon: Icon, gradient }, i) => (
                <motion.div
                  key={key}
                  initial={{ opacity: 0, x: isRTL ? 16 : -16 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ delay: i * 0.1 }}
                >
                  <Link
                    href={href}
                    className={cn(
                      "flex items-center gap-4 p-4 rounded-xl border border-border bg-card",
                      "hover:shadow-md hover:border-primary/30 transition-all group"
                    )}
                  >
                    <div className={cn(
                      "w-10 h-10 rounded-lg bg-gradient-to-br flex items-center justify-center",
                      gradient
                    )}>
                      <Icon className="w-5 h-5 text-white" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-semibold text-foreground">
                        {t(key as Parameters<typeof t>[0])}
                      </p>
                    </div>
                    <ArrowRight
                      size={16}
                      className={cn(
                        "text-muted-foreground transition-transform group-hover:translate-x-1",
                        isRTL && "rotate-180 group-hover:-translate-x-1 group-hover:translate-x-0"
                      )}
                    />
                  </Link>
                </motion.div>
              ))}
            </div>
          </div>

          {/* Recent Insights */}
          <div className="lg:col-span-3 space-y-4">
            <h2 className="text-sm font-semibold text-muted-foreground uppercase tracking-wider">
              {t("recentInsights")}
            </h2>
            <div className="space-y-3">
              {isLoading ? (
                [0, 1, 2].map((i) => (
                  <div key={i} className="h-16 rounded-xl skeleton" />
                ))
              ) : dashboard?.recent_insights.length ? (
                dashboard.recent_insights.map((insight, i) => (
                  <motion.div
                    key={i}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: i * 0.08 }}
                    className="flex items-start gap-3 p-4 rounded-xl bg-card border border-border"
                  >
                    <div className="w-7 h-7 rounded-lg bg-primary/10 text-primary flex items-center justify-center shrink-0 mt-0.5">
                      <InsightIcon type={insight.type} />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm text-foreground">
                        {language === "ar" ? insight.content_ar : insight.content}
                      </p>
                      <div className="flex items-center gap-2 mt-1.5">
                        <span className="text-[10px] text-muted-foreground capitalize px-1.5 py-0.5 bg-muted rounded">
                          {insight.type}
                        </span>
                        <span className="text-[10px] text-muted-foreground">
                          {Math.round(insight.confidence * 100)}% confidence
                        </span>
                      </div>
                    </div>
                  </motion.div>
                ))
              ) : (
                <div className="flex flex-col items-center justify-center py-12 text-muted-foreground border border-dashed border-border rounded-xl">
                  <Sparkles size={32} className="mb-3 opacity-40" />
                  <p className="text-sm">
                    {language === "ar" ? "ارفع وثيقة لبدء الرؤى" : "Upload a document to see AI insights"}
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
