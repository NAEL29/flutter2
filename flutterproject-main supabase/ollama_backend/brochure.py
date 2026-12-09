"""Lecture de la brochure PDF et recherche des passages utiles (RAG).

Chaque page donne plusieurs types de passages :
- "texte"         : le texte de la page, découpé en morceaux ;
- "chiffres clés" : infographies et frises, où chaque grand nombre est
                    associé au libellé écrit en petit juste à côté
                    (grâce à la position et à la taille de police) ;
- "schéma"        : les sigles entre parenthèses d'un schéma, ex. (IIR) ;
- "image"         : le texte lu par OCR dans les images de la page ;
                    une description par un modèle multimodal (llava)
                    peut s'y ajouter si EMSI_VISION=1.

La recherche est hybride :
- BM25 sur des mots sans accents et réduits à leur racine (créée et
  création donnent tous deux "cre") ;
- recherche par le sens avec les embeddings du modèle bge-m3 (Ollama),
  qui relie par exemple "villes" à "Tanger, Rabat, Casablanca".
Si bge-m3 n'est pas installé, seule la recherche BM25 est utilisée.
"""

import base64
import json
import math
import os
import re
import unicodedata
from collections import Counter
from pathlib import Path

import fitz
import httpx

DATA_DIR = Path(__file__).resolve().parent / "data"
INDEX_PATH = DATA_DIR / "index.json"
OLLAMA_URL = "http://127.0.0.1:11434"
EMBED_MODEL = "bge-m3"
VISION_CANDIDATES = ("llava", "llama3.2-vision", "moondream")
USE_VISION = os.getenv("EMSI_VISION") == "1"
CHUNK_SIZE = 900
MIN_IMAGE_SHARE = 0.04  # une image doit couvrir au moins 4 % de la page

STOP_WORDS = {
    "le", "la", "les", "de", "des", "du", "un", "une", "et", "ou", "a", "au",
    "aux", "en", "pour", "sur", "dans", "par", "est", "sont", "que", "qui",
    "quoi", "quel", "quelle", "quels", "quelles", "comment", "combien",
    "apres", "selon", "d", "l", "avec", "son", "sa", "ses", "ce", "cette",
    "ces", "il", "elle", "ne", "pas", "plus", "y", "t", "s", "on", "nous",
    "vous", "ils", "elles", "leur", "leurs", "notre", "nos", "votre", "vos",
    "lesquelles", "lesquels", "laquelle", "lequel", "ete", "etre", "avoir",
    "dont", "ont", "fait", "se", "sont", "y", "il", "presentee", "presentees",
}
SUFFIXES = ("ations", "ation", "ements", "ement", "ees", "ee", "es", "e", "s", "x")
MONTHS = {
    "janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
    "septembre", "octobre", "novembre", "decembre",
}

MIN_SIMILARITY = 0.45  # en dessous, un passage n'a pas le même sens

_passages: list[dict] = []
_vectors: list[list[float]] = []
_document_name = ""
_ocr = None


# ---------------------------------------------------------------- index file

def load_index() -> None:
    global _passages, _vectors, _document_name
    if not INDEX_PATH.exists():
        return
    saved = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    _document_name = saved.get("name", "")
    _passages = saved.get("passages", [])
    _vectors = saved.get("vectors", [])
    if len(_vectors) != len(_passages):
        _vectors = []


def status() -> dict:
    return {
        "ready": bool(_passages),
        "name": _document_name,
        "passages": len(_passages),
        "semantic_search": bool(_vectors),
    }


# ---------------------------------------------------------------- embeddings

def _embed(texts: list[str]) -> list[list[float]] | None:
    """Transforme des textes en vecteurs de sens avec bge-m3 (Ollama)."""
    vectors: list[list[float]] = []
    try:
        for start in range(0, len(texts), 16):
            response = httpx.post(
                f"{OLLAMA_URL}/api/embed",
                json={"model": EMBED_MODEL, "input": texts[start:start + 16]},
                timeout=600,
            )
            response.raise_for_status()
            vectors.extend(response.json()["embeddings"])
    except (httpx.HTTPError, KeyError, ValueError):
        return None
    return vectors


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


# ---------------------------------------------------------------- text tools

def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def _stem(word: str) -> str:
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", _fold(text))
    return [_stem(w) for w in words if w not in STOP_WORDS and len(w) > 1]


def _clean(text: str) -> str:
    lines = []
    for line in text.splitlines():
        line = line.strip()
        # en-têtes écrits en lettres espacées : "L A G R A N D E ..."
        if re.fullmatch(r"(\S ){6,}\S?.*", line) and len(line.split()) > 8:
            continue
        if line:
            lines.append(line)
    return "\n".join(lines)


def _chunks(text: str) -> list[str]:
    chunks, current = [], ""
    for line in text.splitlines():
        if current and len(current) + len(line) + 1 > CHUNK_SIZE:
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}".strip()
    if current:
        chunks.append(current)
    return chunks


# ------------------------------------------------- infographics and timelines

def _lines(page: fitz.Page) -> list[dict]:
    lines = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            text = "".join(s["text"] for s in spans).strip()
            x0, y0, x1, y1 = line["bbox"]
            lines.append({
                "text": text,
                "size": max(s["size"] for s in spans),
                "x": (x0 + x1) / 2,
                "y": (y0 + y1) / 2,
                "box": (x0, y0, x1, y1),
            })
    return lines


def _key_figures(page: fitz.Page) -> str:
    """Associe chaque grand nombre au petit libellé placé à côté de lui."""
    lines = _lines(page)
    figures = [
        line for line in lines
        if re.search(r"\d", line["text"])
        and len(line["text"]) <= 10
        and line["size"] >= 9
    ]
    if not figures:
        return ""
    labels: dict[int, list[dict]] = {id(f): [] for f in figures}
    for line in lines:
        if line in figures:
            continue
        candidates = []
        for figure in figures:
            if line["size"] > figure["size"] * 0.6:
                continue
            x0, y0, x1, y1 = figure["box"]
            if not (x0 - 60 <= line["x"] <= x1 + 60):
                continue
            if not (y0 - 15 <= line["y"] <= y1 + 75):
                continue
            distance = math.hypot(line["x"] - figure["x"], line["y"] - figure["y"])
            candidates.append((distance, figure))
        if candidates:
            labels[id(min(candidates, key=lambda c: c[0])[1])].append(line)
    rows = []
    for figure in sorted(figures, key=lambda f: (f["box"][1], f["box"][0])):
        found = sorted(labels[id(figure)], key=lambda l: (l["box"][1], l["box"][0]))
        if not found:
            continue
        before = [l["text"] for l in found if l["y"] < figure["box"][1] + 8]
        after = [l["text"] for l in found if l["y"] >= figure["box"][1] + 8]
        # frise : "1986" puis "AVRIL" en dessous devient "AVRIL 1986"
        if after and _fold(after[0]).rstrip(" :") in MONTHS:
            before.append(after.pop(0))
            value = " ".join(before[:-1] + [before[-1], figure["text"]])
        else:
            value = " ".join(before + [figure["text"]])
        rows.append(f"- {value} : {' '.join(after)}")
    if len(rows) < 2:
        return ""
    return "Chiffres clés et dates (infographie / frise) :\n" + "\n".join(rows)


# ---------------------------------------------------------------- diagrams

def _diagram(page: fitz.Page) -> str:
    """Repère un schéma qui présente des filières sous forme de sigles."""
    names: dict[str, str] = {}
    lines = sorted(_lines(page), key=lambda l: l["box"][1])
    for index, line in enumerate(lines):
        match = re.search(r"\(([A-Z]{2,5})\)", line["text"])
        if not match or match.group(1) in names:
            continue
        # le nom complet est écrit sur les lignes juste au-dessus du sigle
        parts = [line["text"][: match.start()].strip()]
        top = line["box"][1]
        for above in reversed(lines[:index]):
            if abs(above["x"] - line["x"]) > 30 or "(" in above["text"]:
                continue
            if 0 < top - above["box"][1] <= line["size"] * 1.6:
                parts.insert(0, above["text"])
                top = above["box"][1]
        name = " ".join(p for p in parts if p).strip(" ,-")
        names[match.group(1)] = name.title() if name else match.group(1)
    if len(names) < 3:
        return ""
    listing = "\n".join(f"- {code} : {name}" for code, name in names.items())
    return (
        f"Schéma des formations : {len(names)} filières principales "
        f"({', '.join(names)}).\n{listing}"
    )


# ---------------------------------------------------------------- images

def _ocr_engine():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    return _ocr


def _read_images(page: fitz.Page) -> str:
    """Lit par OCR le texte écrit à l'intérieur des grandes images."""
    page_area = page.rect.width * page.rect.height
    texts = []
    for image in page.get_images(full=True):
        for rect in page.get_image_rects(image[0]):
            if rect.width * rect.height < page_area * MIN_IMAGE_SHARE:
                continue
            png = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=rect).tobytes("png")
            result, _ = _ocr_engine()(png, box_thresh=0.3, unclip_ratio=2.0, text_score=0.3)
            words = [item[1] for item in (result or []) if len(item[1].strip()) > 1 or item[1].strip().isdigit()]
            text = " | ".join(words)
            if len(words) >= 2 and text not in texts:
                texts.append(text)
    return "\n".join(texts)


def _vision_model() -> str | None:
    try:
        response = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=5)
        response.raise_for_status()
        names = [item.get("name", "") for item in response.json().get("models", [])]
    except httpx.HTTPError:
        return None
    for candidate in VISION_CANDIDATES:
        if any(name == candidate or name.startswith(f"{candidate}:") for name in names):
            return candidate
    return None


def _describe_page(page: fitz.Page) -> str:
    """Description par un modèle multimodal (lent sur CPU, désactivé par défaut)."""
    model = _vision_model()
    if model is None:
        return ""
    png = page.get_pixmap(matrix=fitz.Matrix(1.2, 1.2), alpha=False).tobytes("png")
    payload = {
        "model": model,
        "messages": [{
            "role": "user",
            "content": "Décris cette image en français. Relève les chiffres et les libellés visibles.",
            "images": [base64.b64encode(png).decode("ascii")],
        }],
        "stream": False,
    }
    try:
        response = httpx.post(f"{OLLAMA_URL}/api/chat", json=payload, timeout=600)
        response.raise_for_status()
        return response.json()["message"]["content"].strip()
    except (httpx.HTTPError, KeyError, ValueError):
        return ""


# ---------------------------------------------------------------- indexing

def index_pdf(data: bytes, filename: str) -> dict:
    global _passages, _vectors, _document_name
    document = fitz.open(stream=data, filetype="pdf")
    passages: list[dict] = []

    def add(number: int, kind: str, content: str) -> None:
        if content.strip():
            passages.append({"page": number, "kind": kind, "content": content.strip()})

    for number, page in enumerate(document, start=1):
        text = _clean(page.get_text("text"))
        for chunk in _chunks(text):
            add(number, "texte", chunk)
        add(number, "chiffres clés", _key_figures(page))
        add(number, "schéma", _diagram(page))
        try:
            for table in page.find_tables().tables:
                add(number, "tableau", table.to_markdown())
        except Exception:
            pass
        image_text = _read_images(page)
        if USE_VISION and (image_text or page.get_images()):
            description = _describe_page(page)
            if description:
                image_text = f"{image_text}\nDescription : {description}".strip()
        add(number, "image", f"Texte lu dans les images (OCR) :\n{image_text}" if image_text else "")
    document.close()

    vectors = _embed([p["content"][:2000] for p in passages]) or []
    _passages = passages
    _vectors = vectors
    _document_name = filename
    DATA_DIR.mkdir(exist_ok=True)
    INDEX_PATH.write_text(
        json.dumps(
            {"name": filename, "passages": passages, "vectors": vectors},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return status()


# ---------------------------------------------------------------- search

def relevant_passages(question: str, limit: int = 4) -> list[dict]:
    if not _passages:
        return []
    query = set(_tokens(question))

    documents = [Counter(_tokens(p["content"])) for p in _passages]
    count = len(documents)
    average = sum(sum(d.values()) for d in documents) / count or 1
    frequency = Counter(word for d in documents for word in d)

    # 1) score par mots-clés (BM25)
    keyword = []
    for words in documents:
        length = sum(words.values())
        score = 0.0
        for word in query & words.keys():
            idf = math.log(1 + (count - frequency[word] + 0.5) / (frequency[word] + 0.5))
            tf = words[word]
            score += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length / average))
        keyword.append(score)
    top_keyword = max(keyword) or 1.0

    # 2) score par le sens (embeddings bge-m3)
    meaning = [0.0] * count
    question_vector = _embed([question]) if _vectors else None
    if question_vector:
        similarities = [_cosine(question_vector[0], v) for v in _vectors]
        best = max(similarities)
        if best >= MIN_SIMILARITY:
            floor = sorted(similarities)[count // 2]  # la moitié la moins proche compte 0
            meaning = [max(0.0, (s - floor) / ((best - floor) or 1.0)) for s in similarities]

    ranked = []
    for passage, kw, mn in zip(_passages, keyword, meaning):
        score = 0.5 * kw / top_keyword + 0.5 * mn if question_vector else kw
        if score <= 0:
            continue
        ranked.append((score, passage))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [passage for _, passage in ranked[:limit]]


def build_prompt(question: str, passages: list[dict]) -> str:
    if not passages:
        return (
            "Aucun passage de la brochure EMSI ne correspond à la question. "
            "Réponds brièvement en français que l'information n'a pas été "
            "trouvée dans la brochure.\n\n"
            f"Question : {question}"
        )
    context = "\n\n".join(
        f"[Page {item['page']} — {item['kind']}]\n{item['content']}"
        for item in passages
    )
    return (
        "Tu es l'assistant de l'EMSI. Réponds en français, de façon courte et "
        "précise, uniquement à partir des extraits de la brochure ci-dessous. "
        "Dans les extraits « chiffres clés », chaque ligne associe un nombre "
        "à son libellé : « - 19 : CAMPUS » veut dire 19 campus. "
        "Reprends les détails exacts des extraits (nombres, villes, noms "
        "complets). Pour une date, donne le mois et l'année s'ils figurent "
        "dans l'extrait (« AVRIL 1986 » → « en avril 1986 »). "
        "Indique le numéro de page de l'information. "
        "N'invente aucun chiffre absent des extraits.\n\n"
        f"Extraits :\n{context}\n\n"
        f"Question : {question}"
    )


def source_labels(passages: list[dict]) -> list[str]:
    labels = []
    for item in passages:
        label = f"Page {item['page']} — {item['kind']}"
        if label not in labels:
            labels.append(label)
    return labels
