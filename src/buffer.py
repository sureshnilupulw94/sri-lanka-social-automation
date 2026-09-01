import requests

BUFFER_API_URL = "https://api.buffer.com"


def graphql(api_key: str, query: str, variables: dict | None = None) -> dict:
    response = requests.post(
        BUFFER_API_URL,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"query": query, "variables": variables or {}},
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()
    if data.get("errors"):
        raise RuntimeError(str(data["errors"]))
    return data["data"]


def create_post(api_key: str, channel_id: str, text: str) -> dict:
    # Buffer's GraphQL schema can evolve; keeping the mutation isolated here makes updates easy.
    query = """
    mutation CreatePost($input: CreatePostInput!) {
      createPost(input: $input) {
        ... on PostActionSuccess {
          post { id }
        }
        ... on PostActionError {
          message
        }
      }
    }
    """
    variables = {
        "input": {
            "channelId": channel_id,
            "text": text,
        }
    }
    return graphql(api_key, query, variables)
