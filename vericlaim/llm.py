"""Sélection facultative du ton de la lettre avec Ollama local."""
import json
from urllib.error import URLError
from urllib.request import Request, urlopen


def letter_for(decision, model=None):
    subject = f"Objet : dossier {decision['claim_id']}"
    body = decision["explanation"]
    closings = {"standard": "Cordialement,", "formal": "Veuillez agréer nos salutations distinguées."}
    if not model:
        return f"{subject}\n\nMadame, Monsieur,\n\n{body}\n\n{closings['standard']}\nService sinistres VeriClaim", "template"
    payload = {
        "model": model, "stream": False,
        "prompt": f"Choisis uniquement le ton de clôture de cette lettre de sinistre : {body}",
        "format": {"type": "object", "properties": {"tone": {"enum": list(closings)}},
                   "required": ["tone"], "additionalProperties": False},
        "options": {"temperature": 0, "num_predict": 50},
    }
    request = Request("http://127.0.0.1:11434/api/generate", json.dumps(payload).encode(),
                      {"Content-Type": "application/json"})
    closing, mode = closings["standard"], "template_fallback"
    for _ in range(2):
        try:
            with urlopen(request, timeout=20) as response:
                result = json.loads(json.load(response)["response"])
            closing, mode = closings[result["tone"]], "ollama_tone"
            break
        except (URLError, OSError):
            break
        except (ValueError, KeyError, TypeError):
            continue
    return f"{subject}\n\nMadame, Monsieur,\n\n{body}\n\n{closing}\nService sinistres VeriClaim", mode
