import json
from pathlib import Path

import requests


# ============================================================
# Configuratie
# ============================================================

ODATA_BASE_URL = "https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0"

DOCUMENTSOORT = "Inbreng verslag schriftelijk overleg"

# Voor de diagnostische test bewust klein houden.
MAX_INBRENGEN = 20

OUTPUT_PATH = Path("data/inbrengen.json")

TIMEOUT = 30


# ============================================================
# Algemene OData-helper
# ============================================================

def odata_get(endpoint, params=None):
    """
    Voert een GET-request uit op de OData API van de Tweede Kamer
    en geeft de JSON-response terug.
    """
    url = f"{ODATA_BASE_URL}/{endpoint}"

    response = requests.get(
        url,
        params=params,
        timeout=TIMEOUT,
    )

    response.raise_for_status()

    return response.json()


# ============================================================
# Inbrengen ophalen
# ============================================================

def get_inbrengen():
    """
    Haalt de meest recente documenten op van het type
    'Inbreng verslag schriftelijk overleg'.
    """

    params = {
        "$filter": (
            f"Soort eq '{DOCUMENTSOORT}' "
            "and Verwijderd eq false"
        ),
        "$orderby": "Datum desc",
        "$top": MAX_INBRENGEN,
    }

    data = odata_get("Document", params=params)

  
