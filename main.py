#!/usr/bin/env python3
import requests
from bs4 import BeautifulSoup
import subprocess
import os
import re
import json

os.chdir(os.path.dirname(os.path.abspath(__file__)))

# --- VARIABILI GLOBALI ---
anime_scelto = ""
url_scelto = ""
img_anime_scelto = ""
ep_attuale = 0
max_ep = 0
syncplay = False
syncplay_ip = "syncplay.pl:8999"
BASE_URL = "https://www.animeworld.ac/"

# --- CONFIGURAZIONE DATABASE ---
DB_FILE = "db.json"

def load_db():
    if os.path.exists(DB_FILE):
        with open(DB_FILE, "r") as f:
            return json.load(f)
    return {}

def save_db(data):
    with open(DB_FILE, "w") as f:
        json.dump(data, f, indent=4)

# --- UTILS ---
def path_giusto(titolo):
    # Rimuove caratteri illegali per le cartelle
    titolo = titolo.replace(":", " -")
    titolo = "".join(c for c in titolo if c.isalnum() or c in " .-_()[]")
    return titolo.strip()

def parse_metadata_anime(titolo_originale, ani_id):
    """
    Estrae Nome, Stagione, Lingua, ani_id e parte.
    Return: (serie_name, season, lang, ani_id, parte)
    """
    def trova_stagione_1(titolo, db):
        titolo_pulito = titolo.replace(" (ITA)", "").strip()
        for key, _ in db.items():
            key_pulita = key.replace(" (ITA)", "").replace(" (CR)", "").strip()
            if key_pulita == f"{titolo_pulito}_S1":
                return key_pulita.replace("_S1", "")
        return None
    
    data = get_info(ani_id)

    serie_name = data.get("title_english")
    if not serie_name: serie_name = data.get("title")
    airing = data.get("airing")

    # 1. Rileva la lingua
    lang = "ITA" if "(ITA)" in titolo_originale else "SUB"
    titolo_senza_lang = titolo_originale.replace(" (ITA)", "").strip()

    # 2. Rileva e rimuove "Part N" PRIMA di cercare la stagione
    parte = None
    match_part = re.search(r"\s+Part\s+(\d+)$", titolo_senza_lang, re.IGNORECASE)
    if match_part:
        parte = int(match_part.group(1))
        titolo_senza_lang = titolo_senza_lang[:match_part.start()].strip()
    
    # 2. Logica esistente per la stagione
    season = 1

    match_season = re.search(r"^(.*?)\s+(\d+)$", titolo_senza_lang) # "Dr. Stone 2"
    
    if match_season:
        titolo_no_numero = match_season.group(1) # "Dr. Stone"
        season = int(match_season.group(2)) # "2"
    else:
        titolo_no_numero = serie_name

    stagione_1 = trova_stagione_1(titolo_no_numero, load_db())

    if stagione_1:
        serie_name = stagione_1

    return serie_name, season, lang, airing, parte

def get_info(id):
    api = f"https://api.tenrai.org/v1/anime/{id}"
    response = requests.get(api)
    data = response.json().get("data")
    return data

def get_airing(id):
    api = f"https://api.tenrai.org/v1/anime/{id}"
    response = requests.get(api)
    return response.json().get("data").get("airing")

# --- SCRAPING ---
def cerca_nome(query):
    url = f"{BASE_URL}search?keyword={query}"
    response = requests.get(url)

    if response.status_code == 200:
        soup = BeautifulSoup(response.text, "html.parser")

        if soup.find("div", class_="alert alert-danger"):
            print("[!] ANIME NON TROVATO")
            return False

        # Rimuovi tutti i widget-body tranne il primo
        soup = soup.find("div", class_="film-list")

        titoli = soup.find_all("div", class_="inner")
        fatto = {}
        for titolo in titoli:
            a = titolo.find('a', class_="name")
            img = titolo.find("img")["src"]
            fatto[a.text.strip()] = {"url": a["href"], "img": img}

        return fatto if fatto else False
    return False

def cerca_ep(url="", response=None):
    if response is None:
        response = requests.get(url)
    if response.status_code == 200:
        soup = BeautifulSoup(response.text, "html.parser")
        # Naviga la struttura in modo più robusto
        server = soup.find("div", class_="server active")
        episodi = {}
        if server:
            ul_list = server.find_all("ul", class_="episodes range active")
            for ul in ul_list:
                for li in ul.find_all("li"):
                    a = li.find("a")
                    if a and a.text.strip():
                        episodi[int(a.text.strip())] = a['href']
        return episodi
    else:
        print("Errore nella richiesta")

def get_real_video_url(url):
    url_pagina_video = f"{BASE_URL}api/episode/serverPlayerAnimeWorld?id={url.split('/')[-1]}"

    response = requests.get(url_pagina_video)
    soup = BeautifulSoup(response.text, "html.parser")
    link = soup.find("video").find("source")["src"]

    return link

def get_mal_id_from_url(url):
    response = requests.get(url)
    if response.status_code == 200:
        soup = BeautifulSoup(response.text, "html.parser")
        mal_id = soup.find("a", id="mal-button")["href"].split("/")[-1]
        return mal_id
    else:
        print("Errore nella richiesta")

def get_data_from_url(response): # per web
    if response.status_code == 200:
        soup = BeautifulSoup(response.text, "html.parser")
        mal_id = soup.find("a", id="mal-button")["href"].split("/")[-1]
        title = soup.find("h2", class_="title").text.strip()
        img = soup.find("div", id="thumbnail-watch").find("img")["src"]
        return mal_id, title, img
    else:
        print("Errore nella richiesta")

# --- CORE FUNCTIONS ---

def ensure_mpv():
    def down_mpv():
        API_URL = "https://api.github.com/repos/mpv-player/mpv/releases/latest"
        OUTPUT_FILE = "mpv.zip"
        print("🔍 Recupero latest release...")

        r = requests.get(API_URL)
        r.raise_for_status()
        data = r.json()

        assets = data.get("assets", [])

        # Cerca il file giusto (Windows x64 msvc)
        download_url = None
        for asset in assets:
            name = asset["name"]
            if "x86_64-pc-windows-msvc" in name:
                download_url = asset["browser_download_url"]
                print(f"✅ Trovato: {name}")
                break

        if not download_url:
            raise Exception("❌ File Windows x64 non trovato!")

        print("⬇️ Download in corso...")

        with requests.get(download_url, stream=True) as r:
            r.raise_for_status()
            with open(OUTPUT_FILE, "wb") as f:
                for chunk in r.iter_content(chunk_size=8192):
                    f.write(chunk)

        print(f"✅ Scaricato: {OUTPUT_FILE}")

    # Trova mpv nel PATH
    from shutil import which
    mpv_path = which("mpv")
    if mpv_path:
        return mpv_path

    # Prova mpv locale
    local_path = os.path.join("mpv", "mpv.exe")
    if os.path.exists(local_path):
        return local_path

    # Scarica mpv
    print("Download di mpv in corso...")
    down_mpv()

    os.makedirs("mpv", exist_ok=True)

    with zipfile.ZipFile("mpv.zip", "r") as zip_ref:
        zip_ref.extractall("mpv")

    os.remove("mpv.zip")

    # Cerca mpv.exe dentro la cartella estratta
    for root, _, files in os.walk("mpv"):
        if "mpv.exe" in files:
            return os.path.join(root, "mpv.exe")

    raise FileNotFoundError("mpv.exe non trovato dopo l'estrazione")

def apriMpv(url):
    url = get_real_video_url(url)

    mpv_path = ensure_mpv()

    proc = subprocess.Popen(
        [mpv_path, "--save-position-on-quit", url]
    )

    sleep(2)
    proc.wait()

import requests

def url_jelly(episodi_dict, anime_url, anime_scelto_=False,):
    def chiedi_info_a_utente(guess_serie, ani_id, guess_season, guess_status, guess_parte):
        guess_status_str = "In Corso" if guess_status else "Concluso"
        print("\nDati rilevati:")
        print(f"Serie: {guess_serie}" + (" - ATTENZIONE - se vuoi che finiscano nella stessa cartella scrivi lo stesso nome di serie della cartella gia presente." if guess_season != 1 else ""))
        print(f"MAL ID (https://myanimelist.net/anime/{ani_id}): {ani_id}")
        print(f"Stagione: {guess_season}")
        print(f"Stato: {guess_status_str}")
        if guess_parte:
            print(f"Parte: {guess_parte}")

        conferma = prompt([
            {
                "type": "confirm",
                "name": "ok",
                "message": "Le informazioni sono corrette?",
                "default": True
            }
        ])["ok"]

        # 3. Se NON corrette → modifica
        if not conferma:
            q_meta = [
                {
                    "type": "input",
                    "message": "Nome Serie (Cartella Principale):",
                    "name": "serie",
                    "default": guess_serie
                },
                {
                    "type": "input",
                    "message": "Mal id (https://myanimelist.net):",
                    "name": "mal_id",
                    "default": str(ani_id)
                },
                {
                    "type": "input",
                    "message": "Numero Stagione:",
                    "name": "season",
                    "default": str(guess_season),
                    "validate": lambda x: x.isdigit(),
                    "filter": lambda x: int(x)
                },
                {
                    "type": "list",
                    "message": "Stato Anime:",
                    "name": "status",
                    "choices": ["In Corso", "Concluso"],
                    "default": guess_status_str
                },
                {
                    "type": "input",
                    "name": "parte",
                    "message": "Numero Parte (0/1 è la prima parte/non ci sono parti):",
                    "default": str(guess_parte) if guess_parte else "1",
                    "validate": lambda x: x.isdigit(),
                    "filter": lambda x: int(x)
                }
            ]

            meta = prompt(q_meta)

            serie_name = meta["serie"]
            ani_id = meta["mal_id"]
            season = meta["season"]
            status = True if meta["status"] == "In Corso" else False
            parte = meta["parte"] if meta["parte"] > 1 else None

        else:
            # usa i valori automatici
            serie_name = guess_serie
            season = guess_season
            status = guess_status
            parte = guess_parte

        # NUOVO: chiedi modalità di salvataggio
        modalita = prompt([
            {
                "type": "list",
                "name": "modo",
                "message": "Modalità di salvataggio:",
                "choices": [
                    {"name": "Link streaming (.strm) - consigliato per Jellyfin", "value": "strm"},
                    {"name": "Download diretto (.mp4)", "value": "mp4"},
                ],
                "default": "strm"
            }
        ])["modo"]

        return serie_name, season, status, ani_id, parte, modalita
    """
    Gestisce il salvataggio strutturato per Jellyfin e aggiorna il DB locale.
    """
    db = load_db()
    titolo_completo = anime_scelto_ if anime_scelto_ else anime_scelto
    titolo_completo = path_giusto(titolo_completo)

    ani_id = get_mal_id_from_url(anime_url)

    # 1. Indovina i metadati
    guess_serie, guess_season, guess_lang, airing, parte = parse_metadata_anime(titolo_completo, ani_id)
    print(f"\nConfigurazione salvataggio per: {titolo_completo}")

    if guess_lang == "ITA":
        guess_serie = f"{guess_serie} (ITA)"

    # 2. Chiedi conferma all'utente (InquirerPy)
    serie, season, airing, ani_id, parte, modalita = chiedi_info_a_utente(guess_serie, ani_id, guess_season, airing, parte)

    serie_path = path_giusto(serie)
    season_path = f"Season {season:02d}"
    full_path = os.path.join("down", serie_path, season_path)

    os.makedirs(full_path, exist_ok=True)

    # 3. Salva nel DB
    db_key = f"{serie_path}_S{season}" + ( f"_P{parte}" if parte else "")
    db[db_key] = {
        "serie_name": serie,
        "ani_id": ani_id,
        "season": season,
        "url": anime_url,
        "airing": airing,
        "folder": full_path,
        "last_ep_downloaded": [],
        "formato": modalita
    }

    parte_da = 0
    if parte:
        ep_esistenti = [
            f for f in os.listdir(full_path)
            if f.startswith("E") and (f.endswith(".strm") or f.endswith(".mp4"))
        ]
        if ep_esistenti:
            parte_da = max(
                int(f.replace("E", "").replace(".strm", "").replace(".mp4", ""))
                for f in ep_esistenti
            )
        db[db_key]["parte_da"] = parte_da

    # 4. Scarica i file (.strm o .mp4 a seconda della modalità scelta)
    print(f"\nSalvataggio in: {full_path} (modalità: {modalita})")
    progress = tqdm(total=len(episodi_dict), desc="Elaborazione episodi", unit="ep")

    nuovi_ep = []

    for ep_num, link in episodi_dict.items():
        ep_reale = ep_num + parte_da
        ext = "mp4" if modalita == "mp4" else "strm"
        filename = f"E{ep_reale}.{ext}"
        filepath = os.path.join(full_path, filename)

        # Evita di rifare richieste se il file esiste già
        if not os.path.exists(filepath):
            real_url = get_real_video_url(BASE_URL + link)
            if real_url:
                if modalita == "strm":
                    with open(filepath, "w") as f:
                        f.write(real_url)
                else:
                    if scarica_mp4(real_url, filepath, ep_reale):
                        nuovi_ep.append(ep_reale)
                        progress.update(1)
                        continue
                nuovi_ep.append(ep_reale)

        progress.update(1)

    progress.close()

    # Aggiorna lista episodi nel db
    existing_eps = set(db[db_key].get("last_ep_downloaded", []))
    existing_eps.update(nuovi_ep)
    db[db_key]["last_ep_downloaded"] = list(existing_eps)

    save_db(db)
    print("✅ Salvataggio completato e Database aggiornato.")
    sleep(1)

def scarica_mp4(url, filepath, ep_num, chunk_size=1024 * 1024):
    def _scrivi_stream(response, tmp_path, filepath, ep_num, byte_iniziali, chunk_size, modo, total=None):
        with open(tmp_path, modo) as f, tqdm(
            total=total,
            initial=byte_iniziali,
            unit="B",
            unit_scale=True,
            desc=f"  E{ep_num}",
            leave=False
        ) as bar:
            for chunk in response.iter_content(chunk_size=chunk_size):
                if chunk:
                    f.write(chunk)
                    bar.update(len(chunk))

        os.rename(tmp_path, filepath)
        return True
    """
    Scarica un video mp4 in streaming con progress bar dedicata.
    Se esiste già un file .part (download interrotto), riprende da lì
    usando l'header Range, invece di ripartire da zero.
    """
    tmp_path = filepath + ".part"

    # Byte già scaricati (0 se non esiste ancora nulla)
    byte_iniziali = os.path.getsize(tmp_path) if os.path.exists(tmp_path) else 0

    headers = {}
    if byte_iniziali > 0:
        headers["Range"] = f"bytes={byte_iniziali}-"

    try:
        with requests.get(url, headers=headers, stream=True, timeout=30) as r:
            # Se il server non supporta il resume (torna 200 invece di 206),
            # ripartiamo da zero per evitare un file corrotto
            if byte_iniziali > 0 and r.status_code != 206:
                print(f"  ⚠️  Server non supporta il resume per E{ep_num}, riparto da zero")
                byte_iniziali = 0
                r.close()
                with requests.get(url, stream=True, timeout=30) as r2:
                    r2.raise_for_status()
                    return _scrivi_stream(r2, tmp_path, filepath, ep_num, byte_iniziali, chunk_size, modo="wb")

            r.raise_for_status()

            # Calcolo del totale per la progress bar
            if byte_iniziali > 0:
                content_range = r.headers.get("content-range")  # es: "bytes 1234-5678/9999"
                total = int(content_range.split("/")[-1]) if content_range else None
            else:
                cl = r.headers.get("content-length")
                total = int(cl) if cl else None

            modo = "ab" if byte_iniziali > 0 else "wb"
            return _scrivi_stream(r, tmp_path, filepath, ep_num, byte_iniziali, chunk_size, modo=modo, total=total)

    except Exception as e:
        print(f"❌ Errore scaricando episodio {ep_num}: {e}")
        # NON cancelliamo il .part: resta lì per poterlo riprendere al prossimo run
        return False

def aggiorna_libreria():
    """
    Scansiona il DB locale e controlla nuovi episodi solo per le serie 'ongoing'.
    """
    db = load_db()
    ongoing_series = {k: v for k, v in db.items() if v.get("airing") == True}
    
    if not ongoing_series:
        print("Nessuna serie 'In Corso' trovata nel database.")
        sleep(2)
        return

    print(f"Controllo aggiornamenti per {len(ongoing_series)} serie...")
    
    count_new = 0
    
    for key, data in ongoing_series.items():
        print(f"Checking: {data['serie_name']} (Season {data['season']})...")
        episodi_online = cerca_ep(data['url'])

        path_dest = data['folder']
        os.makedirs(path_dest, exist_ok=True)
        
        downloaded = set(data['last_ep_downloaded'])

        parte_da = 0
        if "_P" in key:
            parte_da = data['parte_da']
        
        for ep_num, link in episodi_online.items():
            # Controllo brutale: se non l'abbiamo nella lista o il file non c'è
            filename = f"E{ep_num + parte_da}.strm"
            filepath = os.path.join(path_dest, filename)
            
            if ep_num + parte_da not in downloaded or not os.path.exists(filepath):
                print(f" -> Nuovo episodio trovato: {ep_num + parte_da}")
                real_url = get_real_video_url(BASE_URL + link)
                if real_url:
                    with open(filepath, "w") as f:
                        f.write(real_url)
                    db[key]["last_ep_downloaded"].append(ep_num + parte_da)
                    count_new += 1

    # controllo se ancora ongoing
    for key in list(ongoing_series.keys()):
        value = ongoing_series[key]

        nuovo_airing = get_airing(value["ani_id"])

        if nuovo_airing:
            continue

        # Se NON è più in corso → chiedi conferma
        conferma = prompt([
            {
                "type": "confirm",
                "name": "ok",
                "message": f"'{value['serie_name']}' non è più in corso. Aggiornare?",
                "default": True
            }
        ])["ok"]

        if conferma:
            db[key]["airing"] = False
            ongoing_series.pop(key)
    
    save_db(db)
    print(f"\n✅ Aggiornamento completato. {count_new} nuovi episodi aggiunti.")
    input("Premi invio per tornare al menu...")

# -- SYNCPLAY FUNCTION ---
def ensure_syncplay():
    def down_syncplay(apt=False):
        API_URL = "https://api.github.com/repos/Syncplay/syncplay/releases/latest"
        OUTPUT_FILE = "syncplay.zip" if not apt else "syncplay.deb"
        print("🔍 Recupero latest release...")

        r = requests.get(API_URL)
        r.raise_for_status()
        data = r.json()

        assets = data.get("assets", [])

        # Cerca il file giusto (Portable.zip)
        download_url = None
        for asset in assets:
            name = asset["name"]
            if apt and name.endswith(".deb") and "server" not in name.lower():
                download_url = asset["browser_download_url"]
                print(f"✅ Trovato pacchetto apt: {name}")
                break
            if "Portable.zip" in name and not apt:
                download_url = asset["browser_download_url"]
                print(f"✅ Trovato: {name}")
                break

        if not download_url:
            raise Exception("❌ File Portable.zip non trovato!")

        print("⬇️  Download in corso...")

        with requests.get(download_url, stream=True) as r:
            r.raise_for_status()
            with open(OUTPUT_FILE, "wb") as f:
                for chunk in r.iter_content(chunk_size=8192):
                    f.write(chunk)

        print(f"✅ Scaricato: {OUTPUT_FILE}")

    linux = os.name != 'nt'

    # Trova Syncplay nel PATH
    from shutil import which
    syncplay_path = which("syncplay")
    if syncplay_path:
        return syncplay_path

    # Prova syncplay locale
    local_path = os.path.join("syncplay", "SyncplayConsole.exe")
    if os.path.exists(local_path):
        return local_path

    # installa Syncplay per Linux
    if linux:
        print("Syncplay non trovato. Installazione in corso...")
        if which("pacman"):
            os.system("sudo pacman -S syncplay --noconfirm")
        elif which("apt"):
            down_syncplay(apt=True)
            os.system("sudo apt install ./syncplay.deb -y")
            os.remove("syncplay.deb")
        os.system("pip install --break-system-packages twisted")
        return which("syncplay")

    # Scarica syncplay
    print("Download di syncplay in corso...")
    down_syncplay(apt=False)

    os.makedirs("syncplay", exist_ok=True)

    with zipfile.ZipFile("syncplay.zip", "r") as zip_ref:
        zip_ref.extractall("syncplay")

    os.remove("syncplay.zip")

    # Cerca Syncplay.exe dentro la cartella estratta
    for root, _, files in os.walk("syncplay"):
        if "Syncplay.exe" in files:
            return os.path.join(root, "Syncplay.exe")

    raise FileNotFoundError("Syncplay.exe non trovato dopo l'estrazione")

def syncplay_init(ip=syncplay_ip, url=""):
    def create_playlist(ep_url):
        import tempfile
        tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False)
        tmp.write(ep_url + "\n")
        tmp.close()
        return tmp.name

    syncplay_path = ensure_syncplay()
    
    if url:
        url = get_real_video_url(url)
        playlist_path = create_playlist(url)
    else:
        playlist_path = ""

    print(f"Avvio Syncplay con IP: {ip}, URL: {url}")
    sleep(1)

    # Avvia il client
    proc = subprocess.Popen([
        syncplay_path,
        "--no-gui",
        "-a", ip,
        "-r", "Ani-CLI-ITA-Room",
        "--load-playlist-from-file", playlist_path
    ])
    proc.wait()

def syncplay_config():
    syncplay_path = ensure_syncplay()
    mpv_path = ensure_mpv()

    if os.name == 'nt':
        syncplay_config_path = os.path.join(os.path.dirname(syncplay_path), "syncplay.ini")
    else: # path config di linux
        syncplay_config_path = os.path.expanduser("~/.config/syncplay.ini")

    with open(syncplay_config_path, "r") as f:
        config_content = f.read()
        if "ani-cli-ita config" in config_content:
            # Syncplay già configurato per Ani-CLI-ITA
            return

    answers = prompt([
        {
            "type": "input",
            "name": "name",
            "message": "Inserisci il tuo username:",
            "validate": EmptyInputValidator("Il nome non può essere vuoto"),
        },
    ])

    syncplay_nome = answers["name"]

    config = f"""
# ani-cli-ita config
[client_settings]
trusteddomains = ['youtube.com', 'youtu.be', '*.sweetpixel.org']
perplayerarguments = {{'{mpv_path}': ['--save-position-on-quit']}}
playerpath = {mpv_path}
name = {syncplay_nome}
readyatstart = True
"""

    with open(syncplay_config_path, "w") as f:
        f.write(config)

# --- MENU FUNCTIONS ---

def scegli_anime():
    os.system('cls' if os.name == 'nt' else 'clear')
    global anime_scelto, url_scelto, img_anime_scelto
    try:
        questions = [
            {
                "type": "input",
                "message": "Cerca un anime:",
                "name": "query",
                "validate": EmptyInputValidator(),
            }
        ]
        query_result = prompt(questions)
        if not query_result: return False

        risultati = cerca_nome(query_result["query"])
        if not risultati:
            print("Nessun risultato trovato.")
            return False

        # Salviamo sia il titolo che il dizionario con dati (url, img) nella scelta
        anime_choices = [
            Choice(value={"titolo": titolo, "data": data}, name=titolo) 
            for titolo, data in risultati.items()
        ]
        questions = [
            {
                "type": "list",
                "message": "Seleziona un anime:",
                "choices": anime_choices,
                "max_height": "100%",
                "name": "anime_selection",
            }
        ]
        selection_result = prompt(questions)
        if not selection_result: return False

        scelta = selection_result['anime_selection']

        anime_scelto = scelta["titolo"]
        url_scelto = BASE_URL + scelta["data"]["url"][1:]
        img_anime_scelto = scelta["data"]["img"]
        # input(f"Hai scelto: {anime_scelto,url_scelto,img_anime_scelto}")
        return True

    except KeyboardInterrupt:
        return False

def scegli_ep(next_ep=False, ricarica=False):
    global ep_attuale, max_ep, syncplay
    os.system('cls' if os.name == 'nt' else 'clear')
    episodi = cerca_ep(url_scelto)
    if not episodi:
        print("Nessun episodio trovato.")
        return

    max_ep = len(episodi)
    
    if next_ep:
        ep_attuale += 1
    elif ricarica:
        pass
    else:
        ep_choices = []
        if not syncplay:
            ep_choices.append(Choice(value="jelly", name=f"▶️  Aggiungi a Jellyfin / ⬇️  Scarica"))
            ep_choices.append(Choice(value="sync", name=f"🔗 Avvia Syncplay"))
        ep_choices += [Choice(value=link, name=f"Episodio {i+1}: {nome}") for i, (nome, link) in enumerate(episodi.items())]
        questions = [
            {
                "type": "list",
                "message": f"Scegli un episodio di {anime_scelto}:",
                "choices": ep_choices,
                "name": "episode_selection",
                "max_height": "100%",
                "cycle": False,
            }
        ]
        try:
            selection_result = prompt(questions)
            if not selection_result:
                return None
            if selection_result['episode_selection'] == "jelly":
                url_jelly(episodi, url_scelto)
                return "jelly"
            if selection_result['episode_selection'] == "sync":
                syncplay = True
                syncplay_config()
                os.system('cls' if os.name == 'nt' else 'clear')
                return scegli_ep()

            # Find the index of the chosen episode
            selected_link = selection_result['episode_selection']
            ep_attuale = list(episodi.values()).index(selected_link)

        except KeyboardInterrupt:
            return None

    episodio_nome = list(episodi.keys())[ep_attuale]
    url_ep_scelto = BASE_URL + episodi[episodio_nome]
    
    if syncplay:
        syncplay_init(url=url_ep_scelto)
    else:
        apriMpv(url_ep_scelto)

    return True

def carica_preferiti():
    if os.path.exists("preferiti.json"):
        with open("preferiti.json", "r") as f:
            preferiti = json.load(f)
        return preferiti
    else:
        return {}

def salva_preferito():
    global anime_scelto, url_scelto, img_anime_scelto
    preferiti = carica_preferiti()
    preferiti[anime_scelto] = {"url": url_scelto, "img": img_anime_scelto}
    with open("preferiti.json", "w") as f:
        json.dump(preferiti, f, indent=4)
    print(f"Anime '{anime_scelto}' salvato nei preferiti.")

def rimuovi_preferito():
    preferiti = carica_preferiti()
    if not preferiti:
        print("Nessun preferito da rimuovere.")
        sleep(2)
        return

    try:
        pref_choices = [Choice(value=link, name=nome) for nome, link in preferiti.items()]
        questions = [
            {
                "type": "list",
                "message": "Seleziona un anime da rimuovere:",
                "choices": pref_choices,
                "max_height": "100%",
                "name": "anime_da_rimuovere",
            }
        ]
        selection_result = prompt(questions)
        if not selection_result: return
        
        nome_da_rimuovere = next(key for key, value in preferiti.items() if value == selection_result['anime_da_rimuovere'])
        del preferiti[nome_da_rimuovere]

        with open("preferiti.json", "w") as f:
            json.dump(preferiti, f, indent=4)
        print(f"'{nome_da_rimuovere}' rimosso dai preferiti.")
        sleep(2)

    except KeyboardInterrupt:
        return

def menu_post_visione():
    while True:
        os.system('cls' if os.name == 'nt' else 'clear')
        preferiti = carica_preferiti()
        choices = []

        if ep_attuale < max_ep - 1:
            choices.append(Choice(value="prossimo", name=f"▶️  Prossimo episodio ({ep_attuale + 2})"))
        else:
            choices.append(Choice(value=None, name="⏹️  Non ci sono altri episodi"))

        choices.extend([
            Choice(value="scegli", name="🔢 Scegli un altro episodio"),
            Choice(value="ricarica", name="🔃 Ricarica"),
            Separator(),
        ])

        if anime_scelto not in preferiti:
            choices.append(Choice(value="salva", name="⭐ Salva anime nei preferiti"))
        
        choices.append(Choice(value="esci", name="🚪 Indietro"))

        questions = [{
            "type": "list",
            "message": "Cosa vuoi fare ora?",
            "choices": choices,
            "name": "scelta_finale"
        }]

        try:
            result = prompt(questions)
            if not result: # Handle Ctrl+C
                print("\nUscita dal programma.")
                break
            
            scelta = result['scelta_finale']

            if scelta == "prossimo":
                scegli_ep(next_ep=True)
            elif scelta == "scegli":
                scegli_ep()
            elif scelta == "ricarica":
                scegli_ep(ricarica=True)
            elif scelta == "salva":
                salva_preferito()
            elif scelta == "esci":
                print("\nUscita dal programma.")
                break
        except KeyboardInterrupt:
            print("\nUscita dal programma.")
            break

def main():
    global anime_scelto, url_scelto, syncplay
    
    while True:
        syncplay = False # lo faccio qua pk bo
        os.system('cls' if os.name == 'nt' else 'clear')
        print("Benvenuto in Ani-CLI-ITA!")

        preferiti = carica_preferiti()

        choices = [
            Choice("cerca", "🔍 Cerca un nuovo anime"),
            Choice("aggiorna", "🔄 Aggiorna Libreria (Check Nuovi Episodi)"),
            Choice(value="sync", name=f"🔗 Connettiti a Syncplay"),
            Choice("rimuovi", "🗑️ Rimuovi un anime dai preferiti")
        ]
        
        if preferiti:
            choices.append(Separator("--- PREFERITI ---"))
            pref_choices = [Choice(value=link, name=nome) for nome, link in preferiti.items()]
            choices.extend(pref_choices)

        questions = [
            {
                "type": "list",
                "message": "Scegli un'opzione:",
                "choices": choices,
                "max_height": "100%",
                "name": "scelta_iniziale"
            }
        ]

        try:
            result = prompt(questions)
            if not result: break # Exit on Ctrl+C
            
            scelta = result['scelta_iniziale']

            if scelta == "cerca":
                if scegli_anime():
                    risp = scegli_ep()
                    if risp == "jelly":
                        return
                    if risp:
                        menu_post_visione()
            elif scelta == "rimuovi":
                rimuovi_preferito()
            elif scelta == "aggiorna":
                aggiorna_libreria()
            elif scelta == "sync":
                syncplay = True
                syncplay_config()
                syncplay_init()
            else: # An anime from favorites was selected
                url_scelto = scelta["url"]
                anime_scelto = next(key for key, value in preferiti.items() if value == scelta)
                print(f"Hai scelto: {anime_scelto}")
                risp = scegli_ep()
                if risp == "jelly":
                    return
                if risp:
                    menu_post_visione()

        except KeyboardInterrupt:
            print("\nUscita dal programma.")
            break

if __name__ == "__main__":
    from time import sleep
    from InquirerPy import prompt
    from InquirerPy.validator import EmptyInputValidator
    from InquirerPy.base.control import Choice
    from InquirerPy.separator import Separator
    from tqdm import tqdm
    import zipfile
    
    main()
    # cerca_upt()