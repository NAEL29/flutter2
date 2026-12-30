from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import AliasChoices, BaseModel, Field
import httpx

import brochure
import geo_search
from agent_router import router as agent_router

app = FastAPI(title="Chatbot EMSI")
app.include_router(agent_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

MODEL_NAME = "llama3.2"
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"


class ChatRequest(BaseModel):
    question: str


class GeoSearchRequest(BaseModel):
    # Smart GeoAssist envoie « query », agent_router.py envoie « question »
    query: str = Field(validation_alias=AliasChoices("query", "question"))
    latitude: float | None = None
    longitude: float | None = None


@app.on_event("startup")
def startup() -> None:
    brochure.load_index()


@app.get("/")
def home():
    return {"message": "FastAPI fonctionne !", "brochure": brochure.status()}


@app.get("/brochure")
def brochure_status():
    return brochure.status()


@app.post("/brochure")
async def upload_brochure(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Choisis un fichier PDF.")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Le fichier PDF est vide.")
    try:
        return brochure.index_pdf(data, file.filename)
    except Exception as error:
        raise HTTPException(
            status_code=400,
            detail=f"Impossible de lire ce PDF : {error}",
        ) from error


@app.post("/chat")
async def chat(request: ChatRequest):
    question = request.question.strip()
    if not question:
        raise HTTPException(
            status_code=400,
            detail="La question ne doit pas être vide",
        )
    if not brochure.status()["ready"]:
        raise HTTPException(
            status_code=400,
            detail="Charge d'abord la brochure EMSI.",
        )

    passages = brochure.relevant_passages(question)
    payload = {
        "model": MODEL_NAME,
        "messages": [
            {"role": "user", "content": brochure.build_prompt(question, passages)},
        ],
        "stream": False,
        # température 0 : toujours la même réponse, la plus fidèle aux extraits
        "options": {"temperature": 0},
    }
    try:
        async with httpx.AsyncClient(timeout=180.0) as client:
            response = await client.post(OLLAMA_URL, json=payload)
            response.raise_for_status()
            data = response.json()
            answer = data["message"]["content"]
    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Erreur Ollama : {error}",
        ) from error
    except (KeyError, ValueError) as error:
        raise HTTPException(
            status_code=502,
            detail="Réponse Ollama invalide",
        ) from error

    return {"answer": answer, "sources": brochure.source_labels(passages)}


@app.post("/geo-search")
async def geo_search_places(request: GeoSearchRequest):
    query = request.query.strip()
    if not query:
        raise HTTPException(
            status_code=400,
            detail="La recherche ne doit pas être vide",
        )
    payload = {
        "model": MODEL_NAME,
        "messages": geo_search.build_messages(query),
        "stream": False,
        "format": geo_search.ANSWER_FORMAT,
        "options": {"temperature": 0},
    }
    try:
        # plus court que les 60 s de Flutter, pour renvoyer une erreur claire
        async with httpx.AsyncClient(timeout=50.0) as client:
            response = await client.post(OLLAMA_URL, json=payload)
            response.raise_for_status()
            content = response.json()["message"]["content"]
        return geo_search.build_result(
            geo_search.parse_place_ids(content), request.latitude, request.longitude
        )
    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Erreur Ollama : {error}",
        ) from error
    except (KeyError, TypeError, ValueError) as error:
        raise HTTPException(
            status_code=502,
            detail="Réponse Ollama invalide",
        ) from error
