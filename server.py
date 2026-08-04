import os
import json
from fastapi import FastAPI, Body
from fastapi.middleware.cors import CORSMiddleware  # Added CORS import
from pydantic import BaseModel
from dotenv import load_dotenv

from supabase import create_client
import requests as rq
from model import VERDICTmodel  # your analysis class file

load_dotenv()
supabaseID = os.getenv('SUPABASE_ID')
supabaseKey = os.getenv('SUPABASE_KEY')
apifyKey = os.getenv("APIFY_TOKEN")
geminiKey = os.getenv("GEMINI_KEY")

app = FastAPI()

# ------------------ Enable CORS ------------------
# This allows browsers to make requests from any domain/origin (including local HTML files)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ------------------ Database ------------------
class Database:
    def __init__(self, supabaseID, supabaseKey):
        self.client = create_client(supabaseID, supabaseKey)

    def signUp(self, name, email, password):
        self.client.table("users").insert({
            "email": email,
            "name": name,
            "password": password
        }).execute()
        return self.client.table("users").select("*").limit(5).execute().data

    def login(self, email, password):
        response = self.client.table("users").select("id, email, password").eq("email", email).execute()
        if not response.data:
            return {"error": "No account found"}
        user = response.data[0]
        return {"success": user["email"]} if user["password"] == password else {"error": "Wrong password"}

    def update_analyse(self, email, new_data):
        response = self.client.table("users").select("id, analyse").eq("email", email).execute()
        if not response.data:
            return {"error": "No account found"}
        user = response.data[0]
        user_id = user["id"]
        current_analyse = user["analyse"]
        updated_json = [new_data] if not current_analyse else (current_analyse if isinstance(current_analyse, list) else [current_analyse]) + [new_data]
        self.client.table("users").update({"analyse": updated_json}).eq("id", user_id).execute()
        return {"success": f"Analyse updated for {email}"}

    def delete_user(self, email):
        response = self.client.table("users").delete().eq("email", email).execute()
        return {"success": f"User {email} deleted"} if response.data else {"error": "No user found"}

db = Database(supabaseID, supabaseKey)

# ------------------ Scraper ------------------
class Scraper:
    def __init__(self, apifyKey):
        self.apifyKey = apifyKey

    class Amazon:
        def __init__(self, url, apifyKey, country):
            self.url = url
            self.apifyKey = apifyKey
            self.country = country

        def scrapeReviews(self, reviewsScraped):
            run = rq.post(
                "https://api.apify.com/v2/acts/y2wdujRKD2FUa5h5l/run-sync-get-dataset-items",
                params={"token": self.apifyKey},
                json={"maxReviewsPerAsin": reviewsScraped, "products": [self.url]}
            )
            run.raise_for_status()
            return run.json()

        def scrapeProductData(self):
            run = rq.post(
                "https://api.apify.com/v2/acts/q0wbO1lB6L73SEax7/run-sync-get-dataset-items",
                params={"token": self.apifyKey},
                json={"asins": [self.url], "country": self.country.upper(), "language": "en_US"}
            )
            run.raise_for_status()
            return run.json()

        def scrapePriceHistory(self):
            run = rq.post(
                "https://api.apify.com/v2/acts/gvFpWjQm90ZfTDdEf/run-sync-get-dataset-items",
                params={"token": self.apifyKey},
                json={"identifiers": [self.url], "country": self.country.lower()}
            )
            run.raise_for_status()
            return run.json()

        def dataComplied(self, reviewsScraped=20):
            productData = self.scrapeProductData()
            reviewsData = self.scrapeReviews(reviewsScraped)
            priceData = self.scrapePriceHistory()
            asinValue = productData[0].get("asin", self.url) if isinstance(productData, list) and productData else self.url
            return {"asin": asinValue, "source": "amazon", "product": productData, "reviews": reviewsData, "priceHistory": priceData}

# ------------------ API Models ------------------
class User(BaseModel):
    name: str
    email: str
    password: str

class Login(BaseModel):
    email: str
    password: str

class Analyse(BaseModel):
    email: str
    new_data: dict

class ScrapeRequest(BaseModel):
    url: str
    country: str = "us"
    reviewsScraped: int = 20

# ------------------ Endpoints ------------------
@app.post("/signup")
def signup(user: User):
    return db.signUp(user.name, user.email, user.password)

@app.post("/login")
def login(user: Login):
    return db.login(user.email, user.password)

@app.post("/analyse")
def analyse(data: Analyse):
    return db.update_analyse(data.email, data.new_data)

@app.delete("/delete/{email}")
def delete_user(email: str):
    return db.delete_user(email)

@app.post("/scrape")
def scrape(req: ScrapeRequest):
    amazon = Scraper.Amazon(req.url, apifyKey, req.country)
    return amazon.dataComplied(req.reviewsScraped)

@app.post("/verdict")
def verdict(req: ScrapeRequest):
    amazon = Scraper.Amazon(req.url, apifyKey, req.country)
    compiled = amazon.dataComplied(req.reviewsScraped)
    verdict = VERDICTmodel(compiled, geminiKey)
    return verdict.compileAnalysis()
