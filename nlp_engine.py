import json
import os
import time
import random
import google.genai as genai
from google.genai import types
from google.genai import errors


# Compatibility shim: provide GenerativeModel if missing
if not hasattr(genai, "GenerativeModel"):
    try:
        from google.genai import GenerativeModel as _GenModel
        genai.GenerativeModel = _GenModel  # type: ignore
    except Exception:
        class _GenModel:
            def __init__(self, model_name: str):
                self._model_name = model_name
                self._client = genai.Client()

            def generate_content(self, contents: str):
                return self._client.models.generate_content(
                    model=self._model_name,
                    contents=contents
                )

        genai.GenerativeModel = _GenModel  # type: ignore


class NLPEngine:

    def __init__(self, api_key=None):
        print("Initializing NLP Engine (The Brain)...")

        self.api_key = api_key or os.getenv("GEMINI_API_KEY")

        if self.api_key:
            try:
                self.client = genai.Client(api_key=self.api_key)

                print("[Info] Connected successfully to Google GenAI client.")
                print("[Info] Available Models:")

                try:
                    for m in self.client.models.list():
                        if "gemini" in m.name.lower():
                            print(f"  - {m.name}")

                except Exception as e:
                    print(f"[Warning] Could not list models: {e}")

            except Exception as e:
                print(f"[Error] Failed to initialize GenAI client: {e}")
                self.client = None

        else:
            print("WARNING: No Gemini API Key found.")
            self.client = None

    # --------------------------------------------------
    # STANDARD GEMINI GENERATION WITH RETRIES
    # --------------------------------------------------

    def _generate(self, prompt: str, retries: int = 3) -> str:

        if not self.client:
            raise RuntimeError("Gemini client unavailable.")

        primary_model = os.getenv(
            "GEMINI_MODEL",
            "gemini-2.5-flash"
        )

        fallback_model = os.getenv(
            "GEMINI_FALLBACK_MODEL",
            "gemini-2.5-flash-lite"
        )

        models_to_try = []

        if primary_model:
            models_to_try.append(primary_model)

        if fallback_model and fallback_model not in models_to_try:
            models_to_try.append(fallback_model)

        last_error = None

        for model in models_to_try:

            for attempt in range(retries + 1):

                try:
                    response = self.client.models.generate_content(
                        model=model,
                        contents=prompt
                    )

                    return response.text or ""

                except errors.APIError as e:

                    last_error = e

                    if e.code == 404:
                        print(
                            f"[Warning] Model {model} not found. "
                            "Trying fallback model."
                        )
                        break

                    elif e.code in [429, 500, 503, 504]:

                        if attempt < retries:
                            sleep_time = (2 ** attempt) + random.random()

                            print(
                                f"[Warning] API error {e.code} "
                                f"on {model}. Retrying in "
                                f"{sleep_time:.2f}s..."
                            )

                            time.sleep(sleep_time)

                        else:
                            print(
                                f"[Error] Max retries reached "
                                f"for model {model}."
                            )

                    else:
                        raise

        if last_error:
            raise last_error

        raise Exception("All models and retries failed.")

    # --------------------------------------------------
    # GEMINI FUNCTION-CALLING SAFETY AGENT
    # --------------------------------------------------

    def run_safety_agent(
        self,
        user_query: str,
        tenant_id: int,
        tool_functions: dict,
        policy_context: str = ""
    ) -> str:
        """Run Gemini with controlled, multi-round HSE tool calling."""

        if not self.client:
            return "Gemini client unavailable."

        declarations = [
            types.FunctionDeclaration(
                name="get_incident_details",
                description=(
                    "Retrieve one incident belonging "
                    "to the authenticated tenant."
                ),
                parameters_json_schema={
                    "type": "object",
                    "properties": {
                        "incident_id": {"type": "integer"}
                    },
                    "required": ["incident_id"]
                }
            ),
            types.FunctionDeclaration(
                name="search_safety_policy",
                description=(
                    "Search safety policies for "
                    "the authenticated tenant."
                ),
                parameters_json_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"}
                    },
                    "required": ["query"]
                }
            ),
            types.FunctionDeclaration(
                name="get_pending_reviews",
                description=(
                    "Retrieve pending reviews for "
                    "the authenticated tenant."
                ),
                parameters_json_schema={
                    "type": "object",
                    "properties": {}
                }
            )
        ]

        tools = [
            types.Tool(function_declarations=declarations)
        ]

        config = types.GenerateContentConfig(
            tools=tools,
            system_instruction=(
                "You are an HSE Safety Assistant. "
                "Use the provided retrieved policy context "
                "when answering safety policy questions. "
                "Use tools when additional incident or policy "
                "data is needed. "
                "Never invent incident details, policy rules, "
                "penalties, or fines. "
                "If the retrieved policy context does not "
                "contain the answer, clearly say so. "
                "A human HSE Manager makes final incident decisions. "
                "Never approve, dismiss, or modify incidents. "
                "Never request or expose another tenant's information."
            )
        )

        model = os.getenv(
            "GEMINI_MODEL",
            "gemini-2.5-flash"
        )

        # Include retrieved policy evidence in the initial prompt.
        safe_policy_context = (
            policy_context.strip()
            if isinstance(policy_context, str)
            else ""
        )

        if not safe_policy_context:
            safe_policy_context = (
                "No relevant policy documents were retrieved. "
                "Do not invent policy information."
            )

        agent_prompt = f"""
USER QUESTION:
{user_query}

RETRIEVED SAFETY POLICY CONTEXT:
{safe_policy_context}

INSTRUCTIONS:
1. Answer the user's question using the retrieved policy context.
2. Do not invent policy rules, penalties, fines, or section numbers.
3. If the policy context does not contain the answer,
   explicitly say that the current retrieved policies do not specify it.
4. If additional incident information is needed, use the available tools.
5. Never make final incident approval or dismissal decisions.
"""

        # Initialize conversation with policy evidence.
        contents = [
            types.Content(
                role="user",
                parts=[
                    types.Part.from_text(text=agent_prompt)
                ]
            )
        ]

        try:
            response = self.client.models.generate_content(
                model=model,
                contents=contents,
                config=config
            )

            for _ in range(4):

                function_calls = response.function_calls or []

                if not function_calls:
                    return response.text or "No response generated."

                if (
                    not response.candidates
                    or not response.candidates[0].content
                ):
                    return "Gemini returned an incomplete tool response."

                # Append Gemini's function-call message.
                contents.append(
                    response.candidates[0].content
                )

                function_response_parts = []

                for call in function_calls:

                    name = call.name
                    arguments = dict(call.args or {})

                    if name not in tool_functions:
                        result = {
                            "error": "Tool not authorized."
                        }
                    else:
                        try:
                            result = tool_functions[name](**arguments)

                            result = json.loads(
                                json.dumps(result, default=str)
                            )

                        except Exception as tool_error:
                            result = {
                                "error": str(tool_error)
                            }

                    function_response_parts.append(
                        types.Part.from_function_response(
                            name=name,
                            response={
                                "result": result
                            }
                        )
                    )

                # Send function results back to Gemini.
                contents.append(
                    types.Content(
                        role="user",
                        parts=function_response_parts
                    )
                )

                response = self.client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config
                )

            return (
                response.text
                or "Maximum tool-call rounds reached."
            )

        except Exception as e:
            print(f"[Error] Safety agent failed: {e}")
            return "Safety agent temporarily unavailable."

    # --------------------------------------------------
    # EXISTING COMPLIANCE ANALYSIS
    # --------------------------------------------------

    def analyze_compliance(
        self,
        user_query: str,
        detections: list,
        policy_context: str
    ) -> str:

        if not self.client or not hasattr(self.client, "models"):
            return "⚠️ **Error:** Gemini client unavailable."

        if detections:

            detected_items = [
                f"{item['object']} "
                f"(Confidence: {item.get('confidence', 'N/A')}%)"
                for item in detections
            ]

            objects_str = ", ".join(detected_items)

            prompt = f"""
You are an expert AI Construction Safety Officer.
Analyze the following site situation based on camera detections.

### INPUT DATA:
- **User Question:** {user_query}
- **Camera Detections:** {objects_str}

### RETRIEVED COMPANY SAFETY POLICIES (RAG Context):
{policy_context}

---
### STRICT RULES:
- Use only the camera detections and policy text.
- Do not invent incident IDs, camera IDs, timestamps,
  frame counts, durations, or filenames.
- Do not assume heavy machinery or vehicles are present
  unless a detection says so.
- Helmet violations in active zones decide the verdict.
- If a worker is flagged as Safe Zone Exempt or located
  within a designated Safe Rest Zone under Section 1.5,
  classify them as COMPLIANT.
- If every helmet detection is compliant and the only issue
  is a missing hi-vis vest with no machinery or vehicle detected,
  the verdict must be UNCERTAIN.
- Detections or workers marked "(low confidence)" or "REVIEW"
  are unverified. If present, verdict must be UNCERTAIN
  unless a confident helmet violation already makes it
  VIOLATION DETECTED. Recommend supervisor snapshot review first.
- Never describe an unverified detection as confirmed.
- Use only risk levels explicitly stated in Section 2.1.
- If the policy does not state a risk level, write
  "Not specified in policy".
### REQUIRED OUTPUT FORMAT:

# 🚨 Safety Incident Report

| 🔴 STATUS | ⚠️ RISK | 🎯 CONFIDENCE | ⏱️ SOURCE |
| :---: | :---: | :---: | :---: |
| **<COMPLIANT / VIOLATION DETECTED / UNCERTAIN>** | **<LOW / MEDIUM / HIGH / CRITICAL / Not specified in policy>** | **<top relevant confidence %>** | **<Single snapshot or Video>** |

---

## 🔍 What was detected

| Item | Result |
| --- | --- |
| Helmet | <Worn / Missing / Not detected> |
| Hi-vis vest | <Worn / Missing / Not detected> |
| Rest zone | <Safe Zone Exemption / Active zone / Not specified> |

## 📖 Policy basis

> **<Section name>:** "<Relevant policy quote or summary>"

*Source: <exact source filename(s)>*

## ✅ Recommended actions

1. Supervisor verification.
2. Corrective action based on policy.
3. Applicable policy-based follow-up.

## ⚠️ Limitations

Automated CV/RAG detection; lighting conditions,
occlusion, or similar headgear may affect accuracy.
"""

        else:

            prompt = f"""
You are an expert AI Construction Safety Officer.
The user is asking a general safety policy question.

### INPUT DATA:
- **User Question:** {user_query}

### RETRIEVED COMPANY SAFETY POLICIES (RAG Context):
{policy_context}

---

### REQUIRED OUTPUT FORMAT:

# 📖 Safety Policy Guidance

## Summary

<Direct 1-3 sentence answer to the user's question.>

## Policy Basis

> **<Section / Rule>:** "<Relevant rule or procedure>"

*Source: <exact source filename(s)>*

## Key Points

- <Bullet point 1>
- <Bullet point 2>

If the context does not contain the answer,
clearly state that it is not covered in the
current safety policies.
"""

        print(
            "[Info] Sending structured RAG prompt to Gemini LLM..."
        )

        try:
            return self._generate(prompt)

        except Exception as e:

            print(f"[Error] Gemini generation failed: {e}")

            return (
                "The AI model is temporarily busy. "
                "Here are the relevant policy excerpts:\n\n"
                f"{policy_context}"
            )


# --------------------------------------------------
# DIRECT EXECUTION
# --------------------------------------------------

if __name__ == "__main__":

    from dotenv import load_dotenv

    load_dotenv()

    dummy_detections = [
        {
            "object": "no_helmet",
            "confidence": 95.0
        }
    ]

    dummy_policy = (
        "SECTION 1.1: All workers must wear safety helmets "
        "at all times. Penalty is $50."
    )

    dummy_query = (
        "Is this worker complying with safety rules?"
    )

    engine = NLPEngine(
        api_key=os.getenv("GEMINI_API_KEY")
    )

    report = engine.analyze_compliance(
        dummy_query,
        dummy_detections,
        dummy_policy
    )

    print("\n" + report)
