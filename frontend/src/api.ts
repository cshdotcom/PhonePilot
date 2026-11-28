// API 客户端：统一认证与错误处理
export let authToken = localStorage.getItem("pp_token") || "";

export function setToken(t: string) {
  authToken = t;
  localStorage.setItem("pp_token", t);
}

export function clearToken() {
  authToken = "";
  localStorage.removeItem("pp_token");
}

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(code: string, message: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function request(method: string, path: string, body?: unknown, raw = false): Promise<any> {
  const headers: Record<string, string> = {};
  if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
  if (body !== undefined && !(body instanceof FormData)) headers["Content-Type"] = "application/json";
  const resp = await fetch(path, {
    method,
    headers,
    body: body instanceof FormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (raw) return resp;
  if (!resp.ok) {
    let code = "HTTP_" + resp.status;
    let message = `请求失败 (${resp.status})`;
    try {
      const data = await resp.json();
      if (data?.error) {
        code = data.error.code || code;
        message = data.error.message || message;
      }
    } catch {
      /* ignore */
    }
    if (resp.status === 401 && authToken) clearToken();
    throw new ApiError(code, message, resp.status);
  }
  return resp.json();
}

export const api = {
  get: (p: string) => request("GET", p),
  post: (p: string, b?: unknown) => request("POST", p, b),
  put: (p: string, b?: unknown) => request("PUT", p, b),
  patch: (p: string, b?: unknown) => request("PATCH", p, b),
  del: (p: string) => request("DELETE", p),
  // 带鉴证的二进制内容（截图）
  async blob(path: string): Promise<string> {
    const resp = await fetch(path, { headers: { Authorization: `Bearer ${authToken}` } });
    if (!resp.ok) throw new ApiError("BLOB", "无法加载资源", resp.status);
    const blob = await resp.blob();
    return URL.createObjectURL(blob);
  },
};

// SSE：需要 cookie，登录时后端也会种 cookie；这里退化由轮询兜底
export function openEvents(runId: number, onEvent: (e: any) => void): () => void {
  try {
    const es = new EventSource(`/api/v1/runs/${runId}/events`);
    es.onmessage = (ev) => {
      try { onEvent(JSON.parse(ev.data)); } catch { /* ignore */ }
    };
    es.onerror = () => es.close();
    return () => es.close();
  } catch {
    return () => undefined;
  }
}
