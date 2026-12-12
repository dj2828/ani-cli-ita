#!/usr/bin/env python3
import requests
from bs4 import BeautifulSoup
import os

os.chdir(os.path.dirname(os.path.abspath(__file__)))

BASE_URL = "https://www.mangaworld.me/"

# --- SCRAPING ---

def cerca_nome(query):
    url = f"{BASE_URL}archive?keyword={query}"
    # input(f"[DEBUG] URL di ricerca: {url}")
    response = requests.get(url)

    if response.status_code == 200:
        soup = BeautifulSoup(response.text, "html.parser")

        if soup.find("div", class_="alert alert-danger"):
            print("[!] MANGA NON TROVATO")
            return False

        mangas = soup.find_all("a", class_="card-cover")
        fatto = {}
        for manga in mangas:
            fatto[manga.get("title").strip()] = {"url": manga["href"], "img": manga.find("img")["src"]}

        return fatto if fatto else False
    return False

def cerca_vol(url):
    response = requests.get(url)
    if response.status_code == 200:
        soup = BeautifulSoup(response.text, "html.parser")
        volumi = {}

        title = soup.find("h1", class_="manga-title display").text.strip()
        img = soup.find("div", class_="manga-cover").find("img")["src"]

        volumiDiv = soup.find_all("div", class_="volume")
        for volume in volumiDiv:
            volume_number = volume.find("span", class_="volume-name").text.replace("Volume", "").strip()
            capitoliDiv = volume.find_all("a", class_="ch")
            capitoli = {}
            for capitolo in capitoliDiv:
                capitolo_number = capitolo.find("span", class_="ch-name").text.replace("Capitolo", "").strip()
                capitolo_url = float(capitolo_number if capitolo_number[0] != "0" else capitolo_number[1:]) # Rimuove lo zero davanti se il capitolo è a una cifra (es. 01 -> 1)
                capitolo_url = int(capitolo_url) if capitolo_url % 1 == 0 else capitolo_url # Toglie il .0 se il capitolo è un numero intero (es. 1.0 -> 1)
                capitoli[capitolo_url] = capitolo["href"]

            volumi[volume_number] = capitoli

        return volumi, title, img
    else:
        print("Errore nella richiesta")

def getUrlPagina(url_capitolo):
    response = requests.get(url_capitolo)
    if response.status_code == 200:
        soup = BeautifulSoup(response.text, "html.parser")
        immagini = [img["src"] for img in soup.find_all("img", class_="reader-page")]
        immagine = "/".join(immagini[-1].split("/")[:-1])  # Rimuove l'ultima parte dell'URL
        return immagine
    else:
        print("Errore nella richiesta")