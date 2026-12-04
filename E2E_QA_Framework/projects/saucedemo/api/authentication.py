"""Token-based authentication against the API under test."""

from __future__ import annotations

from dataclasses import dataclass, field

import allure

from api.endpoints import AuthEndpoints
from qa_framework.core.api_client import APIClient, APIResponse
from qa_framework.core.exceptions import AuthenticationError, ConfigurationError
from qa_framework.core.settings import Credentials


@dataclass(frozen=True)
class AuthSession:
    user_id: int
    username: str
    access_token: str = field(repr=False)


class AuthenticationService:
    def __init__(self, client: APIClient) -> None:
        self._client = client

    def request_token(self, username: str, password: str, expires_in_mins: int = 30) -> APIResponse:
        """Raw login call; used directly by negative tests."""
        return self._client.post(
            AuthEndpoints.LOGIN,
            json={"username": username, "password": password, "expiresInMins": expires_in_mins},
        )

    def login(self, credentials: Credentials) -> AuthSession:
        """Authenticate and attach the bearer token to the client session."""
        if not credentials.is_complete:
            raise ConfigurationError("API_USERNAME / API_PASSWORD are not set")
        with allure.step(f"Authenticate API user '{credentials.username}'"):
            response = self.request_token(credentials.username, credentials.password)
            if response.status_code != 200:
                raise AuthenticationError(
                    f"API login failed for '{credentials.username}' "
                    f"(status {response.status_code})"
                )
            body = response.json()
            session = AuthSession(
                user_id=int(body["id"]),
                username=body["username"],
                access_token=body["accessToken"],
            )
            self._client.set_bearer_token(session.access_token)
            return session

    def logout(self) -> None:
        self._client.clear_auth()
