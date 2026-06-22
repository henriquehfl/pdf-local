from __future__ import annotations

import io
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from extract_pages import extract_pages, extract_pages_separate, parse_pages
from pdf_ops import (
    merge_pdfs,
    protect_pdf,
    remove_pages,
    reorder_pages,
    rotate_pages,
    split_all_pages,
    split_by_ranges,
    unlock_pdf,
)
from pypdf import PdfReader

BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"
UPLOAD_DIR = BASE_DIR / "uploads"

app = FastAPI(title="PDF Tools", version="2.0.0")
UPLOAD_DIR.mkdir(exist_ok=True)

ToolName = Literal[
    "extract",
    "remove",
    "split",
    "merge",
    "rotate",
    "reorder",
    "protect",
    "unlock",
]


class ProcessRequest(BaseModel):
    session_id: str
    tool: ToolName
    pages: str | None = None
    separate: bool = False
    split_mode: Literal["all", "ranges"] = "all"
    angle: int = 90
    rotate_all: bool = True
    order: str | None = None
    password: str | None = None
    file_order: list[str] | None = None


def session_dir(session_id: str) -> Path:
    return UPLOAD_DIR / session_id


def list_pdf_files(directory: Path) -> list[Path]:
    return sorted(directory.glob("*.pdf"), key=lambda p: p.name.lower())


def get_pdf_reader(path: Path) -> PdfReader:
    reader = PdfReader(str(path))
    if reader.is_encrypted and reader.decrypt("") == 0:
        raise HTTPException(
            status_code=400,
            detail="PDF protegido por senha. Use 'Remover senha' antes de outras operações.",
        )
    return reader


def zip_files(files: list[Path], zip_name: str) -> StreamingResponse:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, arcname=path.name)
    buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_name}"'},
    )


def pdf_response(path: Path, filename: str) -> FileResponse:
    return FileResponse(
        path=path,
        media_type="application/pdf",
        filename=filename,
    )


@app.post("/api/upload")
async def upload_pdf(
    file: UploadFile = File(...),
    session_id: str | None = Form(None),
) -> dict:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Envie um arquivo PDF válido.")

    if session_id:
        directory = session_dir(session_id)
        if not directory.exists():
            raise HTTPException(status_code=404, detail="Sessão inválida.")
    else:
        session_id = uuid.uuid4().hex
        directory = session_dir(session_id)
        directory.mkdir(parents=True, exist_ok=True)

    safe_name = Path(file.filename).name
    destination = directory / safe_name

    if destination.exists():
        stem = destination.stem
        suffix = destination.suffix
        counter = 1
        while destination.exists():
            destination = directory / f"{stem}_{counter}{suffix}"
            counter += 1
        safe_name = destination.name

    try:
        with destination.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        reader = PdfReader(str(destination))
        encrypted = reader.is_encrypted
        total_pages = 0

        if encrypted:
            if reader.decrypt("") == 0:
                total_pages = 0
            else:
                total_pages = len(reader.pages)
        else:
            total_pages = len(reader.pages)
            if total_pages == 0:
                destination.unlink(missing_ok=True)
                if not list_pdf_files(directory):
                    shutil.rmtree(directory, ignore_errors=True)
                raise HTTPException(status_code=400, detail="O PDF não contém páginas.")
    except HTTPException:
        raise
    except Exception as exc:
        destination.unlink(missing_ok=True)
        if not list_pdf_files(directory):
            shutil.rmtree(directory, ignore_errors=True)
        raise HTTPException(status_code=400, detail=f"Não foi possível ler o PDF: {exc}") from exc

    files = []
    for path in list_pdf_files(directory):
        enc = False
        pages = 0
        try:
            info_reader = PdfReader(str(path))
            enc = info_reader.is_encrypted
            if enc:
                if info_reader.decrypt("") != 0:
                    pages = len(info_reader.pages)
            else:
                pages = len(info_reader.pages)
        except Exception:
            pass

        files.append({
            "filename": path.name,
            "total_pages": pages,
            "encrypted": enc,
        })

    return {
        "session_id": session_id,
        "filename": safe_name,
        "total_pages": total_pages,
        "encrypted": encrypted and total_pages == 0,
        "files": files,
    }


@app.post("/api/process")
async def process_pdf(request: ProcessRequest):
    directory = session_dir(request.session_id)
    if not directory.exists():
        raise HTTPException(status_code=404, detail="Sessão expirada. Envie o PDF novamente.")

    pdfs = list_pdf_files(directory)
    if not pdfs:
        raise HTTPException(status_code=404, detail="Nenhum PDF encontrado na sessão.")

    input_path = pdfs[0]
    stem = input_path.stem
    output_dir = directory / "output"
    if output_dir.exists():
        shutil.rmtree(output_dir)

    try:
        if request.tool == "merge":
            if request.file_order:
                ordered = []
                names = {p.name: p for p in pdfs}
                for name in request.file_order:
                    if name in names:
                        ordered.append(names[name])
                for path in pdfs:
                    if path not in ordered:
                        ordered.append(path)
                pdfs = ordered

            output_path = directory / "pdfs_juntados.pdf"
            merge_pdfs(pdfs, output_path)
            return pdf_response(output_path, "pdfs_juntados.pdf")

        if request.tool == "unlock":
            if not request.password:
                raise HTTPException(status_code=400, detail="Informe a senha do PDF.")
            output_path = directory / f"{stem}_desbloqueado.pdf"
            try:
                unlock_pdf(input_path, request.password, output_path)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return pdf_response(output_path, f"{stem}_desbloqueado.pdf")

        reader = get_pdf_reader(input_path)
        total_pages = len(reader.pages)

        if request.tool == "extract":
            if not request.pages:
                raise HTTPException(status_code=400, detail="Informe as páginas.")
            pages = parse_pages(request.pages, total_pages)

            if request.separate:
                created = extract_pages_separate(input_path, pages, output_dir)
                return zip_files(created, f"{stem}_paginas.zip")

            output_path = directory / f"{stem}_extraido.pdf"
            extract_pages(input_path, pages, output_path)
            return pdf_response(output_path, f"{stem}_extraido.pdf")

        if request.tool == "remove":
            if not request.pages:
                raise HTTPException(status_code=400, detail="Informe as páginas a remover.")
            pages = parse_pages(request.pages, total_pages)
            output_path = directory / f"{stem}_sem_paginas.pdf"
            remove_pages(input_path, pages, output_path)
            return pdf_response(output_path, f"{stem}_sem_paginas.pdf")

        if request.tool == "split":
            if request.split_mode == "all":
                created = split_all_pages(input_path, output_dir)
                return zip_files(created, f"{stem}_dividido.zip")

            if not request.pages:
                raise HTTPException(status_code=400, detail="Informe os intervalos de divisão.")
            created = split_by_ranges(input_path, request.pages, output_dir)
            return zip_files(created, f"{stem}_dividido.zip")

        if request.tool == "rotate":
            pages = None if request.rotate_all else parse_pages(request.pages or "", total_pages)
            output_path = directory / f"{stem}_girado.pdf"
            rotate_pages(input_path, pages, request.angle, output_path)
            return pdf_response(output_path, f"{stem}_girado.pdf")

        if request.tool == "reorder":
            if not request.order:
                raise HTTPException(status_code=400, detail="Informe a nova ordem das páginas.")
            output_path = directory / f"{stem}_reordenado.pdf"
            try:
                reorder_pages(input_path, request.order, output_path)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return pdf_response(output_path, f"{stem}_reordenado.pdf")

        if request.tool == "protect":
            if not request.password:
                raise HTTPException(status_code=400, detail="Informe uma senha.")
            output_path = directory / f"{stem}_protegido.pdf"
            protect_pdf(input_path, request.password, output_path)
            return pdf_response(output_path, f"{stem}_protegido.pdf")

        raise HTTPException(status_code=400, detail="Ferramenta desconhecida.")

    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erro ao processar: {exc}") from exc


@app.delete("/api/session/{session_id}")
async def delete_session(session_id: str) -> dict:
    directory = session_dir(session_id)
    if directory.exists():
        shutil.rmtree(directory, ignore_errors=True)
    return {"ok": True}


app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
