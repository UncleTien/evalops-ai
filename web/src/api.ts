// One thin client for the same authenticated operations the CLI uses. No business rule lives here.
export class ApiError extends Error {
  constructor(public status: number, public code: string, public issues: { code: string; field?: string; row?: number }[] = []) {
    super(`${status} ${code}`);
  }
}

const KEY = "evalops.token"; // kept for the browser tab only
export const token = {
  get: () => sessionStorage.getItem(KEY) ?? "",
  set: (value: string) => (value ? sessionStorage.setItem(KEY, value) : sessionStorage.removeItem(KEY)),
};

export async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token.get()}`);
  if (init.body) headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(`/v1${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "network_unreachable");
  }
  if (!response.ok) {
    let body: any = null;
    try {
      body = await response.json();
    } catch {
      /* not a JSON error */
    }
    throw new ApiError(response.status, body?.error?.code ?? "request_failed", body?.error?.issues ?? []);
  }
  return response;
}

export const get = async <T = any>(path: string): Promise<T> => (await request(path)).json();

export const post = async <T = any>(path: string, body: unknown, headers: Record<string, string> = {}): Promise<T> =>
  (await request(path, { method: "POST", body: JSON.stringify(body), headers })).json();

export const newKey = () => `ui-${crypto.randomUUID()}`;

export async function download(path: string, filename: string) {
  const blob = await (await request(path)).blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
