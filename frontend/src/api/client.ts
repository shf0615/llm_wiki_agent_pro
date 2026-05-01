/**
 * API client base class for LLM Wiki frontend.
 *
 * Provides a thin wrapper around fetch with:
 * - Base URL resolution
 * - JSON request/response handling
 * - Error normalization
 * - Request timeout support
 * - Request/response interceptors (extensible)
 *
 * Extend this class for specific API domains (wiki, source, page, etc.).
 */

const API_BASE = '/api';
const DEFAULT_TIMEOUT = 1800000; // 30min

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public code?: string,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export class NetworkError extends Error {
  constructor(message: string = 'Network error') {
    super(message);
    this.name = 'NetworkError';
  }
}

export class TimeoutError extends Error {
  constructor(message: string = 'Request timeout') {
    super(message);
    this.name = 'TimeoutError';
  }
}

export type RequestInterceptor = (
  url: string,
  options: RequestInit,
) => RequestInit | Promise<RequestInit>;

export type ResponseInterceptor = <T>(
  response: Response,
  data: T,
) => T | Promise<T>;

export class ApiClient {
  private baseUrl: string;
  private timeout: number;
  private requestInterceptors: RequestInterceptor[] = [];
  private responseInterceptors: ResponseInterceptor[] = [];

  constructor(baseUrl: string = API_BASE, timeout: number = DEFAULT_TIMEOUT) {
    this.baseUrl = baseUrl.replace(/\/$/, '');
    this.timeout = timeout;
  }

  addRequestInterceptor(interceptor: RequestInterceptor): () => void {
    this.requestInterceptors.push(interceptor);
    return () => {
      const idx = this.requestInterceptors.indexOf(interceptor);
      if (idx >= 0) this.requestInterceptors.splice(idx, 1);
    };
  }

  addResponseInterceptor(interceptor: ResponseInterceptor): () => void {
    this.responseInterceptors.push(interceptor);
    return () => {
      const idx = this.responseInterceptors.indexOf(interceptor);
      if (idx >= 0) this.responseInterceptors.splice(idx, 1);
    };
  }

  private async applyRequestInterceptors(
    url: string,
    options: RequestInit,
  ): Promise<RequestInit> {
    let result = options;
    for (const interceptor of this.requestInterceptors) {
      result = await interceptor(url, result);
    }
    return result;
  }

  private async applyResponseInterceptors<T>(
    response: Response,
    data: T,
  ): Promise<T> {
    let result = data;
    for (const interceptor of this.responseInterceptors) {
      result = await interceptor(response, result);
    }
    return result;
  }

  private async request<T>(
    method: string,
    path: string,
    options: RequestInit = {},
  ): Promise<T> {
    const url = `${this.baseUrl}${path}`;
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), this.timeout);

    try {
      let fetchOptions: RequestInit = {
        ...options,
        method,
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
          ...options.headers,
        },
        signal: controller.signal,
      };

      fetchOptions = await this.applyRequestInterceptors(url, fetchOptions);

      let response: Response;
      try {
        response = await fetch(url, fetchOptions);
      } catch (err) {
        if (err instanceof Error) {
          if (err.name === 'AbortError') {
            throw new TimeoutError(`Request to ${path} timed out after ${this.timeout}ms`);
          }
          throw new NetworkError(err.message);
        }
        throw new NetworkError();
      }

      if (!response.ok) {
        const errorBody = await response.json().catch(() => ({}));
        throw new ApiError(
          errorBody.message || `HTTP ${response.status}`,
          response.status,
          errorBody.code,
        );
      }

      if (response.status === 204) {
        return undefined as T;
      }

      const data = (await response.json()) as T;
      return await this.applyResponseInterceptors(response, data);
    } finally {
      clearTimeout(timeoutId);
    }
  }

  get<T>(path: string, options?: RequestInit): Promise<T> {
    return this.request<T>('GET', path, options);
  }

  post<T>(path: string, body?: unknown, options?: RequestInit): Promise<T> {
    return this.request<T>('POST', path, {
      ...options,
      body: body ? JSON.stringify(body) : undefined,
    });
  }

  put<T>(path: string, body?: unknown, options?: RequestInit): Promise<T> {
    return this.request<T>('PUT', path, {
      ...options,
      body: body ? JSON.stringify(body) : undefined,
    });
  }

  delete<T>(path: string, options?: RequestInit): Promise<T> {
    return this.request<T>('DELETE', path, options);
  }
}

export const apiClient = new ApiClient();
