import requests

X_API_BASE = "https://api.x.com/2"


def recent_search(bearer_token: str, query: str, max_results: int = 10) -> list[dict]:
    headers = {"Authorization": f"Bearer {bearer_token}"}
    params = {
        "query": query,
        "max_results": max(10, min(max_results, 100)),
        "tweet.fields": "created_at,author_id,lang,public_metrics",
    }
    response = requests.get(f"{X_API_BASE}/tweets/search/recent", headers=headers, params=params, timeout=30)
    response.raise_for_status()
    return response.json().get("data", [])


def get_me(user_access_token: str) -> dict:
    headers = {"Authorization": f"Bearer {user_access_token}"}
    response = requests.get(f"{X_API_BASE}/users/me", headers=headers, timeout=30)
    response.raise_for_status()
    return response.json().get("data", {})
