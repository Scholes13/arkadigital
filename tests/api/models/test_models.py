def test_all_models_importable():
    from apps.api.src.models.account import Account
    from apps.api.src.models.niche import Niche
    from apps.api.src.models.job import Job
    from apps.api.src.models.post_metric import PostMetric
    from apps.api.src.models.niche_playbook import NichePlaybook
    from apps.api.src.models.trending import Trending
    from apps.api.src.models.agent_memory import AgentMemory
    from apps.api.src.models.cron_job import CronJob
    from apps.api.src.models.videogen_account import VideoGenAccount
    from apps.api.src.models.provider_model import ProviderModel
    from apps.api.src.models.videogen_usage import VideoGenUsageLog
    from apps.api.src.models.videogen_budget import VideoGenBudget

    assert Account.__tablename__ == "accounts"
    assert Niche.__tablename__ == "niches"
    assert Job.__tablename__ == "jobs"
    assert PostMetric.__tablename__ == "post_metrics"
    assert NichePlaybook.__tablename__ == "niche_playbooks"
    assert Trending.__tablename__ == "trending"
    assert AgentMemory.__tablename__ == "agent_memory"
    assert CronJob.__tablename__ == "cron_jobs"
    assert VideoGenAccount.__tablename__ == "videogen_accounts"
    assert ProviderModel.__tablename__ == "provider_models"
    assert VideoGenUsageLog.__tablename__ == "videogen_usage_log"
    assert VideoGenBudget.__tablename__ == "videogen_budgets"
