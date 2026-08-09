import subprocess
import time
import urllib.request
import json
import sys

def test_proxy_translation():
    print("[*] Launching local proxy for integration testing...")
    # Spawn proxy server on a test port (11439)
    proxy_proc = subprocess.Popen(
        [sys.executable, "atlas/cli/proxy.py", "11439"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    time.sleep(2)  # Allow server to initialize

    try:
        # Check connection
        print("[*] Sending mock Anthropic Messages POST payload to http://127.0.0.1:11439/v1/messages...")
        url = "http://127.0.0.1:11439/v1/messages"
        payload = {
            "model": "claude-3-5-sonnet-20241022",
            "messages": [
                {"role": "user", "content": "What is the capital of France? Reply in one word."}
            ],
            "max_tokens": 10,
            "stream": False
        }
        
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-API-Key": "test"},
            method="POST"
        )
        
        response = urllib.request.urlopen(req, timeout=60)
        res_data = json.loads(response.read().decode("utf-8"))
        
        print("[OK] Response payload received successfully:")
        print(json.dumps(res_data, indent=2))
        
        # Verify model attribute is returned
        assert "model" in res_data
        print(f"[OK] Active model reported in proxy response: {res_data['model']}")
        
    except Exception as e:
        print(f"[FAIL] Proxy integration test failed: {e}")
        print("    Please ensure Ollama is running and qwen2.5:latest is installed locally.")
        sys.exit(1)
    finally:
        proxy_proc.terminate()
        proxy_proc.wait()
        print("[*] Test proxy server terminated.")

if __name__ == "__main__":
    test_proxy_translation()
