from typing import Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel

from logger import putlog
from services.metrics_service import (
    get_all_time_stats,
    get_daily_trends,
    get_domain_distribution,
    get_insights_summary,
    get_recent_activity,
    get_test_type_distribution,
)
from utils.cache import get as cache_get, set as cache_set

log = putlog("InsightsRoutes")

insights_router = APIRouter(prefix="/api/insights", tags=["Insights"])
_CACHE_PREFIX = "insights"


class InsightsResponse(BaseModel):
    success: bool
    data: dict
    message: Optional[str] = None


@insights_router.get("/summary")
async def get_summary(days: int = Query(30, description="Number of days to include")):
    key = f"{_CACHE_PREFIX}:summary:{days}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        summary = get_insights_summary(days)
        all_time = get_all_time_stats()
        result = {
            "success": True,
            "data": {
                "period_summary": summary,
                "all_time": all_time,
                "period_days": days
            }
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get insights summary: {e}")
        return {
            "success": False,
            "data": {},
            "message": str(e)
        }


@insights_router.get("/trends")
async def get_trends(days: int = Query(30, description="Number of days to include")):
    key = f"{_CACHE_PREFIX}:trends:{days}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        trends = get_daily_trends(days)
        result = {
            "success": True,
            "data": {
                "trends": trends,
                "period_days": days
            }
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get trends: {e}")
        return {
            "success": False,
            "data": {"trends": []},
            "message": str(e)
        }


@insights_router.get("/domains")
async def get_domains_stats(days: int = Query(30, description="Number of days to include")):
    key = f"{_CACHE_PREFIX}:domains:{days}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        distribution = get_domain_distribution(days)
        result = {
            "success": True,
            "data": {
                "distribution": distribution,
                "period_days": days
            }
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get domain distribution: {e}")
        return {
            "success": False,
            "data": {"distribution": []},
            "message": str(e)
        }


@insights_router.get("/test-types")
async def get_test_types_stats(days: int = Query(30, description="Number of days to include")):
    key = f"{_CACHE_PREFIX}:test_types:{days}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        distribution = get_test_type_distribution(days)
        result = {
            "success": True,
            "data": {
                "distribution": distribution,
                "period_days": days
            }
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get test type distribution: {e}")
        return {
            "success": False,
            "data": {"distribution": {}},
            "message": str(e)
        }


@insights_router.get("/activity")
async def get_activity(limit: int = Query(20, description="Number of recent activities")):
    key = f"{_CACHE_PREFIX}:activity:{limit}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        activities = get_recent_activity(limit)
        result = {
            "success": True,
            "data": {
                "activities": activities
            }
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get recent activity: {e}")
        return {
            "success": False,
            "data": {"activities": []},
            "message": str(e)
        }


@insights_router.get("/dashboard")
async def get_dashboard_data(days: int = Query(30, description="Number of days to include")):
    key = f"{_CACHE_PREFIX}:dashboard:{days}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        summary = get_insights_summary(days)
        all_time = get_all_time_stats()
        trends = get_daily_trends(days)
        domains = get_domain_distribution(days)
        test_types = get_test_type_distribution(days)
        activities = get_recent_activity(10)
        result = {
            "success": True,
            "data": {
                "summary": summary,
                "all_time": all_time,
                "trends": trends,
                "domains": domains,
                "test_types": test_types,
                "recent_activities": activities,
                "period_days": days
            }
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get dashboard data: {e}")
        return {
            "success": False,
            "data": {},
            "message": str(e)
        }
