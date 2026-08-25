import requests
import time

# OpenRouter API Key
API_KEY = "Your API KEY"

# ✅ Model you want to use
MODEL = "mistralai/mistral-7b-instruct"  # API key

# Parsing Function
def parse_with_openrouter(dom_chunks, parse_description):
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    }

    parsed_results = []

    for i, chunk in enumerate(dom_chunks, start=1):
        prompt = (
            f"You are tasked with extracting specific information from the following text content:\n\n{chunk}\n\n"
            f"Instructions:\n"
            f"1. Extract only what matches this description: {parse_description}\n"
            f"2. No extra content or explanation\n"
            f"3. If nothing matches, return an empty string ('')"
        )

        payload = {
            "model": MODEL,
            "messages": [
                {"role": "user", "content": prompt}
            ]
        }

        response = requests.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload)

        if response.status_code == 200:
            result = response.json()["choices"][0]["message"]["content"]
            print(f"✅ Parsed batch {i} of {len(dom_chunks)}")
            parsed_results.append(result.strip())
        else:
            print(f"❌ Failed batch {i}: {response.text}")
            parsed_results.append("")

        time.sleep(1)  # Respect API limits

    return "\n".join(parsed_results)
