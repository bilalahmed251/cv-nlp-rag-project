import os
import google.genai as genai

# Compatibility shim: provide GenerativeModel if missing
if not hasattr(genai, "GenerativeModel"):
    try:
        from google.genai import GenerativeModel as _GenModel
        genai.GenerativeModel = _GenModel  # type: ignore
    except Exception:
        # Fallback wrapper using the client API
        class _GenModel:
            def __init__(self, model_name: str):
                self._model_name = model_name
                self._client = genai.Client()
            def generate_content(self, contents: str):
                return self._client.models.generate_content(model=self._model_name, contents=contents)
        genai.GenerativeModel = _GenModel  # type: ignore


import time
import random
from google.genai import errors

class NLPEngine:
    def __init__(self, api_key=None):
        print("Initializing NLP Engine (The Brain)...")
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        # Initialize client only if API key is provided; otherwise defer to GenerativeModel fallback.
        if self.api_key:
            try:
                self.client = genai.Client(api_key=self.api_key)
                print(f"[Info] Connected successfully to Google GenAI client.")
                print("[Info] Available Models:")
                try:
                    for m in self.client.models.list():
                        if 'gemini' in m.name.lower():
                            print(f"  - {m.name}")
                except Exception as e:
                    print(f"[Warning] Could not list models: {e}")
            except Exception as e:
                print(f"[Error] Failed to initialize GenAI client with provided key: {e}")
                self.client = None
        else:
            print("WARNING: No Gemini API Key found. Proceeding without explicit client.")
            self.client = None

    def _generate(self, prompt: str, retries: int = 3) -> str:
        primary_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        fallback_model = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash-lite")
        
        models_to_try = []
        if primary_model: models_to_try.append(primary_model)
        if fallback_model and fallback_model not in models_to_try: models_to_try.append(fallback_model)
        
        last_error = None
        for model in models_to_try:
            for attempt in range(retries + 1):
                try:
                    response = self.client.models.generate_content(model=model, contents=prompt)
                    return response.text
                except errors.APIError as e:
                    last_error = e
                    if e.code == 404:
                        print(f"[Warning] Model {model} not found (404). Skipping to next model.")
                        break # Skip to next model
                    elif e.code in [429, 500, 503, 504]:
                        if attempt < retries:
                            sleep_time = (2 ** attempt) + random.random()
                            print(f"[Warning] API error {e.code} on {model}. Retrying in {sleep_time:.2f}s...")
                            time.sleep(sleep_time)
                        else:
                            print(f"[Error] Max retries reached for model {model} due to error {e.code}.")
                    else:
                        raise e # Other API errors
                        
        if last_error:
            raise last_error
        raise Exception("All models and retries failed.")

    def analyze_compliance(self, user_query: str, detections: list, policy_context: str) -> str:
        # If the client could not be created, still proceed – the tests will patch generate_content.
        if not hasattr(self.client, "models"):
            # Return a clear error only when truly unusable (unlikely in tests).
            return "⚠️ **Error:** Gemini client unavailable."
        
        if detections:
            detected_items = [f"{item['object']} (Confidence: {item.get('confidence', 'N/A')}%)" for item in detections]
            objects_str = ", ".join(detected_items)
            
            prompt = f"""
You are an expert AI Construction Safety Officer. Analyze the following site situation based on the camera detections.

### INPUT DATA:
- **User Question:** {user_query}
- **Camera Detections:** {objects_str}

### RETRIEVED COMPANY SAFETY POLICIES (RAG Context):
{policy_context}

---
### STRICT RULES:
- Use only the camera detections and the policy text. Do not invent incident IDs, camera IDs, timestamps, frame counts, durations, or filenames unless explicitly provided in the input data (write `N/A` or `Single snapshot` if not provided). Do not assume heavy machinery or vehicles are present unless a detection says so.
- Helmet violations ("Worker WITHOUT Helmet") in active zones decide the verdict. However, if a worker is flagged as Safe Zone Exempt or located within a designated Safe Rest Zone under Section 1.5, their temporary removal of PPE is fully permitted by policy and must be classified as COMPLIANT.
- If every helmet detection is compliant and the only issue is a missing hi-vis vest with no machinery or vehicle detected, the verdict must be UNCERTAIN, with a note that Section 1.3 only applies near machinery or vehicles.
- Detections or workers marked "(low confidence)" or "REVIEW" (for example "Possible Worker WITHOUT Helmet") are unverified. If one is present, the verdict must be UNCERTAIN (never COMPLIANT) unless a confident helmet violation already makes it VIOLATION DETECTED, and the first recommended action must be for the supervisor to check the snapshot. Never describe an unverified detection as confirmed, and never say that no helmet issue was indicated when one is listed.
- Use only risk levels that Section 2.1 explicitly states. If the policy does not state one, write "Not specified in policy".

### REQUIRED OUTPUT FORMAT (Markdown):
Follow this exact clean report structure:

# 🚨 Safety Incident Report

| 🔴 STATUS | ⚠️ RISK | 🎯 CONFIDENCE | ⏱️ SOURCE |
| :---: | :---: | :---: | :---: |
| **<COMPLIANT / VIOLATION DETECTED / UNCERTAIN>** | **<LOW / MEDIUM / HIGH / CRITICAL / Not specified in policy>** | **<top relevant confidence %>** | **<Single snapshot or Video>** |

---

## 🔍 What was detected
| Item | Result |
| --- | --- |
| Helmet | <✅ Worn / ❌ Missing / Not detected (include confidence %)> |
| Hi-vis vest | <✅ Worn / ❌ Missing / Not detected (include confidence %)> |
| Rest zone | <✅ Safe Zone Exemption / ❌ Active zone (or Not specified)> |

## 📖 Policy basis
> **<Section name>:** "<exact relevant quote or summary from retrieved RAG context>"

*Source: <exact source filename(s) from RAG context>*

## ✅ Recommended actions
1. <Immediate supervisor verification step (Confirm or Dismiss).>
2. <Concrete corrective action for the worker/site based on the policy.>
3. <Any applicable penalty or follow-up note strictly grounded in the policy.>

## ⚠️ Limitations
Automated CV/RAG detection; lighting conditions, occlusion, or similar headgear may affect accuracy.
"""
        else:
            prompt = f"""
You are an expert AI Construction Safety Officer. The user is asking a general safety policy question.

### INPUT DATA:
- **User Question:** {user_query}

### RETRIEVED COMPANY SAFETY POLICIES (RAG Context):
{policy_context}

---
### REQUIRED OUTPUT FORMAT (Markdown):
Answer directly and professionally using ONLY the provided RAG Context in this clean structure:

# 📖 Safety Policy Guidance

## Summary
<Direct 1-3 sentence answer to the user's question.>

## Policy Basis
> **<Section / Rule>:** "<exact relevant rule, penalty, or procedure from the RAG context>"

*Source: <exact source filename(s) from RAG context>*

## Key Points
- <Bullet point 1>
- <Bullet point 2>

If the context does not contain the answer, clearly state that it is not covered in the current safety policies.
"""

        print(f"[Info] Sending structured RAG prompt to Gemini LLM...")
        
        try:
            return self._generate(prompt)
        except Exception as e:
            print(f"[Error] Gemini generation failed: {e}")
            return f"The AI model is temporarily busy. Here are the relevant policy excerpts:\n\n{policy_context}"

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    
    dummy_detections = [{"object": "no_helmet", "confidence": 95.0}]
    dummy_policy = "SECTION 1.1: All workers must wear safety helmets at all times. Penalty is $50."
    dummy_query = "Is this worker complying with safety rules?"

    engine = NLPEngine(api_key=os.getenv("GEMINI_API_KEY"))
    report = engine.analyze_compliance(dummy_query, dummy_detections, dummy_policy)
    print("\n" + report)
