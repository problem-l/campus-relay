/**
 * 校顺达 API 客户端：统一封装 fetch、X-Session-Token 与 {ok,data,error} 信封。
 * 仅使用浏览器原生能力，零构建依赖。
 */

const TOKEN_KEY = 'campus_relay_token';

let memoryToken = '';
let unauthorizedHandler = null;

export class ApiError extends Error {
  constructor(message, code = 'UNKNOWN_ERROR', status = 0, payload = null) {
    super(message || '请求失败');
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.payload = payload;
  }
}

export function getToken() {
  return memoryToken;
}

export function setToken(token) {
  memoryToken = token || '';
  try {
    if (memoryToken) {
      window.localStorage.setItem(TOKEN_KEY, memoryToken);
    } else {
      window.localStorage.removeItem(TOKEN_KEY);
    }
  } catch (err) {
    /* 隐私模式等场景下 localStorage 不可用时退化为内存会话 */
  }
}

export function clearToken() {
  setToken('');
}

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = typeof handler === 'function' ? handler : null;
}

function loadStoredToken() {
  try {
    return window.localStorage.getItem(TOKEN_KEY) || '';
  } catch (err) {
    return '';
  }
}

memoryToken = loadStoredToken();

/**
 * 发起 API 请求。
 * @param {string} path 以 /api/ 开头的路径
 * @param {{method?: string, body?: any, auth?: boolean}} options
 * @returns {Promise<any>} 成功信封中的 data
 */
export async function api(path, options = {}) {
  const method = (options.method || 'GET').toUpperCase();
  const auth = options.auth !== false;
  const headers = { Accept: 'application/json' };

  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  const tokenAtStart = memoryToken;
  if (auth && tokenAtStart) {
    headers['X-Session-Token'] = tokenAtStart;
  }

  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      cache: 'no-store',
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    });
  } catch (err) {
    throw new ApiError('网络请求失败，请确认服务已启动后重试', 'NETWORK_ERROR', 0);
  }

  let payload = null;
  try {
    payload = await response.json();
  } catch (err) {
    payload = null;
  }

  if (payload && payload.ok === true) {
    return payload.data;
  }

  const errInfo = payload && payload.error ? payload.error : {};
  const message =
    (typeof errInfo.message === 'string' && errInfo.message) ||
    (response.status === 401
      ? '登录状态已失效，请重新登录'
      : `请求失败（HTTP ${response.status}）`);
  const error = new ApiError(message, errInfo.code || 'UNKNOWN_ERROR', response.status, payload);

  if (response.status === 401 && auth) {
    if (memoryToken && memoryToken === tokenAtStart) {
      clearToken();
    }
    if (unauthorizedHandler) {
      try {
        unauthorizedHandler(error);
      } catch (handlerError) {
        /* 忽略处理器自身异常，保证调用方仍能收到业务错误 */
      }
    }
  }

  throw error;
}

export function errorText(error) {
  if (!error) return '操作失败，请稍后重试';
  if (typeof error === 'string') return error;
  if (error.message) return error.message;
  return '操作失败，请稍后重试';
}
