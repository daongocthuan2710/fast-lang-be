import base64
import hashlib
import secrets
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from fastlang.core.config import Settings
from fastlang.modules.auth.domain import GoogleProfile
from fastlang.modules.auth.exceptions import GoogleError

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]


class GoogleClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        self._settings = settings
        self._http = http
        self._keys: dict[str, jwt.PyJWK] = {}

    def start(self) -> tuple[str, dict[str, str]]:
        """Return the Google URL to open, and the values the callback must check."""
        checks = {name: secrets.token_urlsafe(32) for name in ("state", "nonce", "verifier")}
        digest = hashlib.sha256(checks["verifier"].encode()).digest()
        query = {
            "client_id": self._settings.google_client_id,
            "redirect_uri": self._settings.google_redirect_uri,
            "response_type": "code",
            "scope": "openid email",
            "state": checks["state"],
            "nonce": checks["nonce"],
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}", checks

    async def finish(self, code: str, verifier: str, nonce: str) -> GoogleProfile:
        try:
            response = await self._http.post(
                TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "code_verifier": verifier,
                    "client_id": self._settings.google_client_id,
                    "client_secret": self._settings.google_client_secret,
                    "redirect_uri": self._settings.google_redirect_uri,
                },
            )
            response.raise_for_status()
            claims = await self._verify(response.json()["id_token"])
        except (httpx.HTTPError, jwt.PyJWTError, KeyError, ValueError) as exc:
            raise GoogleError(type(exc).__name__) from exc
        if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
            raise GoogleError("nonce mismatch")
        email = str(claims.get("email", "")).strip().lower()
        return GoogleProfile(
            subject=claims["sub"],
            email=email,
            email_verified=bool(email) and claims.get("email_verified") is True,
            google_hosts_email=email.endswith("@gmail.com") or bool(claims.get("hd")),
        )

    async def _verify(self, id_token: str) -> dict[str, Any]:
        kid = jwt.get_unverified_header(id_token)["kid"]
        if kid not in self._keys:  # first use, or Google rotated its keys
            response = await self._http.get(JWKS_URL)
            response.raise_for_status()
            keys = jwt.PyJWKSet.from_dict(response.json()).keys
            self._keys = {k.key_id: k for k in keys if k.key_id}
        return jwt.decode(
            id_token,
            self._keys[kid].key,
            algorithms=["RS256"],
            audience=self._settings.google_client_id,
            issuer=ISSUERS,
            leeway=30,
            options={"require": ["exp", "iat", "aud", "iss", "sub"]},
        )
