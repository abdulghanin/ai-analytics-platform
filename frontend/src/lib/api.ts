/**
 * Axios API client with automatic JWT injection, token refresh, and error handling.
 */
import axios, { AxiosError, AxiosInstance, InternalAxiosRequestConfig } from "axios";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

// Token storage helpers (localStorage in browser)
export const tokenStorage = {
  getAccess: () =>
    typeof window !== "undefined" ? localStorage.getItem("access_token") : null,
  getRefresh: () =>
    typeof window !== "undefined" ? localStorage.getItem("refresh_token") : null,
  set: (access: string, refresh: string) => {
    localStorage.setItem("access_token", access);
    localStorage.setItem("refresh_token", refresh);
  },
  clear: () => {
    localStorage.removeItem("access_token");
    localStorage.removeItem("refresh_token");
  },
};

// ─── Create Axios Instance ─────────────────────────────────────
const apiClient: AxiosInstance = axios.create({
  baseURL: `${API_URL}/api/v1`,
  timeout: 30000,
  headers: {
    "Content-Type": "application/json",
    Accept: "application/json",
  },
});

// ─── Request Interceptor: Inject Auth Token ────────────────────
apiClient.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = tokenStorage.getAccess();
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// ─── Response Interceptor: Handle 401 and Token Refresh ────────
let isRefreshing = false;
let refreshQueue: Array<{
  resolve: (value: string) => void;
  reject: (reason: unknown) => void;
}> = [];

const processRefreshQueue = (token: string | null, error: unknown = null) => {
  refreshQueue.forEach(({ resolve, reject }) => {
    if (token) {
      resolve(token);
    } else {
      reject(error);
    }
  });
  refreshQueue = [];
};

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & {
      _retry?: boolean;
    };

    if (error.response?.status === 401 && !originalRequest._retry) {
      if (isRefreshing) {
        // Queue this request until token is refreshed
        return new Promise((resolve, reject) => {
          refreshQueue.push({ resolve, reject });
        }).then((token) => {
          originalRequest.headers.Authorization = `Bearer ${token}`;
          return apiClient(originalRequest);
        });
      }

      originalRequest._retry = true;
      isRefreshing = true;

      const refreshToken = tokenStorage.getRefresh();
      if (!refreshToken) {
        tokenStorage.clear();
        window.location.href = "/auth/login";
        return Promise.reject(error);
      }

      try {
        const response = await axios.post(`${API_URL}/api/v1/auth/refresh`, {
          refresh_token: refreshToken,
        });

        const { access_token, refresh_token: new_refresh } = response.data;
        tokenStorage.set(access_token, new_refresh);
        processRefreshQueue(access_token);

        originalRequest.headers.Authorization = `Bearer ${access_token}`;
        return apiClient(originalRequest);
      } catch (refreshError) {
        processRefreshQueue(null, refreshError);
        tokenStorage.clear();
        window.location.href = "/auth/login";
        return Promise.reject(refreshError);
      } finally {
        isRefreshing = false;
      }
    }

    return Promise.reject(error);
  }
);

export default apiClient;

// ─── Typed API Functions ───────────────────────────────────────

export const authAPI = {
  login: (email: string, password: string) =>
    apiClient.post("/auth/login", { email, password }),
  register: (data: Record<string, unknown>) =>
    apiClient.post("/auth/register", data),
  refresh: (refresh_token: string) =>
    apiClient.post("/auth/refresh", { refresh_token }),
  me: () => apiClient.get("/auth/me"),
  updateProfile: (data: Record<string, unknown>) =>
    apiClient.patch("/auth/me", data),
};

export const documentsAPI = {
  upload: (file: File, language: string = "en") => {
    const form = new FormData();
    form.append("file", file);
    return apiClient.post(`/documents/upload?language=${language}`, form, {
      headers: { "Content-Type": "multipart/form-data" },
    });
  },
  list: (params?: Record<string, unknown>) =>
    apiClient.get("/documents", { params }),
  get: (id: string) => apiClient.get(`/documents/${id}`),
  delete: (id: string) => apiClient.delete(`/documents/${id}`),
  reprocess: (id: string) => apiClient.post(`/documents/${id}/reprocess`),
};

export const chatAPI = {
  createConversation: (data: Record<string, unknown>) =>
    apiClient.post("/chat/conversations", data),
  listConversations: (params?: Record<string, unknown>) =>
    apiClient.get("/chat/conversations", { params }),
  getMessages: (conversationId: string) =>
    apiClient.get(`/chat/conversations/${conversationId}/messages`),
  deleteConversation: (id: string) =>
    apiClient.delete(`/chat/conversations/${id}`),
};

export const analyticsAPI = {
  getDashboard: () => apiClient.get("/analytics/dashboard"),
  getStats: (documentId: string, column?: string) =>
    apiClient.get(`/analytics/documents/${documentId}/stats`, {
      params: { column },
    }),
  getForecast: (documentId: string, column: string, periods: number = 6) =>
    apiClient.get(`/analytics/documents/${documentId}/forecast`, {
      params: { column, periods },
    }),
  getAnomalies: (documentId: string, column: string, threshold: number = 2.5) =>
    apiClient.get(`/analytics/documents/${documentId}/anomalies`, {
      params: { column, threshold },
    }),
  generateChart: (data: Record<string, unknown>) =>
    apiClient.post("/analytics/charts/generate", data),
};
