from dotenv import load_dotenv
import os
from supabase import create_client

load_dotenv()
supabaseID = os.getenv('SUPABASE_ID')
supabaseKey = os.getenv('SUPABASE_KEY')

class Database:
    def __init__(self, supabaseID, supabaseKey):
        self.supabaseID = supabaseID
        self.supabaseKey = supabaseKey
        self.client = create_client(self.supabaseID, self.supabaseKey)

    def signUp(self, name, email, password):
        self.client.table("users").insert({
            "email": email,
            "name": name,
            "password": password
        }).execute()

        result = self.client.table("users").select("*").limit(5).execute()
        return result.data

    def login(self, email, password):
        response = self.client.table("users").select("id, email, password").eq("email", email).execute()
        if not response.data:
            return "No account found"

        user = response.data[0]
        stored_password = user["password"]

        if stored_password == password:
            return f"Login successful for {user['email']}"
        else:
            return "Wrong password"

    def update_analyse(self, email, new_data):
        response = self.client.table("users").select("id, analyse").eq("email", email).execute()

        if not response.data:
            return "❌ No account found"

        user = response.data[0]
        user_id = user["id"]
        current_analyse = user["analyse"]

        if not current_analyse:
            updated_json = [new_data]
        else:
            try:
                existing = current_analyse if isinstance(current_analyse, list) else [current_analyse]
                existing.append(new_data)
                updated_json = existing
            except Exception:
                updated_json = [current_analyse, new_data]

        self.client.table("users").update({"analyse": updated_json}).eq("id", user_id).execute()
        return f"✅ Analyse updated for {email}"

    def delete_user(self, email):
        response = self.client.table("users").delete().eq("email", email).execute()

        if response.data:
            return f"User {email} deleted"
        else:
            return "No user found with that email"
