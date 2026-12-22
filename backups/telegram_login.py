"""Telegram OIDC browser login. Session cookies are accepted only on the backend origin."""
import asyncio
import base64
import hashlib
import os
import secrets
import time
from urllib.parse import urlencode, urlsplit

import jwt
from aiohttp import ClientSession, ClientTimeout, BasicAuth, web

ISSUER = 'https://oauth.telegram.org'
STATE_COOKIE = '__Host-dk_state'
SESSION_COOKIE = '__Host-dk_session'

class TelegramLogin:
    def __init__(self):
        self.client_id = os.getenv('TELEGRAM_CLIENT_ID', '').strip()
        self.client_secret = os.getenv('TELEGRAM_CLIENT_SECRET', '').strip()
        self.base = os.getenv('PUBLIC_BASE_URL', '').strip().rstrip('/')
        url = urlsplit(self.base)
        self.enabled = bool(self.client_id and self.client_secret and url.scheme == 'https' and url.hostname and not url.path and not url.query and not url.fragment and not url.username and not url.password)
        self.pending = {}
        self.sessions = {}
        self.keys = jwt.PyJWKClient(ISSUER + '/.well-known/jwks.json', cache_jwk_set=True, lifespan=300, timeout=10)

    def clean(self, store):
        now = time.time()
        for k in list(store):
            if store[k][0] <= now:
                del store[k]

    def user(self, request):
        if not self.enabled or request.headers.get('Origin') != self.base:
            raise ValueError('Invalid browser origin')
        self.clean(self.sessions)
        sid = request.cookies.get(SESSION_COOKIE, '')
        entry = self.sessions.get(sid)
        if not entry:
            raise ValueError('Sign in with Telegram first')
        return entry[1].copy()

    def install(self, app):
        app.router.add_get('/auth/telegram/start', self.start)
        app.router.add_get('/auth/telegram/callback', self.callback)
        app.router.add_post('/auth/telegram/logout', self.logout)
        app.router.add_get('/auth/telegram/status', self.status)

    async def status(self, request):
        self.clean(self.sessions)
        return web.json_response({'enabled': self.enabled, 'signed_in': self.enabled and request.cookies.get(SESSION_COOKIE, '') in self.sessions})

    async def start(self, request):
        if not self.enabled:
            return web.Response(status=503, text='Telegram browser login is not configured yet.')
        self.clean(self.pending)
        if len(self.pending) >= 1024:
            return web.Response(status=429, text='Too many login requests. Try again shortly.')
        old = request.cookies.get(STATE_COOKIE, '')
        self.pending.pop(old, None)
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        self.pending[state] = (time.time() + 300, verifier)
        params = {'client_id': self.client_id, 'redirect_uri': self.base + '/auth/telegram/callback', 'response_type': 'code', 'scope': 'openid profile telegram:bot_access', 'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256'}
        response = web.HTTPFound(ISSUER + '/auth?' + urlencode(params))
        response.set_cookie(STATE_COOKIE, state, max_age=300, secure=True, httponly=True, samesite='Lax', path='/')
        return response

    async def callback(self, request):
        def failure():
            r = web.Response(status=400, text='Telegram login failed or expired. Return to DAIKO and try again.')
            r.set_cookie(STATE_COOKIE, '', max_age=0, secure=True, httponly=True, samesite='Lax', path='/')
            return r
        if not self.enabled:
            return failure()
        self.clean(self.pending)
        state = request.query.get('state', '')
        browser_state = request.cookies.get(STATE_COOKIE, '')
        if not state or not secrets.compare_digest(state, browser_state):
            return failure()
        entry = self.pending.pop(state, None)
        code = request.query.get('code', '')
        if not entry or not code or len(code) > 4096 or request.query.get('error'):
            return failure()
        try:
            async with ClientSession(timeout=ClientTimeout(total=15)) as http:
                async with http.post(ISSUER + '/token', auth=BasicAuth(self.client_id, self.client_secret), data={'grant_type':'authorization_code','code':code,'redirect_uri': self.base + '/auth/telegram/callback','client_id':self.client_id,'code_verifier':entry[1]}, allow_redirects=False) as r:
                    r.raise_for_status()
                    token = (await r.json())['id_token']
            if not isinstance(token, str) or len(token) > 24000:
                return failure()
            key = await asyncio.to_thread(self.keys.get_signing_key_from_jwt, token)
            claims = jwt.decode(token, key.key, algorithms=['RS256'], audience=self.client_id, issuer=ISSUER, options={'require':['iss','aud','sub','iat','exp']}, leeway=30)
            uid = claims.get('id')
            if type(uid) is not int or uid <= 0:
                return failure()  # never substitute the OIDC sub for the Telegram numeric ID
            if abs(time.time() - claims['iat']) > 300:
                return failure()
            name = claims.get('name') or ''
            first = claims.get('given_name') or name
            last = claims.get('family_name') or ''
            user = {'id':uid,'first_name':first,'last_name':last,'username':claims.get('preferred_username') or ''}
            for k in ('first_name','last_name','username'):
                user[k] = user[k][:128] if isinstance(user[k], str) else ''
            self.clean(self.sessions)
            if len(self.sessions) >= 2048:
                return failure()
            self.sessions.pop(request.cookies.get(SESSION_COOKIE, ''), None)
            sid = secrets.token_urlsafe(32)
            ttl = min(3600, int(claims['exp'] - time.time()))
            if ttl <= 0:
                return failure()
            self.sessions[sid] = (time.time()+ttl, user)
            response = web.HTTPFound('/')
            response.set_cookie(STATE_COOKIE, '', max_age=0, secure=True, httponly=True, samesite='Lax', path='/')
            response.set_cookie(SESSION_COOKIE, sid, max_age=ttl, secure=True, httponly=True, samesite='Lax', path='/')
            return response
        except (Exception,):
            # Do not log tokens, authorization codes or credentials.
            return failure()

    async def logout(self, request):
        if not self.enabled or request.headers.get('Origin') != self.base:
            return web.Response(status=403)
        self.sessions.pop(request.cookies.get(SESSION_COOKIE, ''), None)
        r = web.json_response({'ok':True})
        r.set_cookie(SESSION_COOKIE, '', max_age=0, secure=True, httponly=True, samesite='Lax', path='/')
        return r
