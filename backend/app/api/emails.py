import asyncio
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from ..models.jobs import Job, JobDetail, OptOutRequest, PreviewRequest, ResolveRequest, SendRequest, TemplateUpdate, TestRequest
from ..models.mail import ComposePayload
from ..services.template_service import EXAMPLE_CONTACT, EmailTemplate, RenderedEmail, render
from .deps import Context

router = APIRouter(prefix="/api/email", tags=["email"])


@router.get("/template")
def read_template(context: Context) -> EmailTemplate:
    return context.templates.read()


@router.put("/template")
def save_template(update: TemplateUpdate, context: Context) -> EmailTemplate:
    return context.templates.save(update.subject, update.html)


@router.post("/preview")
def preview(request: PreviewRequest) -> RenderedEmail:
    return render(request.subject, request.html, EXAMPLE_CONTACT if request.values is None else request.values)


@router.post("/test")
def send_test(request: TestRequest, context: Context) -> dict:
    context.emails.send_test(request.to, request.subject, request.html, request.values)
    return {"ok": True}


@router.post("/drafts")
def save_draft(payload: ComposePayload, context: Context) -> dict:
    return {"id": context.emails.save_draft(payload)}


@router.post("/message")
def send_message(payload: ComposePayload, context: Context) -> dict:
    context.emails.send(payload)
    return {"ok": True}


@router.put("/opt-outs")
def set_opt_out(request: OptOutRequest, context: Context) -> dict:
    context.contacts.set_opt_out(request.email, request.opted_out)
    return {"ok": True}


# Bulk sending


@router.post("/send", status_code=202)
def send(request: SendRequest, context: Context) -> Job:
    return context.sending.create(request)


@router.get("/jobs")
def jobs(context: Context) -> dict[str, list[Job]]:
    return {"items": context.sending.jobs()}


@router.get("/jobs/{job_id}")
def job(job_id: str, context: Context) -> JobDetail:
    return context.sending.detail(job_id)


@router.post("/jobs/{job_id}/pause")
def pause(job_id: str, context: Context) -> Job:
    return context.sending.pause(job_id)


@router.post("/jobs/{job_id}/resume")
def resume(job_id: str, context: Context) -> Job:
    return context.sending.resume(job_id)


@router.post("/jobs/{job_id}/stop")
def stop(job_id: str, context: Context) -> Job:
    return context.sending.stop(job_id)


@router.post("/jobs/{job_id}/retry-sheet")
def retry_sheet(job_id: str, context: Context) -> Job:
    return context.sending.retry_sheet(job_id)


@router.post("/jobs/{job_id}/recheck")
def recheck(job_id: str, context: Context) -> Job:
    return context.sending.recheck(job_id)


@router.post("/items/{item_id}/resolve")
def resolve(item_id: int, request: ResolveRequest, context: Context) -> Job:
    return context.sending.resolve(item_id, request.sent)


@router.get("/events")
async def events(request: Request, context: Context) -> StreamingResponse:
    """Server-Sent Events with the latest job, whenever anything about it changes."""

    async def stream() -> AsyncIterator[str]:
        seen, idle = -1, 0
        while not context.sending.closing and not await request.is_disconnected():
            if context.sending.version != seen:
                seen, idle = context.sending.version, 0
                job = await asyncio.to_thread(context.sending.latest)
                if job:
                    yield f"event: job\ndata: {job.model_dump_json()}\n\n"
            elif idle >= 60:
                idle = 0
                yield ": still here\n\n"
            idle += 1
            await asyncio.sleep(0.25)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})
