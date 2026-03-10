from pydantic import BaseModel


class Settings(BaseModel):
    github_webhook_secret: str = ""
    large_pr_lines_threshold: int = 500
    fast_approval_minutes_threshold: int = 5
    high_commit_count_threshold: int = 20
    churn_lines_threshold: int = 300
    low_comment_density_threshold: float = 0.2


settings = Settings()
