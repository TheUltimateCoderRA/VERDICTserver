import statistics
from collections import Counter
from datetime import datetime
from google import genai
import json
import re

class VERDICTmodel:
    def __init__(self, data, gemini):
        self.data = data
        # Configure Gemini client with API key
        self.client = genai.Client(api_key=gemini)

    def priceHistory(self, threshold=0.2):
        history = self.data.get('priceHistory', [])
        flagged, price, date = [], [], []
        for i in range(1, len(history)):
            oldPrice = history[i - 1].get("price")
            newPrice = history[i].get("price")

            if oldPrice and newPrice:
                change = (newPrice - oldPrice) / oldPrice
                if abs(change) > threshold:
                    flagged.append({
                        "date": history[i].get("date"),
                        "oldPrice": oldPrice,
                        "newPrice": newPrice,
                        "changePercent": round(change * 100, 2)
                    })

            price.append(newPrice)
            date.append(history[i].get("date"))

        return flagged, price, date

    def detectReviewSpikes(self, min_count=20, pct_total_threshold=0.2):
        reviews = self.data.get("reviews", [])
        dates = []
        for r in reviews:
            d = r.get("review_date") or r.get("date")
            if d and "Reviewed in" in d:
                d = d.split(" on ")[-1].strip()
            try:
                parsed = datetime.strptime(d, "%B %d, %Y").date()
                dates.append(parsed)
            except Exception:
                continue

        counts = Counter(dates)
        total_reviews = len(reviews)

        flagged = []
        for date, count in counts.items():
            percent_total = count / total_reviews if total_reviews else 0
            if count >= min_count and percent_total >= pct_total_threshold:
                flagged.append({
                    "date": str(date),
                    "currCount": count,
                    "percentOfTotal": round(percent_total * 100, 2)
                })

        # Always include top 3 busiest days as fallback
        top_days = sorted(counts.items(), key=lambda x: x[1], reverse=True)[:3]
        for d, c in top_days:
            if not any(f["date"] == str(d) for f in flagged):
                flagged.append({
                    "date": str(d),
                    "currCount": c,
                    "percentOfTotal": round(c / total_reviews * 100, 2)
                })

        return flagged

    def fakeReviewsLLM(self,  model, reviewsPerCall=20):
        reviews = self.data.get("reviews", [])
        allResults = []

        def buildPrompt(batch):
            example = [
                {
                    "rating": 5,
                    "specificity": 9,
                    "generic": False,
                    "mentions_usage_duration": True,
                    "usage_duration": "6 months",
                    "mentions_pros": ["battery", "screen"],
                    "mentions_cons": ["fan noise"],
                    "mentions_defect": False,
                    "defect_type": "",
                    "mentions_return": False,
                    "sentiment": "positive",
                    "confidence": 98
                },
                {
                    "rating": 1,
                    "specificity": 8,
                    "generic": False,
                    "mentions_usage_duration": True,
                    "usage_duration": "3 weeks",
                    "mentions_pros": [],
                    "mentions_cons": ["dead pixels"],
                    "mentions_defect": True,
                    "defect_type": "dead pixels",
                    "mentions_return": True,
                    "sentiment": "negative",
                    "confidence": 97
                }
            ]

            return f"""
You are an expert at analysing Amazon reviews.

Analyse EVERY review separately.

Return ONLY valid JSON.

The output must be a JSON array.

Each object must have EXACTLY these fields:

{json.dumps(example, indent=4)}

Reviews:

{json.dumps(batch, indent=2)}

Return ONLY valid JSON.
Do NOT include markdown.
Do NOT wrap the JSON in ``` blocks.
Do NOT explain anything.
Do NOT skip reviews.
"""

        for i in range(0, len(reviews), reviewsPerCall):
            batch = reviews[i:i + reviewsPerCall]
            prompt = buildPrompt(batch)

            response = self.client.models.generate_content(
                model=model,
                contents=prompt
            )

            text = response.text.strip()
            if text.startswith("```"):
                text = text.replace("```json", "").replace("```", "").strip()

            try:
                parsed = json.loads(text)
                allResults.extend(parsed)
            except Exception as e:
                print(f"Batch {(i // reviewsPerCall) + 1} failed: {e}")

        return allResults

    def aggregrateFakeLLM(self, data, model):
        exampleOutput = {
            "topPros": [["Performance", 92], ["Battery", 51]],
            "topCons": [["Heating", 18], ["Fan Noise", 10]]
        }
        prompt = f"""
    Scan through all these reviews and output similar to:
    {json.dumps(exampleOutput, indent=2)}

    Only output JSON.

    Reviews:
    {json.dumps(data, indent=2)}
    """
        response = self.client.models.generate_content(
            model=model,
            contents=prompt
        )

        text = response.text.strip()
        if text.startswith("```"):
            text = text.replace("```json", "").replace("```", "").strip()

        return text

    def ratingDistribution(self):
        reviews = self.data.get("reviews", [])
        counts = {i: 0 for i in range(1, 6)}
        for r in reviews:
            try:
                rating = int(r.get("review_star_rating", "0"))  # convert string → int
                if rating in counts:
                    counts[rating] += 1
            except ValueError:
                continue
        total = sum(counts.values())
        return {
            "counts": counts,
            "total": total,
            "percent_5_star": round(counts[5] / total * 100, 2) if total else 0,
            "percent_1_star": round(counts[1] / total * 100, 2) if total else 0,
            "five_star_flag": counts[5] / total > 0.9 if total else False,
            "one_star_flag": counts[1] / total > 0.5 if total else False
        }

    def detectBotLanguage(self, min_duplicate=5, diversity_threshold=0.3):
        reviews = self.data.get("reviews", [])
        texts = [r.get("review_comment", "").lower() for r in reviews]

        # Normalize text (remove punctuation, collapse spaces)
        normalized = [re.sub(r"[^a-z0-9 ]", "", t) for t in texts]

        # Count duplicates
        counts = Counter(normalized)
        duplicates = [{"text": txt, "count": c} for txt, c in counts.items() if c >= min_duplicate]

        # Lexical diversity: unique words / total words
        all_words = " ".join(normalized).split()
        unique_words = set(all_words)
        diversity = len(unique_words) / len(all_words) if all_words else 0

        flagged = {
            "duplicatePhrases": duplicates,
            "lexicalDiversity": round(diversity, 2),
            "isLowDiversity": diversity < diversity_threshold
        }
        return flagged

    def summarise_reviews(self, analysed_reviews):
        ratings = [r.get("rating") for r in analysed_reviews if "rating" in r]
        sentiments = [r.get("sentiment") for r in analysed_reviews if "sentiment" in r]
        pros = [p for r in analysed_reviews for p in r.get("mentions_pros", [])]
        cons = [c for r in analysed_reviews for c in r.get("mentions_cons", [])]
        defects = [r.get("defect_type") for r in analysed_reviews if r.get("mentions_defect")]
        returns = sum(1 for r in analysed_reviews if r.get("mentions_return"))
        confidences = [r.get("confidence") for r in analysed_reviews if "confidence" in r]
        durations = [r.get("usage_duration") for r in analysed_reviews if r.get("mentions_usage_duration")]

        return {
            "average_rating": round(statistics.mean(ratings), 2) if ratings else 0,
            "sentiment_counts": Counter(sentiments),
            "top_pros": Counter(pros).most_common(5),
            "top_cons": Counter(cons).most_common(5),
            "defect_counts": Counter(defects),
            "return_percent": round(returns / len(analysed_reviews) * 100, 2) if analysed_reviews else 0,
            "average_confidence": round(statistics.mean(confidences), 2) if confidences else 0,
            "usage_durations": durations
        }

    def compileAnalysis(self, model="gemini-3.1-flash-lite"):
        price_flags = self.priceHistory(threshold=0.1)
        review_spikes = self.detectReviewSpikes()
        rating_dist = self.ratingDistribution()
        bot_lang = self.detectBotLanguage()
        llm_results = self.fakeReviewsLLM(model=model, reviewsPerCall=20)
        agg_results_raw = self.aggregrateFakeLLM(llm_results, model=model)

        # Try parsing aggregated output
        try:
            agg_results = json.loads(agg_results_raw)
        except Exception:
            agg_results = {"raw": agg_results_raw}

        summary = self.summarise_reviews(llm_results)

        # Normalize signals
        # Stricter thresholds
        price_score = 1 if any(abs(f["changePercent"]) > 50 for f in price_flags[0]) else 0
        spike_score = max([f["percentOfTotal"] / 100 for f in review_spikes]) if review_spikes else 0
        rating_score = 1 if rating_dist["percent_5_star"] > 85 else 0
        bot_score = 1 if bot_lang["isLowDiversity"] else (1 - bot_lang["lexicalDiversity"])
        llm_score = 1 if summary["average_confidence"] < 95 or summary["average_rating"] > 4.8 else 0

        # Stricter weighting: anomalies count more
        scam_score = round(
            0.3 * price_score +
            0.25 * spike_score +
            0.2 * rating_score +
            0.15 * bot_score +
            0.1 * llm_score, 2
        )

        return {
            "PriceHistoryFlags": price_flags,
            "ReviewSpikes": review_spikes,
            "RatingDistribution": rating_dist,
            "BotLanguage": bot_lang,
            "LLMReviewAnalysis": llm_results,
            "LLMAggregatedProsCons": agg_results,
            "ReviewSummary": summary,
            "ScamScore": scam_score
        }

