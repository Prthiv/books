import urllib.request
import json
import sys

try:
    # Set a small timeout so it fails fast if server is offline
    res = urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3)
    data = json.loads(res.read().decode('utf-8'))
    models = [m['name'] for m in data.get('models', [])]
    
    # Check if target model or close variations are loaded
    if not any("qwen2.5:latest" in m for m in models):
        print("MISSING_MODEL")
    else:
        print("OLLAMA_OK")
except Exception:
    print("CONNECTION_FAILED")
    sys.exit(1)
