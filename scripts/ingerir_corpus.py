#!/usr/bin/env python3
"""Prepara chunks do manifesto canônico; por padrão executa apenas dry-run.

Dry-run: python scripts/ingerir_corpus.py [--simulate-qdrant]
Real:    python scripts/ingerir_corpus.py --ingest --ids ID [ID ...]
         python scripts/ingerir_corpus.py --ingest --all
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from numbers import Real
import re
import sys
import time
import uuid
from importlib.metadata import version
from pathlib import Path
from typing import Callable, TypeVar

from pypdf import PdfReader
from langchain_text_splitters import RecursiveCharacterTextSplitter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.config import get_config  # noqa: E402

MANIFEST = ROOT / "curadoria/manifesto_corpus.csv"
COLLECTION = "pln_legislacao_corpus"
MODEL_KEY = "openai"
MODEL_NAME = "text-embedding-3-small"
DIMENSION = 1536
NAMESPACE = uuid.UUID("a76bbd70-7908-5e26-9a7b-fb5b440c81df")
PIPELINE = "pln-pdf-page-chunks-v1"
PAYLOAD_SCHEMA = "pln-legislacao-payload-v1"
SEPARATORS = ["\n\n", "\n", ". ", "! ", "? ", "; ", ", ", " "]
REQUIRED = {
    "id", "arquivo", "sha256", "tamanho_bytes", "paginas", "tema_coleta",
    "tema_oficial", "temas_oficiais", "ano", "primeiro_autor", "url_pdf",
    "proposicao", "data_apresentacao", "ementa",
}
RETRY_DELAYS = (2, 5)
T = TypeVar("T")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_dense_vector(vector: object, context: str) -> list[float]:
    """Recusa vetores ausentes, malformados ou sem magnitude útil."""
    if not isinstance(vector, (list, tuple)) or len(vector) != DIMENSION:
        raise RuntimeError(f"Embedding inválido para {context}: dimensão diferente de {DIMENSION}")
    if any(isinstance(value, bool) or not isinstance(value, Real) for value in vector):
        raise RuntimeError(f"Embedding inválido para {context}: componente não numérico")
    try:
        values = [float(value) for value in vector]
    except (OverflowError, ValueError, TypeError) as exc:
        raise RuntimeError(f"Embedding inválido para {context}: componente fora da faixa numérica") from exc
    if not all(math.isfinite(value) for value in values):
        raise RuntimeError(f"Embedding inválido para {context}: componente não finito")
    if not math.isfinite(math.hypot(*values)) or not any(value != 0.0 for value in values):
        raise RuntimeError(f"Embedding inválido para {context}: norma nula ou não finita")
    return values


def validate_sparse_vector(vector: object, context: str) -> None:
    indices = vector.get("indices") if isinstance(vector, dict) else getattr(vector, "indices", None)
    values = vector.get("values") if isinstance(vector, dict) else getattr(vector, "values", None)
    if (not isinstance(indices, (list, tuple)) or not isinstance(values, (list, tuple))
            or not indices or len(indices) != len(values)):
        raise RuntimeError(f"Vetor esparso inválido para {context}: índices ou valores ausentes")
    if (any(isinstance(index, bool) or not isinstance(index, int) or index < 0 for index in indices)
            or any(isinstance(value, bool) or not isinstance(value, Real)
                   or not math.isfinite(value) or value < 0 for value in values)
            or not any(value > 0 for value in values)):
        raise RuntimeError(f"Vetor esparso inválido para {context}: componentes inválidos ou zerados")


def is_transient_error(error: BaseException) -> bool:
    import httpx
    from openai import APIConnectionError, APITimeoutError, InternalServerError, RateLimitError
    from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

    if isinstance(error, (APIConnectionError, APITimeoutError, InternalServerError,
                          RateLimitError, httpx.NetworkError, httpx.TimeoutException,
                          httpx.RemoteProtocolError)):
        return True
    if isinstance(error, UnexpectedResponse):
        return error.status_code in (408, 429) or (error.status_code is not None and error.status_code >= 500)
    if isinstance(error, ResponseHandlingException):
        return is_transient_error(error.source)
    return False


def retry_transient(action: Callable[[], T], context: str) -> T:
    """Repete no máximo duas vezes erros transitórios, sem repetir erros de dados."""
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            return action()
        except Exception as error:
            if not is_transient_error(error):
                raise
            if attempt == len(RETRY_DELAYS):
                raise RuntimeError(
                    f"{context}: falha transitória após {attempt + 1} tentativas ({type(error).__name__})"
                ) from error
            delay = RETRY_DELAYS[attempt]
            print(
                f"AVISO: {context}: {type(error).__name__}; tentativa {attempt + 1}/3, aguardando {delay}s",
                file=sys.stderr, flush=True,
            )
            time.sleep(delay)
    raise AssertionError("Tentativas esgotadas sem resultado")


def load_manifest() -> list[dict]:
    if not MANIFEST.is_file():
        raise FileNotFoundError(f"Manifesto canônico ausente: {MANIFEST}")
    with MANIFEST.open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or REQUIRED - set(reader.fieldnames):
            raise ValueError(f"Manifesto sem campos obrigatórios: {sorted(REQUIRED - set(reader.fieldnames or []))}")
        rows = list(reader)
    if not rows:
        raise ValueError("Manifesto canônico vazio")

    ids: set[str] = set()
    hashes: set[str] = set()
    for row in rows:
        pid = row["id"]
        if not pid.isdigit() or pid in ids:
            raise ValueError(f"ID da proposição inválido ou duplicado: {pid}")
        ids.add(pid)
        digest = row["sha256"].lower()
        if not re.fullmatch(r"[a-f0-9]{64}", digest) or digest in hashes:
            raise ValueError(f"SHA-256 inválido ou duplicado: {pid}")
        hashes.add(digest)
        relative = Path(row["arquivo"])
        full = (ROOT / relative).resolve()
        if relative.is_absolute() or ".." in relative.parts or not full.is_relative_to(ROOT) or not full.is_file():
            raise ValueError(f"Caminho fora do repositório ou arquivo ausente: {pid}")
        data = full.read_bytes()
        if data[:5] != b"%PDF-" or b"%%EOF" not in data[-2048:]:
            raise ValueError(f"Assinatura ou fim de PDF inválido: {pid}")
        if len(data) != int(row["tamanho_bytes"]) or sha256(data) != digest:
            raise ValueError(f"Tamanho ou SHA-256 divergente: {pid}")
        if not row["data_apresentacao"].startswith(f"{row['ano']}-"):
            raise ValueError(f"Ano e data divergentes: {pid}")
        themes = json.loads(row["temas_oficiais"])
        if not isinstance(themes, list) or not themes or row["tema_oficial"] not in {t.get("tema") for t in themes}:
            raise ValueError(f"Temas oficiais inconsistentes: {pid}")
        row["_path"] = full
        row["_themes"] = themes
    return rows


def select_rows(rows: list[dict], ids: list[str] | None, all_rows: bool, limit: int) -> list[dict]:
    if ids:
        by_id = {row["id"]: row for row in rows}
        missing = set(ids) - set(by_id)
        if missing:
            raise ValueError(f"IDs fora do manifesto: {sorted(missing)}")
        if len(ids) != len(set(ids)):
            raise ValueError("IDs repetidos na seleção")
        return [by_id[pid] for pid in ids]
    if all_rows:
        return rows
    selected, themes = [], set()
    for row in rows:
        if row["tema_coleta"] in themes:
            continue
        selected.append(row)
        themes.add(row["tema_coleta"])
        if len(selected) == limit:
            return selected
    raise ValueError(f"Não há {limit} temas distintos no manifesto")


def processing_version(chunk_size: int, overlap: int) -> str:
    parameters = {
        "pipeline": PIPELINE, "payload_schema": PAYLOAD_SCHEMA,
        "pypdf": version("pypdf"),
        "langchain_text_splitters": version("langchain-text-splitters"),
        "chunk_size": chunk_size, "chunk_overlap": overlap,
        "separators": SEPARATORS, "keep_separator": True,
        "strip_whitespace": True, "pagewise": True, "enhance": False,
    }
    return PIPELINE + ":" + sha256(json.dumps(parameters, ensure_ascii=False, sort_keys=True).encode("utf-8"))[:16]


def prepare_document(row: dict, splitter: RecursiveCharacterTextSplitter, process_version: str) -> dict:
    pid = row["id"]
    reader = PdfReader(row["_path"], strict=True)
    if reader.is_encrypted or len(reader.pages) != int(row["paginas"]):
        raise ValueError(f"Número de páginas divergente ou PDF criptografado: {pid}")
    fragments: list[tuple[int, str]] = []
    warnings: list[str] = []
    for page_number, page in enumerate(reader.pages, 1):
        text = page.extract_text()
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"Página {page_number} sem texto extraível: {pid}")
        text.encode("utf-8", "strict")
        for chunk in splitter.split_text(text):
            if not chunk.strip():
                raise ValueError(f"Chunk vazio na página {page_number}: {pid}")
            chunk.encode("utf-8", "strict")
            if len(chunk) > splitter._chunk_size:
                warnings.append(f"Chunk de {len(chunk)} caracteres supera CHUNK_SIZE na página {page_number}")
            fragments.append((page_number, chunk))
    if not fragments:
        raise ValueError(f"PDF sem chunks: {pid}")

    payloads = []
    for index, (page_number, content) in enumerate(fragments):
        point_id = str(uuid.uuid5(NAMESPACE, f"{COLLECTION}:{pid}:{index}"))
        payload = {
            "chunk_id": point_id,
            "document_id": pid,
            "proposicao": row["proposicao"],
            "ementa": row["ementa"],
            "source": row["_path"].name,
            "file_name": row["_path"].name,
            "file_name_safe": row["_path"].name,
            "file_path": row["arquivo"],
            "url_pdf": row["url_pdf"],
            "tema_coleta": row["tema_coleta"],
            "tema_oficial": row["tema_oficial"],
            "temas_oficiais": row["_themes"],
            "ano": int(row["ano"]),
            "data_apresentacao": row["data_apresentacao"],
            "primeiro_autor": row["primeiro_autor"],
            "primeiro_autor_id": row.get("primeiro_autor_id", ""),
            "sha256": row["sha256"],
            "page": page_number - 1,  # Convenção zero-based do PyPDFLoader.
            "page_number": page_number,  # Número legível, iniciado em 1.
            "chunk_index": index,
            "total_chunks": len(fragments),
            "chunk_size": len(content),
            "content": content,
            "content_sha256": sha256(content.encode("utf-8")),
            "processing_version": process_version,
            "enhanced": False,
            "minio_path": "",
        }
        json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8", "strict")
        payloads.append(payload)
    return {
        "row": row, "payloads": payloads, "pages": len(reader.pages),
        "estimated_tokens": sum(math.ceil(len(p["content"]) / 4) for p in payloads),
        "warnings": warnings,
    }


def existing_points(client, pid: str, collection_name: str = COLLECTION) -> dict[str, object]:
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    points = {}
    offset = None
    query_filter = Filter(must=[FieldCondition(key="document_id", match=MatchValue(value=pid))])
    while True:
        batch, offset = client.scroll(
            collection_name=collection_name, scroll_filter=query_filter,
            limit=100, offset=offset, with_payload=True, with_vectors=True,
        )
        for point in batch:
            if point.id == 0:
                raise RuntimeError("O ponto de metadados ID 0 não pode representar um documento")
            points[str(point.id)] = point
        if offset is None:
            return points


def missing_payloads(client, document: dict, collection_name: str = COLLECTION) -> list[dict]:
    expected = {p["chunk_id"]: p for p in document["payloads"]}
    found = existing_points(client, document["row"]["id"], collection_name)
    extra = set(found) - set(expected)
    if extra:
        raise RuntimeError(f"Documento tem {len(extra)} pontos inesperados ou versão antiga; revisão manual necessária")
    for point_id, point in found.items():
        payload = point.payload or {}
        planned = expected[point_id]
        if payload != planned:
            raise RuntimeError(f"Ponto {point_id} divergente; não haverá sobrescrita automática")
        vectors = point.vector
        if not isinstance(vectors, dict) or "sparse" not in vectors:
            raise RuntimeError(f"Ponto {point_id} sem vetores densos/esparsos completos")
        validate_dense_vector(vectors.get("dense"), point_id)
        validate_sparse_vector(vectors["sparse"], point_id)
    return [p for p in document["payloads"] if p["chunk_id"] not in found]


def simulate_qdrant(documents: list[dict]) -> tuple[int, str]:
    """Usa Qdrant em memória com vetores sintéticos; não toca na collection real."""
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, PointStruct, SparseVectorParams, VectorParams
    from src.sparse_encoder import text_to_sparse_vector

    client = QdrantClient(":memory:")
    name = COLLECTION + "_dryrun_local"
    client.create_collection(
        collection_name=name,
        vectors_config={"dense": VectorParams(size=DIMENSION, distance=Distance.COSINE)},
        sparse_vectors_config={"sparse": SparseVectorParams()},
    )
    count = 0
    for document in documents:
        points = []
        for payload in document["payloads"]:
            digest = hashlib.sha256(payload["content"].encode("utf-8")).digest()
            dense = [(value + 1) / 256 for value in digest] + [0.0] * (DIMENSION - len(digest))
            points.append(PointStruct(
                id=payload["chunk_id"],
                vector={"dense": dense, "sparse": text_to_sparse_vector(payload["content"])},
                payload=payload,
            ))
        half = max(1, len(points) // 2)
        client.upsert(collection_name=name, points=points[:half], wait=True)
        missing = missing_payloads(client, document, name)
        if len(missing) != len(points) - half:
            raise RuntimeError("Simulação não identificou corretamente a ingestão parcial")
        client.upsert(collection_name=name, points=points[half:], wait=True)
        if missing_payloads(client, document, name):
            raise RuntimeError("Simulação não reconheceu o documento completo")
        retrieved = client.retrieve(name, ids=[p.id for p in points], with_payload=True)
        expected = {p["chunk_id"]: p["content"] for p in document["payloads"]}
        if len(retrieved) != len(points) or any(expected.get(str(p.id)) != (p.payload or {}).get("content") for p in retrieved):
            raise RuntimeError("Simulação local não preservou todos os chunks")
        count += len(points)
    return count, name


def ensure_real_collection(store) -> None:
    names = {item.name for item in store.client.get_collections().collections}
    if COLLECTION not in names:
        store.create_collection(COLLECTION, MODEL_KEY, "Corpus legislativo curado de PLN")
    metadata = store._get_collection_metadata(COLLECTION)
    if not metadata or metadata.get("embedding_model") != MODEL_KEY:
        raise RuntimeError("Collection sem metadados do modelo OpenAI no ponto ID 0")
    model = (metadata.get("model_config") or {}).get("model")
    if model != MODEL_NAME:
        raise RuntimeError(f"Modelo da collection incompatível: {model}")
    vectors = store.client.get_collection(COLLECTION).config.params.vectors
    if not hasattr(vectors, "keys") or "dense" not in vectors or vectors["dense"].size != DIMENSION:
        raise RuntimeError("Collection exige vetor nomeado 'dense' com 1536 dimensões")
    if store._sparse_vector_name(COLLECTION) != "sparse":
        raise RuntimeError("Collection exige vetor esparso nomeado 'sparse'")
    offset = None
    while True:
        batch, offset = store.client.scroll(
            collection_name=COLLECTION, limit=100, offset=offset,
            with_payload=True, with_vectors=False,
        )
        for point in batch:
            if point.id != 0 and not (point.payload or {}).get("document_id"):
                raise RuntimeError("Collection contém pontos sem document_id; revisar dados existentes antes de ingerir")
        if offset is None:
            break


def ingest(documents: list[dict]) -> list[str]:
    from qdrant_client.models import PointStruct
    from src.vector_store import EmbeddingManager, QdrantVectorStore

    if not (get_config().OPENAI_API_KEY or "").strip():
        raise RuntimeError("OPENAI_API_KEY ausente; nenhuma collection foi criada")
    store = QdrantVectorStore()
    ensure_real_collection(store)
    manager = None
    messages = []
    for document in documents:
        pid = document["row"]["id"]
        missing = retry_transient(
            lambda: missing_payloads(store.client, document), f"conferência de {pid}"
        )
        if not missing:
            messages.append(f"{pid}: completo; {len(document['payloads'])} chunks já conferidos")
            continue
        # A checagem de completude precede a primeira chamada paga.
        if manager is None:
            manager = EmbeddingManager(MODEL_KEY)
        for start in range(0, len(missing), 16):
            batch = []
            for payload in missing[start:start + 16]:
                content = payload["content"]
                content.encode("utf-8", "strict")
                # Chama o modelo gerenciado pelo template diretamente: get_embedding()
                # possui fallback ASCII silencioso, inadequado para este corpus.
                dense = retry_transient(
                    lambda: manager.model.embed_query(content),
                    f"embedding de {pid}/{payload['chunk_index']}",
                )
                dense = validate_dense_vector(dense, f"{pid}/{payload['chunk_index']}")
                vectors = store._compose_point_vector(COLLECTION, dense, content)
                validate_sparse_vector(vectors["sparse"], f"{pid}/{payload['chunk_index']}")
                batch.append(PointStruct(
                    id=payload["chunk_id"],
                    vector=vectors,
                    payload=payload,
                ))
            retry_transient(
                lambda: store.client.upsert(collection_name=COLLECTION, points=batch, wait=True),
                f"gravação de {pid} ({len(batch)} chunks)",
            )
        remaining = retry_transient(
            lambda: missing_payloads(store.client, document), f"verificação final de {pid}"
        )
        if remaining:
            raise RuntimeError(f"Ingestão parcial persistente em {pid}: {len(remaining)} chunks ausentes")
        messages.append(f"{pid}: {len(missing)} chunks inseridos; {len(document['payloads'])} conferidos")
    return messages


def make_report(documents: list[dict], process_version: str, simulation: tuple[int, str] | None) -> str:
    lines = [
        "# Dry-run da ingestão vetorial", "",
        f"- Manifesto: `curadoria/manifesto_corpus.csv` (todos os arquivos e hashes validados).",
        f"- Collection real planejada: `{COLLECTION}`; modelo: `{MODEL_NAME}`, {DIMENSION} dimensões.",
        f"- Versão de processamento: `{process_version}`; `enhance=False`.",
        "- Tokens estimados: arredondamento de caracteres/4 por chunk; aproximação, não faturamento real.",
        "- Nenhuma chamada à OpenAI nem escrita na collection real.",
        "", "| ID | Tema | Arquivo | Páginas | Chunks | Tokens estimados |",
        "| --- | --- | --- | ---: | ---: | ---: |",
    ]
    for doc in documents:
        row = doc["row"]
        lines.append(f"| {row['id']} | {row['tema_coleta']} | `{row['arquivo']}` | {doc['pages']} | {len(doc['payloads'])} | {doc['estimated_tokens']} |")
    lines += [
        f"| **Total** | | | **{sum(d['pages'] for d in documents)}** | **{sum(len(d['payloads']) for d in documents)}** | **{sum(d['estimated_tokens'] for d in documents)}** |",
        "", "## Payload", "",
        "Cada ponto tem ID UUIDv5 e os campos: `chunk_id`, `document_id`, `proposicao`, `ementa`, `source`, `file_name`, `file_name_safe`, `file_path`, `url_pdf`, `tema_coleta`, `tema_oficial`, `temas_oficiais`, `ano`, `data_apresentacao`, `primeiro_autor`, `primeiro_autor_id`, `sha256`, `page`, `page_number`, `chunk_index`, `total_chunks`, `chunk_size`, `content`, `content_sha256`, `processing_version`, `enhanced` e `minio_path`.",
        "", "Exemplo do primeiro ponto (conteúdo abreviado apenas neste relatório):", "",
    ]
    example = documents[0]["payloads"][0].copy()
    example["content"] = example["content"][:180] + ("…" if len(example["content"]) > 180 else "")
    lines += ["```json", json.dumps(example, ensure_ascii=False, indent=2), "```", ""]
    for doc in documents:
        for warning in doc["warnings"]:
            lines.append(f"- Aviso {doc['row']['id']}: {warning}")
    if simulation:
        lines.append(f"- Simulação Qdrant: {simulation[0]} pontos com vetores sintéticos na collection em memória `{simulation[1]}`; retomada parcial, completude e payloads recuperados foram conferidos.")
    lines += ["", "## Erros e incompatibilidades", ""]
    if not any(doc["warnings"] for doc in documents):
        lines.append("Nenhum erro de manifesto, PDF, chunking, metadados ou simulação foi encontrado.")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingestão idempotente do manifesto legislativo")
    parser.add_argument("--ingest", action="store_true", help="Habilita embeddings reais e escrita no Qdrant")
    parser.add_argument("--ids", nargs="+", help="IDs da proposição no manifesto")
    parser.add_argument("--all", action="store_true", help="Seleciona o corpus inteiro (requer --ingest)")
    parser.add_argument("--limit", type=int, default=2, help="Temas diferentes no dry-run padrão")
    parser.add_argument("--simulate-qdrant", action="store_true", help="Valida pontos em Qdrant local em memória")
    parser.add_argument("--report", type=Path, default=ROOT / "curadoria/dry_run_ingestao.md")
    args = parser.parse_args()
    if args.ids and args.all:
        parser.error("Escolha --ids ou --all")
    if args.ingest and not (args.ids or args.all):
        parser.error("A ingestão real exige --ids ou --all explícito")
    if args.simulate_qdrant and args.ingest:
        parser.error("--simulate-qdrant funciona apenas no dry-run")
    if not args.ingest and args.all:
        parser.error("--all exige --ingest")
    if args.limit < 1 or args.limit > 4:
        parser.error("--limit deve estar entre 1 e 4")

    cfg = get_config()
    model = cfg.EMBEDDING_MODELS[MODEL_KEY]
    if model["model"] != MODEL_NAME or model["dimension"] != DIMENSION:
        raise RuntimeError("Configuração de embedding divergente do template")
    if cfg.CHUNK_SIZE <= 0 or cfg.CHUNK_OVERLAP < 0 or cfg.CHUNK_OVERLAP >= cfg.CHUNK_SIZE:
        raise ValueError("CHUNK_SIZE/CHUNK_OVERLAP inválidos")
    rows = load_manifest()
    selected = select_rows(rows, args.ids, args.all, args.limit)
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=cfg.CHUNK_SIZE, chunk_overlap=cfg.CHUNK_OVERLAP,
        length_function=len, separators=SEPARATORS,
    )
    process_version = processing_version(cfg.CHUNK_SIZE, cfg.CHUNK_OVERLAP)
    documents = [prepare_document(row, splitter, process_version) for row in selected]
    if args.ingest:
        for line in ingest(documents):
            print(line)
    else:
        simulation = simulate_qdrant(documents) if args.simulate_qdrant else None
        report = make_report(documents, process_version, simulation)
        output = args.report.resolve()
        if not output.is_relative_to(ROOT / "curadoria"):
            raise ValueError("O relatório deve ficar em curadoria/")
        output.write_text(report, encoding="utf-8")
        print(report)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        raise SystemExit(1)
