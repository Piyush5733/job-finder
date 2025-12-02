# src/helper.py
import fitz  # PyMuPDF
import os
from dotenv import load_dotenv

# Try import groq but don't crash at import time
try:
    from groq import Groq
    _HAS_GROQ = True
except Exception:
    Groq = None
    _HAS_GROQ = False

load_dotenv()

# Read env vars but don't raise on import
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
# Allow override of model name; default to a current/generic model name.
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")

# Create client only if possible
_groq_client = None
if _HAS_GROQ and GROQ_API_KEY:
    try:
        _groq_client = Groq(api_key=GROQ_API_KEY)
    except Exception:
        _groq_client = None
else:
    _groq_client = None


def extract_text_from_pdf(uploaded_file):
    """
    Extract text from a Streamlit UploadedFile or file-like object.
    Returns the text (string). If extraction fails, returns an informative string.
    """
    try:
        # uploaded_file is a stream-like object from Streamlit
        file_bytes = uploaded_file.read()
        if not file_bytes:
            return ""
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        text_parts = []
        for page in doc:
            text_parts.append(page.get_text())
        return "\n".join(text_parts).strip()
    except Exception as e:
        # Return a short error string instead of raising to keep Streamlit from crashing on import
        return f"[ERROR extracting PDF text: {e}]"


def ask_openai(prompt, max_tokens=500, temperature=0.5):
    """
    Send prompt to LLM and return response text.
    If Groq client isn't configured, returns an informative string (so Streamlit UI can show it).
    """
    if _groq_client is None:
        return (
            "[LLM client not configured: set GROQ_API_KEY in your .env or export it. "
            "This app was designed to use Groq. See README for details.]"
        )

    try:
        response = _groq_client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        # Robust extraction
        try:
            return response.choices[0].message["content"]
        except Exception:
            try:
                return response.choices[0].message.content
            except Exception:
                return str(response)
    except Exception as e:
        return f"[ERROR calling LLM: {e}]"
