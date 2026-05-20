/**
 * Hook for consuming Server-Sent Events from the chat streaming endpoint.
 * Manages streaming state, token accumulation, and citations.
 */
"use client";

import { useState, useCallback, useRef } from "react";
import { Citation, StreamChunk } from "@/types";
import { tokenStorage } from "@/lib/api";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface StreamingState {
  isStreaming: boolean;
  content: string;
  citations: Citation[];
  error: string | null;
  usage: { input_tokens: number; output_tokens: number } | null;
}

interface UseStreamChatOptions {
  onToken?: (token: string) => void;
  onDone?: (citations: Citation[], usage: { input_tokens: number; output_tokens: number } | null) => void;
  onError?: (error: string) => void;
}

export function useStreamChat(options: UseStreamChatOptions = {}) {
  const [state, setState] = useState<StreamingState>({
    isStreaming: false,
    content: "",
    citations: [],
    error: null,
    usage: null,
  });

  const abortRef = useRef<AbortController | null>(null);

  const sendMessage = useCallback(
    async (
      conversationId: string,
      message: string,
      language: string = "en",
      documentIds?: string[]
    ) => {
      // Cancel any existing stream
      if (abortRef.current) {
        abortRef.current.abort();
      }

      abortRef.current = new AbortController();

      setState({
        isStreaming: true,
        content: "",
        citations: [],
        error: null,
        usage: null,
      });

      const token = tokenStorage.getAccess();

      try {
        const response = await fetch(`${API_URL}/api/v1/chat/stream`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({
            conversation_id: conversationId,
            message,
            language,
            document_ids: documentIds,
          }),
          signal: abortRef.current.signal,
        });

        if (!response.ok) {
          const err = await response.json();
          throw new Error(err.detail || "Request failed");
        }

        const reader = response.body?.getReader();
        if (!reader) throw new Error("No response body");

        const decoder = new TextDecoder();
        let accumulated = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          const chunk = decoder.decode(value, { stream: true });
          const lines = chunk.split("\n");

          for (const line of lines) {
            if (!line.startsWith("data: ")) continue;
            const data = line.slice(6).trim();
            if (!data) continue;

            try {
              const event: StreamChunk = JSON.parse(data);

              if (event.type === "token" && event.content) {
                accumulated += event.content;
                options.onToken?.(event.content);
                setState((prev) => ({
                  ...prev,
                  content: accumulated,
                }));
              } else if (event.type === "citations" && event.citations) {
                setState((prev) => ({
                  ...prev,
                  citations: event.citations!,
                }));
              } else if (event.type === "done") {
                const usage = event.usage || null;
                setState((prev) => ({
                  ...prev,
                  isStreaming: false,
                  usage,
                }));
                options.onDone?.(state.citations, usage);
              } else if (event.type === "error") {
                throw new Error(event.message || "Stream error");
              }
            } catch (parseError) {
              // Skip malformed SSE events
            }
          }
        }
      } catch (error: unknown) {
        if (error instanceof Error && error.name === "AbortError") {
          setState((prev) => ({ ...prev, isStreaming: false }));
          return;
        }

        const errMsg = error instanceof Error ? error.message : "Unknown error";
        options.onError?.(errMsg);
        setState((prev) => ({
          ...prev,
          isStreaming: false,
          error: errMsg,
        }));
      } finally {
        abortRef.current = null;
      }
    },
    [options]
  );

  const cancel = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();
      setState((prev) => ({ ...prev, isStreaming: false }));
    }
  }, []);

  return { ...state, sendMessage, cancel };
}
