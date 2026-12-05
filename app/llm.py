import os

from dotenv import load_dotenv

load_dotenv()


def get_chat_model():
    provider = os.getenv("LLM_PROVIDER", "openai").lower()
    if provider == "gemini" or provider == "google":
        key = os.getenv("GOOGLE_API_KEY")
        if not key:
            return None
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=os.getenv("GOOGLE_MODEL", "gemini-2.0-flash"),
            google_api_key=key,
            temperature=0.2,
        )

    key = os.getenv("OPENAI_API_KEY")
    if not key:
        return None
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        api_key=key,
        temperature=0.2,
    )
