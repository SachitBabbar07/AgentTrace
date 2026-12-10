import { useCallback, useEffect, useState } from 'react';
import { filterQuery, type Query } from './trace-model';

export class ApiError extends Error {
  readonly status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body) headers.set('Content-Type', 'application/json');
  headers.set('Accept', 'application/json');
  const response = await fetch('/api' + path, { ...options, headers, credentials: 'same-origin' });
  if (!response.ok) {
    const data: { detail?: unknown; error?: { message?: string } } = await response.json().catch(() => ({}));
    const validation = Array.isArray(data.detail)
      ? data.detail.map(item => item.loc?.slice(1).join('.') + ' ' + item.msg).join(' · ')
      : undefined;
    const message = validation || (typeof data.detail === 'string' ? data.detail : data.error?.message);
    throw new ApiError(message || 'Request failed (' + response.status + ').', response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function write<T>(path: string, data?: object, method = 'POST') {
  return request<T>(path, { method, body: data === undefined ? undefined : JSON.stringify(data) });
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
