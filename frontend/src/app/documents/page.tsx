"use client";

import { useState, useCallback } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { motion, AnimatePresence } from "framer-motion";
import { useDropzone } from "react-dropzone";
import { toast } from "sonner";
import {
  Upload, Trash2, RefreshCw, FileText, Eye,
  CheckCircle2, Clock, AlertCircle, Loader2,
  ChevronRight, Database,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { documentsAPI } from "@/lib/api";
import { useTranslation } from "@/hooks/useTranslation";
import { useAuthStore } from "@/stores/auth.store";
import { cn, formatBytes, formatDate, getFileIcon } from "@/lib/utils";
import type { DocumentListItem, DocumentStatus } from "@/types";

const STATUS_CONFIG: Record<DocumentStatus, { label: string; labelAr: string; icon: React.ElementType; className: string }> = {
  ready:      { label: "Ready",      labelAr: "جاهز",           icon: CheckCircle2, className: "status-ready" },
  pending:    { label: "Pending",    labelAr: "في الانتظار",    icon: Clock,        className: "status-pending" },
  processing: { label: "Processing", labelAr: "معالجة",         icon: Loader2,      className: "status-processing" },
  failed:     { label: "Failed",     labelAr: "فشل",            icon: AlertCircle,  className: "status-failed" },
};

function StatusBadge({ status, language }: { status: DocumentStatus; language: string }) {
  const config = STATUS_CONFIG[status];
  const Icon = config.icon;
  return (
    <span className={cn("inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium", config.className)}>
      <Icon size={11} className={status === "processing" ? "animate-spin" : ""} />
      {language === "ar" ? config.labelAr : config.label}
    </span>
  );
}

function UploadZone({ onUpload, language }: { onUpload: (files: File[]) => void; language: string }) {
  const { t } = useTranslation();
  const onDrop = useCallback((files: File[]) => onUpload(files), [onUpload]);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      "application/pdf": [".pdf"],
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"],
      "application/vnd.ms-excel": [".xls"],
      "text/csv": [".csv"],
    },
    maxSize: 100 * 1024 * 1024,
    multiple: true,
  });

  return (
    <div
      {...getRootProps()}
      className={cn(
        "border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition-colors",
        isDragActive
          ? "border-primary bg-primary/5"
          : "border-border hover:border-primary/50 hover:bg-muted/50"
      )}
    >
      <input {...getInputProps()} />
      <div className="flex flex-col items-center gap-3">
        <div className={cn(
          "w-14 h-14 rounded-2xl flex items-center justify-center transition-colors",
          isDragActive ? "gradient-brand" : "bg-muted"
        )}>
          <Upload className={cn("w-6 h-6", isDragActive ? "text-white" : "text-muted-foreground")} />
        </div>
        <div>
          <p className="text-sm font-semibold text-foreground">
            {isDragActive
              ? (language === "ar" ? "أفلت الملفات هنا..." : "Drop files here...")
              : t("dragDropFiles")}
          </p>
          <p className="text-xs text-muted-foreground mt-1">{t("supportedFormats")}</p>
        </div>
      </div>
    </div>
  );
}

async function uploadFilesWithLimit(
  files: File[],
  language: string,
  concurrency = 2
) {
  let nextIndex = 0;
  const failures: string[] = [];

  async function worker() {
    while (nextIndex < files.length) {
      const file = files[nextIndex++];
      try {
        await documentsAPI.upload(file, language);
      } catch {
        failures.push(file.name);
      }
    }
  }

  await Promise.all(
    Array.from({ length: Math.min(concurrency, files.length) }, () => worker())
  );

  if (failures.length) {
    throw new Error(failures.join(", "));
  }
}

export default function DocumentsPage() {
  const { language } = useAuthStore();
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [deleteId, setDeleteId] = useState<string | null>(null);

  const { data: documents = [], isLoading } = useQuery<DocumentListItem[]>({
    queryKey: ["documents"],
    queryFn: () => documentsAPI.list().then((r) => r.data),
    refetchInterval: (query) => {
      const docs = query.state.data as DocumentListItem[] | undefined;
      const hasPending = docs?.some(
        (d) => d.status === "pending" || d.status === "processing"
      );
      return hasPending ? 3000 : false;
    },
  });

  const uploadMutation = useMutation({
    mutationFn: (files: File[]) => uploadFilesWithLimit(files, language),
    onSuccess: (_data, files) => {
      queryClient.invalidateQueries({ queryKey: ["documents"] });
      toast.success(
        language === "ar"
          ? `تم رفع ${files.length} ملف`
          : `${files.length} file${files.length === 1 ? "" : "s"} uploaded`
      );
    },
    onError: (err: unknown) => {
      const msg = (err as { response?: { data?: { detail?: string } }; message?: string })?.response?.data?.detail
        || (err as { message?: string })?.message;
      toast.error(msg || (language === "ar" ? "فشل رفع الملف" : "Upload failed"));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => documentsAPI.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["documents"] });
      toast.success(language === "ar" ? "تم حذف الوثيقة" : "Document deleted");
      setDeleteId(null);
    },
    onError: () => toast.error(language === "ar" ? "فشل الحذف" : "Delete failed"),
  });

  const reprocessMutation = useMutation({
    mutationFn: (id: string) => documentsAPI.reprocess(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["documents"] });
      toast.success(language === "ar" ? "جاري إعادة المعالجة" : "Reprocessing started");
    },
  });

  const handleUpload = (files: File[]) => {
    uploadMutation.mutate(files);
  };

  return (
    <AppShell title={t("myDocuments")}>
      <div className="p-6 space-y-6 max-w-6xl mx-auto">

        {/* Upload Zone */}
        <UploadZone onUpload={handleUpload} language={language} />

        {/* Upload in progress */}
        {uploadMutation.isPending && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            className="flex items-center gap-3 p-4 rounded-xl bg-primary/5 border border-primary/20"
          >
            <Loader2 className="w-4 h-4 text-primary animate-spin" />
            <p className="text-sm text-primary font-medium">
              {language === "ar" ? "جاري رفع الملف..." : "Uploading file..."}
            </p>
          </motion.div>
        )}

        {/* Documents List */}
        <div>
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-muted-foreground uppercase tracking-wider">
              {language === "ar" ? `الوثائق (${documents.length})` : `Documents (${documents.length})`}
            </h2>
          </div>

          {isLoading ? (
            <div className="space-y-3">
              {[0, 1, 2].map((i) => (
                <div key={i} className="h-20 rounded-xl skeleton" />
              ))}
            </div>
          ) : documents.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-16 text-muted-foreground border border-dashed border-border rounded-xl">
              <FileText size={40} className="mb-4 opacity-30" />
              <p className="font-semibold">{t("noDocuments")}</p>
              <p className="text-sm mt-1">{t("uploadFirst")}</p>
            </div>
          ) : (
            <div className="space-y-2">
              <AnimatePresence>
                {documents.map((doc, i) => (
                  <motion.div
                    key={doc.id}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, x: language === "ar" ? 40 : -40 }}
                    transition={{ delay: i * 0.04 }}
                    className={cn(
                      "flex items-center gap-4 p-4 rounded-xl bg-card border border-border",
                      "hover:shadow-sm hover:border-primary/20 transition-all group"
                    )}
                  >
                    {/* File icon */}
                    <div className="w-10 h-10 rounded-lg bg-muted flex items-center justify-center text-xl shrink-0">
                      {getFileIcon(doc.file_type)}
                    </div>

                    {/* Info */}
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-semibold text-foreground truncate">
                        {doc.original_filename}
                      </p>
                      <div className="flex items-center gap-3 mt-1 flex-wrap">
                        <span className="text-xs text-muted-foreground">
                          {formatBytes(doc.file_size)}
                        </span>
                        <span className="text-xs text-muted-foreground">
                          {formatDate(doc.created_at, language)}
                        </span>
                        {doc.row_count && (
                          <span className="flex items-center gap-1 text-xs text-muted-foreground">
                            <Database size={10} />
                            {doc.row_count.toLocaleString()} {t("rowCount")}
                          </span>
                        )}
                        {doc.chunk_count && (
                          <span className="text-xs text-muted-foreground">
                            {doc.chunk_count} {t("chunkCount")}
                          </span>
                        )}
                        {typeof doc.processing_progress === "number" && (doc.status === "pending" || doc.status === "processing") && (
                          <div className="w-full mt-2">
                            <div className="h-2 rounded-full bg-muted overflow-hidden">
                              <div
                                className="h-full rounded-full bg-primary transition-all duration-300"
                                style={{ width: `${Math.min(Math.max(doc.processing_progress, 0), 100)}%` }}
                              />
                            </div>
                            <p className="text-[10px] text-muted-foreground uppercase tracking-[0.15em] mt-1">
                              {language === "ar"
                                ? `التقدم: ${doc.processing_progress}%`
                                : `Progress: ${doc.processing_progress}%`}
                            </p>
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Status */}
                    <StatusBadge status={doc.status} language={language} />

                    {/* Actions */}
                    <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                      {doc.status === "failed" && (
                        <button
                          onClick={() => reprocessMutation.mutate(doc.id)}
                          className="p-2 rounded-lg hover:bg-muted text-muted-foreground hover:text-foreground transition-colors"
                          title={t("reprocess")}
                        >
                          <RefreshCw size={14} />
                        </button>
                      )}
                      {doc.status === "ready" && (
                        <a
                          href={`/analytics?docId=${doc.id}`}
                          className="p-2 rounded-lg hover:bg-muted text-muted-foreground hover:text-foreground transition-colors"
                          title={language === "ar" ? "تحليل" : "Analyze"}
                        >
                          <ChevronRight size={14} className={language === "ar" ? "rotate-180" : ""} />
                        </a>
                      )}
                      <button
                        onClick={() => setDeleteId(doc.id)}
                        className="p-2 rounded-lg hover:bg-destructive/10 text-muted-foreground hover:text-destructive transition-colors"
                        title={t("deleteDocument")}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </motion.div>
                ))}
              </AnimatePresence>
            </div>
          )}
        </div>
      </div>

      {/* Delete Confirmation Modal */}
      <AnimatePresence>
        {deleteId && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4"
            onClick={() => setDeleteId(null)}
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              onClick={(e) => e.stopPropagation()}
              className="bg-card border border-border rounded-2xl p-6 w-full max-w-sm shadow-2xl"
            >
              <div className="w-12 h-12 rounded-xl bg-destructive/10 flex items-center justify-center mb-4">
                <Trash2 className="text-destructive" size={20} />
              </div>
              <h3 className="font-semibold text-foreground mb-2">
                {language === "ar" ? "حذف الوثيقة؟" : "Delete Document?"}
              </h3>
              <p className="text-sm text-muted-foreground mb-6">
                {language === "ar"
                  ? "سيتم حذف الوثيقة وجميع البيانات المرتبطة بها بشكل دائم."
                  : "This will permanently delete the document and all associated data including embeddings."}
              </p>
              <div className="flex gap-3">
                <button
                  onClick={() => setDeleteId(null)}
                  className="flex-1 px-4 py-2 rounded-lg border border-border text-sm font-medium hover:bg-muted transition-colors"
                >
                  {t("cancel")}
                </button>
                <button
                  onClick={() => deleteMutation.mutate(deleteId)}
                  disabled={deleteMutation.isPending}
                  className="flex-1 px-4 py-2 rounded-lg bg-destructive text-destructive-foreground text-sm font-medium hover:bg-destructive/90 transition-colors disabled:opacity-50"
                >
                  {deleteMutation.isPending ? (
                    <Loader2 size={14} className="animate-spin mx-auto" />
                  ) : t("delete")}
                </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </AppShell>
  );
}
