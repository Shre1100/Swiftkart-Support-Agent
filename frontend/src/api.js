const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export async function request(path, options = {}) {
  const isForm = options.body instanceof FormData;
  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...options,
      headers: isForm ? {} : { "Content-Type": "application/json", ...(options.headers || {}) },
    });
  } catch {
    throw new ApiError("Cannot reach the server. Is the backend running?", 0);
  }
  if (!res.ok) {
    let detail = res.statusText || `Error ${res.status}`;
    try {
      const body = await res.json();
      if (body.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* the error body was not JSON: keep the status text */
    }
    throw new ApiError(detail, res.status);
  }
  return res.json();
}

const qs = (params) => {
  const p = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== "" && v !== undefined && v !== null) p.set(k, String(v));
  });
  const s = p.toString();
  return s ? `?${s}` : "";
};

export const api = {
  chat: (message, conversationId) =>
    request("/chat", { method: "POST", body: JSON.stringify({ message, conversation_id: conversationId ?? null }) }),
  conversation: (id) => request(`/chat/${id}`),
  trace: (id) => request(`/chat/${id}/trace`),
  tickets: (params = {}) => request(`/tickets${qs(params)}`),
  report: () => request("/ingest/report"),
  upload: (file) => {
    const form = new FormData();
    form.append("file", file);
    return request("/ingest", { method: "POST", body: form });
  },
  classify: () => request("/classify", { method: "POST" }),
  escalations: (status) => request(`/escalations${qs({ status })}`),
  resolve: (id) => request(`/escalations/${id}/resolve`, { method: "POST" }),
};
