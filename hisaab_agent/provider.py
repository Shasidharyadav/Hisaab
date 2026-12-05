"""One server-side Gemini authentication route for the launch configuration."""
import os


def api_key():
    return os.getenv('GOOGLE_API_KEY', '').strip() or os.getenv('GEMINI_API_KEY', '').strip()


def provider():
    # A cloud project is explicit configuration, not proof of ADC or entitlement.
    if os.getenv('GOOGLE_CLOUD_PROJECT', '').strip():
        return 'vertex'
    if os.getenv('HISAAB_MODE', 'local') == 'local' and not os.getenv('K_SERVICE'):
        if api_key():
            return 'developer'
    return None


def ai_configured():
    return provider() is not None


def planner_model():
    return os.getenv('GEMINI_PLANNER_MODEL') or 'gemini-3.5-flash-lite'


def live_model():
    return os.getenv('GEMINI_LIVE_MODEL') or 'gemini-3.8-live'


def configure_adk():
    """Align implicit SDK/ADK authentication with the selected route.

    Configuration is fixed for the lifetime of the process. Normalize the SDK
    flags before model creation; in cloud mode discard competing key variables
    from this process so the SDK uses ADC. Never retry on a different backend.
    """
    selected = provider()
    if selected is None:
        raise RuntimeError('Gemini credentials not configured.')
    vertex = selected == 'vertex'
    if vertex:
        os.environ.pop('GOOGLE_API_KEY', None)
        os.environ.pop('GEMINI_API_KEY', None)
        if not os.getenv('GOOGLE_CLOUD_LOCATION'):
            os.environ['GOOGLE_CLOUD_LOCATION'] = 'us-central1'
    else:
        os.environ['GOOGLE_API_KEY'] = api_key()
        os.environ.pop('GEMINI_API_KEY', None)
    os.environ['GOOGLE_GENAI_USE_VERTEXAI'] = 'true' if vertex else 'false'
    os.environ['GOOGLE_GENAI_USE_ENTERPRISE'] = 'true' if vertex else 'false'
    return selected


def create_client():
    selected = configure_adk()
    from google import genai
    if selected == 'vertex':
        return genai.Client(
            vertexai=True,
            project=os.environ['GOOGLE_CLOUD_PROJECT'],
            location=os.environ['GOOGLE_CLOUD_LOCATION'],
        )
    return genai.Client(vertexai=False, api_key=api_key())
