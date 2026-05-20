/**
 * useTranslation — flat-key function-based translation hook.
 * Reads language from Zustand auth store.
 * Usage: const { t, language, isRTL, dir } = useTranslation()
 *        t("dashboard")  →  "Dashboard" | "لوحة التحكم"
 */
"use client";

import { useAuthStore } from "@/stores/auth.store";

// ─── Flat translation map ──────────────────────────────────────
const strings = {
  en: {
    // Nav
    dashboard: "Dashboard",
    analytics: "Analytics",
    documents: "Documents",
    chat: "Chat",
    settings: "Settings",
    logout: "Sign Out",
    profile: "Profile",

    // Auth
    signIn: "Sign In",
    signUp: "Sign Up",
    email: "Email",
    password: "Password",
    fullName: "Full Name",
    username: "Username",
    organization: "Organization",
    confirmPassword: "Confirm Password",
    forgotPassword: "Forgot Password?",
    noAccount: "Don't have an account?",
    hasAccount: "Already have an account?",
    signingIn: "Signing in...",
    registering: "Creating account...",

    // Dashboard
    welcomeBack: "Welcome back",
    totalDocuments: "Total Documents",
    dataRecords: "Data Records",
    aiConversations: "AI Conversations",
    recentInsights: "Recent Insights",
    quickActions: "Quick Actions",
    uploadDocument: "Upload Document",
    startChat: "Start Analysis",
    viewReports: "View Reports",

    // Documents
    myDocuments: "My Documents",
    uploadFile: "Upload File",
    dragDropFiles: "Drag & drop files here, or click to browse",
    supportedFormats: "Supported: PDF, Excel (.xlsx, .xls), CSV",
    processing: "Processing...",
    ready: "Ready",
    failed: "Failed",
    pending: "Pending",
    fileSize: "File Size",
    uploadedAt: "Uploaded",
    rowCount: "Rows",
    chunkCount: "Chunks",
    reprocess: "Reprocess",
    deleteDocument: "Delete",
    noDocuments: "No documents yet",
    uploadFirst: "Upload your first document to get started",

    // Chat
    newConversation: "New Conversation",
    myConversations: "Conversations",
    typeMessage: "Ask anything about your data...",
    sendMessage: "Send",
    thinking: "Analyzing...",
    sources: "Sources",
    noConversations: "No conversations yet",
    startNewChat: "Start a new conversation to analyze your documents",
    attachDocuments: "Attach Documents",
    clearHistory: "Clear History",
    copyResponse: "Copy",
    generatingChart: "Generating chart...",

    // Analytics
    statisticalAnalysis: "Statistical Analysis",
    forecast: "Forecast",
    anomalyDetection: "Anomaly Detection",
    generateChart: "Generate Chart",
    selectColumn: "Select Column",
    forecastPeriods: "Forecast Periods",
    anomalyThreshold: "Anomaly Threshold",
    mean: "Mean",
    median: "Median",
    stdDev: "Std Dev",
    min: "Minimum",
    max: "Maximum",
    count: "Count",
    noAnomalies: "No anomalies detected",
    anomaliesFound: "anomalies detected",

    // Charts
    chartQuery: "Describe the chart you want to generate...",
    generateWithAI: "Generate with AI",
    chartType: "Chart Type",
    saveChart: "Save Chart",
    exportChart: "Export",

    // Common
    loading: "Loading...",
    error: "Error",
    retry: "Retry",
    cancel: "Cancel",
    save: "Save",
    delete: "Delete",
    confirm: "Confirm",
    close: "Close",
    back: "Back",
    next: "Next",
    search: "Search",
    filter: "Filter",
    export: "Export",
    refresh: "Refresh",
    language: "Language",
    theme: "Theme",
    lightMode: "Light",
    darkMode: "Dark",
  },

  ar: {
    // Nav
    dashboard: "لوحة التحكم",
    analytics: "التحليلات",
    documents: "الوثائق",
    chat: "المحادثة",
    settings: "الإعدادات",
    logout: "تسجيل الخروج",
    profile: "الملف الشخصي",

    // Auth
    signIn: "تسجيل الدخول",
    signUp: "إنشاء حساب",
    email: "البريد الإلكتروني",
    password: "كلمة المرور",
    fullName: "الاسم الكامل",
    username: "اسم المستخدم",
    organization: "المنظمة",
    confirmPassword: "تأكيد كلمة المرور",
    forgotPassword: "نسيت كلمة المرور؟",
    noAccount: "ليس لديك حساب؟",
    hasAccount: "لديك حساب بالفعل؟",
    signingIn: "جاري تسجيل الدخول...",
    registering: "جاري إنشاء الحساب...",

    // Dashboard
    welcomeBack: "مرحباً بعودتك",
    totalDocuments: "إجمالي الوثائق",
    dataRecords: "سجلات البيانات",
    aiConversations: "محادثات الذكاء الاصطناعي",
    recentInsights: "الرؤى الأخيرة",
    quickActions: "الإجراءات السريعة",
    uploadDocument: "رفع وثيقة",
    startChat: "بدء التحليل",
    viewReports: "عرض التقارير",

    // Documents
    myDocuments: "وثائقي",
    uploadFile: "رفع ملف",
    dragDropFiles: "اسحب وأفلت الملفات هنا، أو انقر للتصفح",
    supportedFormats: "المدعومة: PDF، Excel (.xlsx, .xls)، CSV",
    processing: "جاري المعالجة...",
    ready: "جاهز",
    failed: "فشل",
    pending: "في الانتظار",
    fileSize: "حجم الملف",
    uploadedAt: "تاريخ الرفع",
    rowCount: "الصفوف",
    chunkCount: "المقاطع",
    reprocess: "إعادة المعالجة",
    deleteDocument: "حذف",
    noDocuments: "لا توجد وثائق بعد",
    uploadFirst: "ارفع وثيقتك الأولى للبدء",

    // Chat
    newConversation: "محادثة جديدة",
    myConversations: "المحادثات",
    typeMessage: "اسأل أي شيء عن بياناتك...",
    sendMessage: "إرسال",
    thinking: "جاري التحليل...",
    sources: "المصادر",
    noConversations: "لا توجد محادثات بعد",
    startNewChat: "ابدأ محادثة جديدة لتحليل وثائقك",
    attachDocuments: "إرفاق وثائق",
    clearHistory: "مسح السجل",
    copyResponse: "نسخ",
    generatingChart: "جاري إنشاء المخطط...",

    // Analytics
    statisticalAnalysis: "التحليل الإحصائي",
    forecast: "التنبؤ",
    anomalyDetection: "كشف الشذوذ",
    generateChart: "إنشاء مخطط",
    selectColumn: "اختر العمود",
    forecastPeriods: "فترات التنبؤ",
    anomalyThreshold: "عتبة الشذوذ",
    mean: "المتوسط",
    median: "الوسيط",
    stdDev: "الانحراف المعياري",
    min: "الحد الأدنى",
    max: "الحد الأقصى",
    count: "العدد",
    noAnomalies: "لم يتم اكتشاف أي شذوذ",
    anomaliesFound: "شذوذ مكتشف",

    // Charts
    chartQuery: "صف المخطط الذي تريد إنشاءه...",
    generateWithAI: "إنشاء بالذكاء الاصطناعي",
    chartType: "نوع المخطط",
    saveChart: "حفظ المخطط",
    exportChart: "تصدير",

    // Common
    loading: "جاري التحميل...",
    error: "خطأ",
    retry: "إعادة المحاولة",
    cancel: "إلغاء",
    save: "حفظ",
    delete: "حذف",
    confirm: "تأكيد",
    close: "إغلاق",
    back: "رجوع",
    next: "التالي",
    search: "بحث",
    filter: "تصفية",
    export: "تصدير",
    refresh: "تحديث",
    language: "اللغة",
    theme: "المظهر",
    lightMode: "فاتح",
    darkMode: "داكن",
  },
} as const;

export type TranslationKey = keyof typeof strings.en;

export function useTranslation() {
  const language = useAuthStore((s) => s.language);

  /**
   * Translate a flat key.
   * Falls back to English if the key is missing in the current language.
   */
  const t = (key: TranslationKey): string =>
    (strings[language] as Record<string, string>)[key] ??
    (strings.en as Record<string, string>)[key] ??
    key;

  const isRTL = language === "ar";
  const dir: "rtl" | "ltr" = isRTL ? "rtl" : "ltr";

  return { t, language, isRTL, dir };
}
