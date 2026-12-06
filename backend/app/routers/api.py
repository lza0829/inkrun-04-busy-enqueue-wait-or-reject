from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.services import spool

router = APIRouter()


class EnqueueBody(BaseModel):
    title: str = Field(..., min_length=1)
    head_id: str
    pages: int = 1


class PolicyBody(BaseModel):
    exclusive_mode: str = "独占开打"
    jam_fate: str = "卡纸挂起"
    cancel_releases: bool = True
    requeue_front: bool = False


class JamBody(BaseModel):
    jammed: bool
    note: str = ""


@router.get("/机头")
def api_heads():
    return spool.list_heads()


@router.get("/作业")
def api_jobs():
    return spool.list_jobs()


@router.get("/独占")
def api_locks():
    return spool.list_locks()


@router.get("/纸道")
def api_paper():
    return spool.get_paper()


@router.get("/策略")
def api_policy():
    return spool.get_policy()


@router.put("/策略")
def api_save_policy(body: PolicyBody):
    return spool.save_policy(body.model_dump())


@router.post("/作业")
def api_enqueue(body: EnqueueBody):
    try:
        return spool.enqueue(body.title, body.head_id, body.pages)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/作业/{job_id}/开打")
def api_start(job_id: int):
    try:
        return spool.start_print(job_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/作业/{job_id}/收口")
def api_finish(job_id: int):
    try:
        return spool.finish_print(job_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/作业/{job_id}/取消")
def api_cancel(job_id: int):
    try:
        return spool.cancel_job(job_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/作业/{job_id}/重排队")
def api_requeue(job_id: int):
    try:
        return spool.requeue_job(job_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/纸道/卡纸")
def api_jam(body: JamBody):
    return spool.set_jam(body.jammed, body.note)


@router.get("/合缝")
def api_verify():
    return spool.verify_seam()


@router.get("/事记")
def api_events():
    return spool.list_events()
