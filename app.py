from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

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
IS_VERCEL = bool(os.environ.get("VERCEL"))
UPLOAD_DIR = Path("/tmp/pdf-uploads") if IS_VERCEL else BASE_DIR / "uploads"

app = FastAPI(title="PDF Tools", version="2.1.0")

if not IS_VERCEL:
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


def analyze_upload(file: UploadFile) -> dict:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Envie um arquivo PDF válido.")

    try:
        content = file.file.read()
        reader = PdfReader(io.BytesIO(content))
        encrypted = reader.is_encrypted
        total_pages = 0

        if encrypted:
            if reader.decrypt("") != 0:
                total_pages = len(reader.pages)
        else:
            total_pages = len(reader.pages)
            if total_pages == 0:
                raise HTTPException(status_code=400, detail="O PDF não contém páginas.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Não foi possível ler o PDF: {exc}") from exc

    safe_name = Path(file.filename).name
    return {
        "filename": safe_name,
        "total_pages": total_pages,
        "encrypted": encrypted and total_pages == 0,
    }


def zip_bytes(files: list[Path], zip_name: str) -> StreamingResponse:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, arcname=path.name)
    buffer.seek(0)
    return stream_bytes(buffer.getvalue(), "application/zip", zip_name)


def stream_bytes(data: bytes, media_type: str, filename: str) -> StreamingResponse:
    return StreamingResponse(
        io.BytesIO(data),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def stream_file(path: Path, media_type: str, filename: str) -> StreamingResponse:
    return stream_bytes(path.read_bytes(), media_type, filename)


def save_uploads(files: list[UploadFile], directory: Path) -> list[Path]:
    saved: list[Path] = []
    for upload in files:
        if not upload.filename or not upload.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Envie apenas arquivos PDF válidos.")

        safe_name = Path(upload.filename).name
        destination = directory / safe_name
        if destination.exists():
            stem = destination.stem
            suffix = destination.suffix
            counter = 1
            while destination.exists():
                destination = directory / f"{stem}_{counter}{suffix}"
                counter += 1

        with destination.open("wb") as buffer:
            shutil.copyfileobj(upload.file, buffer)
        saved.append(destination)

    return saved


def order_paths(paths: list[Path], file_order: list[str] | None) -> list[Path]:
    if not file_order:
        return paths

    names = {path.name: path for path in paths}
    ordered: list[Path] = []
    for name in file_order:
        if name in names:
            ordered.append(names[name])
    for path in paths:
        if path not in ordered:
            ordered.append(path)
    return ordered


def execute_process(
    directory: Path,
    tool: ToolName,
    pdfs: list[Path],
    *,
    pages: str | None = None,
    separate: bool = False,
    split_mode: Literal["all", "ranges"] = "all",
    angle: int = 90,
    rotate_all: bool = True,
    order: str | None = None,
    password: str | None = None,
    file_order: list[str] | None = None,
) -> StreamingResponse:
    if not pdfs:
        raise HTTPException(status_code=400, detail="Nenhum PDF enviado.")

    pdfs = order_paths(pdfs, file_order)
    input_path = pdfs[0]
    stem = input_path.stem
    output_dir = directory / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    if tool == "merge":
        if len(pdfs) < 2:
            raise HTTPException(status_code=400, detail="Selecione ao menos dois PDFs para juntar.")
        output_path = directory / "pdfs_juntados.pdf"
        merge_pdfs(pdfs, output_path)
        return stream_file(output_path, "application/pdf", "pdfs_juntados.pdf")

    if tool == "unlock":
        if not password:
            raise HTTPException(status_code=400, detail="Informe a senha do PDF.")
        output_path = directory / f"{stem}_desbloqueado.pdf"
        try:
            unlock_pdf(input_path, password, output_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return stream_file(output_path, "application/pdf", f"{stem}_desbloqueado.pdf")

    reader = get_pdf_reader(input_path)
    total_pages = len(reader.pages)

    if tool == "extract":
        if not pages:
            raise HTTPException(status_code=400, detail="Informe as páginas.")
        page_list = parse_pages(pages, total_pages)
        if separate:
            created = extract_pages_separate(input_path, page_list, output_dir)
            return zip_bytes(created, f"{stem}_paginas.zip")
        output_path = directory / f"{stem}_extraido.pdf"
        extract_pages(input_path, page_list, output_path)
        return stream_file(output_path, "application/pdf", f"{stem}_extraido.pdf")

    if tool == "remove":
        if not pages:
            raise HTTPException(status_code=400, detail="Informe as páginas a remover.")
        page_list = parse_pages(pages, total_pages)
        output_path = directory / f"{stem}_sem_paginas.pdf"
        remove_pages(input_path, page_list, output_path)
        return stream_file(output_path, "application/pdf", f"{stem}_sem_paginas.pdf")

    if tool == "split":
        if split_mode == "all":
            created = split_all_pages(input_path, output_dir)
            return zip_bytes(created, f"{stem}_dividido.zip")
        if not pages:
            raise HTTPException(status_code=400, detail="Informe os intervalos de divisão.")
        created = split_by_ranges(input_path, pages, output_dir)
        return zip_bytes(created, f"{stem}_dividido.zip")

    if tool == "rotate":
        page_list = None if rotate_all else parse_pages(pages or "", total_pages)
        output_path = directory / f"{stem}_girado.pdf"
        rotate_pages(input_path, page_list, angle, output_path)
        return stream_file(output_path, "application/pdf", f"{stem}_girado.pdf")

    if tool == "reorder":
        if not order:
            raise HTTPException(status_code=400, detail="Informe a nova ordem das páginas.")
        output_path = directory / f"{stem}_reordenado.pdf"
        try:
            reorder_pages(input_path, order, output_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return stream_file(output_path, "application/pdf", f"{stem}_reordenado.pdf")

    if tool == "protect":
        if not password:
            raise HTTPException(status_code=400, detail="Informe uma senha.")
        output_path = directory / f"{stem}_protegido.pdf"
        protect_pdf(input_path, password, output_path)
        return stream_file(output_path, "application/pdf", f"{stem}_protegido.pdf")

    raise HTTPException(status_code=400, detail="Ferramenta desconhecida.")


@app.post("/api/analyze")
async def analyze_pdf(file: UploadFile = File(...)) -> dict:
    return analyze_upload(file)


@app.post("/api/process")
async def process_pdf_multipart(
    files: list[UploadFile] = File(...),
    tool: ToolName = Form(...),
    pages: str | None = Form(None),
    separate: bool = Form(False),
    split_mode: Literal["all", "ranges"] = Form("all"),
    angle: int = Form(90),
    rotate_all: bool = Form(True),
    order: str | None = Form(None),
    password: str | None = Form(None),
    file_order: str | None = Form(None),
):
    directory = Path(tempfile.mkdtemp(prefix="pdfproc_"))
    try:
        saved = save_uploads(files, directory)
        order_list = json.loads(file_order) if file_order else None
        return execute_process(
            directory,
            tool,
            saved,
            pages=pages,
            separate=separate,
            split_mode=split_mode,
            angle=angle,
            rotate_all=rotate_all,
            order=order,
            password=password,
            file_order=order_list,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erro ao processar: {exc}") from exc
    finally:
        shutil.rmtree(directory, ignore_errors=True)


@app.post("/api/upload")
async def upload_pdf(
    file: UploadFile = File(...),
    session_id: str | None = Form(None),
) -> dict:
    info = analyze_upload(file)
    file.file.seek(0)

    if session_id:
        directory = session_dir(session_id)
        if not directory.exists():
            raise HTTPException(status_code=404, detail="Sessão inválida.")
    else:
        session_id = uuid.uuid4().hex
        directory = session_dir(session_id)
        directory.mkdir(parents=True, exist_ok=True)

    safe_name = info["filename"]
    destination = directory / safe_name
    if destination.exists():
        stem = destination.stem
        suffix = destination.suffix
        counter = 1
        while destination.exists():
            destination = directory / f"{stem}_{counter}{suffix}"
            counter += 1
        safe_name = destination.name

    with destination.open("wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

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
        "total_pages": info["total_pages"],
        "encrypted": info["encrypted"],
        "files": files,
    }


@app.post("/api/process/session")
async def process_pdf_session(request: ProcessRequest):
    directory = session_dir(request.session_id)
    if not directory.exists():
        raise HTTPException(status_code=404, detail="Sessão expirada. Envie o PDF novamente.")

    pdfs = list_pdf_files(directory)
    try:
        return execute_process(
            directory,
            request.tool,
            pdfs,
            pages=request.pages,
            separate=request.separate,
            split_mode=request.split_mode,
            angle=request.angle,
            rotate_all=request.rotate_all,
            order=request.order,
            password=request.password,
            file_order=request.file_order,
        )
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


if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
