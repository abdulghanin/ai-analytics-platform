"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery, useMutation } from "@tanstack/react-query";
import { motion, AnimatePresence } from "framer-motion"
import { toast } from "sonner";
import {
  BarChart3, TrendingUp, AlertTriangle, Sparkles,
  Loader2, ChevronDown, Play,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { EChartsWrapper } from "@/components/charts/EChartsWrapper";
import { analyticsAPI, documentsAPI } from "@/lib/api";
import { useAuthStore } from "@/stores/auth.store";
import { useTranslation } from "@/hooks/useTranslation";
import { cn } from "@/lib/utils";
import type { DocumentListItem, EChartsConfig } from "@/types";

function StatCard({ label, value, unit }: { label: string; value: number | string; unit?: string }) {
  return (
    <div className="bg-card border border-border rounded-xl p-4">
      <p className="text-xs text-muted-foreground mb-1">{label}</p>
      <p className="text-xl font-bold text-foreground tabular-nums">
        {typeof value === "number" ? value.toLocaleString(undefined, { maximumFractionDigits: 2 }) : value}
        {unit && <span className="text-sm font-normal text-muted-foreground ms-1">{unit}</span>}
      </p>
    </div>
  );
}

const TABS = ["overview", "forecast", "anomalies", "charts"] as const;
type Tab = typeof TABS[number];

export default function AnalyticsPage() {
  const { language } = useAuthStore();
  const { t, isRTL } = useTranslation();
  const searchParams = useSearchParams();
  const [activeTab, setActiveTab] = useState<Tab>("overview");
  const [selectedDocId, setSelectedDocId] = useState<string>("");
  const [selectedColumn, setSelectedColumn] = useState<string>("");
  const [chartQuery, setChartQuery] = useState("");
  const [generatedChart, setGeneratedChart] = useState<EChartsConfig | null>(null);
  const [chartTitle, setChartTitle] = useState("");

  useEffect(() => {
    const docId = searchParams.get("docId");
    if (docId) {
      setSelectedDocId(docId);
    }
  }, [searchParams]);

  // Load ready documents
  const { data: documents = [] } = useQuery<DocumentListItem[]>({
    queryKey: ["documents", "ready"],
    queryFn: () => documentsAPI.list({ status: "ready" }).then((r) => r.data),
  });

  // Document stats
  const { data: stats, isLoading: statsLoading } = useQuery({
    queryKey: ["doc-stats", selectedDocId, selectedColumn],
    queryFn: () =>
      analyticsAPI.getStats(selectedDocId, selectedColumn || undefined).then((r) => r.data),
    enabled: !!selectedDocId,
  });

  // Forecast
  const { data: forecast, isLoading: forecastLoading } = useQuery({
    queryKey: ["forecast", selectedDocId, selectedColumn],
    queryFn: () =>
      analyticsAPI.getForecast(selectedDocId, selectedColumn, 6).then((r) => r.data),
    enabled: !!selectedDocId && !!selectedColumn && activeTab === "forecast",
  });

  // Anomalies
  const { data: anomalies, isLoading: anomalyLoading } = useQuery({
    queryKey: ["anomalies", selectedDocId, selectedColumn],
    queryFn: () =>
      analyticsAPI.getAnomalies(selectedDocId, selectedColumn).then((r) => r.data),
    enabled: !!selectedDocId && !!selectedColumn && activeTab === "anomalies",
  });

  // Chart generation
  const chartMutation = useMutation({
    mutationFn: () =>
      analyticsAPI.generateChart({
        document_id: selectedDocId || undefined,
        query: chartQuery,
        language,
      }).then((r) => r.data),
    onSuccess: (data) => {
      setGeneratedChart(data.echarts_config);
      setChartTitle(language === "ar" ? (data.title_ar || data.title) : data.title);
      toast.success(language === "ar" ? "تم إنشاء المخطط" : "Chart generated");
    },
    onError: () => toast.error(language === "ar" ? "فشل إنشاء المخطط" : "Chart generation failed"),
  });

  const numericColumns = stats
    ? (stats.numeric_columns as string[]) || []
    : [];

  // Build forecast chart config
  const forecastChartConfig: EChartsConfig | null = forecast
    ? {
        title: { text: selectedColumn },
        tooltip: { trigger: "axis" as const },
        xAxis: { type: "category" as const, data: [...forecast.historical, ...forecast.forecast].map((p: { period: string }) => p.period) },
        yAxis: { type: "value" as const },
        series: [
          {
            name: "Historical",
            type: "line",
            data: forecast.historical.map((p: { value: number }) => p.value),
            smooth: true,
            lineStyle: { width: 2 },
          },
          {
            name: "Forecast",
            type: "line",
            data: [
              ...new Array(forecast.historical.length).fill(null),
              ...forecast.forecast.map((p: { value: number }) => p.value),
            ],
            smooth: true,
            lineStyle: { type: "dashed", width: 2 },
          },
        ],
      }
    : null;

  const tabLabels: Record<Tab, string> = {
    overview:  language === "ar" ? "نظرة عامة" : "Overview",
    forecast:  language === "ar" ? "التنبؤ" : "Forecast",
    anomalies: language === "ar" ? "الشذوذ" : "Anomalies",
    charts:    language === "ar" ? "المخططات الذكية" : "AI Charts",
  };

  return (
    <AppShell title={t("analytics")}>
      <div className="p-6 space-y-6 max-w-7xl mx-auto">

        {/* Document + Column Selectors */}
        <div className="flex flex-wrap gap-3 p-4 bg-card border border-border rounded-xl">
          <div className="relative min-w-[200px] flex-1">
            <select
              value={selectedDocId}
              onChange={(e) => { setSelectedDocId(e.target.value); setSelectedColumn(""); }}
              className="w-full appearance-none bg-background border border-border rounded-lg px-3 py-2.5 text-sm pe-8 focus:outline-none focus:ring-2 focus:ring-ring"
              style={{ direction: isRTL ? "rtl" : "ltr" }}
            >
              <option value="">{language === "ar" ? "اختر وثيقة" : "Select a document"}</option>
              {documents.map((d) => (
                <option key={d.id} value={d.id}>{d.original_filename}</option>
              ))}
            </select>
            <ChevronDown size={14} className={cn("absolute top-1/2 -translate-y-1/2 text-muted-foreground pointer-events-none", isRTL ? "left-3" : "right-3")} />
          </div>

          {numericColumns.length > 0 && (
            <div className="relative min-w-[180px]">
              <select
                value={selectedColumn}
                onChange={(e) => setSelectedColumn(e.target.value)}
                className="w-full appearance-none bg-background border border-border rounded-lg px-3 py-2.5 text-sm pe-8 focus:outline-none focus:ring-2 focus:ring-ring"
                style={{ direction: isRTL ? "rtl" : "ltr" }}
              >
                <option value="">{t("selectColumn")}</option>
                {numericColumns.map((col) => (
                  <option key={col} value={col}>{col}</option>
                ))}
              </select>
              <ChevronDown size={14} className={cn("absolute top-1/2 -translate-y-1/2 text-muted-foreground pointer-events-none", isRTL ? "left-3" : "right-3")} />
            </div>
          )}
        </div>

        {/* Tabs */}
        <div className="flex gap-1 bg-muted p-1 rounded-xl w-fit">
          {TABS.map((tab) => (
            <button
              key={tab}
              onClick={() => setActiveTab(tab)}
              className={cn(
                "px-4 py-2 rounded-lg text-sm font-medium transition-colors",
                activeTab === tab
                  ? "bg-card text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              {tabLabels[tab]}
            </button>
          ))}
        </div>

        {/* Tab Content */}
        <AnimatePresence mode="wait">
          <motion.div
            key={activeTab}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
          >

            {/* ── Overview ── */}
            {activeTab === "overview" && (
              <div className="space-y-6">
                {!selectedDocId ? (
                  <div className="flex flex-col items-center justify-center py-20 text-muted-foreground border border-dashed border-border rounded-xl">
                    <BarChart3 size={40} className="mb-4 opacity-30" />
                    <p className="font-semibold">
                      {language === "ar" ? "اختر وثيقة للبدء" : "Select a document to analyze"}
                    </p>
                  </div>
                ) : statsLoading ? (
                  <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
                    {[0,1,2,3].map((i) => <div key={i} className="h-24 rounded-xl skeleton" />)}
                  </div>
                ) : stats?.statistics && selectedColumn ? (
                  <>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                      {Object.entries(stats.statistics[selectedColumn] || {}).map(([k, v]) => (
                        <StatCard
                          key={k}
                          label={k.charAt(0).toUpperCase() + k.slice(1)}
                          value={v as number}
                        />
                      ))}
                    </div>
                  </>
                ) : (
                  <div className="p-6 text-center text-muted-foreground bg-card border border-border rounded-xl">
                    <p className="text-sm">
                      {numericColumns.length > 0
                        ? (language === "ar" ? "اختر عموداً لتحليله" : "Select a column to analyze")
                        : (language === "ar" ? "لا توجد أعمدة رقمية في هذه الوثيقة" : "No numeric columns found in this document")}
                    </p>
                  </div>
                )}
              </div>
            )}

            {/* ── Forecast ── */}
            {activeTab === "forecast" && (
              <div>
                {!selectedColumn ? (
                  <div className="flex flex-col items-center justify-center py-20 text-muted-foreground border border-dashed border-border rounded-xl">
                    <TrendingUp size={40} className="mb-4 opacity-30" />
                    <p className="font-semibold">{language === "ar" ? "اختر عموداً للتنبؤ" : "Select a column to forecast"}</p>
                  </div>
                ) : forecastLoading ? (
                  <div className="h-72 rounded-xl skeleton" />
                ) : forecastChartConfig ? (
                  <div className="bg-card border border-border rounded-xl p-5">
                    <h3 className="font-semibold text-foreground mb-4">
                      {language === "ar" ? `تنبؤ: ${selectedColumn}` : `Forecast: ${selectedColumn}`}
                    </h3>
                    <EChartsWrapper config={forecastChartConfig} height={320} isRTL={isRTL} />
                    <p className="text-xs text-muted-foreground mt-3">
                      {language === "ar" ? "نموذج:" : "Model:"} {forecast?.model} (α={forecast?.alpha})
                    </p>
                  </div>
                ) : null}
              </div>
            )}

            {/* ── Anomalies ── */}
            {activeTab === "anomalies" && (
              <div>
                {!selectedColumn ? (
                  <div className="flex flex-col items-center justify-center py-20 text-muted-foreground border border-dashed border-border rounded-xl">
                    <AlertTriangle size={40} className="mb-4 opacity-30" />
                    <p className="font-semibold">{language === "ar" ? "اختر عموداً للكشف" : "Select a column to detect anomalies"}</p>
                  </div>
                ) : anomalyLoading ? (
                  <div className="h-32 rounded-xl skeleton" />
                ) : anomalies ? (
                  <div className="space-y-4">
                    <div className="flex items-center gap-3 p-4 rounded-xl bg-card border border-border">
                      <div className={cn(
                        "w-10 h-10 rounded-lg flex items-center justify-center",
                        anomalies.anomaly_count > 0 ? "bg-amber-100 text-amber-700" : "bg-emerald-100 text-emerald-700"
                      )}>
                        <AlertTriangle size={18} />
                      </div>
                      <div>
                        <p className="font-semibold text-foreground">
                          {anomalies.anomaly_count === 0
                            ? t("noAnomalies")
                            : `${anomalies.anomaly_count} ${t("anomaliesFound")}`}
                        </p>
                        <p className="text-xs text-muted-foreground">
                          μ={anomalies.mean?.toFixed(2)} σ={anomalies.std?.toFixed(2)}
                        </p>
                      </div>
                    </div>

                    {anomalies.anomalies?.length > 0 && (
                      <div className="space-y-2 max-h-80 overflow-y-auto">
                        {anomalies.anomalies.map((a: { index: number; value: number; expected_value: number; deviation_pct: number; severity: string }, i: number) => (
                          <div key={i} className="flex items-center gap-4 p-3 rounded-lg bg-card border border-border text-sm">
                            <span className={cn(
                              "px-2 py-0.5 rounded-full text-xs font-medium",
                              a.severity === "high" ? "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400"
                              : a.severity === "medium" ? "bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400"
                              : "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/30 dark:text-yellow-400"
                            )}>
                              {a.severity}
                            </span>
                            <span className="text-muted-foreground">Row {a.index}</span>
                            <span className="font-medium text-foreground">Value: {a.value}</span>
                            <span className="text-muted-foreground">Expected: {a.expected_value}</span>
                            <span className={cn("ms-auto font-medium", a.deviation_pct > 0 ? "text-red-500" : "text-emerald-500")}>
                              {a.deviation_pct > 0 ? "+" : ""}{a.deviation_pct.toFixed(1)}%
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ) : null}
              </div>
            )}

            {/* ── AI Charts ── */}
            {activeTab === "charts" && (
              <div className="space-y-5">
                <div className="flex gap-3">
                  <textarea
                    value={chartQuery}
                    onChange={(e) => setChartQuery(e.target.value)}
                    placeholder={language === "ar"
                      ? "صف المخطط الذي تريده... مثال: أظهر مبيعات الربع الأول مقارنة بالربع الثاني"
                      : t("chartQuery")}
                    rows={2}
                    className={cn(
                      "flex-1 resize-none rounded-xl border border-border bg-background px-4 py-3",
                      "text-sm placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                    )}
                    style={{ direction: isRTL ? "rtl" : "ltr" }}
                  />
                  <button
                    onClick={() => chartMutation.mutate()}
                    disabled={!chartQuery.trim() || chartMutation.isPending}
                    className={cn(
                      "shrink-0 flex items-center gap-2 px-5 py-2.5 rounded-xl font-medium text-sm transition-colors",
                      "gradient-brand text-white hover:opacity-90 disabled:opacity-50 disabled:cursor-not-allowed"
                    )}
                  >
                    {chartMutation.isPending
                      ? <Loader2 size={16} className="animate-spin" />
                      : <Sparkles size={16} />
                    }
                    {t("generateWithAI")}
                  </button>
                </div>

                {generatedChart && (
                  <motion.div
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    className="bg-card border border-border rounded-xl p-5"
                  >
                    {chartTitle && (
                      <h3 className="font-semibold text-foreground mb-4">{chartTitle}</h3>
                    )}
                    <EChartsWrapper config={generatedChart} height={380} isRTL={isRTL} />
                  </motion.div>
                )}

                {!generatedChart && !chartMutation.isPending && (
                  <div className="flex flex-col items-center justify-center py-20 text-muted-foreground border border-dashed border-border rounded-xl">
                    <Sparkles size={40} className="mb-4 opacity-30" />
                    <p className="font-semibold">
                      {language === "ar" ? "أنشئ مخططاً بالذكاء الاصطناعي" : "Generate a chart with AI"}
                    </p>
                    <p className="text-sm mt-1">
                      {language === "ar"
                        ? "صف البيانات التي تريد تصورها"
                        : "Describe the data you want to visualize"}
                    </p>
                  </div>
                )}
              </div>
            )}
          </motion.div>
        </AnimatePresence>
      </div>
    </AppShell>
  );
}
