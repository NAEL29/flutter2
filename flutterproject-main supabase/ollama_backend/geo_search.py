"""Recherche intelligente : une phrase libre -> des identifiants de lieux.

Le LLM ne reçoit et ne renvoie aucune coordonnée : il choisit des identifiants.
Les coordonnées ci-dessous (les mêmes que dans lib/models/place.dart) servent
seulement à calculer les distances.
"""
import json
import math

PLACES = [
    {"id": "bibliotheque", "name": "Bibliothèque démo", "type": "étude",
     "description": "Calme, lecture, travail individuel",
     "lat": 33.586, "lon": -7.611},
    {"id": "cowork", "name": "Coworking démo", "type": "travail",
     "description": "Wi-Fi, projet, réunion",
     "lat": 33.574, "lon": -7.597},
    {"id": "impression", "name": "Impression démo", "type": "service",
     "description": "Photocopie, impression, reliure",
     "lat": 33.567, "lon": -7.615},
    {"id": "restauration", "name": "Restauration démo", "type": "repas",
     "description": "Déjeuner, pause, restauration",
     "lat": 33.578, "lon": -7.581},
    {"id": "salle", "name": "Salle de travail démo", "type": "étude",
     "description": "Révisions, groupe, travail calme",
     "lat": 33.563, "lon": -7.600},
]
PLACE_IDS = [place["id"] for place in PLACES]

# Ollama est obligé de répondre avec ce format, donc avec ces cinq ids.
ANSWER_FORMAT = {
    "type": "object",
    "properties": {
        "place_ids": {
            "type": "array",
            "items": {"type": "string", "enum": PLACE_IDS},
        }
    },
    "required": ["place_ids"],
}


def build_messages(query: str) -> list[dict]:
    catalogue = "\n".join(
        f"- {p['id']} : {p['name']} ({p['type']}) - {p['description']}"
        for p in PLACES
    )
    system = (
        "Tu choisis des lieux pour un utilisateur. Voici les seuls lieux :\n"
        f"{catalogue}\n\n"
        "Renvoie dans place_ids les identifiants des lieux qui répondent "
        "vraiment à la demande, du plus adapté au moins adapté. "
        "Ne renvoie pas un lieu sans rapport avec la demande. "
        "Ne tiens pas compte de la distance ni de la position (« à proximité », "
        "« près d'ici ») : elles sont calculées ensuite. "
        "Si aucun lieu ne convient, renvoie une liste vide : "
        '{"place_ids": []}.'
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": query},
    ]


def parse_place_ids(content: str) -> list[str]:
    """Garde seulement les identifiants connus, sans doublon."""
    found = json.loads(content)["place_ids"]
    if not isinstance(found, list):
        raise ValueError("place_ids doit être une liste")
    return [i for i in dict.fromkeys(map(str, found)) if i in PLACE_IDS]


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance à vol d'oiseau (formule de haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * 6378.137 * math.asin(math.sqrt(a))


def build_result(
    place_ids: list[str], latitude: float | None, longitude: float | None
) -> dict:
    """Réponse complète ; les lieux les plus proches d'abord si on a le GPS."""
    by_id = {place["id"]: place for place in PLACES}
    found = [dict(by_id[place_id]) for place_id in place_ids]
    if latitude is not None and longitude is not None:
        for place in found:
            place["distance_km"] = round(
                _distance_km(latitude, longitude, place["lat"], place["lon"]), 2
            )
        found.sort(key=lambda place: place["distance_km"])
    answer = (
        "Lieux trouvés : " + ", ".join(place["name"] for place in found) + "."
        if found
        else "Aucun lieu ne correspond à votre demande."
    )
    return {"place_ids": place_ids, "answer": answer, "places": found}
