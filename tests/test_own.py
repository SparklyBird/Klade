"""Own servers. A small server plays llama.cpp, LM Studio, Ollama, vLLM and simple ones, the way each of them really answers."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.llm import LLMError, build_llm, own
from app.llm.remote import list_models, pick_default_model
from app.models import ProviderConfig

QWEN = "someone/Qwen4-35B-A3B-GGUF:Q4_K_M"
ANSWER = '{"items": ["Ieņēmumi 1 234,50\u2028EUR", "Доход"]}'
SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "string"}}}, "required": ["items"]}


class Played:
    """What the server says. pages: other addresses. refuse: names of fields it does not know."""

    def __init__(self, models, pages=None, refuse=(), answer=ANSWER, thinks=False, stream=True, before=None, error=None, wait=0.0):
        self.models, self.pages, self.refuse, self.answer = models, pages or {}, refuse, answer
        self.thinks, self.stream, self.before, self.error, self.wait = thinks, stream, before, error, wait
        self.asked, self.seen, self.closed = [], [], threading.Event()


@pytest.fixture
def serve():
    running = []
    own._KNOWN.clear()

    def start(**how):
        play = Played(**how)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def say(self, status, data, kind="application/json"):
                data = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                play.seen.append(self.path)
                if self.path == "/v1/models":
                    return self.say(200, play.models() if callable(play.models) else play.models)
                page = play.pages.get(self.path.split("?")[0])
                self.say(200 if page is not None else 404, (page() if callable(page) else page) if page is not None else {"error": "Unexpected endpoint"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                if self.path != "/v1/chat/completions":
                    page = play.pages.get(self.path)
                    return self.say(200 if page else 404, page(body) if page else {})
                play.asked.append(body)
                if play.before and (no := play.before(body)):
                    return self.say(*no)
                bad = next((n for n in play.refuse if n in body or n == "json_schema" and body.get("response_format", {}).get("type") == n), None)
                if bad:
                    return self.say(400, {"error": {"message": f"'{bad}' is not supported here"}})
                if not play.stream:
                    return self.say(200, {"choices": [{"message": {"content": play.answer}, "finish_reason": "stop"}]})
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()

                def event(d):
                    self.wfile.write(b"data: " + json.dumps(d, ensure_ascii=False).encode() + b"\n\n")
                    self.wfile.flush()
                try:
                    if play.wait:
                        time.sleep(play.wait)
                    left = body.get("max_tokens", 900)
                    if play.thinks:
                        for _ in range(min(left, 900)):
                            event({"choices": [{"delta": {"reasoning_content": "hm "}, "finish_reason": None}]})
                        left -= 900
                    if play.error:
                        event({"error": play.error})
                        return
                    if left > 0:
                        text = play.answer() if callable(play.answer) else play.answer
                        for piece in ([text[i:i + 3] for i in range(0, len(text), 3)] if isinstance(text, str) else text):
                            event({"choices": [{"delta": {"content": piece}, "finish_reason": None}]})
                    event({"choices": [{"delta": {}, "finish_reason": "stop" if left > 0 else "length"}]})
                    self.wfile.write(b"data: [DONE]\n\n")
                except (BrokenPipeError, ConnectionError):
                    play.closed.set()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        running.append(server)
        play.url = f"http://127.0.0.1:{server.server_port}/v1"
        return play
    yield start
    for s in running:
        s.shutdown()
        s.server_close()


def ask(url, model=None, **more):
    llm = build_llm(ProviderConfig(provider="custom", base_url=url, model=model, **more))
    return llm, llm.complete_json("Only JSON.", "Say it.", 900, SCHEMA)


def one(name=QWEN, **more):
    return {"object": "list", "data": [{"id": name, "object": "model", **more}]}


def props(n, sees=False):
    return {"/props": {"default_generation_settings": {"n_ctx": n}, "modalities": {"vision": sees}}}


def test_the_only_model_is_taken_without_choosing(serve):
    """A friend's server had one model, Klade saw it and still said "Choose a model in Settings"."""
    s = serve(models=one(owned_by="llamacpp", meta={"n_ctx_train": 262144}), pages=props(16384))
    assert list_models("custom", "", s.url) == [QWEN] and pick_default_model("custom", [QWEN]) == QWEN
    llm, got = ask(s.url)
    assert got["items"] == ["Ieņēmumi 1 234,50\u2028EUR", "Доход"]
    assert llm.model == QWEN and s.asked[0]["model"] == QWEN
    assert llm.context_tokens == 16384 and llm.max_output_tokens == 16384 // 3 and llm.blind        # what the server holds, not what the model could
    b = s.asked[0]
    assert b["reasoning_effort"] == "none" and b["chat_template_kwargs"] == {"enable_thinking": False} and b["response_format"]["json_schema"]["schema"] == SCHEMA
    assert [m["role"] for m in b["messages"]] == ["user"]


def test_settings_say_which_model_is_used(serve, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from app import server
    s = serve(models=one(), pages=props(8192))
    monkeypatch.setattr(server, "_load", dict)
    c = TestClient(server.app, base_url="http://127.0.0.1", headers={"X-Klade": "1"})
    for sent in ({"provider": "custom", "baseUrl": s.url}, {"baseUrl": s.url.replace("http://", "").replace("/v1", "/")}):
        r = c.post("/api/settings/models", json=sent).json()
        assert r["provider"] == "custom" and r["models"] == [QWEN] and r["defaultModel"] == QWEN
    assert server._view({"baseUrl": s.url})["providerLabel"] == "Own server"


@pytest.mark.parametrize("typed, meant", [
    ("127.0.0.1:8000", "http://127.0.0.1:8000/v1"), ("http://localhost:1234/", "http://localhost:1234/v1"), (" \"http://0.0.0.0:8000/v1/\" ", "http://127.0.0.1:8000/v1"),
    ("http://10.0.0.7:8080/v1/chat/completions", "http://10.0.0.7:8080/v1"), ("https://api.example.com/openai/v1", "https://api.example.com/openai/v1"), ("", "")])
def test_addresses_as_people_paste_them(typed, meant):
    assert own.address(typed) == meant


def test_near():
    assert all(own.near(f"http://{h}/v1") for h in ("127.0.0.1:1", "localhost:1", "192.168.1.5", "my-pc:80", "[::1]:80", "nas.local"))
    assert not own.near("https://api.example.com/v1") and not own.near("http://8.8.8.8/v1")


def test_lm_studio_the_loaded_model_and_its_real_size(serve):
    ids = ["text-embedding-nomic", "a-first", "loaded-one"]
    s = serve(models={"data": [{"id": i} for i in ids]}, refuse=("json_object",), pages={"/api/v0/models": {"data": [
        {"id": ids[0], "type": "embeddings", "state": "loaded"}, {"id": ids[1], "type": "llm", "state": "not-loaded", "max_context_length": 131072},
        {"id": ids[2], "type": "vlm", "state": "loaded", "max_context_length": 131072, "loaded_context_length": 4096}]}})
    llm, got = ask(s.url)
    assert llm.model == "loaded-one" and llm.context_tokens == 4096 and not llm.blind and got["items"]


def test_ollama_loads_the_model_first_and_then_tells_its_size(serve):
    there = []

    def before(body):
        there[:] = [{"model": body["model"], "context_length": 4096}]
    s = serve(models={"data": [{"id": "gemma4:12b", "owned_by": "library"}, {"id": "nomic-embed-text:latest"}]}, before=before, pages={"/api/ps": lambda: {"models": there}})
    llm, _ = ask(s.url)
    assert llm.model == "gemma4:12b" and llm.context_tokens == 4096
    assert s.asked[0]["max_tokens"] == 1 and "response_format" not in s.asked[0] and len(s.asked) == 2


def test_llama_router_takes_the_model_that_runs(serve):
    s = serve(models={"data": [{"id": "sleepy", "status": {"value": "unloaded"}, "context_length": 4096},
                               {"id": "busy", "status": {"value": "loaded"}, "context_length": 32768, "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}},
                               {"id": "decider", "status": {"value": "loaded"}, "context_length": 32768, "architecture": {"output_modalities": ["decisions"]}}]})
    llm, _ = ask(s.url)
    assert llm.model == "busy" and llm.context_tokens == 32768 and not llm.blind and len(s.asked) == 1
    llm, _ = ask(s.url, "sleepy")
    assert llm.model == "sleepy" and s.asked[-1]["model"] == "sleepy"


def test_vllm_and_servers_that_tell_nothing(serve):
    assert ask(serve(models=one(max_model_len=20000)).url)[0].context_tokens == 20000
    assert ask(serve(models=one()).url)[0].context_tokens == 8192


def test_fields_a_server_does_not_know_are_left_out_and_remembered(serve):
    s = serve(models=one(), refuse=("reasoning_effort", "chat_template_kwargs", "json_schema", "temperature"))
    assert ask(s.url)[1]["items"]
    assert s.asked[-1]["response_format"] == {"type": "json_object"} and set(s.asked[-1]) == {"model", "messages", "max_tokens", "stream", "response_format"}
    n = len(s.asked)
    assert ask(s.url)[1]["items"] and len(s.asked) == n + 1
    s = serve(models=one(), refuse=("response_format",), stream=False)
    assert ask(s.url)[1]["items"] and "response_format" not in s.asked[-1]


def test_the_newer_name_of_the_limit(serve):
    s = serve(models=one(), before=lambda b: (400, {"error": {"message": "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."}}) if "max_tokens" in b else None, stream=False)
    assert ask(s.url)[1]["items"] and s.asked[-1]["max_completion_tokens"] == 900 and "reasoning_effort" in s.asked[-1]


def test_a_model_that_thinks_anyway_gets_more_room(serve):
    s = serve(models=one(max_model_len=32768), thinks=True)
    assert ask(s.url)[1]["items"]
    assert [b["max_tokens"] for b in s.asked] == [900, 5600]
    assert ask(s.url)[1]["items"] and s.asked[-1]["max_tokens"] == 5600 and len(s.asked) == 3          # the next time at once
    s = serve(models=one(max_model_len=2000), thinks=True, answer="")
    with pytest.raises(LLMError, match="only thought"):
        ask(s.url)
    s = serve(models=one(), answer="<think>Let me see.</think>" + ANSWER)
    assert ask(s.url)[1]["items"]


def test_stop_works_while_the_server_is_silent(serve):
    s = serve(models=one(), wait=6)
    llm = build_llm(ProviderConfig(provider="custom", base_url=s.url))
    stop = threading.Event()
    llm.should_stop = stop.is_set
    threading.Timer(0.5, stop.set).start()
    start = time.monotonic()
    with pytest.raises(LLMError, match="Cancelled"):
        llm.complete_json("a", "b", 100, SCHEMA)
    assert time.monotonic() - start < 3


def test_stop_ends_the_writing_on_the_server_too(serve):
    def slowly():
        for i in range(4000):
            time.sleep(0.01)
            yield f"word{i} "
    s = serve(models=one(), answer=slowly)
    llm = build_llm(ProviderConfig(provider="custom", base_url=s.url))
    counted, stop = [], threading.Event()
    llm.on_tokens = lambda n, rate: (counted.append((n, rate)), stop.set() if n >= 20 else None)
    llm.should_stop = stop.is_set
    with pytest.raises(LLMError, match="Cancelled"):
        llm.complete("a", "b", 100, SCHEMA)
    assert counted[0][0] == 10 and counted[-1][1] > 0 and s.closed.wait(5)


def test_going_in_circles_is_cut(serve):
    s = serve(models=one(), answer=lambda: ['{"items": ["first", "'] + ["the same words again "] * 3000)
    llm = build_llm(ProviderConfig(provider="custom", base_url=s.url))
    raw = llm.complete("a", "b", 4000, SCHEMA)
    assert llm.circled and len(raw) < 2000 and s.closed.wait(5)


@pytest.mark.parametrize("status, said, told", [
    (400, {"error": {"code": 400, "message": "the request exceeds the available context size (4096 tokens), try increasing it", "n_ctx": 4096}}, "does not fit the model's context"),
    (400, {"error": {"message": "This model's maximum context length is 2048 tokens. However, you requested 3000 tokens."}}, "does not fit the model's context"),
    (404, {"error": {"message": "model 'x' not found"}}, "does not know the model"),
    (401, {"error": "Unauthorized"}, "wants an API key"),
    (507, "<html><b>Out of memory</b></html>".encode(), "error 507: .*Out of memory")])
def test_what_went_wrong_is_said_in_words(serve, status, said, told):
    s = serve(models=one(), before=lambda b: (status, said))
    with pytest.raises(LLMError, match=told):
        ask(s.url)
    assert len(s.asked) == 1
    if "context" in told:                                       # and the next try makes smaller parts
        assert build_llm(ProviderConfig(provider="custom", base_url=s.url)).context_tokens in (4096, 2048)


def test_errors_in_the_middle_of_an_answer(serve):
    with pytest.raises(LLMError, match="ran out of paper"):
        ask(serve(models=one(), error={"code": 501, "message": "ran out of paper"}).url)


def test_a_model_that_is_still_loading_is_waited_for(serve):
    late = []

    def before(body):
        late.append(1)
        return (503, {"error": {"message": "Loading model", "code": 503}}) if len(late) < 2 else None
    assert ask(serve(models=one(), before=before).url)[1]["items"]


def test_no_server_no_list_no_model(serve):
    with pytest.raises(LLMError, match="No server answers at http://127.0.0.1:9/v1"):
        ask("127.0.0.1:9")
    with pytest.raises(LLMError, match="no list of models"):
        ask(serve(models={"hello": 1}).url)
    with pytest.raises(LLMError, match="no model yet"):
        ask(serve(models={"data": []}).url)
    s = serve(models={"hello": 1})
    assert ask(s.url, "named-by-hand")[1]["items"]               # no list, but it answers
    with pytest.raises(LLMError):
        ask("http://[broken")


def test_pictures(serve):
    s = serve(models=one(), pages=props(8192, True))
    llm = build_llm(ProviderConfig(provider="custom", base_url=s.url))
    llm.complete("a", "b", 100, SCHEMA, images=[b"PNG"])
    assert [p["type"] for p in s.asked[0]["messages"][0]["content"]] == ["image_url", "text"]
    s = serve(models=one(), before=lambda b: (500, {"error": {"message": "image input is not supported - hint: you may need to provide the mmproj"}}))
    llm = build_llm(ProviderConfig(provider="custom", base_url=s.url))
    with pytest.raises(LLMError, match="mmproj"):
        llm.complete("a", "b", 100, SCHEMA, images=[b"PNG"])
    assert len(s.asked) == 1


def test_llama_counts_tokens(serve):
    s = serve(models=one(), pages={**props(8192), "/tokenize": lambda b: {"tokens": b["content"].split()}})
    assert build_llm(ProviderConfig(provider="custom", base_url=s.url)).count_tokens("a b c") == 3
    llm = build_llm(ProviderConfig(provider="custom", base_url=serve(models=one()).url))
    assert llm.count_tokens("a b c") is None and llm._counts is False


def test_other_providers_choose_too():
    assert pick_default_model("openrouter", ["a/b", "openrouter/auto"]) == "openrouter/auto"
    assert pick_default_model("groq", ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "whisper-large-v3"]) == "openai/gpt-oss-120b"
    assert pick_default_model("xai", ["grok-4-0709", "grok-4.5", "grok-4.5-mini", "grok-2-image"]) == "grok-4.5"
    assert pick_default_model("anthropic", ["claude-sonnet-4-20250514", "claude-sonnet-4-5"]) == "claude-sonnet-4-5"
