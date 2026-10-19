#!/usr/bin/env python3
"""Copia chunks existentes para coleções por cluster, sem gerar embeddings.

Uso: .venv/bin/python scripts/materializar_clusters_qdrant.py --dry-run
     .venv/bin/python scripts/materializar_clusters_qdrant.py --apply

O preflight consulta todos os pontos e todas as coleções de destino antes da
primeira escrita. Uma coleção parcial só é retomada quando seus pontos já
presentes coincidem com a origem e com os metadados analíticos esperados.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.preparar_golden_ner import read_key  # noqa: E402

URL = "http://127.0.0.1:6333"
SOURCE = "pln_legislacao_corpus"
DESTINATIONS = {
    0: ("pln_cluster_0_saude", "Saúde — interpretação exploratória do cluster", 32),
    1: ("pln_cluster_1_seguranca", "Segurança Pública — interpretação exploratória do cluster", 30),
    2: ("pln_cluster_2_meio_ambiente", "Meio Ambiente — interpretação exploratória do cluster", 29),
    3: ("pln_cluster_3_educacao", "Educação — interpretação exploratória do cluster", 29),
}
CLUSTER_METHOD = "KMeans exploratório; k=4; vetores documentais L2 1536D; seed=20261018; n_init=20"
ASSIGNMENTS = ROOT / "curadoria/analise_embeddings/clusterizacao_exploratoria/atribuicoes_documentos.csv"
ORDER = ROOT / "curadoria/analise_embeddings/ordem_documentos.csv"
PARAMETERS = ROOT / "curadoria/analise_embeddings/clusterizacao_exploratoria/configuracao_resultados.json"
DOCUMENT_VECTORS = ROOT / "curadoria/analise_embeddings/vetores_documentos_l2.npy"
MANIFEST = ROOT / "curadoria/manifesto_corpus.csv"
REPORT = ROOT / "curadoria/analise_embeddings/clusterizacao_exploratoria/relatorio_colecoes_qdrant.md"
SCROLL_LIMIT = 64
UPSERT_LIMIT = 32


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def qdrant(session: requests.Session, method: str, path: str, body: dict | None = None) -> dict:
    if method in {"PUT", "POST", "PATCH", "DELETE"} and path.startswith(f"/collections/{SOURCE}"):
        # POST de scroll/count na origem é leitura; mutações nunca são permitidas.
        if not (method == "POST" and path.endswith(("/points/scroll", "/points/count"))):
            raise RuntimeError("Operação de escrita na coleção original bloqueada")
    for attempt in range(3):
        try:
            response = session.request(method, URL + path, json=body, timeout=90)
        except (requests.Timeout, requests.ConnectionError):
            if attempt == 2:
                raise
            time.sleep(1 + attempt * 2)
            continue
        if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
            time.sleep(1 + attempt * 2)
            continue
        if response.status_code != 200:
            raise RuntimeError(f"Qdrant {method} {path}: HTTP {response.status_code}")
        result = response.json()
        if result.get("status") != "ok":
            raise RuntimeError(f"Qdrant {method} {path}: status inesperado")
        return result["result"]
    raise RuntimeError(f"Qdrant {method} {path}: tentativas esgotadas")


def collection_info(session: requests.Session, name: str) -> dict:
    return qdrant(session, "GET", f"/collections/{name}")


def count_exact(session: requests.Session, name: str) -> int:
    result = qdrant(session, "POST", f"/collections/{name}/points/count", {"exact": True})
    return int(result["count"])


def scroll_all(session: requests.Session, name: str) -> list[dict]:
    points: list[dict] = []
    offset = None
    while True:
        body = {"limit": SCROLL_LIMIT, "with_payload": True, "with_vector": True}
        if offset is not None:
            body["offset"] = offset
        result = qdrant(session, "POST", f"/collections/{name}/points/scroll", body)
        points.extend(result["points"])
        offset = result.get("next_page_offset")
        if offset is None:
            break
    if len({str(point["id"]) for point in points}) != len(points):
        raise RuntimeError(f"IDs de ponto repetidos no scroll de {name}")
    if count_exact(session, name) != len(points):
        raise RuntimeError(f"Contagem exata diverge do scroll de {name}")
    return points


def fingerprint(points: list[dict]) -> str:
    digest = hashlib.sha256()
    for point in sorted(points, key=lambda item: str(item["id"])):
        digest.update(json.dumps(point, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def validate_assignments() -> tuple[dict[str, int], dict[str, dict[str, str]], dict]:
    assignments = rows(ASSIGNMENTS)
    order = rows(ORDER)
    manifest_rows = rows(MANIFEST)
    config = json.loads(PARAMETERS.read_text(encoding="utf-8"))
    if config.get("chosen_k") != 4 or config.get("seed") != 20261018 or config.get("n_init") != 20:
        raise RuntimeError("Parâmetros K-Means diferentes dos aprovados")
    if config.get("input_vector_sha256") != sha256_file(DOCUMENT_VECTORS):
        raise RuntimeError("Vetores documentais mudaram após a clusterização")
    if config.get("manifest_sha256") != sha256_file(MANIFEST):
        raise RuntimeError("Manifesto mudou após a clusterização")
    if len(assignments) != 120 or len(order) != 120 or len(manifest_rows) != 120:
        raise RuntimeError("Atribuições, ordem e manifesto devem conter 120 documentos")
    if len({row["document_id"] for row in assignments}) != 120 or len({row["id"] for row in manifest_rows}) != 120:
        raise RuntimeError("IDs de documento duplicados")
    manifest = {row["id"]: row for row in manifest_rows}
    if {row["document_id"] for row in assignments} != set(manifest):
        raise RuntimeError("Documentos do CSV não coincidem com o manifesto")
    if [row["document_id"] for row in assignments] != [row["document_id"] for row in order]:
        raise RuntimeError("Ordem do CSV diverge da matriz documental")
    mapping: dict[str, int] = {}
    for i, row in enumerate(assignments):
        doc_id = row["document_id"]
        if int(row["row_index"]) != i or int(order[i]["row_index"]) != i:
            raise RuntimeError(f"Índice de linha desalinhado: {doc_id}")
        if row["proposicao"] != manifest[doc_id]["proposicao"]:
            raise RuntimeError(f"Proposição divergente: {doc_id}")
        if row["tema_coleta_comparacao_posterior"] != manifest[doc_id]["tema_coleta"]:
            raise RuntimeError(f"Tema de comparação divergente: {doc_id}")
        try:
            cluster = int(row["cluster"])
        except ValueError as exc:
            raise RuntimeError(f"Cluster inválido para {doc_id}") from exc
        if cluster not in DESTINATIONS:
            raise RuntimeError(f"Cluster fora de 0..3 para {doc_id}")
        mapping[doc_id] = cluster
    for cluster, (_, _, expected) in DESTINATIONS.items():
        if Counter(mapping.values())[cluster] != expected:
            raise RuntimeError(f"Quantidade de documentos divergente no cluster {cluster}")
    return mapping, manifest, config


def vector_schema(info: dict) -> tuple[dict, dict]:
    params = info["config"]["params"]
    dense = params.get("vectors")
    sparse = params.get("sparse_vectors")
    if not isinstance(dense, dict) or not dense or not isinstance(sparse, dict) or not sparse:
        raise RuntimeError("Esquema de vetores nomeados inválido ou incompleto")
    for name, spec in dense.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("size"), int) or spec["size"] <= 0:
            raise RuntimeError(f"Configuração densa inválida: {name}")
    return dense, sparse


def validate_vector(point: dict, dense: dict, sparse: dict) -> None:
    vector = point.get("vector")
    if not isinstance(vector, dict) or set(vector) != set(dense) | set(sparse):
        raise RuntimeError(f"Nomes dos vetores inválidos no ponto {point['id']}")
    for name, spec in dense.items():
        values = vector[name]
        if not isinstance(values, list) or len(values) != spec["size"]:
            raise RuntimeError(f"Dimensão densa inválida em {point['id']}/{name}")
        arr = np.asarray(values, dtype=np.float64)
        if not np.isfinite(arr).all() or np.linalg.norm(arr) <= 0:
            raise RuntimeError(f"Vetor denso inválido em {point['id']}/{name}")
    for name in sparse:
        values = vector[name]
        if not isinstance(values, dict):
            raise RuntimeError(f"Vetor esparso inválido em {point['id']}/{name}")
        indices, weights = values.get("indices"), values.get("values")
        if (not isinstance(indices, list) or not isinstance(weights, list)
                or not indices or len(indices) != len(weights)
                or any(not isinstance(index, int) or index < 0 for index in indices)
                or len(set(indices)) != len(indices)
                or not np.isfinite(np.asarray(weights, dtype=np.float64)).all()):
            raise RuntimeError(f"Vetor esparso inválido em {point['id']}/{name}")


def validate_source(points: list[dict], mapping: dict[str, int], manifest: dict, dense: dict, sparse: dict) -> dict[int, list[dict]]:
    if len(points) != 1290 or sum(point["id"] == 0 for point in points) != 1:
        raise RuntimeError("Esperados 1290 pontos, incluindo exatamente um controle ID 0")
    partitions: dict[int, list[dict]] = defaultdict(list)
    per_doc: dict[str, list[int]] = defaultdict(list)
    totals: dict[str, set[int]] = defaultdict(set)
    for point in points:
        if point["id"] == 0:
            if (point.get("payload") or {}).get("document_id") is not None:
                raise RuntimeError("Ponto de controle parece representar documento")
            continue
        try:
            uuid.UUID(str(point["id"]))
        except ValueError as exc:
            raise RuntimeError(f"ID de chunk inválido: {point['id']}") from exc
        payload = point.get("payload")
        if not isinstance(payload, dict):
            raise RuntimeError(f"Payload ausente em {point['id']}")
        doc_id = str(payload.get("document_id"))
        if doc_id not in mapping:
            raise RuntimeError(f"Chunk sem atribuição de cluster: {doc_id}")
        row = manifest[doc_id]
        for field, expected in (
            ("sha256", row["sha256"]), ("file_path", row["arquivo"]),
            ("proposicao", row["proposicao"]), ("tema_coleta", row["tema_coleta"]),
        ):
            if payload.get(field) != expected:
                raise RuntimeError(f"Payload/manifesto divergentes em {point['id']}/{field}")
        content = payload.get("content")
        if (not isinstance(content, str) or not content.strip()
                or hashlib.sha256(content.encode("utf-8")).hexdigest() != payload.get("content_sha256")):
            raise RuntimeError(f"Texto ou hash de conteúdo inválido em {point['id']}")
        index, total, page = payload.get("chunk_index"), payload.get("total_chunks"), payload.get("page_number")
        if (not isinstance(index, int) or not isinstance(total, int) or not isinstance(page, int)
                or index < 0 or total < 1 or index >= total or page < 1):
            raise RuntimeError(f"Índice/página de chunk inválido em {point['id']}")
        validate_vector(point, dense, sparse)
        per_doc[doc_id].append(index)
        totals[doc_id].add(total)
        partitions[mapping[doc_id]].append(point)
    if len(per_doc) != 120 or sum(map(len, partitions.values())) != 1289:
        raise RuntimeError("Os 1289 chunks não cobrem exatamente 120 documentos")
    for doc_id, indices in per_doc.items():
        if len(totals[doc_id]) != 1 or sorted(indices) != list(range(len(indices))) or totals[doc_id] != {len(indices)}:
            raise RuntimeError(f"Chunks incompletos ou duplicados no documento {doc_id}")
    for cluster, (_, _, expected_docs) in DESTINATIONS.items():
        docs = {str(point["payload"]["document_id"]) for point in partitions[cluster]}
        if len(docs) != expected_docs:
            raise RuntimeError(f"Documentos incompletos no cluster {cluster}")
    return partitions


def expected_point(source_point: dict, cluster: int) -> dict:
    payload = dict(source_point["payload"])
    payload.update({
        "cluster_id": cluster,
        "cluster_metodo": CLUSTER_METHOD,
        "cluster_tema_interpretado": DESTINATIONS[cluster][1],
    })
    return {"id": source_point["id"], "vector": source_point["vector"], "payload": payload}


def compare_vectors(expected: dict, actual: dict, point_id: str) -> None:
    if set(expected) != set(actual):
        raise RuntimeError(f"Vetores divergentes no destino: {point_id}")
    for name, values in expected.items():
        if isinstance(values, list):
            if not np.allclose(values, actual[name], rtol=1e-6, atol=1e-7):
                raise RuntimeError(f"Vetor denso divergente no destino: {point_id}/{name}")
        else:
            exp = sorted(zip(values["indices"], values["values"]))
            got = sorted(zip(actual[name]["indices"], actual[name]["values"]))
            if ([item[0] for item in exp] != [item[0] for item in got]
                    or not np.allclose([item[1] for item in exp], [item[1] for item in got], rtol=1e-6, atol=1e-7)):
                raise RuntimeError(f"Vetor esparso divergente no destino: {point_id}/{name}")


def existing_and_missing(session: requests.Session, name: str, expected: list[dict], dense: dict, sparse: dict) -> list[dict]:
    info = collection_info(session, name)
    if vector_schema(info) != (dense, sparse):
        raise RuntimeError(f"Collection preexistente com esquema divergente: {name}")
    found = scroll_all(session, name)
    planned = {str(point["id"]): point for point in expected}
    for point in found:
        key = str(point["id"])
        if key not in planned or point.get("payload") != planned[key]["payload"]:
            raise RuntimeError(f"Collection preexistente com ponto/payload divergente: {name}/{key}")
        compare_vectors(planned[key]["vector"], point["vector"], key)
    found_ids = {str(point["id"]) for point in found}
    return [point for point in expected if str(point["id"]) not in found_ids]


def write_report(partitions: dict[int, list[dict]], source_digest: str, counts: dict[int, int], schema: tuple[dict, dict]) -> None:
    lines = [
        "# Materialização dos clusters no Qdrant\n",
        "Coleção de origem: `pln_legislacao_corpus`, lida sem operações de escrita. "
        "As quatro coleções abaixo foram criadas ou conferidas a partir dos chunks já armazenados; "
        "nenhum embedding foi gerado. O ponto de controle ID `0` foi excluído.\n",
        "| Collection | PDFs | Pontos/chunks |",
        "|---|---:|---:|",
    ]
    for cluster, (name, _, expected_docs) in DESTINATIONS.items():
        lines.append(f"| `{name}` | {expected_docs} | {counts[cluster]} |")
    lines.extend([
        f"| **Total** | **120** | **{sum(counts.values())}** |\n",
        "## Procedimento e validação\n",
        "A atribuição por `document_id` veio de `atribuicoes_documentos.csv` (K-Means "
        "exploratório, `k=4`, seed `20261018`, `n_init=20`). Todos os 120 IDs coincidiram com "
        "a ordem dos vetores documentais e o manifesto; todos os 1.289 chunks da origem "
        "foram atribuídos uma só vez. A configuração vetorial foi copiada do "
        "esquema real da origem: `" + json.dumps(
            {"vectors": schema[0], "sparse_vectors": schema[1]},
            ensure_ascii=False, sort_keys=True,
        ) + "`. "
        "Após a escrita, cada ponto foi relido: IDs, textos e payloads originais coincidiram "
        "exatamente; vetores densos/esparsos coincidiram dentro de `rtol=1e-6, atol=1e-7` "
        "(o Qdrant pode renormalizar vetores cosseno). A origem manteve 1.290 pontos e "
        f"fingerprint SHA-256 `{source_digest}` antes/depois.\n",
        "Os campos adicionais `cluster_id`, `cluster_metodo` e `cluster_tema_interpretado` "
        "são **resultados analíticos exploratórios**. Eles não substituem `tema_coleta`, "
        "`tema_oficial` nem `temas_oficiais`. Os nomes temáticos das collections são "
        "interpretações para apresentação, não categorias validadas.\n",
        "## Compatibilidade e limite\n",
        "O Qdrant permite consultar diretamente as novas collections. A busca densa do backend "
        "do template consulta o ponto de metadados ID `0` para identificar o modelo; por "
        "exigência desta etapa, esse ponto não foi copiado. Assim, não se presume que a "
        "busca densa do backend funcione nelas sem adaptação futura. A collection original "
        "permanece disponível para os fluxos existentes.\n",
        "Reprodução: `.venv/bin/python scripts/materializar_clusters_qdrant.py --dry-run` "
        "e, após inspeção, `.venv/bin/python scripts/materializar_clusters_qdrant.py --apply`. "
        "A prévia verifica conflitos nas collections existentes; a execução só acrescenta "
        "pontos ausentes quando todos os pontos já existentes coincidem com o esperado.\n",
    ])
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Valida e mostra o plano, sem escrita")
    mode.add_argument("--apply", action="store_true", help="Cria/retoma collections após preflight integral")
    args = parser.parse_args()
    mapping, manifest, _ = validate_assignments()
    session = requests.Session()
    session.headers["api-key"] = read_key()
    source_info = collection_info(session, SOURCE)
    dense, sparse = vector_schema(source_info)
    source_count = count_exact(session, SOURCE)
    if source_count != 1290:
        raise RuntimeError(f"Coleção original com {source_count} pontos; esperados 1290")
    source_points = scroll_all(session, SOURCE)
    partitions = validate_source(source_points, mapping, manifest, dense, sparse)
    source_digest = fingerprint(source_points)
    all_names = {item["name"] for item in qdrant(session, "GET", "/collections")["collections"]}
    expected = {cluster: [expected_point(point, cluster) for point in partitions[cluster]] for cluster in DESTINATIONS}
    missing = {}
    for cluster, (name, _, _) in DESTINATIONS.items():
        missing[cluster] = (
            existing_and_missing(session, name, expected[cluster], dense, sparse)
            if name in all_names else expected[cluster]
        )
    print(f"Preflight OK: 120 PDFs, 1289 chunks; origem 1290 pontos; SHA-256 {source_digest}")
    for cluster, (name, _, docs) in DESTINATIONS.items():
        print(f"{name}: {docs} PDFs; {len(expected[cluster])} chunks; "
              f"{len(missing[cluster])} a inserir; existente={name in all_names}")
    if args.dry_run:
        print("Dry-run concluído sem escrita no Qdrant.")
        return

    # Nenhuma coleção é escrita até todos os preflights acima terminarem.
    for cluster, (name, _, _) in DESTINATIONS.items():
        if name not in all_names:
            qdrant(session, "PUT", f"/collections/{name}", {"vectors": dense, "sparse_vectors": sparse})
            if vector_schema(collection_info(session, name)) != (dense, sparse):
                raise RuntimeError(f"Esquema criado diverge da origem: {name}")
        todo = missing[cluster]
        for start in range(0, len(todo), UPSERT_LIMIT):
            batch = todo[start : start + UPSERT_LIMIT]
            qdrant(session, "PUT", f"/collections/{name}/points?wait=true", {"points": batch})
        print(f"{name}: escrita de {len(todo)} chunks concluída")

    counts = {}
    for cluster, (name, _, docs) in DESTINATIONS.items():
        remaining = existing_and_missing(session, name, expected[cluster], dense, sparse)
        if remaining:
            raise RuntimeError(f"Validação pós-escrita encontrou {len(remaining)} chunks ausentes em {name}")
        counts[cluster] = count_exact(session, name)
        if counts[cluster] != len(expected[cluster]):
            raise RuntimeError(f"Contagem final divergente em {name}")
        actual_docs = {str(point["payload"]["document_id"]) for point in partitions[cluster]}
        if len(actual_docs) != docs:
            raise RuntimeError(f"Contagem documental divergente em {name}")
    if sum(counts.values()) != 1289:
        raise RuntimeError("Soma das quatro collections não é 1289")
    if vector_schema(collection_info(session, SOURCE)) != (dense, sparse) or count_exact(session, SOURCE) != 1290:
        raise RuntimeError("Esquema/contagem da origem mudou")
    if fingerprint(scroll_all(session, SOURCE)) != source_digest:
        raise RuntimeError("Pontos da coleção original mudaram durante a operação")
    write_report(partitions, source_digest, counts, (dense, sparse))
    print("Validação final OK: 4 collections, 120 PDFs, 1289 chunks; origem inalterada.")
    print(f"Relatório: {REPORT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
