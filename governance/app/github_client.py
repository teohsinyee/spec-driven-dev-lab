from app.storage import InMemoryStore


class GitHubBotClient:
    def __init__(self, store: InMemoryStore) -> None:
        self.store = store

    def upsert_governance_comment(self, repository: str, pr_number: int, body: str) -> int:
        state = self.store.upsert_comment(repository, pr_number, body)
        if state.comment_id is None:
            raise RuntimeError("comment id was not assigned")
        return state.comment_id
