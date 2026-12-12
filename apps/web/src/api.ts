import { useCallback, useEffect, useState } from 'react';
import { filterQuery, type Query } from './trace-model';

export class ApiError extends Error {
  readonly status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function openRequest(path: string, options: RequestInit, accept = 'application/json'): Promise<Response> {
  const headers = new Headers(options.headers);
  if (options.body) headers.set('Content-Type', 'application/json');
  headers.set('Accept', accept);
  const response = await fetch('/api' + path, { ...options, headers, credentials: 'same-origin' }).catch((error: unknown) => {
    if (error instanceof TypeError) throw new ApiError('Could not reach AgentTrace. Check your connection and try again.', 0);
    throw error;
  });
  if (!response.ok) {
    const data: { detail?: unknown; error?: { message?: string } } = await response.json().catch(() => ({}));
    const validation = Array.isArray(data.detail)
      ? data.detail.map(item => item.loc?.slice(1).join('.') + ' ' + item.msg).join(' · ')
      : undefined;
    const message = validation || (typeof data.detail === 'string' ? data.detail : data.error?.message);
    const fallback = [502, 503, 504].includes(response.status)
      ? 'AgentTrace is temporarily unavailable. Try again in a moment.'
      : 'Request failed (' + response.status + ').';
    throw new ApiError(message || fallback, response.status);
  }
  return response;
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await openRequest(path, options);
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function write<T>(path: string, data?: object, method = 'POST') {
  return request<T>(path, { method, body: data === undefined ? undefined : JSON.stringify(data) });
}

export async function stream<T>(path: string, data: object, onEvent: (event: T) => void) {
  const mediaType = 'application/x-ndjson';
  const response = await openRequest(path, { method: 'POST', body: JSON.stringify(data) }, mediaType);
  if (!response.body || !response.headers.get('Content-Type')?.startsWith(mediaType)) {
    throw new Error('The server did not return a comparison stream.');
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  function emit(line: string) {
    if (line.trim()) onEvent(JSON.parse(line) as T);
  }
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      const lines = (buffer + value).split('\n');
      buffer = lines.pop() ?? '';
      lines.forEach(emit);
    }
    emit(buffer);
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export const projectPath = (project: string, child = '', query: Query = {}) =>
  '/projects/' + encodeURIComponent(project) + child + filterQuery(query);

export function useApi<T>(path?: string, pollMs = 0) {
  const [state, setState] = useState<{ path?: string; data?: T; error?: string }>({});
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!path) return;
    let controller: AbortController | undefined;
    let active = true;
    const load = async () => {
      if (controller) return;
      controller = new AbortController();
      try {
        const data = await request<T>(path, { signal: controller.signal });
        if (active) setState({ path, data });
      } catch (error) {
        if (active) setState(previous => ({
          path,
          data: previous.path === path ? previous.data : undefined,
          error: error instanceof Error ? error.message : 'Connection failed.',
        }));
      } finally {
        controller = undefined;
      }
    };
    void load();
    const timer = pollMs ? window.setInterval(() => {
      if (document.visibilityState === 'visible') void load();
    }, pollMs) : undefined;
    return () => {
      active = false;
      controller?.abort();
      if (timer) window.clearInterval(timer);
    };
  }, [path, pollMs, revision]);
  const reload = useCallback(() => setRevision(previous => previous + 1), []);
  return {
    data: state.path === path ? state.data : undefined,
    error: state.path === path ? state.error : undefined,
    loading: Boolean(path) && state.path !== path,
    reload,
  };
}
