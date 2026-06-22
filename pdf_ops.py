from __future__ import annotations

import re
from pathlib import Path

from pypdf import PdfReader, PdfWriter

from extract_pages import extract_pages, extract_pages_separate, parse_pages


def parse_range_groups(spec: str, total_pages: int) -> list[list[int]]:
    groups: list[list[int]] = []

    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue

        if "-" in part:
            match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
            if not match:
                raise ValueError(f"Intervalo inválido: '{part}'")
            start, end = int(match.group(1)), int(match.group(2))
            if start > end:
                raise ValueError(f"Intervalo inválido: '{part}'")
            group = list(range(start, end + 1))
        else:
            if not part.isdigit():
                raise ValueError(f"Página inválida: '{part}'")
            group = [int(part)]

        for page in group:
            if page < 1 or page > total_pages:
                raise ValueError(
                    f"Página {page} fora do intervalo (PDF tem {total_pages} página(s))"
                )

        groups.append(group)

    if not groups:
        raise ValueError("Nenhum intervalo especificado")

    return groups


def read_pdf(path: Path, password: str | None = None) -> PdfReader:
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        pwd = password or ""
        if reader.decrypt(pwd) == 0:
            raise ValueError("PDF protegido por senha. Use a ferramenta 'Remover senha' primeiro.")
    return reader


def write_writer(writer: PdfWriter, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as f:
        writer.write(f)


def remove_pages(input_path: Path, pages_to_remove: list[int], output_path: Path) -> None:
    reader = read_pdf(input_path)
    total = len(reader.pages)
    remove_set = set(pages_to_remove)
    keep = [p for p in range(1, total + 1) if p not in remove_set]

    if not keep:
        raise ValueError("Não é possível remover todas as páginas.")

    extract_pages(input_path, keep, output_path)


def split_all_pages(input_path: Path, output_dir: Path) -> list[Path]:
    reader = read_pdf(input_path)
    pages = list(range(1, len(reader.pages) + 1))
    return extract_pages_separate(input_path, pages, output_dir)


def split_by_ranges(
    input_path: Path,
    ranges_spec: str,
    output_dir: Path,
) -> list[Path]:
    reader = read_pdf(input_path)
    total = len(reader.pages)
    groups = parse_range_groups(ranges_spec, total)

    output_dir.mkdir(parents=True, exist_ok=True)
    stem = input_path.stem
    created: list[Path] = []

    for index, group in enumerate(groups, start=1):
        writer = PdfWriter()
        for page in group:
            writer.add_page(reader.pages[page - 1])

        start, end = group[0], group[-1]
        label = f"{start:04d}-{end:04d}" if len(group) > 1 else f"{start:04d}"
        output_path = output_dir / f"{stem}_parte_{index:02d}_p{label}.pdf"
        write_writer(writer, output_path)
        created.append(output_path)

    return created


def merge_pdfs(input_paths: list[Path], output_path: Path) -> None:
    if len(input_paths) < 2:
        raise ValueError("Selecione ao menos dois PDFs para juntar.")

    writer = PdfWriter()
    for path in input_paths:
        reader = read_pdf(path)
        for page in reader.pages:
            writer.add_page(page)

    write_writer(writer, output_path)


def rotate_pages(
    input_path: Path,
    pages: list[int] | None,
    angle: int,
    output_path: Path,
) -> None:
    if angle not in (90, 180, 270):
        raise ValueError("Ângulo deve ser 90, 180 ou 270 graus.")

    reader = read_pdf(input_path)
    total = len(reader.pages)
    target = set(pages) if pages else set(range(1, total + 1))

    writer = PdfWriter()
    for index, page in enumerate(reader.pages, start=1):
        if index in target:
            page.rotate(angle)
        writer.add_page(page)

    write_writer(writer, output_path)


def reorder_pages(input_path: Path, order_spec: str, output_path: Path) -> None:
    reader = read_pdf(input_path)
    total = len(reader.pages)
    order = parse_pages(order_spec, total)

    if len(order) != total:
        raise ValueError(
            f"A nova ordem deve incluir todas as {total} páginas (recebidas: {len(order)})."
        )

    writer = PdfWriter()
    for page in order:
        writer.add_page(reader.pages[page - 1])

    write_writer(writer, output_path)


def protect_pdf(input_path: Path, password: str, output_path: Path) -> None:
    if not password:
        raise ValueError("Informe uma senha.")

    reader = read_pdf(input_path)
    writer = PdfWriter()

    for page in reader.pages:
        writer.add_page(page)

    writer.encrypt(password)
    write_writer(writer, output_path)


def unlock_pdf(input_path: Path, password: str, output_path: Path) -> None:
    if not password:
        raise ValueError("Informe a senha do PDF.")

    reader = PdfReader(str(input_path))
    if not reader.is_encrypted:
        raise ValueError("Este PDF não está protegido por senha.")

    if reader.decrypt(password) == 0:
        raise ValueError("Senha incorreta.")

    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)

    write_writer(writer, output_path)


def pdf_info(path: Path, password: str | None = None) -> dict:
    reader = PdfReader(str(path))
    encrypted = reader.is_encrypted

    if encrypted:
        if reader.decrypt(password or "") == 0:
            return {"encrypted": True, "total_pages": 0}

    return {
        "encrypted": encrypted,
        "total_pages": len(reader.pages),
    }
