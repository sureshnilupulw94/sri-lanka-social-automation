import requests

THREADS_BASE = "https://graph.threads.net/v1.0"


def get_me(access_token: str) -> dict:
    response = requests.get(
        f"{THREADS_BASE}/me",
        params={"fields": "id,username,name", "access_token": access_token},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()
