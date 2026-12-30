"""Route Smart Agent à ajouter à un backend FastAPI existant.

À adapter : RAG_PATH et GEO_PATH selon les routes existantes.
L'API de chat Ollama est supposée disponible en local.
"""
import json
import os

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()
OLLAMA_URL = os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434/api/chat')
MODEL_NAME = os.getenv('MODEL_NAME', 'llama3.2')
BACKEND_URL = os.getenv('BACKEND_URL', 'http://127.0.0.1:8000')
RAG_PATH = os.getenv('RAG_PATH', '/chat')
GEO_PATH = os.getenv('GEO_PATH', '/geo-search')

class AgentRequest(BaseModel):
    question: str
    latitude: float | None = None
    longitude: float | None = None

async def choose_tool(question: str) -> str:
    prompt = (
        'Classe cette demande selon l outil pertinent. '
        'rag_search pour une question sur les documents EMSI, '
        'geo_search pour une recherche de lieu, '
        'none si aucun outil ne convient. '
        'Réponds UNIQUEMENT par un objet JSON de forme '
        '{"tool": "rag_search"}. Demande : ' + question
    )
    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(OLLAMA_URL, json={
            'model': MODEL_NAME,
            'messages': [{'role': 'user', 'content': prompt}],
            'format': 'json',
            'stream': False,
            'options': {'temperature': 0},
        })
        response.raise_for_status()
    raw = response.json()['message']['content']
    try:
        tool = json.loads(raw).get('tool', 'none')
    except (json.JSONDecodeError, AttributeError):
        tool = 'none'
    return tool if tool in {'rag_search', 'geo_search'} else 'none'

@router.post('/agent')
async def run_agent(payload: AgentRequest):
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail='Question vide')

    try:
        selected = await choose_tool(question)
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=502, detail='Ollama indisponible') from exc

    if selected == 'none':
        return {'tool_used': 'none', 'answer': 'Demande hors des outils disponibles.',
                'places': [], 'sources': []}

    if selected == 'geo_search' and (
        payload.latitude is None or payload.longitude is None
    ):
        raise HTTPException(status_code=400, detail='Position GPS requise pour GeoAssist')

    endpoint = RAG_PATH if selected == 'rag_search' else GEO_PATH
    request_body = {'question': question}
    if selected == 'geo_search':
        request_body.update({
            'latitude': payload.latitude,
            'longitude': payload.longitude,
        })

    # Adapter les URL/routes si vos deux services utilisent d'autres chemins.
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(BACKEND_URL + endpoint, json=request_body)
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=502, detail='Outil indisponible') from exc

    return {
        'tool_used': selected,
        'answer': data.get('answer', data.get('response', '')),
        'places': data.get('places', []) if selected == 'geo_search' else [],
        'sources': data.get('sources', []) if selected == 'rag_search' else [],
    }
