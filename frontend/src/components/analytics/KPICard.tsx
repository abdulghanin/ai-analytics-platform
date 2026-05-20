"use client";

import { motion } from "framer-motion";
import { TrendingUp, TrendingDown, Minus, FileText, Database, MessageCircle, BarChart3 } from "lucide-react";
import { cn, formatNumber } from "@/lib/utils";
import type { KPIMetric } from "@/types";

const ICONS: Record<string, React.ElementType> = {
  "file-text": FileText,
  database: Database,
  "message-circle": MessageCircle,
  "bar-chart": BarChart3,
};

interface KPICardProps {
  metric: KPIMetric;
  index?: number;
  language?: "en" | "ar";
}

export function KPICard({ metric, index = 0, language = "en" }: KPICardProps) {
  const Icon = ICONS[metric.icon ?? "bar-chart"] ?? BarChart3;
  const label = language === "ar" ? metric.label_ar : metric.label;

  const TrendIcon =
    metric.trend === "up"
      ? TrendingUp
      : metric.trend === "down"
      ? TrendingDown
      : Minus;

  const trendColor =
    metric.trend === "up"
      ? "text-emerald-500"
      : metric.trend === "down"
      ? "text-red-500"
      : "text-muted-foreground";

  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.08, duration: 0.3 }}
      className={cn(
        "bg-card border border-border rounded-xl p-5",
        "hover:shadow-md hover:border-primary/20 transition-all duration-200"
      )}
    >
      <div className="flex items-start justify-between mb-4">
        <div className="w-10 h-10 rounded-lg gradient-brand flex items-center justify-center">
          <Icon className="w-5 h-5 text-white" />
        </div>
        {metric.trend && (
          <div className={cn("flex items-center gap-1 text-xs font-medium", trendColor)}>
            <TrendIcon size={14} />
            {metric.change_pct !== undefined && (
              <span>{Math.abs(metric.change_pct).toFixed(1)}%</span>
            )}
          </div>
        )}
      </div>

      <div>
        <p className="text-2xl font-bold text-foreground tabular-nums">
          {formatNumber(metric.value)}
          {metric.unit && (
            <span className="text-sm font-normal text-muted-foreground ms-1.5">
              {metric.unit}
            </span>
          )}
        </p>
        <p className="text-sm text-muted-foreground mt-1">{label}</p>
      </div>
    </motion.div>
  );
}
