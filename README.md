# PDF Local

Ferramenta web para manipular PDFs rodando **100% no seu computador**. Nada é enviado para a nuvem — os arquivos ficam na sua máquina durante todo o processo.

## Funcionalidades

| Ferramenta | Descrição |
|---|---|
| Extrair páginas | Baixa só as páginas selecionadas (PDF único ou ZIP) |
| Remover páginas | Exclui páginas e mantém o restante do documento |
| Dividir PDF | Separa cada página ou divide por intervalos |
| Juntar PDFs | Combina vários arquivos em um só |
| Girar páginas | Rotação em 90°, 180° ou 270° |
| Reordenar páginas | Define uma nova ordem para o documento |
| Proteger com senha | Adiciona senha de abertura |
| Remover senha | Desbloqueia PDF protegido |

## Requisitos

- Python 3.10+

## Instalação

```bash
git clone https://github.com/henriquehfl/pdf-local.git
cd pdf-local
pip install -r requirements.txt
```

## Uso

Inicie o servidor:

```bash
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Abra no navegador: **http://127.0.0.1:8000**

### Linha de comando (extrair páginas)

Também é possível usar o script direto no terminal:

```bash
python extract_pages.py documento.pdf -p 1-8,14-17,21
python extract_pages.py documento.pdf -p 1-10 -o resultado.pdf
python extract_pages.py documento.pdf -p 3,7,20-25 --separate
```

Formato das páginas: números individuais (`21`), intervalos (`10-15`) ou combinações (`1-8, 14-17, 21`).

## Stack

- [FastAPI](https://fastapi.tiangolo.com/) — API e servidor
- [pypdf](https://pypdf.readthedocs.io/) — manipulação de PDFs
- HTML / CSS / JavaScript — interface

## Estrutura

```
pdf-local/
├── app.py              # Servidor web
├── pdf_ops.py          # Operações de PDF
├── extract_pages.py    # CLI para extração
├── requirements.txt
└── static/             # Interface
```

## Licença

Uso livre.
