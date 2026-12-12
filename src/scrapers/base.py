
import requests
from bs4 import BeautifulSoup


class BaseScraper:
    def __init__(self, url: str):
        self.url = url

    def download_page(self):
        """Descarga el contenido HTML de una página web."""

        headers = {
            "User-Agent": "FinancialResearchBot/1.0"
        }

        response = requests.get(
            self.url,
            headers=headers,
            timeout=20
        )

        response.raise_for_status()

        return response.text

    def parse_page(self, html: str):
        """Convierte el HTML en un objeto BeautifulSoup."""

        return BeautifulSoup(html, "html.parser")

    def get_title(self, soup):
        """Extrae el título de la página."""

        if soup.title:
            return soup.title.get_text(strip=True)

        return "Sin título"

    def run(self):
        """Ejecuta el proceso completo."""

        print(f"Analizando: {self.url}")

        html = self.download_page()
        soup = self.parse_page(html)

        print(f"Título encontrado: {self.get_title(soup)}")
        print(f"Cantidad de enlaces: {len(soup.find_all('a'))}")
        print(f"Cantidad de tablas: {len(soup.find_all('table'))}")

        return soup
