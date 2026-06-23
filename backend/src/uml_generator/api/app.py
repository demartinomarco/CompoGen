from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, TypeAdapter
from uml_generator.api.generation_service import GenerationService
from uml_generator.domains.inference import AgenticOutput
from uml_generator.domains.models import ModelConfig, TaskType


class GenerateDiagramResponse(BaseModel):
    generated_text: str
    sent_prompt: str
    agentic_output: AgenticOutput | None = None


model_config_adapter = TypeAdapter(ModelConfig)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    service = GenerationService.create_default()
    app.state.generation_service = service

    try:
        yield
    finally:
        service.close()


app = FastAPI(
    title="UML Generator API",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
def health(request: Request) -> dict[str, Any]:
    service: GenerationService = request.app.state.generation_service

    return {
        "status": "ok",
        "registered_model_hosts": [host.value for host in service.registered_hosts()],
    }


@app.post("/v1/diagrams/generate", response_model=GenerateDiagramResponse)
def generate_diagram(
    body: dict[str, Any],
    request: Request,
) -> GenerateDiagramResponse:
    try:
        config = model_config_adapter.validate_python(body)
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid ModelConfig: {exc}",
        ) from exc

    if config.task_type != TaskType.GENERATION:
        raise HTTPException(
            status_code=422,
            detail="Only task_type='generation' is supported by this endpoint.",
        )

    service: GenerationService = request.app.state.generation_service

    try:
        generated_text, sent_prompt, agentic_output = service.generate(config)

    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    except NotImplementedError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc

    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Generation failed: {type(exc).__name__}: {exc}",
        ) from exc

    return GenerateDiagramResponse(
        generated_text=generated_text,
        sent_prompt=sent_prompt,
        agentic_output=agentic_output,
    )
