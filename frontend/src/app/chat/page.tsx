"use client";

import { useState, useRef, useEffect } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { motion, AnimatePresence } from "framer-motion";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { toast } from "sonner";
import {
  Send, Plus, MessageSquare, Loader2, Bot, User,
  BookOpen, ChevronRight, Trash2, X, Copy, Check,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { chatAPI } from "@/lib/api";
import { useStreamChat } from "@/hooks/useStreamChat";
import { useAuthStore } from "@/stores/auth.store";
import { useTranslation } from "@/hooks/useTranslation";
import { cn, formatDate } from "@/lib/utils";
import type { Conversation, Message, Citation } from "@/types";

function CitationCard({ citation }: { citation: Citation }) {
  return (
    <div className="flex items-start gap-2 p-2.5 rounded-lg bg-muted/50 border border-border/50 text-xs">
      <BookOpen size={12} className="text-primary shrink-0 mt-0.5" />
      <div className="min-w-0">
        <p className="font-medium text-foreground truncate">{citation.document_name}</p>
        {citation.page_number && (
          <p className="text-muted-foreground">Page {citation.page_number}</p>
        )}
        <p className="text-muted-foreground line-clamp-2 mt-0.5">{citation.content_preview}</p>
      </div>
      <span className="shrink-0 text-[10px] text-muted-foreground tabular-nums">
        {Math.round(citation.relevance_score * 100)}%
      </span>
    </div>
  );
}

function MessageBubble({ message, isStreaming, language }: {
  message: Message & { isStreamingNow?: boolean };
  isStreaming?: boolean;
  language: string;
}) {
  const [copied, setCopied] = useState(false);
  const [showCitations, setShowCitations] = useState(false);
  const isUser = message.role === "user";

  const handleCopy = async () => {
    await navigator.clipboard.writeText(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className={cn("flex gap-3 group", isUser ? "flex-row-reverse" : "flex-row")}
    >
      {/* Avatar */}
      <div className={cn(
        "w-7 h-7 rounded-lg flex items-center justify-center shrink-0 mt-1",
        isUser ? "bg-primary" : "gradient-brand"
      )}>
        {isUser ? <User size={14} className="text-white" /> : <Bot size={14} className="text-white" />}
      </div>

      {/* Bubble */}
      <div className={cn("max-w-[80%] min-w-0", isUser ? "items-end" : "items-start")}>
        <div className={cn(
          "rounded-2xl px-4 py-3",
          isUser
            ? "bg-primary text-primary-foreground rounded-tr-sm"
            : "bg-card border border-border rounded-tl-sm"
        )}>
          {isUser ? (
            <p className="text-sm whitespace-pre-wrap">{message.content}</p>
          ) : (
            <div className={cn("prose-chat", message.isStreamingNow && !message.content ? "stream-cursor" : "")}>
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {message.content}
              </ReactMarkdown>
              {message.isStreamingNow && message.content && (
                <span className="stream-cursor" />
              )}
            </div>
          )}
        </div>

        {/* Actions + citations */}
        {!isUser && !message.isStreamingNow && (
          <div className="flex items-center gap-2 mt-1.5 px-1">
            <button
              onClick={handleCopy}
              className="flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground transition-colors"
            >
              {copied ? <Check size={11} className="text-emerald-500" /> : <Copy size={11} />}
              {copied ? "Copied" : "Copy"}
            </button>

            {message.citations && message.citations.length > 0 && (
              <button
                onClick={() => setShowCitations(!showCitations)}
                className="flex items-center gap-1 text-[11px] text-muted-foreground hover:text-primary transition-colors"
              >
                <BookOpen size={11} />
                {message.citations.length} {language === "ar" ? "مصادر" : "sources"}
                <ChevronRight size={11} className={cn("transition-transform", showCitations ? "rotate-90" : "")} />
              </button>
            )}
          </div>
        )}

        {/* Citations panel */}
        <AnimatePresence>
          {showCitations && message.citations && (
            <motion.div
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: "auto" }}
              exit={{ opacity: 0, height: 0 }}
              className="mt-2 space-y-1.5 overflow-hidden"
            >
              {message.citations.map((cit, i) => (
                <CitationCard key={i} citation={cit} />
              ))}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </motion.div>
  );
}

export default function ChatPage() {
  const { language } = useAuthStore();
  const { t, isRTL } = useTranslation();
  const queryClient = useQueryClient();
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<(Message & { isStreamingNow?: boolean })[]>([]);
  const [input, setInput] = useState("");
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const { isStreaming, sendMessage, cancel } = useStreamChat({
    onToken: (token) => {
      setMessages((prev) => {
        const last = prev[prev.length - 1];
        if (last?.isStreamingNow) {
          return [
            ...prev.slice(0, -1),
            { ...last, content: last.content + token },
          ];
        }
        return prev;
      });
    },
    onDone: (citations, usage) => {
      setMessages((prev) =>
        prev.map((m) =>
          m.isStreamingNow ? { ...m, isStreamingNow: false, citations } : m
        )
      );
    },
  });

  // Scroll to bottom on new messages
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const { data: conversations = [] } = useQuery<Conversation[]>({
    queryKey: ["conversations"],
    queryFn: () => chatAPI.listConversations().then((r) => r.data),
  });

  const createConvMutation = useMutation({
    mutationFn: () =>
      chatAPI.createConversation({ language }).then((r) => r.data),
    onSuccess: (conv: Conversation) => {
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
      setActiveConvId(conv.id);
      setMessages([]);
    },
    onError: () => toast.error("Failed to create conversation"),
  });

  const deleteConvMutation = useMutation({
    mutationFn: (id: string) => chatAPI.deleteConversation(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
      if (deleteConvMutation.variables === activeConvId) {
        setActiveConvId(null);
        setMessages([]);
      }
    },
  });

  const loadConversation = async (conv: Conversation) => {
    setActiveConvId(conv.id);
    try {
      const res = await chatAPI.getMessages(conv.id);
      setMessages(res.data);
    } catch {
      setMessages([]);
    }
  };

  const handleSend = async () => {
    const text = input.trim();
    if (!text || isStreaming) return;

    let convId = activeConvId;
    if (!convId) {
      const conv = await chatAPI.createConversation({ language }).then((r) => r.data);
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
      convId = conv.id;
      setActiveConvId(conv.id);
    }

    // Optimistically add user message
    const userMsg: Message & { isStreamingNow?: boolean } = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
      language,
      created_at: new Date().toISOString(),
    };
    const aiMsg: Message & { isStreamingNow?: boolean } = {
      id: crypto.randomUUID(),
      role: "assistant",
      content: "",
      language,
      created_at: new Date().toISOString(),
      isStreamingNow: true,
    };

    setMessages((prev) => [...prev, userMsg, aiMsg]);
    setInput("");

    await sendMessage(convId!, text, language);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <AppShell title={t("chat")}>
      <div className="flex h-[calc(100vh-64px)] overflow-hidden">

        {/* Conversation Sidebar */}
        <div className="w-64 shrink-0 border-e border-border bg-card flex flex-col overflow-hidden">
          <div className="p-3 border-b border-border">
            <button
              onClick={() => createConvMutation.mutate()}
              disabled={createConvMutation.isPending}
              className="w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-lg gradient-brand text-white text-sm font-medium hover:opacity-90 transition-opacity"
            >
              {createConvMutation.isPending
                ? <Loader2 size={14} className="animate-spin" />
                : <Plus size={14} />
              }
              {t("newConversation")}
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-2 space-y-1">
            {conversations.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-32 text-muted-foreground text-center px-4">
                <MessageSquare size={24} className="mb-2 opacity-30" />
                <p className="text-xs">{t("noConversations")}</p>
              </div>
            ) : (
              conversations.map((conv) => (
                <div
                  key={conv.id}
                  onClick={() => loadConversation(conv)}
                  className={cn(
                    "group flex items-center gap-2 px-3 py-2.5 rounded-lg cursor-pointer transition-colors",
                    activeConvId === conv.id
                      ? "bg-primary/10 text-primary"
                      : "hover:bg-muted text-muted-foreground hover:text-foreground"
                  )}
                >
                  <MessageSquare size={14} className="shrink-0" />
                  <span className="flex-1 text-xs truncate font-medium">
                    {conv.title || (language === "ar" ? "محادثة جديدة" : "New conversation")}
                  </span>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      deleteConvMutation.mutate(conv.id);
                    }}
                    className="opacity-0 group-hover:opacity-100 p-1 rounded hover:bg-destructive/10 hover:text-destructive transition-all"
                  >
                    <Trash2 size={11} />
                  </button>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Main Chat Area */}
        <div className="flex-1 flex flex-col min-w-0 bg-background">

          {/* Messages */}
          <div className="flex-1 overflow-y-auto p-6 space-y-6">
            {!activeConvId && messages.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-full text-center max-w-md mx-auto">
                <div className="w-16 h-16 rounded-2xl gradient-brand flex items-center justify-center mb-4">
                  <Bot className="w-8 h-8 text-white" />
                </div>
                <h3 className="text-lg font-bold text-foreground mb-2">
                  {language === "ar" ? "مساعد التحليلات الذكي" : "AI Analytics Assistant"}
                </h3>
                <p className="text-sm text-muted-foreground">
                  {language === "ar"
                    ? "اسأل أي سؤال عن وثائقك وبياناتك. سأقوم بتحليل المعلومات وتقديم رؤى مفيدة."
                    : "Ask any question about your documents and data. I'll analyze the information and provide actionable insights."}
                </p>
              </div>
            ) : (
              messages.map((msg) => (
                <MessageBubble
                  key={msg.id}
                  message={msg}
                  isStreaming={isStreaming}
                  language={language}
                />
              ))
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Input Area */}
          <div className="border-t border-border p-4 bg-card/80 backdrop-blur-sm">
            <div className="flex items-end gap-3 max-w-4xl mx-auto">
              {isStreaming && (
                <button
                  onClick={cancel}
                  className="shrink-0 p-2.5 rounded-xl border border-border hover:bg-muted text-muted-foreground transition-colors"
                  title="Stop generating"
                >
                  <X size={16} />
                </button>
              )}
              <div className="flex-1 relative">
                <textarea
                  ref={inputRef}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder={t("typeMessage")}
                  disabled={isStreaming}
                  rows={1}
                  className={cn(
                    "w-full resize-none rounded-xl border border-border bg-background px-4 py-3 pe-12",
                    "text-sm placeholder:text-muted-foreground",
                    "focus:outline-none focus:ring-2 focus:ring-ring focus:border-transparent",
                    "disabled:opacity-50 max-h-32 overflow-y-auto",
                    "transition-colors"
                  )}
                  style={{ direction: isRTL ? "rtl" : "ltr" }}
                />
                <button
                  onClick={handleSend}
                  disabled={!input.trim() || isStreaming}
                  className={cn(
                    "absolute bottom-2.5 p-1.5 rounded-lg transition-colors",
                    isRTL ? "left-2.5" : "right-2.5",
                    input.trim() && !isStreaming
                      ? "text-primary hover:bg-primary/10"
                      : "text-muted-foreground opacity-40 cursor-not-allowed"
                  )}
                >
                  {isStreaming
                    ? <Loader2 size={18} className="animate-spin" />
                    : <Send size={18} />
                  }
                </button>
              </div>
            </div>
            <p className="text-center text-[11px] text-muted-foreground mt-2">
              {language === "ar"
                ? "اضغط Enter للإرسال • Shift+Enter لسطر جديد"
                : "Press Enter to send • Shift+Enter for new line"}
            </p>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
