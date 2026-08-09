import json
import logging
import random
import string
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from typing import Dict, Any, List

# Setup logger
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("atlas.proxy")

OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen2.5:latest"

def generate_id() -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=16))

class AnthropicToOllamaHandler(BaseHTTPRequestHandler):
    """
    HTTP Request Handler translating Anthropic Messages API -> Ollama Chat API.
    """
    def log_message(self, format: str, *args: Any) -> None:
        # Override default server logs to print clean logger statements
        logger.info(format % args)

    def do_OPTIONS(self) -> None:
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key, anthropic-version")
        self.end_headers()

    def do_POST(self) -> None:
        if self.path != "/v1/messages":
            self.send_error(404, f"Endpoint {self.path} not supported")
            return

        content_length = int(self.headers.get("Content-Length", 0))
        post_data = self.rfile.read(content_length)
        
        try:
            anthropic_req = json.loads(post_data.decode("utf-8"))
        except json.JSONDecodeError as e:
            self.send_error(400, f"Invalid JSON payload: {e}")
            return

        logger.info(f"Intercepted Anthropic request. Stream={anthropic_req.get('stream', False)}")
        
        # Translate to Ollama API Request
        ollama_req = self._translate_request(anthropic_req)
        
        # Send request to Ollama
        try:
            req = urllib.request.Request(
                f"{OLLAMA_URL}/api/chat",
                data=json.dumps(ollama_req).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            response = urllib.request.urlopen(req)
        except urllib.error.URLError as e:
            logger.error(f"Failed to connect to local Ollama server: {e}")
            self.send_error(502, f"Ollama connection error. Ensure Ollama is running. Error: {e}")
            return

        # Handle Stream vs Non-Stream Response
        is_stream = anthropic_req.get("stream", False)
        
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream" if is_stream else "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        if is_stream:
            self._handle_stream(response)
        else:
            self._handle_non_stream(response)

    def _translate_request(self, req: Dict[str, Any]) -> Dict[str, Any]:
        """
        Translates Anthropic JSON structure into Ollama format.
        """
        messages = []
        
        # 1. Handle system prompt (prepending as system role message)
        if "system" in req and req["system"]:
            messages.append({"role": "system", "content": req["system"]})

        # 2. Add message history
        for msg in req.get("messages", []):
            role = msg.get("role")
            content = msg.get("content")
            
            # Map Anthropic user / assistant role
            # If content is a list (e.g. tool results or images), simplify it to text or format it
            simplified_content = ""
            tool_calls_reply = None
            
            if isinstance(content, list):
                simplified_parts = []
                for part in content:
                    if part.get("type") == "text":
                        simplified_parts.append(part.get("text", ""))
                    elif part.get("type") == "tool_result":
                        # Anthropic tool results are converted to content for Ollama
                        simplified_parts.append(f"Tool Result ({part.get('tool_use_id')}): {part.get('content', '')}")
                    elif part.get("type") == "tool_use":
                        # Anthropic representation of assistant requesting tool use
                        tool_calls_reply = {
                            "name": part.get("name"),
                            "arguments": part.get("input", {})
                        }
                simplified_content = "\n".join(simplified_parts)
            else:
                simplified_content = str(content)

            ollama_msg = {"role": role, "content": simplified_content}
            
            # If message was assistant calling a tool
            if tool_calls_reply:
                ollama_msg["tool_calls"] = [{"function": tool_calls_reply}]

            messages.append(ollama_msg)

        # 3. Convert tools schema if present
        ollama_tools = []
        for tool in req.get("tools", []):
            ollama_tools.append({
                "type": "function",
                "function": {
                    "name": tool.get("name"),
                    "description": tool.get("description", ""),
                    "parameters": tool.get("input_schema", {})
                }
            })

        # Construct final payload
        payload: Dict[str, Any] = {
            "model": DEFAULT_MODEL,
            "messages": messages,
            "stream": req.get("stream", False)
        }

        # Transfer options
        options: Dict[str, Any] = {}
        if "temperature" in req:
            options["temperature"] = req["temperature"]
        if "max_tokens" in req:
            options["num_predict"] = req["max_tokens"]
        if options:
            payload["options"] = options

        if ollama_tools:
            payload["tools"] = ollama_tools

        return payload

    def _handle_stream(self, response: Any) -> None:
        """
        Reads Ollama SSE chunks and yields Anthropic SSE format stream.
        """
        message_id = f"msg_{generate_id()}"
        
        # 1. Send message_start event
        self.wfile.write(b"event: message_start\n")
        self.wfile.write(f"data: {json.dumps({'type': 'message_start', 'message': {'id': message_id, 'type': 'message', 'role': 'assistant', 'model': DEFAULT_MODEL, 'content': [], 'stop_reason': None, 'stop_sequence': None, 'usage': {'input_tokens': 0, 'output_tokens': 0}}})}\n\n".encode("utf-8"))
        
        # 2. Send content_block_start event
        self.wfile.write(b"event: content_block_start\n")
        self.wfile.write(f"data: {json.dumps({'type': 'content_block_start', 'index': 0, 'content_block': {'type': 'text', 'text': ''}})}\n\n".encode("utf-8"))

        # Stream delta updates
        for line in response:
            if not line.strip():
                continue
            try:
                chunk = json.loads(line.decode("utf-8"))
                text = chunk.get("message", {}).get("content", "")
                
                # Check for tool calls
                tool_calls = chunk.get("message", {}).get("tool_calls")
                
                if text:
                    self.wfile.write(b"event: content_block_delta\n")
                    self.wfile.write(f"data: {json.dumps({'type': 'content_block_delta', 'index': 0, 'delta': {'type': 'text_delta', 'text': text}})}\n\n".encode("utf-8"))
                    self.wfile.flush()

                if tool_calls:
                    # If model decides to invoke tools, format it as Anthropic tool_use
                    for tc in tool_calls:
                        func = tc.get("function", {})
                        t_id = f"toolu_{generate_id()}"
                        
                        # Send content_block_start for tool use
                        self.wfile.write(b"event: content_block_start\n")
                        self.wfile.write(f"data: {json.dumps({'type': 'content_block_start', 'index': 1, 'content_block': {'type': 'tool_use', 'id': t_id, 'name': func.get('name'), 'input': func.get('arguments', {})}})}\n\n".encode("utf-8"))
                        self.wfile.flush()
            except Exception as e:
                logger.error(f"Error streaming response chunk: {e}")
                continue

        # 3. Close block and message
        self.wfile.write(b"event: content_block_stop\n")
        self.wfile.write(b"data: {\"type\": \"content_block_stop\", \"index\": 0}\n\n")
        
        self.wfile.write(b"event: message_delta\n")
        self.wfile.write(f"data: {json.dumps({'type': 'message_delta', 'delta': {'stop_reason': 'end_turn', 'stop_sequence': None}, 'usage': {'output_tokens': 1}})}\n\n".encode("utf-8"))
        
        self.wfile.write(b"event: message_stop\n")
        self.wfile.write(b"data: {\"type\": \"message_stop\"}\n\n")
        self.wfile.flush()

    def _handle_non_stream(self, response: Any) -> None:
        """
        Resolves non-streamed requests and sends back formatted JSON.
        """
        try:
            raw_data = response.read()
            ollama_res = json.loads(raw_data.decode("utf-8"))
            
            message_text = ollama_res.get("message", {}).get("content", "")
            tool_calls = ollama_res.get("message", {}).get("tool_calls", [])
            
            content_blocks = []
            if message_text:
                content_blocks.append({"type": "text", "text": message_text})
                
            for tc in tool_calls:
                func = tc.get("function", {})
                content_blocks.append({
                    "type": "tool_use",
                    "id": f"toolu_{generate_id()}",
                    "name": func.get("name"),
                    "input": func.get("arguments", {})
                })

            anthropic_res = {
                "id": f"msg_{generate_id()}",
                "type": "message",
                "role": "assistant",
                "model": DEFAULT_MODEL,
                "content": content_blocks,
                "stop_reason": "tool_use" if tool_calls else "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1}
            }
            
            self.wfile.write(json.dumps(anthropic_res).encode("utf-8"))
        except Exception as e:
            logger.error(f"Error handling non-streamed response: {e}")
            self.send_error(500, f"Error building response: {e}")

def run_server(port: int = 11435) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), AnthropicToOllamaHandler)
    logger.info(f"Starting Local translation proxy on http://127.0.0.1:{port} -> forwarding to Ollama at {OLLAMA_URL}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Proxy server stopped.")
    finally:
        server.server_close()

if __name__ == "__main__":
    import sys
    port = 11435
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            pass
    run_server(port)
