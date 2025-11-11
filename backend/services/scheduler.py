"""
Scheduler service for managing recurring sync jobs.
"""
from datetime import datetime, timedelta
from typing import Dict, Optional, Callable, Any
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import Session
import logging

logger = logging.getLogger(__name__)

class SchedulerService:
    """Service for managing scheduled sync jobs."""
    
    def __init__(self):
        self.scheduler = AsyncIOScheduler()
        self.jobs: Dict[int, str] = {}  # org_id -> job_id
    
    def start(self):
        """Start the scheduler."""
        if not self.scheduler.running:
            self.scheduler.start()
            logger.info("Scheduler started")
    
    def shutdown(self):
        """Shutdown the scheduler."""
        if self.scheduler.running:
            self.scheduler.shutdown()
            logger.info("Scheduler stopped")
    
    def schedule_sync_job(
        self,
        org_id: int,
        sync_func: Callable,
        interval_hours: int = 24,
        **kwargs: Any
    ) -> str:
        """
        Schedule a recurring sync job for an organization.
        
        Args:
            org_id: Organization ID
            sync_func: The sync function to call
            interval_hours: Sync interval in hours
            **kwargs: Additional arguments to pass to sync_func
            
        Returns:
            Job ID
        """
        job_id = f"sync_org_{org_id}"
        
        # Remove existing job if it exists
        self.remove_sync_job(org_id)
        
        # Add new job
        job = self.scheduler.add_job(
            sync_func,
            trigger=IntervalTrigger(hours=interval_hours),
            args=[org_id, *kwargs.get('args', [])],
            id=job_id,
            name=f"Sync job for org {org_id}",
            replace_existing=True,
            **{k: v for k, v in kwargs.items() if k != 'args'}
        )
        
        self.jobs[org_id] = job_id
        logger.info(f"Scheduled sync job {job_id} to run every {interval_hours} hours")
        return job_id
    
    def remove_sync_job(self, org_id: int) -> bool:
        """Remove a scheduled sync job."""
        job_id = f"sync_org_{org_id}"
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)
            if org_id in self.jobs:
                del self.jobs[org_id]
            logger.info(f"Removed sync job {job_id}")
            return True
        return False
    
    def get_sync_schedule(self, org_id: int) -> Optional[dict]:
        """Get the schedule for an organization's sync job."""
        job_id = f"sync_org_{org_id}"
        job = self.scheduler.get_job(job_id)
        
        if not job:
            return None
            
        next_run = job.next_run_time
        if next_run:
            next_run = next_run.isoformat()
            
        return {
            "job_id": job_id,
            "next_run": next_run,
            "interval_hours": job.trigger.interval.seconds // 3600 if job.trigger else None,
            "enabled": True  # Job exists, so it's enabled
        }
    
    def update_sync_interval(
        self,
        org_id: int,
        sync_func: Callable,
        interval_hours: int,
        **kwargs: Any
    ) -> str:
        """Update the sync interval for an organization."""
        return self.schedule_sync_job(
            org_id=org_id,
            sync_func=sync_func,
            interval_hours=interval_hours,
            **kwargs
        )
    
    def pause_sync_job(self, org_id: int) -> bool:
        """Pause a scheduled sync job."""
        job_id = f"sync_org_{org_id}"
        job = self.scheduler.get_job(job_id)
        if job:
            job.pause()
            logger.info(f"Paused sync job {job_id}")
            return True
        return False
    
    def resume_sync_job(self, org_id: int) -> bool:
        """Resume a paused sync job."""
        job_id = f"sync_org_{org_id}"
        job = self.scheduler.get_job(job_id)
        if job and job.next_run_time is None:  # Job exists but has no next run (paused)
            job.resume()
            logger.info(f"Resumed sync job {job_id}")
            return True
        return False
    
    def run_job_now(self, org_id: int) -> bool:
        """Run a sync job immediately."""
        job_id = f"sync_org_{org_id}"
        job = self.scheduler.get_job(job_id)
        if job:
            job.modify(next_run_time=datetime.now())
            logger.info(f"Triggered immediate run for job {job_id}")
            return True
        return False

# Global scheduler instance
scheduler_service = SchedulerService()
