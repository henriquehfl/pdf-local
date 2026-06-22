from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter


def parse_pages(spec: str, total_pages: int) -> list[int]:
    pages: list[int] = []
    seen: set[int] = set()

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
                raise ValueError(f"Intervalo inválido: '{part}' (início maior que fim)")
            page_range = range(start, end + 1)
        else:
            if not part.isdigit():
                raise ValueError(f"Página inválida: '{part}'")
            page_range = [int(part)]

        for page in page_range:
            if page < 1 or page > total_pages:
                raise ValueError(
                    f"Página {page} fora do intervalo (PDF tem {total_pages} página(s))"
                )
            if page not in seen:
                seen.add(page)
                pages.append(page)

    if not pages:
        raise ValueError("Nenhuma página especificada")

    return pages


def extract_pages(
    input_path: Path,
    pages: list[int],
    output_path: Path,
) -> None:
    reader = PdfReader(str(input_path))
    writer = PdfWriter()

    for page in pages:
        writer.add_page(reader.pages[page - 1])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as f:
        writer.write(f)


def extract_pages_separate(
    input_path: Path,
    pages: list[int],
    output_dir: Path,
) -> list[Path]:
    reader = PdfReader(str(input_path))
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = input_path.stem
    created: list[Path] = []

    for page in pages:
        writer = PdfWriter()
        writer.add_page(reader.pages[page - 1])
        output_path = output_dir / f"{stem}_pagina_{page:04d}.pdf"
        with output_path.open("wb") as f:
            writer.write(f)
        created.append(output_path)

    return created


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extrai páginas específicas de um PDF.",
    )
    parser.add_argument(
        "input",
        type=Path,
        help="Caminho do PDF de entrada",
    )
    parser.add_argument(
        "-p",
        "--pages",
        required=True,
        help="Páginas a extrair (ex: 1,5,10-15,50)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Arquivo PDF de saída (padrão: <nome>_paginas.pdf)",
    )
    parser.add_argument(
        "--separate",
        action="store_true",
        help="Gera um PDF separado para cada página",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Pasta de saída ao usar --separate (padrão: <nome>_paginas/)",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    input_path: Path = args.input
    if not input_path.is_file():
        print(f"Erro: arquivo não encontrado: {input_path}", file=sys.stderr)
        return 1

    try:
        reader = PdfReader(str(input_path))
        total_pages = len(reader.pages)
        pages = parse_pages(args.pages, total_pages)
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    print(f"PDF: {input_path.name} ({total_pages} página(s))")
    print(f"Extraindo: {', '.join(str(p) for p in pages)}")

    try:
        if args.separate:
            output_dir = args.output_dir or input_path.parent / f"{input_path.stem}_paginas"
            created = extract_pages_separate(input_path, pages, output_dir)
            print(f"\n{len(created)} arquivo(s) criado(s) em: {output_dir}")
            for path in created:
                print(f"  - {path.name}")
        else:
            output_path = args.output or input_path.parent / f"{input_path.stem}_paginas.pdf"
            extract_pages(input_path, pages, output_path)
            print(f"\nArquivo criado: {output_path}")
    except Exception as exc:
        print(f"Erro ao gerar PDF: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
