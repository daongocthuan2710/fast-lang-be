"""Stands in for Google's token and key endpoints, signing real RS256 ID tokens."""

import base64
import hashlib
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from fastlang.modules.auth.google import AUTHORIZE_URL, JWKS_URL, TOKEN_URL

CLIENT_ID = "client-id.apps.googleusercontent.com"


class FakeGoogle:
    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.signing_key = self.key
        self.claims: dict = {}
        self.challenge = ""

    def approve(self, authorize_url: str, **claims) -> dict[str, str]:
        """The user picks an account. Returns what Google adds to the redirect."""
        assert authorize_url.startswith(AUTHORIZE_URL)
        query = {k: v[0] for k, v in parse_qs(urlsplit(authorize_url).query).items()}
        assert query["code_challenge_method"] == "S256"
        self.challenge = query["code_challenge"]
        self.claims = {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "sub": "google-1",
            "email": "ann@gmail.com",
            "email_verified": True,
            "nonce": query["nonce"],
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
            **claims,
        }
        return {"code": "good-code", "state": query["state"]}

    def handle(self, request: httpx.Request) -> httpx.Response:
        if str(request.url) == JWKS_URL:
            jwk = jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
            return httpx.Response(200, json={"keys": [{**jwk, "kid": "k1", "alg": "RS256"}]})
        assert str(request.url) == TOKEN_URL
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        digest = hashlib.sha256(form["code_verifier"].encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        if form["code"] != "good-code" or challenge != self.challenge:
            return httpx.Response(400, json={"error": "invalid_grant"})
        token = jwt.encode(self.claims, self.signing_key, algorithm="RS256", headers={"kid": "k1"})
        return httpx.Response(200, json={"id_token": token})
