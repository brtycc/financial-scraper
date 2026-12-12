
from src.scrapers.base import BaseScraper


BBVA_PERSONAL_LOANS_URL = (
    "https://www.bbva.pe/personas/productos/"
    "prestamos/personales.html"
)


class BBVAScraper(BaseScraper):

    def __init__(self):
        super().__init__(BBVA_PERSONAL_LOANS_URL)

    def extract_information(self, soup):
        print("\n--- INFORMACIÓN DE BBVA ---")

        title = self.get_title(soup)
        print(f"\nTítulo: {title}")

        print("\n--- ENCABEZADOS ---")

        for heading in soup.find_all(
            ["h1", "h2", "h3"]
        ):
            text = heading.get_text(" ", strip=True)

            if text:
                print(text)

        print("\n--- ENLACES RELACIONADOS ---")

        for link in soup.find_all("a", href=True):
            text = link.get_text(" ", strip=True)
            url = link["href"]

            if any(
                word in (text + url).lower()
                for word in [
                    "préstamo",
                    "prestamo",
                    "crédito",
                    "credito",
                    "tasa",
                ]
            ):
                print(f"{text}: {url}")

    def run(self):
        print("Iniciando scraper de BBVA...")

        soup = super().run()

        self.extract_information(soup)


if __name__ == "__main__":
    scraper = BBVAScraper()
    scraper.run()
