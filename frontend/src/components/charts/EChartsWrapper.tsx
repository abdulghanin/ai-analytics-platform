"use client";

import { useRef, useEffect } from "react";
import { useTheme } from "next-themes";
import * as echarts from "echarts";
import { cn } from "@/lib/utils";
import type { EChartsConfig } from "@/types";
import type { EChartsOption } from "echarts";

interface EChartsWrapperProps {
  config: EChartsConfig;
  height?: number | string;
  className?: string;
  isRTL?: boolean;
}

const LIGHT_THEME: EChartsOption = {
  backgroundColor: "transparent",
  textStyle: { color: "#64748b", fontFamily: "IBM Plex Sans, sans-serif" },
};

const DARK_THEME: EChartsOption = {
  backgroundColor: "transparent",
  textStyle: { color: "#94a3b8", fontFamily: "IBM Plex Sans, sans-serif" },
};

const BRAND_COLORS = [
  "#0ea5e9", "#14b8a6", "#8b5cf6", "#f97316", "#eab308",
  "#ec4899", "#10b981", "#3b82f6", "#ef4444", "#06b6d4",
];

export function EChartsWrapper({
  config,
  height = 320,
  className,
  isRTL = false,
}: EChartsWrapperProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const { theme } = useTheme();

  const isDark = theme === "dark";

  useEffect(() => {
    if (!containerRef.current) return;

    if (chartRef.current) {
      chartRef.current.dispose();
    }

    echarts.registerTheme("light", LIGHT_THEME);
    echarts.registerTheme("dark", DARK_THEME);

    chartRef.current = echarts.init(
      containerRef.current,
      isDark ? "dark" : "light",
      { renderer: "canvas" }
    );

    // Merge brand defaults into config
    const mergedConfig: echarts.EChartsOption = {
      color: BRAND_COLORS,
      grid: {
        left: isRTL ? "3%" : "3%",
        right: isRTL ? "3%" : "3%",
        top: "12%",
        bottom: "12%",
        containLabel: true,
      },
      tooltip: {
        trigger: "axis",
        backgroundColor: isDark ? "#1e293b" : "#ffffff",
        borderColor: isDark ? "#334155" : "#e2e8f0",
        textStyle: {
          color: isDark ? "#e2e8f0" : "#0f172a",
          fontSize: 12,
        },
        ...config.tooltip,
      },
      legend: {
        textStyle: { color: isDark ? "#94a3b8" : "#64748b", fontSize: 12 },
        ...config.legend,
      },
      ...config,
    };

    chartRef.current.setOption(mergedConfig, true);

    // Responsive resize
    const resizeObserver = new ResizeObserver(() => {
      chartRef.current?.resize();
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      chartRef.current?.dispose();
    };
  }, [config, isDark, isRTL]);

  return (
    <div
      ref={containerRef}
      style={{ height }}
      className={cn("w-full", className)}
    />
  );
}
