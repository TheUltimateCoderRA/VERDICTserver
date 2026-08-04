import os
import requests as rq
from dotenv import load_dotenv
import json

load_dotenv()
apifyKey = os.getenv("APIFY_TOKEN")


class Scraper:
    def __init__(self, apifyKey):
        self.apifyKey = apifyKey

    class Amazon:
        def __init__(self, url, apifyKey, country):
            self.url = url
            self.apifyKey = apifyKey
            self.country = country

        def scrapeReviews(self, reviewsScraped):
            reviewActor = "y2wdujRKD2FUa5h5l"
            reviewParams = {
                "includeTopReviewsFallback": False,
                "maxReviewsPerAsin": reviewsScraped,
                "products": [self.url],  # full URL
                "stopOnError": False
            }

            run = rq.post(
                f"https://api.apify.com/v2/acts/{reviewActor}/run-sync-get-dataset-items",
                params={"token": self.apifyKey},
                json=reviewParams
            )
            run.raise_for_status()
            return run.json()

        def scrapeProductData(self):
            dataActor = "q0wbO1lB6L73SEax7"
            dataParams = {
                "asins": [self.url],  # full URL or ASIN
                "country": self.country.upper(),  # FIXED: uppercase
                "language": "en_US"
            }

            run = rq.post(
                f"https://api.apify.com/v2/acts/{dataActor}/run-sync-get-dataset-items",
                params={"token": self.apifyKey},
                json=dataParams
            )
            run.raise_for_status()
            return run.json()

        def scrapePriceHistory(self):
            priceActor = "gvFpWjQm90ZfTDdEf"
            priceParams = {
                "identifiers": [self.url],
                "include_variants": False,
                "stream_output": True,
                "country": self.country.lower()  # expects "us"
            }

            run = rq.post(
                f"https://api.apify.com/v2/acts/{priceActor}/run-sync-get-dataset-items",
                params={"token": self.apifyKey},
                json=priceParams
            )
            print(run.text)  # debug output if needed
            run.raise_for_status()
            return run.json()

        def dataComplied(self, reviewsScraped=20):
            productDataRaw = self.scrapeProductData()
            if isinstance(productDataRaw, list):
                productData = productDataRaw[0] if len(productDataRaw) > 0 else {}
            elif isinstance(productDataRaw, dict):
                productData = productDataRaw
            else:
                productData = {}

            reviewsDataRaw = self.scrapeReviews(reviewsScraped)
            if isinstance(reviewsDataRaw, list):
                reviewsData = reviewsDataRaw
            else:
                reviewsData = [reviewsDataRaw]

            priceDataRaw = self.scrapePriceHistory()
            if isinstance(priceDataRaw, list):
                priceData = priceDataRaw
            else:
                priceData = [priceDataRaw]

            asinValue = productData.get("asin", self.url) if isinstance(productData, dict) else self.url

            compiled = {
                "asin": asinValue,
                "source": "amazon",
                "product": productData,
                "reviews": reviewsData,
                "priceHistory": priceData
            }

            return compiled
