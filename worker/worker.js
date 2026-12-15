// 판매자문의 조회/답변(CS API 47·48) 전용 Cloudflare Worker 프록시.
// 허용한 Origin(GitHub Pages)에서 허용한 API 경로로만 POST를 중계한다.

const ALLOWED_ORIGINS = new Set([
  'https://namsub-glitch.github.io',
  'http://localhost:8787',
]);

const ALLOWED_PATHS = new Set([
  '/item/v1/communications/customer/bulletin-board',
  '/item/v1/communications/customer/bulletin-board/qna',
]);

const DEFAULT_UPSTREAM = 'https://sa-sandbox.esmplus.com';
const MAX_BODY_BYTES = 1024 * 1024;

function corsHeaderValue(origin) {
  return ALLOWED_ORIGINS.has(origin) ? origin : null;
}

function jsonResponse(status, payload, origin) {
  const headers = {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'Vary': 'Origin',
  };
  const allow = corsHeaderValue(origin);
  if (allow) headers['Access-Control-Allow-Origin'] = allow;
  return new Response(JSON.stringify(payload), { status, headers });
}

function isAllowedBase(apiBase) {
  try {
    const u = new URL(apiBase);
    if (u.protocol !== 'https:') return false;
    const host = u.hostname.toLowerCase();
    return host === 'esmplus.com' || host.endsWith('.esmplus.com');
  } catch (e) {
    return false;
  }
}

export default {
  async fetch(request) {
    const origin = request.headers.get('Origin') || '';
    const url = new URL(request.url);

    if (request.method === 'OPTIONS') {
      const allow = corsHeaderValue(origin);
      if (!allow) {
        return jsonResponse(403, { error: 'origin_not_allowed', message: '허용되지 않은 Origin입니다.' }, origin);
      }
      return new Response(null, {
        status: 204,
        headers: {
          'Access-Control-Allow-Origin': allow,
          'Access-Control-Allow-Methods': 'POST, OPTIONS',
          'Access-Control-Allow-Headers': 'Content-Type, Accept, Authorization, X-Api-Base',
          'Access-Control-Max-Age': '86400',
          'Vary': 'Origin',
        },
      });
    }

    if (request.method !== 'POST') {
      return jsonResponse(405, { error: 'method_not_allowed', message: 'POST만 허용됩니다.' }, origin);
    }

    if (origin && !ALLOWED_ORIGINS.has(origin)) {
      return jsonResponse(403, { error: 'origin_not_allowed', message: '허용되지 않은 Origin입니다.' }, origin);
    }

    if (!ALLOWED_PATHS.has(url.pathname)) {
      return jsonResponse(404, { error: 'path_not_allowed', message: '허용되지 않은 경로입니다.' }, origin);
    }

    const apiBase = (request.headers.get('X-Api-Base') || DEFAULT_UPSTREAM).trim().replace(/\/+$/, '');
    if (!isAllowedBase(apiBase)) {
      return jsonResponse(400, { error: 'invalid_api_base', message: 'API 주소는 https://*.esmplus.com 형식이어야 합니다.' }, origin);
    }

    const auth = request.headers.get('Authorization');
    if (!auth) {
      return jsonResponse(401, { error: 'authorization_required', message: 'Authorization 헤더가 필요합니다.' }, origin);
    }

    const body = await request.arrayBuffer();
    if (body.byteLength > MAX_BODY_BYTES) {
      return jsonResponse(413, { error: 'body_too_large', message: '요청 본문이 너무 큽니다.' }, origin);
    }

    const headers = {
      'Content-Type': request.headers.get('Content-Type') || 'application/json',
      'Accept': 'application/json',
      'Authorization': auth,
      'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    };

    let upstream;
    try {
      upstream = await fetch(apiBase + url.pathname, { method: 'POST', headers, body });
    } catch (e) {
      return jsonResponse(502, {
        error: 'upstream_unreachable',
        message: 'Worker → API 연결 실패: ' + String((e && e.message) || e),
      }, origin);
    }

    const buf = await upstream.arrayBuffer();
    const outHeaders = {
      'Content-Type': upstream.headers.get('Content-Type') || 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      'Vary': 'Origin',
    };
    const allow = corsHeaderValue(origin);
    if (allow) outHeaders['Access-Control-Allow-Origin'] = allow;
    return new Response(buf, { status: upstream.status, headers: outHeaders });
  },
};
