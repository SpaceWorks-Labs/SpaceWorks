"""Round 15 lane A shard 10 (decisions 760, 898): the backup retention task runs the same archive-retention world as its service.

``backup.tasks.purge_expired_backup_archives_task`` is a ``bind=True`` task (not a thin wrapper the family mechanism can credit), so it gets its own proof: the REAL task runs against the
persisted archives of round 11 shard ad2-05 (an archive past ``expires_at`` is pruned at the instant, an archive one microsecond before it is kept, a build in flight is never pruned underneath), and the
task's return value is the service's pruned count. Its Beat entry is credited through the task function by the family mechanism.
"""
from tests.census.ad_common_census_D04 import register
from tests.census.round11_ad2_05_census_D04 import purge_archives

CASES = register([("backup.tasks", "purge_expired_backup_archives_task", purge_archives)])
DATABASE_CASES = set(CASES)
