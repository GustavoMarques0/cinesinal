"""Servidor local e motor de recomendação do CineSinal."""
from __future__ import annotations

import json
import base64
import math
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request
import shutil
import subprocess
import html
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
def tmdb_api_key() -> str:
    """Aceita os nomes usados na documentação e na configuração pessoal do Windows."""
    return (os.environ.get("API_TMDB_KEY") or os.environ.get("TMDB_API_KEY") or "").strip()


def consultar_json(url: str) -> dict:
    """Faz uma consulta HTTP; no Windows, usa a rede do PowerShell se o TLS do Python falhar."""
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception:
        powershell = (shutil.which("powershell.exe") or shutil.which("pwsh.exe") or shutil.which("pwsh")) if os.name == "nt" else None
        if not powershell:
            raise
        # A URL com a chave vai no ambiente do processo filho, nunca na linha de comando.
        env = os.environ.copy()
        env["CINESINAL_TMDB_URL"] = url
        script = (
            "$ErrorActionPreference='Stop'; "
            "try { $data=Invoke-RestMethod -Uri $env:CINESINAL_TMDB_URL -TimeoutSec 12; "
            "$json=ConvertTo-Json -InputObject $data -Depth 50 -Compress; "
            "[Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($json)) } catch { exit 1 }"
        )
        result = subprocess.run(
            [powershell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
            env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=18,
        )
        if result.returncode:
            raise RuntimeError("A consulta ao catálogo externo falhou.")
        raw = base64.b64decode(result.stdout.strip())
        return json.loads(raw.decode("utf-8"))


def consultar_json_com_retentativas(url: str) -> dict:
    """Repete chamadas ao catálogo quando a conexão falha de forma transitória."""
    for tentativa in range(3):
        try:
            return consultar_json(url)
        except Exception:
            if tentativa == 2:
                raise
            time.sleep(0.35 * (tentativa + 1))

def carregar_configuracao_local() -> None:
    """Lê segredos opcionais do .env deste projeto sem sobrescrever o ambiente."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name, value = name.strip(), value.strip().strip("\"'")
        if name in {"TMDB_API_KEY", "API_TMDB_KEY"} and value:
            os.environ.setdefault(name, value)

carregar_configuracao_local()
CATALOG = json.loads((ROOT / "catalogo.json").read_text(encoding="utf-8"))
TMDB_GENRES = {
    28: "Ação", 12: "Aventura", 16: "Animação", 35: "Comédia", 80: "Crime",
    99: "Documentário", 18: "Drama", 10751: "Família", 14: "Fantasia",
    36: "História", 27: "Terror", 10402: "Música", 9648: "Mistério",
    10749: "Romance", 878: "Ficção científica", 10770: "Cinema TV",
    53: "Suspense", 10752: "Guerra", 37: "Faroeste", 10759: "Ação e aventura",
    10762: "Infantil", 10763: "Notícias", 10764: "Reality", 10765: "Ficção científica e fantasia",
    10766: "Novela", 10767: "Talk show", 10768: "Guerra e política",
}
TMDB_IDS = {name.casefold(): ident for ident, name in TMDB_GENRES.items()}
PAISES = {"US": "Estados Unidos", "BR": "Brasil", "GB": "Reino Unido", "KR": "Coreia do Sul", "JP": "Japão", "FR": "França", "IN": "Índia", "ES": "Espanha", "DE": "Alemanha", "CA": "Canadá", "IT": "Itália", "MX": "México", "AU": "Austrália", "CN": "China", "AR": "Argentina"}
STREAMING_PROVIDERS = {"netflix": {"id": "8", "nome": "Netflix"}}
IDIOMAS = {"en": "Inglês", "pt": "Português", "ko": "Coreano", "ja": "Japonês", "fr": "Francês", "es": "Espanhol", "hi": "Hindi", "de": "Alemão", "it": "Italiano", "zh": "Chinês", "ar": "Árabe", "ru": "Russo", "th": "Tailandês", "tr": "Turco", "sv": "Sueco", "da": "Dinamarquês", "no": "Norueguês", "nl": "Holandês", "pl": "Polonês", "fa": "Persa"}
SAMPLE_COUNTRIES = {1: "US", 2: "US", 3: "KR", 4: "FR", 5: "US", 6: "US", 7: "US", 8: "US", 9: "DE", 10: "US", 11: "US", 12: "BR"}
SAMPLE_LANGUAGES = {1: "en", 2: "en", 3: "ko", 4: "fr", 5: "en", 6: "en", 7: "en", 8: "en", 9: "de", 10: "en", 11: "en", 12: "pt"}
for _item in CATALOG:
    _item["paises"] = [SAMPLE_COUNTRIES.get(_item["id"], "US")]
    _item["pais_nome"] = PAISES[_item["paises"][0]]
    _item["idioma_original"] = SAMPLE_LANGUAGES.get(_item["id"], "en")
    _item["idioma_nome"] = IDIOMAS[_item["idioma_original"]]
    _item["pais_opcoes"] = [{"codigo": _item["paises"][0], "nome": _item["pais_nome"]}]
STOP_WORDS = {"para", "como", "mais", "menos", "muito", "muita", "quero", "queria", "filme", "filmes", "serie", "série", "uma", "uns", "umas", "com", "sem", "que", "por", "dos", "das", "aos", "nas", "nos", "sobre", "algo", "pode", "ser", "assistir", "gostei", "gosto", "tipo", "estilo", "tenha", "tem", "esteja", "estejam", "sao", "são", "mais", "bem", "me", "um", "uma", "de", "do", "da", "e", "ou", "no", "na", "ao", "em", "eu"}
SINONIMOS = {
    "mistério": ["segredo", "enigmas", "investigação", "mistério"], "misterio": ["segredo", "enigmas", "investigação", "mistério"],
    "suspense": ["tensão", "mistério", "segredo", "perigo"], "leve": ["comédia", "humor", "otimismo", "romance"],
    "engraçado": ["humor", "comédia", "divertido"], "engracado": ["humor", "comedia", "divertido"], "emocionante": ["drama", "aventura", "afeto", "família"],
    "espaço": ["espacial", "planeta", "alienígena", "universo"], "espaco": ["espacial", "planeta", "alienígena", "universo"],
    "inteligente": ["complexo", "mistério", "enigmas", "mente"], "reviravolta": ["surpresa", "segredo", "inesperado"],
    "romântico": ["romance", "amor", "relacionamento"], "romantico": ["romance", "amor", "relacionamento"],
    "sombrio": ["terror", "suspense", "ameaça", "noite"], "assustador": ["terror", "medo", "suspense"],
    "ação": ["aventura", "luta", "perseguição"], "acao": ["aventura", "luta", "perseguicao"],
    "família": ["família", "filha", "pai", "mãe", "afeto"], "familia": ["familia", "filha", "pai", "mae", "afeto"],
}
_cache = {"at": 0, "catalog": []}
_person_credit_cache = {}
_tvmaze_cache = {"at": 0, "catalog": []}
_trending_cache = {"at": 0, "items": []}
_api_problem = ""
TVMAZE_GENRES = {"Action": "Ação", "Adventure": "Aventura", "Animation": "Animação", "Anime": "Animação",
    "Comedy": "Comédia", "Crime": "Crime", "Drama": "Drama", "Family": "Família", "Fantasy": "Fantasia",
    "History": "História", "Horror": "Terror", "Music": "Música", "Mystery": "Mistério", "Romance": "Romance",
    "Science-Fiction": "Ficção científica", "Thriller": "Suspense", "War": "Guerra", "Western": "Faroeste",
    "Children": "Infantil", "Sports": "Esporte", "Supernatural": "Fantasia"}


def buscar_tmdb(endpoint: str, params: dict) -> list[dict]:
    """Consulta o catálogo TMDB; a chave fica no servidor, nunca na página."""
    key = tmdb_api_key()
    if not key:
        return []
    query = urllib.parse.urlencode({**params, "api_key": key, "language": "pt-BR", "include_adult": "false"})
    payload = consultar_json_com_retentativas(f"https://api.themoviedb.org/3/{endpoint}?{query}")
    output = []
    for item in payload.get("results", []):
        is_tv = endpoint.endswith("tv") or "/tv/" in f"/{endpoint.strip('/')}/"
        if item.get("adult"):
            continue
        date = item.get("first_air_date" if is_tv else "release_date") or ""
        tv_aliases = {10765: "Ficção científica", 10759: "Aventura", 9648: "Suspense"}
        genres = [tv_aliases.get(g, TMDB_GENRES[g]) for g in item.get("genre_ids", []) if g in TMDB_GENRES]
        countries = item.get("origin_country") or [c.get("iso_3166_1") for c in item.get("production_countries", []) if c.get("iso_3166_1")]
        if not countries and params.get("with_origin_country"):
            countries = [params["with_origin_country"]]
        poster = item.get("poster_path")
        output.append({
            "id": f"tmdb-{item['id']}", "titulo": item.get("name" if is_tv else "title", "Sem título"),
            "ano": int(date[:4]) if len(date) >= 4 and date[:4].isdigit() else None,
            "tipo": "Série" if is_tv else "Filme", "generos": genres,
            "avaliacao": round(float(item.get("vote_average", 0)), 1), "votos": int(item.get("vote_count", 0)),
            "sinopse": item.get("overview") or "Sinopse ainda não disponível em português.",
            "temas": [], "poster": f"https://image.tmdb.org/t/p/w500{poster}" if poster else "",
            "backdrop": f"https://image.tmdb.org/t/p/w1280{item['backdrop_path']}" if item.get("backdrop_path") else "",
            "paises": countries, "pais_nome": ", ".join(PAISES.get(code, code) for code in countries),
            "idioma_original": item.get("original_language", ""),
            "idioma_nome": IDIOMAS.get(item.get("original_language", ""), item.get("original_language", "").upper()),
            "pais_opcoes": [{"codigo": code, "nome": PAISES.get(code, code)} for code in countries],
            "popularidade": float(item.get("popularity", 0)),
        })
    return output


def tmdb_json(endpoint: str, params: dict) -> dict:
    """Chamada autenticada ao TMDB para endpoints além do Discover."""
    key = tmdb_api_key()
    if not key:
        return {}
    query = urllib.parse.urlencode({**params, "api_key": key, "language": "pt-BR", "include_adult": "false"})
    return consultar_json_com_retentativas(f"https://api.themoviedb.org/3/{endpoint}?{query}")


def buscar_creditos_pessoa(nome: str, tipo: str = "Todos", direcao: bool = False) -> list[dict]:
    """Recupera créditos de atuação, recorrendo ao filtro de elenco do TMDB se preciso."""
    cache_key = (normalizar(nome), tipo, bool(direcao))
    cached = _person_credit_cache.get(cache_key)
    if cached and time.time() - cached[0] < 1800:
        return list(cached[1])
    people = tmdb_json("search/person", {"query": nome, "page": 1}).get("results", [])
    if not people:
        return []
    wanted = normalizar(nome)
    person = max(people, key=lambda p: (normalizar(p.get("name", "")) == wanted, p.get("popularity", 0)))
    credits = []
    kinds = ("movie", "tv") if tipo == "Todos" else (("movie",) if tipo == "Filme" else ("tv",))
    for kind in kinds:
        try:
            resposta = tmdb_json(f"person/{person['id']}/{kind}_credits", {})
            cast = ([p for p in resposta.get("crew", []) if p.get("job") == "Director"]
                    if direcao else resposta.get("cast", []))
        except Exception:
            cast = []
        if cast:
            credits.extend((kind, item) for item in cast)
            continue
        # Alguns proxies interrompem a resposta grande de movie_credits. O
        # Discover retorna os mesmos títulos com pôster/sinopse usando o id no elenco.
        for page in range(1, 6 if kind == "movie" and not direcao else 1):
            try:
                found = tmdb_json(f"discover/{kind}", {
                    "with_cast": person["id"], "sort_by": "popularity.desc", "page": page,
                }).get("results", [])
            except Exception:
                break
            credits.extend((kind, item) for item in found)
            if len(found) < 20:
                break
    credits.sort(key=lambda pair: (float(pair[1].get("popularity", 0)), int(pair[1].get("vote_count", 0))), reverse=True)
    seen = set()
    results = []
    for kind, item in credits:
        ident = item.get("id")
        key = (kind, ident)
        if not ident or key in seen or item.get("adult"):
            continue
        seen.add(key)
        # Os créditos já contêm poster, sinopse, ano, gêneros e popularidade;
        # evitar uma chamada adicional ao TMDB para cada título acelera a busca.
        results.append(buscar_tmdb_item(item, kind == "tv"))
        if len(results) >= 100:
            break
    if results:
        if len(_person_credit_cache) >= 100:
            oldest = min(_person_credit_cache, key=lambda cached_name: _person_credit_cache[cached_name][0])
            _person_credit_cache.pop(oldest, None)
        _person_credit_cache[cache_key] = (time.time(), results)
    return results


def buscar_tmdb_item(item: dict, is_tv: bool) -> dict:
    date = item.get("first_air_date" if is_tv else "release_date") or ""
    aliases = {10765: "Ficção científica", 10759: "Aventura", 9648: "Suspense"}
    genres = [g.get("name") for g in item.get("genres", []) if isinstance(g, dict) and g.get("name")]
    if not genres:
        genres = [aliases.get(g, TMDB_GENRES[g]) for g in item.get("genre_ids", []) if g in TMDB_GENRES]
    poster = item.get("poster_path")
    countries = item.get("origin_country") or [c.get("iso_3166_1") for c in item.get("production_countries", []) if c.get("iso_3166_1")]
    return {"id": f"tmdb-{item['id']}", "titulo": item.get("name" if is_tv else "title", "Sem título"),
        "ano": int(date[:4]) if len(date) >= 4 and date[:4].isdigit() else None, "tipo": "Série" if is_tv else "Filme",
        "generos": genres, "avaliacao": round(float(item.get("vote_average", 0)), 1), "votos": int(item.get("vote_count", 0)),
        "sinopse": item.get("overview") or "Sinopse ainda não disponível em português.", "temas": [],
        "poster": f"https://image.tmdb.org/t/p/w500{poster}" if poster else "", "paises": countries,
        "pais_nome": ", ".join(PAISES.get(code, code) for code in countries), "idioma_original": item.get("original_language", ""),
        "idioma_nome": IDIOMAS.get(item.get("original_language", ""), item.get("original_language", "").upper()),
        "pais_opcoes": [{"codigo": code, "nome": PAISES.get(code, code)} for code in countries], "popularidade": float(item.get("popularity", 0))}


@lru_cache(maxsize=200)
def ficha_tmdb(kind: str, ident: int, hora: int) -> dict:
    dados = tmdb_json(f"{kind}/{ident}", {"append_to_response": "credits,watch/providers"})
    if not dados.get("id") or dados.get("adult"):
        return {}
    creditos = dados.get("credits", {})
    brasil = dados.get("watch/providers", {}).get("results", {}).get("BR", {})
    modalidades = {"flatrate": "Assinatura", "free": "Grátis", "ads": "Com anúncios", "rent": "Aluguel", "buy": "Compra"}
    ofertas = {nome: list(dict.fromkeys(p["provider_name"] for p in brasil.get(chave, []) if p.get("provider_name")))
               for chave, nome in modalidades.items() if brasil.get(chave)}
    autores = (dados.get("created_by", []) if kind == "tv" else
               [p for p in creditos.get("crew", []) if p.get("job") == "Director"])
    return {"elenco": [p["name"] for p in creditos.get("cast", [])[:6] if p.get("name")],
            "autoria": [p["name"] for p in autores if p.get("name")],
            "duracao": dados.get("runtime"), "temporadas": dados.get("number_of_seasons"),
            "ofertas": ofertas, "link": brasil.get("link", "")}


def interpretar_pedido_local(preferencias: dict) -> dict:
    """Extrai intenção com Ollama local e conserva uma extração determinística de reserva."""
    text = str(preferencias.get("texto", "")).strip()
    intent = {"pessoas": [], "generos_obrigatorios": preferencias.get("generos", []), "tipo": "Todos",
              "termos_historia": [], "excluir": [], "periodo_desde": None, "pais": "",
              "provedor_id": "", "provedor_nome": "", "em_alta": False}
    if not text:
        return intent
    base_url = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    model = os.environ.get("OLLAMA_MODEL", "llama3.2")
    schema = {"type": "object", "properties": {"pessoas": {"type": "array", "items": {"type": "string"}},
        "generos_obrigatorios": {"type": "array", "items": {"type": "string"}}, "tipo": {"type": "string", "enum": ["Filme", "Série", "Todos"]},
        "termos_historia": {"type": "array", "items": {"type": "string"}}, "excluir": {"type": "array", "items": {"type": "string"}}},
        "required": ["pessoas", "generos_obrigatorios", "tipo", "termos_historia", "excluir"], "additionalProperties": False}
    body = {"model": model, "stream": False, "format": schema, "options": {"temperature": 0, "num_predict": 500},
        "messages": [{"role": "system", "content": "Interprete a busca inteira em português. Identifique atores, atrizes e diretores quando aparecerem em formas naturais como 'filmes com o Ryan Gosling', 'filmes do Ryan Gosling', 'séries da atriz Zendaya' ou 'obras dirigidas por Christopher Nolan'. Retorne o nome próprio sem artigos. Gêneros ligados por 'e' são todos obrigatórios. Separe gêneros, formato, época, pessoas, temas, tom e exclusões. Não invente pessoas nem restrições. Responda somente JSON."}, {"role": "user", "content": text}]}
    try:
        request = urllib.request.Request(f"{base_url}/api/chat", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
        if os.environ.get("OLLAMA_ENABLED", "true").lower() == "false":
            raise ValueError("Modo local")
        with urllib.request.urlopen(request, timeout=35) as response:
            result = json.loads(response.read().decode())
        parsed = json.loads(result.get("message", {}).get("content", "{}"))
        if isinstance(parsed, dict):
            intent.update(parsed)
    except Exception:
        # Fallback explícito para buscas comuns quando Ollama não estiver disponível.
        norm = normalizar(text)
        intent["generos_obrigatorios"] = [g for g in TMDB_IDS if normalizar(g) in norm]
        if "serie" in norm:
            intent["tipo"] = "Série"
        elif "filme" in norm or "filmes" in norm:
            intent["tipo"] = "Filme"
        # Fallback para nomes próprios mesmo quando o modelo local falha.
    # O modelo pequeno pode inventar pessoas e restrições: só aceitar nomes
    # presentes no pedido e exclusões explicitamente negadas pelo usuário.
    normalized = normalizar(text)
    # Resolve menções explícitas mesmo se a saída JSON do modelo deixou pessoas vazias.
    # Procura todas as relações, pois em "filmes de ação com Ryan Gosling" a
    # primeira preposição descreve o gênero e a segunda identifica a pessoa.
    stop = {"e", "que", "sobre", "em", "no", "na", "para", "sem", "tenha", "tenham", "seja", "sejam", "com", "mas", "por", "mais", "menos", "de", "do", "da", "dos", "das"}
    direcao = re.search(r"\b(?:dirigid[oa]s? por|diretor[ae]?|direcao de)\s+([\w-]+(?:\s+[\w-]+){0,3})", normalized)
    explicit_names = []
    if direcao:
        director_words = direcao[1].strip().split()
        end = next((i for i, word in enumerate(director_words) if normalizar(word) in stop), len(director_words))
        director_name = " ".join(director_words[:end]).strip()
        if director_name:
            explicit_names.append(director_name)
    media_context = re.search(r"\b(?:filmes?|series?|obras?|filmografia|trabalhos?)\b", text, re.I)
    if media_context:
        context = text[media_context.end():media_context.end() + 180]
        relation = re.compile(r"\b(?:de|do|da|dos|das|com)\s+(?:(?:o|a|os|as|ator|atriz|diretor|diretora)\s+)*(?P<nome>[\wÀ-ÿ]+(?:\s+[\wÀ-ÿ]+){0,3})", re.I)
        for match in relation.finditer(context):
            words = match.group("nome").strip().split()
            name = " ".join(words[:next((i for i, word in enumerate(words) if normalizar(word) in stop), len(words))])
            movie_terms = {"viagem", "viagens", "tempo", "familia", "espaco", "vinganca", "historias", "mundo", "aventuras", "robo", "robos",
                           "universo", "universos", "detetive", "detetives", "assalto", "assaltos", "roubo"}
            if len(name.split()) >= 2 and not set(normalizar(name).split()).intersection(movie_terms) and not any(normalizar(g) == normalizar(name) for g in TMDB_GENRES.values()):
                explicit_names.append(name)
    valid_people = {}
    for name in [*intent.get("pessoas", []), *explicit_names]:
        if not isinstance(name, str) or normalizar(name) not in normalized:
            continue
        person_name = re.escape(normalizar(name))
        explicit_person_context = re.search(r"\b(?:filmes?|series?|obras?|filmografia|trabalhos?)\b.{0,180}?\b(?:de|do|da|dos|das|com)\s+(?:(?:o|a|os|as|ator|atriz|diretor|diretora)\s+)*" + person_name + r"\b", normalized)
        is_director = bool(direcao and normalizar(name) in direcao[1])
        if (explicit_person_context or is_director) and not any(normalizar(g) == normalizar(name) for g in TMDB_GENRES.values()):
            valid_people.setdefault(normalizar(name), name.strip())
    intent["pessoas"] = list(valid_people.values())
    intent["diretores"] = [n for n in valid_people if direcao and n in direcao[1]]
    intent["excluir"] = [g for g in intent.get("excluir", []) if isinstance(g, str) and re.search(r"(?:sem|nao quero|evitar|nada de)\s+" + re.escape(normalizar(g)), normalized)]
    # Reconcile the model output with genres literally stated by the user.
    movie_genre_ids = {28, 12, 16, 35, 80, 99, 18, 10751, 14, 36, 27, 10402, 9648, 10749, 878, 53, 10752, 37}
    genre_aliases = {
        "acao": {"acao", "acoes"}, "aventura": {"aventura", "aventuras"},
        "animacao": {"animacao", "animacoes", "anime", "animes", "animado", "animada", "animados", "animadas"},
        "comedia": {"comedia", "comedias"}, "crime": {"crime", "crimes"},
        "documentario": {"documentario", "documentarios", "documentaria", "documentarias"},
        "drama": {"drama", "dramas"}, "familia": {"familia", "familias"},
        "fantasia": {"fantasia", "fantasias"}, "historia": {"historia", "historias"},
        "terror": {"terror", "terrores"}, "musica": {"musica", "musicais"},
        "misterio": {"misterio", "misterios"}, "romance": {"romance", "romances"},
        "ficcao cientifica": {"ficcao cientifica", "ficcoes cientificas"},
        "suspense": {"suspense"}, "guerra": {"guerra", "guerras"},
        "faroeste": {"faroeste", "faroestes"},
    }
    def genero_mencionado(nome: str) -> bool:
        base = normalizar(nome)
        aliases = genre_aliases.get(base, {base})
        return any(re.search(r"\b" + re.escape(alias) + r"\b", normalized) for alias in aliases)
    explicit_genres = [name for ident, name in TMDB_GENRES.items()
                       if ident in movie_genre_ids and genero_mencionado(name)]
    # O modelo local pode alucinar gêneros. Eles só viram filtros obrigatórios
    # quando escritos pelo usuário; a interpretação semântica continua sendo
    # usada no ranking da IA, sem excluir títulos por engano.
    negados = [g for g in explicit_genres if re.search(r"\b(?:sem|nao quero|evitar|nada de)\s+" + re.escape(normalizar(g)) + r"\b", normalized)]
    intent["excluir"] = list(dict.fromkeys([*intent["excluir"], *negados]))
    intent["generos_obrigatorios"] = list(dict.fromkeys([*preferencias.get("generos", []), *(g for g in explicit_genres if g not in negados)]))
    country_aliases = {
        "US": ("americano", "americana", "americanos", "americanas", "estadunidense", "estadunidenses"),
        "BR": ("brasileiro", "brasileira", "brasileiros", "brasileiras"),
        "GB": ("britanico", "britanica", "britanicos", "britanicas", "ingles", "inglesa", "ingleses", "inglesas"),
        "KR": ("coreano", "coreana", "coreanos", "coreanas", "sul coreano", "sul coreana", "sul coreanos", "sul coreanas"),
        "JP": ("japones", "japonesa", "japoneses", "japonesas"),
        "FR": ("frances", "francesa", "franceses", "francesas"),
        "IN": ("indiano", "indiana", "indianos", "indianas"),
        "ES": ("espanhol", "espanhola", "espanhois", "espanholas"),
    }
    for codigo, pais_nome in PAISES.items():
        formas = {normalizar(pais_nome), *country_aliases.get(codigo, ())}
        if any(re.search(r"\b" + re.escape(forma) + r"\b", normalized) for forma in formas):
            intent["pais"] = codigo
            break
    for slug, provider in STREAMING_PROVIDERS.items():
        if re.search(r"\b" + re.escape(slug) + r"\b", normalized):
            intent["provedor_id"] = provider["id"]
            intent["provedor_nome"] = provider["nome"]
            break
    intent["em_alta"] = bool(re.search(
        r"\b(?:em alta|alta agora|popular agora|populares agora|tendencias? (?:de|do) momento|mais populares? agora)\b",
        normalized,
    ))
    if re.search(r"\b(filme|filmes)\b", normalized):
        intent["tipo"] = "Filme"
    elif re.search(r"\b(serie|series)\b", normalized):
        intent["tipo"] = "Série"
    if re.search(r"\b(?:atual|atuais|atualidade|recente|recentes|novidade|novidades|lancamento|lancamentos|ultimos anos)\b", normalized):
        intent["periodo_desde"] = time.localtime().tm_year - 4
    else:
        ano_pedido = re.search(r"\b(?:em|de|do ano de)\s+(20\d{2})\b", normalized)
        if ano_pedido:
            intent["ano"] = int(ano_pedido[1])
    return intent


def buscar_lote(pedidos: list[tuple[str, dict]]) -> list[dict]:
    """Busca páginas independentes em paralelo para evitar espera serial."""
    def buscar_seguro(pedido):
        try:
            return buscar_tmdb(pedido[0], pedido[1])
        except Exception:
            # Uma página isolada indisponível não deve apagar as demais válidas.
            return []
    with ThreadPoolExecutor(max_workers=min(4, max(1, len(pedidos)))) as pool:
        conjuntos = pool.map(buscar_seguro, pedidos)
        return deduplicar_titulos([item for conjunto in conjuntos for item in conjunto])


def buscar_candidatos_recomendacao(preferencias: dict, tipos: list[str], pagina_inicial: int = 1,
                                   paginas: int = 12) -> list[dict]:
    """Busca páginas estáveis e prioriza títulos com público mensurável."""
    votos = int(preferencias.get("qualidade_votos_minimos", 500))
    nota = float(preferencias.get("qualidade_nota_minima", 6.3))
    pedidos = []
    for kind in tipos:
        for page in range(pagina_inicial, pagina_inicial + paginas):
            params = parametros_descoberta(preferencias, kind, page)
            params.update({"vote_count.gte": votos, "vote_average.gte": nota})
            pedidos.append((f"discover/{kind}", params))
    return buscar_lote(pedidos)


def catalogo_tmdb() -> list[dict]:
    global _api_problem
    if time.time() - _cache["at"] < 1800 and _cache["catalog"]:
        return _cache["catalog"]
    if _api_problem and time.time() - _cache["at"] < 60:
        return CATALOG
    try:
        requests = [(f"discover/{kind}", {"sort_by": sort, "page": page, "vote_count.gte": 100})
                    for kind in ("movie", "tv")
                    for sort, pages in (("popularity.desc", range(1, 16)), ("vote_count.desc", range(1, 9)))
                    for page in pages]
        all_items = buscar_lote(requests)
        movies = [item for item in all_items if item["tipo"] == "Filme"]
        shows = [item for item in all_items if item["tipo"] == "Série"]
        if movies or shows:
            _cache.update(at=time.time(), catalog=movies + shows)
            _api_problem = ""
        else:
            _api_problem = "Não foi possível acessar o TMDB; exibindo as fontes de reserva do catálogo."
            _cache["at"] = time.time()
    except Exception:
        _api_problem = "Não foi possível acessar o TMDB; exibindo as fontes de reserva do catálogo."
        _cache["at"] = time.time()
    return _cache["catalog"] or CATALOG


def buscar_tvmaze_pagina(page: int) -> list[dict]:
    """Dados públicos de séries para ampliar o modo sem chave TMDB."""
    request = urllib.request.Request(f"https://api.tvmaze.com/shows?page={page}", headers={"User-Agent": "CineSinal/1.0"})
    with urllib.request.urlopen(request, timeout=15) as response:
        shows = json.loads(response.read().decode("utf-8"))
    output = []
    for show in shows:
        country = ((show.get("network") or {}).get("country") or (show.get("webChannel") or {}).get("country") or {})
        code = country.get("code") or ""
        year = (show.get("premiered") or "")[:4]
        poster = show.get("image") or {}
        output.append({"id": f"tvmaze-{show['id']}", "titulo": show.get("name") or "Sem título",
            "ano": int(year) if year.isdigit() else None, "tipo": "Série", "generos": [TVMAZE_GENRES.get(g, g) for g in show.get("genres", [])],
            "avaliacao": float(((show.get("rating") or {}).get("average")) or 0), "votos": 0,
            "sinopse": re.sub(r"<[^>]+>", " ", html.unescape(show.get("summary") or "Sinopse indisponível.")),
            "temas": [], "poster": poster.get("medium") or poster.get("original") or "",
            "paises": [code] if code else [], "pais_nome": country.get("name", ""), "idioma_original": "",
            "idioma_nome": "", "pais_opcoes": ([{"codigo": code, "nome": country.get("name", code)}] if code else []),
            "popularidade": float(show.get("weight") or 0), "fonte_item": "TVmaze"})
    return output


def catalogo_completo() -> tuple[list[dict], str]:
    """Combina filmes/séries do TMDB; em modo sem chave amplia séries via TVmaze."""
    if tmdb_api_key():
        tmdb = catalogo_tmdb()
        if not _api_problem:
            return tmdb, "TMDB"
    if time.time() - _tvmaze_cache["at"] < 86400 and _tvmaze_cache["catalog"]:
        return deduplicar_titulos(CATALOG + _tvmaze_cache["catalog"]), "Demonstração + TVmaze"
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            pages = pool.map(buscar_tvmaze_pagina, range(12))
            shows = [show for page in pages for show in page]
        _tvmaze_cache.update(at=time.time(), catalog=shows)
        return deduplicar_titulos(CATALOG + shows), "Demonstração + TVmaze"
    except Exception:
        return deduplicar_titulos(CATALOG), "Demonstração"


def catalogo_em_alta() -> list[dict]:
    """Busca tendências diárias do TMDB e mantém um cache curto para reduzir chamadas."""
    if not tmdb_api_key() or _api_problem:
        return []
    if time.time() - _trending_cache["at"] < 900 and _trending_cache["items"]:
        return _trending_cache["items"]

    def buscar(endpoint: str) -> list[dict]:
        try:
            return buscar_tmdb(endpoint, {"page": 1})
        except Exception:
            return []

    with ThreadPoolExecutor(max_workers=2) as pool:
        movies = pool.submit(buscar, "trending/movie/day")
        shows = pool.submit(buscar, "trending/tv/day")
        items = deduplicar_titulos(movies.result() + shows.result())
    if items:
        _trending_cache.update(at=time.time(), items=items)
    return items


TEMAS_TMDB = {
    3801: r"(?:no espaco|viage(?:m|ns) espacia(?:l|is)|aventura espacial|missao espacial)",
    4379: r"(?:viage(?:m|ns) (?:no|pelo) tempo|viajar no tempo)",
    10051: r"(?:assaltos?|roubo a banco)",
    703: r"detetives?",
    9748: r"vinganca",
    243230: r"(?:universos? paralelos?|multiverso)",
}


def parametros_descoberta(preferencias: dict, kind: str, page: int) -> dict:
    params = {"sort_by": "popularity.desc", "page": page}
    texto = normalizar(str(preferencias.get("texto", "")))
    temas, excluidos = [], []
    for ident, padrao in TEMAS_TMDB.items():
        mencao = re.search(r"\b" + padrao + r"\b", texto)
        if mencao:
            negado = re.search(r"\b(?:sem|evitar|nao quero|nada de)\s+(?:(?:historia|filmes?) de\s+)?$", texto[:mencao.start()])
            (excluidos if negado else temas).append(str(ident))
    if temas:
        params["with_keywords"] = ("|" if " ou " in texto else ",").join(temas)
    if excluidos:
        params["without_keywords"] = ",".join(excluidos)
    generos = list(dict.fromkeys(str(g).casefold() for g in preferencias.get("generos", [])))
    aliases = {"ficção científica": 10765, "aventura": 10759, "ação": 10759,
               "ação e aventura": 10759, "suspense": 9648} if kind == "tv" else {}
    genre_ids = list(dict.fromkeys(aliases.get(g, TMDB_IDS[g]) for g in generos if g in aliases or g in TMDB_IDS))
    if genre_ids:
        # TMDB usa vírgula para exigir todos os gêneros; pipe aceita qualquer um.
        params["with_genres"] = ",".join(map(str, genre_ids))
    ano = preferencias.get("ano", "")
    date_key = "primary_release_date" if kind == "movie" else "first_air_date"
    if ano and ano != "Qualquer":
        params[f"{date_key}.gte"] = f"{int(ano)}-01-01"
        params[f"{date_key}.lte"] = f"{int(ano)}-12-31"
    elif preferencias.get("periodo_desde"):
        params[f"{date_key}.gte"] = f"{int(preferencias['periodo_desde'])}-01-01"
        params[f"{date_key}.lte"] = time.strftime("%Y-%m-%d")
    country = preferencias.get("pais", "")
    if country:
        params["with_origin_country"] = country
    provider_id = preferencias.get("provedor_id")
    if provider_id:
        params["with_watch_providers"] = str(provider_id)
        params["watch_region"] = preferencias.get("provedor_regiao", "BR")
        params["with_watch_monetization_types"] = "flatrate"
    return params


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFD", texto.casefold())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


STOP_NORMALIZADAS = {normalizar(w) for w in STOP_WORDS}


def tokens(texto: str) -> list[str]:
    return [t for t in re.findall(r"\w+", normalizar(texto)) if len(t) > 2 and t not in STOP_NORMALIZADAS]


def deduplicar_titulos(itens: list[dict]) -> list[dict]:
    """Remove cópias por ID ou por título, formato e ano, mantendo o registro mais completo."""
    saida = []
    indices = {}

    def identidade(item):
        tipo = normalizar(str(item.get("tipo", "")))
        titulo = " ".join(re.findall(r"\w+", normalizar(str(item.get("titulo", "")))))
        ano = str(item.get("ano") or "")
        chaves = []
        ident = str(item.get("id") or "").strip()
        if ident:
            chaves.append((tipo, "id", ident))
        if titulo:
            chaves.append((tipo, "titulo", titulo, ano))
        return chaves

    def numero(item, chave):
        try:
            return float(item.get(chave) or 0)
        except (TypeError, ValueError):
            return 0.0

    def qualidade(item):
        ident = str(item.get("id", ""))
        fonte = 3 if ident.startswith("tmdb-") else 2 if ident.startswith("tvmaze-") or item.get("fonte_item") == "TVmaze" else 1
        return (fonte, numero(item, "relevancia"), numero(item, "votos"), numero(item, "popularidade"),
                bool(item.get("poster")), len(str(item.get("sinopse") or "")))

    for item in itens:
        chaves = identidade(item)
        encontrados = {indices[key] for key in chaves if key in indices}
        if not encontrados:
            indice = len(saida)
            saida.append(item)
        else:
            indice = min(encontrados)
            atual = saida[indice]
            principal, secundario = (item, atual) if qualidade(item) > qualidade(atual) else (atual, item)
            unido = {**secundario, **principal}
            for campo in ("poster", "sinopse", "pais_nome", "idioma_nome"):
                if not unido.get(campo):
                    unido[campo] = secundario.get(campo) or principal.get(campo) or ""
            unido["votos"] = int(max(numero(atual, "votos"), numero(item, "votos")))
            unido["popularidade"] = max(numero(atual, "popularidade"), numero(item, "popularidade"))
            saida[indice] = unido
        for key in chaves:
            indices[key] = indice
        # Se aliases diferentes do mesmo ID já apontavam para outros índices,
        # a próxima ocorrência também resolve para o primeiro registro.
        if len(encontrados) > 1:
            for key, old_index in list(indices.items()):
                if old_index in encontrados and old_index != indice:
                    indices[key] = indice
            for old_index in encontrados - {indice}:
                saida[old_index] = None
    return [item for item in saida if item is not None]


def recomendar_com_ia_local(preferencias: dict, candidatos: list[dict]) -> list[dict]:
    """Compara sinopses por posição para distinguir filmes e séries com o mesmo ID."""
    pedido = str(preferencias.get("texto") or "").strip()
    if not pedido or not candidatos:
        return candidatos
    base_url = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    amostra = candidatos[:32]
    compacto = [{"n": i, "titulo": f["titulo"], "ano": f.get("ano"), "generos": f.get("generos", []),
                 "nota": f.get("avaliacao"), "avaliacoes": f.get("votos"),
                 "popularidade": f.get("popularidade"), "sinopse": f.get("sinopse", "")[:260]}
                for i, f in enumerate(amostra)]
    schema = {"type": "object", "properties": {"ordem": {"type": "array", "minItems": 1, "maxItems": min(24, len(amostra)),
               "items": {"type": "integer", "enum": list(range(len(amostra)))}}}, "required": ["ordem"], "additionalProperties": False}
    corpo = {"model": os.environ.get("OLLAMA_MODEL", "llama3.2"), "stream": False, "format": schema,
             "options": {"temperature": 0, "num_predict": 360},
             "messages": [{"role": "system", "content": "Ordene os candidatos fornecidos por afinidade com o pedido. Compare a sinopse e o tom, obedecendo aos gêneros obrigatórios, período e formato. Entre títulos com compatibilidade semelhante, prefira a melhor nota, mais avaliações e maior popularidade. Não trate títulos sem evidência de público como boas sugestões. Comece pelo número do candidato mais compatível. Não invente títulos."},
                          {"role": "user", "content": json.dumps({"pedido": pedido, "candidatos": compacto}, ensure_ascii=False)}]}
    request = urllib.request.Request(f"{base_url}/api/chat", data=json.dumps(corpo).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.load(response)
    conteudo = payload.get("message", {}).get("content", "{}")
    try:
        ordem = json.loads(conteudo).get("ordem", [])
    except json.JSONDecodeError:
        # O modelo pode atingir o limite de tokens antes do colchete final.
        inicio = re.match(r'^\s*\{\s*"ordem"\s*:\s*\[([\d,\s]*)', conteudo)
        ordem = [int(n) for n in re.findall(r'(\d+)\s*,', inicio[1])] if inicio else []
    indices = list(dict.fromkeys(i for i in ordem if type(i) is int and 0 <= i < len(amostra)))[:24]
    if not indices:
        return candidatos
    ordenados = [{**amostra[i], "metodo_ia": True} for i in indices]
    ordenados.extend(item for i, item in enumerate(candidatos) if i not in indices)
    return ordenados[:24]


def ordenar_por_sinais_publicos(candidatos: list[dict]) -> list[dict]:
    """Combina a ordem contextual com evidência pública para conter títulos obscuros."""
    if len(candidatos) < 2:
        return candidatos
    total = len(candidatos)
    def pontuacao(par):
        posicao, item = par
        votos = max(0, int(item.get("votos") or 0))
        nota = float(item.get("nota_confiavel", item.get("avaliacao") or 0))
        popularidade = max(0.0, float(item.get("popularidade") or 0))
        afinidade = max(0.0, min(1.0, float(item.get("relevancia") or 0) / 99))
        sinal_publico = min(1.0, math.log1p(votos) / math.log1p(5000))
        sinal_nota = max(0.0, min(1.0, (nota - 6.0) / 3.0))
        sinal_popularidade = min(1.0, math.log1p(popularidade) / math.log1p(100))
        posicao_ia = 1.0 - posicao / max(1, total - 1)
        return (0.48 * sinal_publico + 0.22 * sinal_nota + 0.16 * sinal_popularidade
                + 0.10 * posicao_ia + 0.04 * afinidade)
    return [item for _, item in sorted(enumerate(candidatos), key=pontuacao, reverse=True)]


def ordenar_por_popularidade_atual(candidatos: list[dict]) -> list[dict]:
    return sorted(candidatos, key=lambda item: (
        float(item.get("popularidade") or 0),
        float(item.get("nota_confiavel", item.get("avaliacao") or 0)),
        int(item.get("votos") or 0),
    ), reverse=True)


def recomendar(preferencias: dict, use_api: bool = True, candidates: list[dict] | None = None) -> list[dict]:
    texto = str(preferencias.get("texto", "")).casefold()
    generos = {normalizar(str(g)) for g in preferencias.get("generos", [])}
    tipo = preferencias.get("tipo", "")
    ano = preferencias.get("ano", "")
    resultados = []
    api_key = tmdb_api_key() if use_api else ""
    if candidates is not None:
        pool = candidates
    elif api_key:
        kinds = ["movie", "tv"] if not tipo or tipo == "Todos" else (["movie"] if tipo == "Filme" else ["tv"])
        discovery = []
        try:
            paginas = 3 if preferencias.get("em_alta") else 12
            pool = buscar_candidatos_recomendacao(preferencias, kinds, paginas=paginas)
        except Exception as exc:
            pool = []
        if not pool and api_key:
            # Se o lote paralelo for bloqueado/interrompido, tente uma página
            # diretamente por tipo antes de recorrer à amostra demonstrativa.
            for kind in kinds:
                try:
                    pool.extend(buscar_candidatos_recomendacao(preferencias, [kind], paginas=1))
                except Exception:
                    continue
        if not pool and not preferencias.get("provedor_id"):
            pool, _ = catalogo_completo()
            api_key = ""
    else:
        if preferencias.get("provedor_id"):
            return []
        pool, _ = catalogo_completo()
    pool = deduplicar_titulos(pool)
    prepared = []
    query_terms = tokens(texto)
    if preferencias.get("provedor_id"):
        provider_words = set(normalizar(preferencias.get("provedor_nome", "")).split())
        query_terms = [term for term in query_terms if term not in provider_words]
    if preferencias.get("em_alta"):
        query_terms = [term for term in query_terms if term not in {"alta", "agora", "popular", "populares", "tendencia", "tendencias", "momento"}]
    feedback = preferencias.get("feedback", [])
    disliked_ids = {(item.get("tipo"), str(item.get("id"))) for item in feedback if item.get("voto") == "dislike"}
    liked_genres = {normalizar(g) for item in feedback if item.get("voto") == "like" for g in item.get("generos", [])}
    disliked_genres = {normalizar(g) for item in feedback if item.get("voto") == "dislike" for g in item.get("generos", [])}
    for filme in pool:
        if api_key and not preferencias.get("filmografia"):
            minimo_votos = int(preferencias.get("qualidade_votos_minimos", 500))
            minimo_nota = float(preferencias.get("qualidade_nota_minima", 6.3))
            if int(filme.get("votos") or 0) < minimo_votos or float(filme.get("avaliacao") or 0) < minimo_nota:
                continue
        if (filme["tipo"], str(filme["id"])) in disliked_ids or (None, str(filme["id"])) in disliked_ids:
            continue
        if tipo and tipo != "Todos" and filme["tipo"] != tipo:
            continue
        if ano and ano != "Qualquer" and (filme.get("ano") is None or filme["ano"] != int(ano)):
            continue
        periodo_desde = preferencias.get("periodo_desde")
        if periodo_desde and (filme.get("ano") is None or filme["ano"] < int(periodo_desde)):
            continue
        available_genres = {normalizar(g) for g in filme["generos"]}
        # TMDB/TVmaze usam rótulos compostos diferentes para famílias equivalentes.
        if "acao e aventura" in available_genres:
            available_genres.update({"acao", "aventura"})
        if any("ficcao cientifica" in g for g in available_genres):
            available_genres.add("ficcao cientifica")
        required_genres = set(generos)
        if required_genres and not required_genres.issubset(available_genres):
            continue
        if any(normalizar(str(g)) in available_genres for g in preferencias.get("excluir", [])):
            continue
        country = preferencias.get("pais", "")
        # Discover já aplicou o país no TMDB; alguns resultados de filmes não
        # incluem origin_country no objeto resumido, então não filtre novamente.
        if country and (not api_key or filme.get("paises")) and country not in filme.get("paises", []):
            continue
        corpus = " ".join([filme["titulo"], filme["sinopse"], *filme["generos"], *filme["temas"]]).casefold()
        doc = tokens(corpus)
        prepared.append((filme, doc))

    # Expansão semântica local: termos próximos ajudam sem enviar o texto a terceiros.
    weighted_query = {}
    for term in query_terms:
        weighted_query[term] = max(weighted_query.get(term, 0), 1.0)
        for related in SINONIMOS.get(term, []):
            related = normalizar(related)
            if related not in query_terms:
                weighted_query[related] = max(weighted_query.get(related, 0), 0.42)
    document_frequency = {term: sum(term in doc for _, doc in prepared) for term in weighted_query}
    total_docs = max(len(prepared), 1)
    for filme, doc in prepared:
        available_genres = {normalizar(g) for g in filme["generos"]}
        doc_set = set(doc)
        matched = [term for term in query_terms if term in doc_set]
        expanded = [term for term, weight in weighted_query.items() if weight < 1 and term in doc_set]
        cosine = 0.0
        if weighted_query and doc:
            doc_tf = {}
            for term in doc:
                doc_tf[term] = doc_tf.get(term, 0) + 1
            idf = {term: math.log(1 + (total_docs - document_frequency.get(term, 0) + 0.5) / (document_frequency.get(term, 0) + 0.5)) for term in weighted_query}
            numerator = sum(weight * idf[term] * (1 + math.log(doc_tf.get(term, 0))) for term, weight in weighted_query.items() if doc_tf.get(term, 0))
            qnorm = math.sqrt(sum((weight * idf[term]) ** 2 for term, weight in weighted_query.items())) or 1
            dnorm = math.sqrt(sum((1 + math.log(count)) ** 2 for count in doc_tf.values())) or 1
            cosine = numerator / (qnorm * dnorm)
        selected = [g for g in filme["generos"] if normalizar(g) in {normalizar(value) for value in generos}]
        popularity = min(1.0, float(filme.get("popularidade", 0)) / 100) if api_key else min(1.0, float(filme.get("votos", 0)) / 2_000_000)
        # Compatibilidade domina; popularidade só desempata e não resgata título irrelevante.
        history_genres = {normalizar(g) for h in preferencias.get("historico", [])[-10:] for g in h.get("generos", [])}
        affinity = min(2, len(history_genres.intersection(available_genres)))
        feedback_affinity = 3 * len(liked_genres.intersection(available_genres)) - 5 * len(disliked_genres.intersection(available_genres))
        votes = max(0, int(filme.get("votos") or 0))
        rating = float(filme.get("avaliacao") or 0)
        fiable = (votes * rating + 800 * 6.5) / (votes + 800) if votes else rating
        confianza = min(8, math.log10(votes + 1) * 2) if votes else 0
        calidad = max(0, fiable - 5) * 3 + confianza
        score = affinity + feedback_affinity + min(70, cosine * 100) + (12 if selected else 0) + (3 if not query_terms else 0) + popularity * 4 + calidad
        reasons = []
        if matched:
            reasons.append("Sua descrição citou " + ", ".join(matched[:4]) + ".")
        if expanded:
            reasons.append("Também combina por temas próximos: " + ", ".join(expanded[:3]) + ".")
        if selected:
            reasons.append("Gênero selecionado: " + ", ".join(selected) + ".")
        if not reasons:
            reasons.append("Está entre os títulos mais populares do catálogo dentro dos filtros escolhidos." if not query_terms else "Não encontrei termos próximos na sinopse; esta opção aparece pela relevância do público.")
        if query_terms and cosine < 0.035 and os.environ.get("OLLAMA_ENABLED", "true").casefold() == "false":
            continue
        prepared_result = {**filme, "relevancia": min(99, max(0, round(score))), "motivo": " ".join(reasons),
                           "popularidade_score": popularity, "nota_confiavel": round(fiable, 1)}
        resultados.append(prepared_result)
    if preferencias.get("em_alta"):
        resultados = ordenar_por_popularidade_atual(resultados)
    else:
        sort_key = lambda x: (x["relevancia"], x.get("popularidade_score", 0), x["avaliacao"])
        resultados = sorted(resultados, key=sort_key, reverse=True)
    excluded = {str(ident) for ident in preferencias.get("excluir_ids", [])}
    fresh = [item for item in resultados if str(item.get("id")) not in excluded]
    # Não deixar o histórico do navegador reduzir a lista abaixo de dez quando
    # ainda existirem títulos compatíveis no catálogo.
    if len(fresh) < min(10, len(resultados)):
        fresh_ids = {str(item.get("id")) for item in fresh}
        fresh.extend(item for item in resultados if str(item.get("id")) in excluded and str(item.get("id")) not in fresh_ids)
    return (fresh or resultados)[:70]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        route = urlparse(self.path).path
        ficha = re.fullmatch(r"/api/ficha/(movie|tv)/(\d{1,10})", route)
        if ficha:
            try:
                self.send_json(ficha_tmdb(ficha[1], int(ficha[2]), int(time.time() // 3600)) if tmdb_api_key() else {})
            except Exception:
                self.send_json({"indisponivel": True})
            return
        if route == "/api/amostra":
            self.send_json({"catalogo": CATALOG})
            return
        if route == "/api/catalogo":
            catalog, source = catalogo_completo()
            if _api_problem:
                source = "Demonstração + TVmaze" if any(item.get("fonte_item") == "TVmaze" for item in catalog) else "Demonstração"
            trending = catalogo_em_alta()
            trending_source = "TMDB · tendências de hoje" if trending else "Popularidade do catálogo disponível"
            if not trending:
                trending = sorted(catalog, key=lambda item: (float(item.get("popularidade") or 0), int(item.get("votos") or 0)), reverse=True)
            self.send_json({"catalogo": catalog, "em_alta": trending, "em_alta_origem": trending_source,
                "recomendacoes": recomendar({}, use_api="TMDB" in source, candidates=catalog), "fonte": source, "aviso": _api_problem})
            return
        assets = {"/": "index.html", "/index.html": "index.html", "/styles.css": "styles.css", "/ui.css": "ui.css",
                  "/carousel.css": "carousel.css", "/app.js": "app.js"}
        if route not in assets:
            self.send_error(404)
            return
        path = ROOT / assets[route]
        content_type = {".jpg": "image/jpeg", ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                        ".js": "text/javascript; charset=utf-8"}[path.suffix]
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(path.read_bytes())

    def do_POST(self):
        route = urlparse(self.path).path
        if route not in ("/api/recomendar", "/api/mais"):
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length))
            if route == "/api/mais":
                page = max(1, min(500, int(payload.get("pagina", 13))))
                prefs = payload.get("preferencias", {})
                if prefs.get("provedor_id") and not tmdb_api_key():
                    self.send_json({"recomendacoes": [], "pagina": page, "tem_mais": False})
                    return
                candidates = []
                if tmdb_api_key():
                    kinds = ["movie", "tv"] if prefs.get("tipo", "Todos") == "Todos" else (["movie"] if prefs.get("tipo") == "Filme" else ["tv"])
                    candidates.extend(buscar_candidatos_recomendacao(prefs, kinds, pagina_inicial=page, paginas=1))
                elif prefs.get("tipo", "Todos") != "Filme":
                    candidates.extend(buscar_tvmaze_pagina(page - 9))
                if not tmdb_api_key() and prefs.get("tipo", "Todos") != "Série":
                    candidates.extend(CATALOG)
                prefs["excluir_ids"] = payload.get("excluir_ids", [])
                more = recomendar(prefs, candidates=candidates)
                if os.environ.get("OLLAMA_ENABLED", "true").casefold() != "false":
                    try:
                        more = recomendar_com_ia_local(prefs, more)
                    except Exception:
                        pass
                more = ordenar_por_popularidade_atual(more) if prefs.get("em_alta") else ordenar_por_sinais_publicos(more)
                limite = 250 if any(item.get("fonte_item") == "TVmaze" for item in candidates) else 20 * max(1, len(kinds) if tmdb_api_key() else 1)
                self.send_json({"recomendacoes": more, "pagina": page, "tem_mais": len(candidates) >= limite})
                return
            intent = interpretar_pedido_local(payload)
            prefs = {**payload, "generos": intent.get("generos_obrigatorios", payload.get("generos", [])),
                     "pais": intent.get("pais") or payload.get("pais", ""),
                     "provedor_id": intent.get("provedor_id", ""), "provedor_nome": intent.get("provedor_nome", ""),
                     "provedor_regiao": "BR", "em_alta": bool(intent.get("em_alta")),
                     "excluir": intent.get("excluir", []), "periodo_desde": intent.get("periodo_desde"),
                     "filmografia": bool(intent.get("pessoas")), "qualidade_votos_minimos": 100 if intent.get("em_alta") else 500,
                     "qualidade_nota_minima": 6.3}
            if intent.get("ano"):
                prefs["ano"] = intent["ano"]
            if (not prefs.get("tipo") or prefs.get("tipo") == "Todos") and intent.get("tipo") != "Todos":
                prefs["tipo"] = intent["tipo"]
            results = []
            people = intent.get("pessoas", [])
            provider_unavailable = bool(prefs["provedor_id"] and not tmdb_api_key())
            pessoa_erro_tmdb = False
            pessoa_creditos_encontrados = False
            if provider_unavailable:
                results = []
            elif people and not tmdb_api_key():
                results = []
            elif people:
                try:
                    credits = None
                    for nome in people[:4]:
                        filmes = buscar_creditos_pessoa(nome, prefs.get("tipo", "Todos"), normalizar(nome) in intent.get("diretores", []))
                        if credits is None:
                            credits = filmes
                        else:
                            ids = {(f["tipo"], f["id"]) for f in filmes}
                            credits = [f for f in credits if (f["tipo"], f["id"]) in ids]
                    pessoa_creditos_encontrados = bool(credits)
                    # A própria busca de créditos já garante a pessoa no elenco;
                    # não exigir que o nome do ator apareça na sinopse.
                    results = recomendar({**prefs, "texto": ""}, candidates=credits)
                except Exception:
                    pessoa_erro_tmdb = True
                    results = []
            if not results and not people and not provider_unavailable:
                results = recomendar(prefs)
            aviso = ""
            proxima_pagina = 4 if intent.get("em_alta") else 13
            sem_ano_exato = not prefs.get("ano") or prefs.get("ano") == "Qualquer"
            if not people and tmdb_api_key() and len(results) < 10 and prefs.get("periodo_desde") and sem_ano_exato:
                kinds = ["movie", "tv"] if prefs.get("tipo", "Todos") == "Todos" else (["movie"] if prefs.get("tipo") == "Filme" else ["tv"])
                requested_period = int(prefs["periodo_desde"])
                fallbacks = [(requested_period, 200), (max(requested_period - 5, 2012), 200)]
                for period, minimum_votes in fallbacks:
                    broadened = {**prefs, "periodo_desde": period, "qualidade_votos_minimos": minimum_votes}
                    candidates = buscar_candidatos_recomendacao(broadened, kinds, paginas=1)
                    ranked = recomendar(broadened, candidates=candidates)
                    if len(ranked) > len(results):
                        results, prefs = ranked, broadened
                    if len(results) >= 10:
                        proxima_pagina = 2
                        if period != requested_period:
                            aviso = (f"Para encontrar pelo menos dez títulos, ampliei o período de {requested_period} "
                                     f"para {period}, mantendo os gêneros, nota mínima 6,3 e pelo menos {minimum_votes} avaliações.")
                        elif minimum_votes < 500:
                            aviso = ("Para encontrar mais títulos desse período, considerei obras com pelo menos "
                                     f"{minimum_votes} avaliações e nota mínima 6,3.")
                        break
            metodo = "local"
            if people and results:
                # A busca por pessoa já é um filtro exato de elenco. Preservar a
                # ordenação de popularidade evita que a IA promova participações
                # pequenas e documentários acima dos filmes mais conhecidos.
                metodo = "filmografia"
            elif os.environ.get("OLLAMA_ENABLED", "true").casefold() != "false":
                try:
                    results = recomendar_com_ia_local({**prefs, "intencao": intent}, results)
                    metodo = "ollama" if results and results[0].get("metodo_ia") else "local"
                except Exception:
                    metodo = "local"
            if not results and not people and not provider_unavailable and tmdb_api_key():
                kinds = ["movie", "tv"] if prefs.get("tipo", "Todos") == "Todos" else (["movie"] if prefs.get("tipo") == "Filme" else ["tv"])
                for kind in kinds:
                    try:
                        retry = buscar_candidatos_recomendacao(prefs, [kind], paginas=1)
                        results.extend(recomendar(prefs, candidates=retry))
                    except Exception:
                        continue
                metodo = "local"
            if provider_unavailable:
                aviso = "Para confirmar séries disponíveis na Netflix no Brasil, configure a chave da API do TMDB."
            elif prefs.get("provedor_id") and not results:
                aviso = "Não encontrei séries populares disponíveis na Netflix no Brasil agora. Tente novamente em instantes."
            elif people and not tmdb_api_key():
                aviso = "Para buscar a filmografia por pessoa, configure API_TMDB_KEY ou TMDB_API_KEY."
            elif people and pessoa_erro_tmdb:
                tipo_texto = {"Filme": "filmes", "Série": "séries"}.get(prefs.get("tipo"), "filmes ou séries")
                alvo = f"{tipo_texto} de {', '.join(people)}"
                generos_pedidos = intent.get("generos_obrigatorios", [])
                if generos_pedidos:
                    alvo += " com " + " e ".join(generos_pedidos)
                aviso = (f"Interpretei sua busca como {alvo}, mas não consegui carregar os créditos no TMDB. "
                         "Confira a conexão com a internet e a chave API e tente novamente.")
            elif people and not results and pessoa_creditos_encontrados:
                filtros = intent.get("generos_obrigatorios", [])
                filtro_texto = " e ".join(filtros)
                aviso = (f"Encontrei créditos para {', '.join(people)}, mas nenhum título corresponde a todos os filtros"
                         + (f" ({filtro_texto})" if filtro_texto else "")
                         + ". Tente remover um filtro ou escolher outro período.")
            elif people and not results:
                aviso = f"Não encontrei créditos de {', '.join(people)} para esse tipo de título. Confira a grafia ou escolha Todos."
            if not people:
                results = ordenar_por_popularidade_atual(results) if prefs.get("em_alta") else ordenar_por_sinais_publicos(results)
            self.send_json({"recomendacoes": results[:100 if people else 40], "fonte": "TMDB" if tmdb_api_key() else "Demonstração", "metodo": metodo,
                            "aviso": aviso, "permite_mais": not people and not provider_unavailable, "proxima_pagina": proxima_pagina,
                            "filtros_resolvidos": {"generos": prefs["generos"], "tipo": prefs.get("tipo", "Todos"),
                                                   "ano": prefs.get("ano"), "periodo_desde": prefs.get("periodo_desde"),
                                                   "provedor_id": prefs.get("provedor_id"), "provedor_nome": prefs.get("provedor_nome"),
                                                   "em_alta": prefs.get("em_alta", False),
                                                   "qualidade_votos_minimos": prefs["qualidade_votos_minimos"],
                                                   "qualidade_nota_minima": prefs["qualidade_nota_minima"],
                                                   "excluir": prefs["excluir"]},
                            "sinais_qualidade": {"nota_minima": prefs["qualidade_nota_minima"],
                                                 "votos_minimos": prefs["qualidade_votos_minimos"],
                                                 "aplicado": not bool(prefs.get("filmografia"))}})
        except (OSError, RuntimeError, subprocess.SubprocessError):
            self.send_json({"erro": "Não foi possível consultar o catálogo agora.", "recomendacoes": []})
        except (ValueError, TypeError, json.JSONDecodeError):
            self.send_error(400, "Preferências inválidas")

    def send_json(self, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    print("CineSinal disponível em http://127.0.0.1:8000")
    ThreadingHTTPServer((os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8000"))), Handler).serve_forever()

